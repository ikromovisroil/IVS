"""
Tarix: amal bajarilgan paytdagi tashkilot/departament/lavozim keyin ham ko'rinadi — xodim ko'chsa ham, o'chirilsa ham.
(main/positions.py: EmployeePosition, TechnicsHolder)

    ./venv/Scripts/python.exe manage.py test main.tests.test_history
"""
from io import BytesIO

from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from main.employee_lifecycle import deactivate_employee
from main.models import (Deed, DeedConsent, Directorate, Division, Employee, EmployeePosition, Material,
                         MaterialMovement, Order, Rank, Technics, TechnicsHolder)
from main.positions import PositionBook, movement_places, place_text
from main.testing import make_department, make_employee, make_goal, make_org, make_region


@override_settings(CONTEXT_CACHE_SECONDS=0)
class HistoryTests(TestCase):
    def setUp(self):
        self.region = make_region("Toshkent")
        self.org, self.new_org = make_org("worker", "IVC"), make_org("client", "Yangi tashkilot")
        self.dep = make_department(self.org, self.region, "Eski departament")
        self.dir = Directorate.objects.create(department=self.dep, name="Eski boshqarma")
        self.div = Division.objects.create(directorate=self.dir, name="Eski xona")
        self.new_dep = make_department(self.new_org, self.region, "Yangi departament")
        self.rank, self.new_rank = Rank.objects.create(name="Muhandis"), Rank.objects.create(name="Direktor")
        self.admin_user, self.admin = make_employee(self.org, self.region, superuser=True, last="Admin",
                                                     perms=["main.shop_employee"])
        _, self.emp = make_employee(self.org, self.region, last="Ko'chuvchi")
        self.emp.division, self.emp.rank = self.div, self.rank
        self.emp.save()
        # O'tmishdagi joyi sinov davomidagi ko'chishdan aniq oldin boshlangan bo'lsin (Windows soati aniqligi past)
        self.start = timezone.now() - timezone.timedelta(days=30)
        EmployeePosition.objects.filter(employee=self.emp, date_to__isnull=False).delete()
        EmployeePosition.objects.filter(employee=self.emp).update(date_from=self.start)
        self.acted = timezone.now() - timezone.timedelta(days=5)
        self.client = APIClient()
        self.client.force_login(self.admin_user)

    PLACE = "Eski departament / Eski boshqarma / Eski xona"

    def move(self):
        self.emp.refresh_from_db()
        self.emp.division = self.emp.directorate = None
        self.emp.organization, self.emp.department, self.emp.rank = self.new_org, self.new_dep, self.new_rank
        self.emp.save()

    def leave(self):
        self.emp.refresh_from_db()
        deactivate_employee(self.emp)

    def get(self, url, **params):
        r = self.client.get(url, params)
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        return r.data

    def after_each(self, check):
        """Bir xil tekshiruv: ko'chguncha, ko'chgandan keyin va o'chirilgandan keyin."""
        for step in (lambda: None, self.move, self.leave):
            step()
            with self.subTest(step=getattr(step, "__name__", "")):
                check()

    # ── yozilishi ──
    def test_positions_follow_save_update_and_deactivation(self):
        rows = EmployeePosition.objects.filter(employee=self.emp).order_by("date_from", "id")
        self.assertEqual(rows.count(), 1)
        self.emp.phone = "1"
        self.emp.save()
        self.assertEqual(rows.count(), 1)                    # joyi o'zgarmadi
        self.move()
        self.assertEqual([r.name_of("rank") for r in rows.all()], ["Muhandis", "Direktor"])
        Employee.objects.filter(pk=self.emp.pk).update(rank=self.rank)      # .update() ham yoziladi
        self.assertEqual([r.name_of("rank") for r in rows.all()], ["Muhandis", "Direktor", "Muhandis"])
        self.leave()
        self.assertEqual(rows.count(), 3)
        self.assertFalse(rows.filter(date_to__isnull=True).exists())
        self.assertEqual(PositionBook().at(self.emp.pk, self.acted)["division"], "Eski xona")

    def test_deleted_department_keeps_name_and_merged_rank_is_not_a_move(self):
        self.move()
        self.dep.delete()
        self.assertEqual(PositionBook().at(self.emp.pk, self.acted)["department"], "Eski departament")

        twin = Rank.objects.create(name="Direktor")
        _, other = make_employee(self.org, self.region)
        other.rank = twin
        other.save()
        before = EmployeePosition.objects.filter(employee=other).count()
        call_command("merge_duplicate_ranks", "--apply", verbosity=0)
        self.assertEqual(Rank.objects.filter(name="Direktor").count(), 1)
        rows = EmployeePosition.objects.filter(employee=other)
        self.assertEqual(rows.count(), before)
        self.assertEqual(rows.get(date_to__isnull=True).rank.name, "Direktor")

    # ── ko'rinishi ──
    def test_order_windows(self):
        order = Order.objects.create(goal=make_goal(self.org), sender=self.emp, receiver=self.emp, user=self.emp,
                                     status="finished", date_process=self.acted)
        Order.objects.filter(pk=order.pk).update(date_creat=self.acted)

        def check():
            data = self.get(f"/api/v1/spa/orders/{order.pk}/")
            for role in ("sender_info", "receiver_info", "user_info"):
                p = data[role]
                self.assertEqual((p["organization"], p["department"], p["directorate"], p["division"], p["rank"]),
                                 ("IVC", "Eski departament", "Eski boshqarma", "Eski xona", "Muhandis"), role)
        self.after_each(check)

    def test_document_windows(self):
        deed = Deed.objects.create(user=self.emp, sender=self.emp, receiver=self.emp, organization=self.org,
                                   status="act", code="KOD1", file="deed/a.pdf")
        consent = DeedConsent.objects.create(deed=deed, employee=self.emp)
        Deed.objects.filter(pk=deed.pk).update(date_creat=self.acted)
        DeedConsent.objects.filter(pk=consent.pk).update(date_creat=self.acted)
        old = ("IVC", self.PLACE, "Muhandis")

        def check():
            row = next(d for d in self.get("/api/v1/spa/people/files/", name="KOD1")["results"] if d["id"] == deed.pk)
            for p in (row["user"], row["sender"], row["receiver"], row["consents"][0]["employee"]):
                self.assertEqual((p["organization_name"], p["place_name"], p["rank_name"]), old)
            for url in (f"/api/v1/spa/messages/deeds/{deed.pk}/", f"/api/v1/spa/messages/status/KOD1/{deed.pk}/"):
                data = self.get(url)
                for key in ("user_info", "sender_info", "receiver_info"):
                    p = data[key]
                    self.assertEqual((p["organization_name"], p["place_name"], p["rank_name"]), old, (url, key))
                c = data["consents"][0]
                self.assertEqual((c["employee_organization"], c["employee_place"], c["employee_rank"]), old)
            page = self.client.get(f"/deed/status/KOD1/{deed.pk}/")
            if page.status_code == 200:
                self.assertContains(page, "IVC")
        self.after_each(check)

    def test_material_movements_and_excel(self):
        mat = Material.objects.create(name="Kabel", organization=self.org, employee=self.admin, number=5, price=10)
        MaterialMovement.objects.all().delete()
        mv = MaterialMovement.objects.create(material=mat, user=self.emp, employee=self.admin, income=5)
        taken = MaterialMovement(material=mat, user=self.admin, employee=self.emp, date_creat=self.acted)
        MaterialMovement.objects.filter(pk=mv.pk).update(date_creat=self.acted)
        params = {"employee": self.admin.pk, "date1": self.start.date().isoformat(),
                  "date2": timezone.now().date().isoformat()}

        def check():
            row = self.get("/api/v1/materials/report/", **params)["results"][0]["movements"][0]
            self.assertEqual((row["user_rank"], row["user_place"]), ("Muhandis", self.PLACE))
            to = movement_places(taken, PositionBook())[1]
            self.assertEqual((to["rank"], place_text(to)), ("Muhandis", self.PLACE))
            r = self.client.get("/api/v1/export/material-report.xlsx", params)
            self.assertEqual(r.status_code, 200)
            sheet = load_workbook(BytesIO(r.content))["Harakatlar"]
            self.assertEqual(sheet.cell(2, 5).value, f"Muhandis, {self.PLACE}")
        self.after_each(check)

    def test_technics_holders(self):
        tex = Technics.objects.create(name="Noutbuk", organization=self.org, region=self.region)
        self.assertFalse(tex.holders.exists())
        tex.employee = self.emp
        tex.save()
        tex.save()                                                      # qayta saqlash yangi davr emas
        Technics.objects.filter(pk=tex.pk).update(employee=self.admin)
        Technics.objects.filter(pk=tex.pk).update(employee=self.emp)
        self.leave()                                                    # o'chirilganda texnika ajratiladi
        rows = self.get(f"/api/v1/spa/warehouse/technics/{tex.pk}/history/")["holders"]
        people = [h for h in rows if h["name"]]
        self.assertEqual([h["name"] for h in people], [self.emp.full_name, self.admin.full_name, self.emp.full_name])
        self.assertTrue(all(h["date_from"] and h["date_to"] for h in people))
        self.assertEqual((people[0]["rank"], people[0]["place"]), ("Muhandis", self.PLACE))
        self.assertLessEqual(TechnicsHolder.objects.filter(technics=tex, date_to__isnull=True).count(), 1)

    # ── tezlik ──
    def test_lists_do_not_query_per_row(self):
        def add(n):
            for _ in range(n):
                _, e = make_employee(self.org, self.region)
                d = Deed.objects.create(user=e, sender=self.admin, receiver=e, organization=self.org, status="act", file="deed/a.pdf")
                DeedConsent.objects.create(deed=d, employee=e)

        for url, params in (("/api/v1/spa/people/files/", {"status": "act"}), ("/api/v1/spa/messages/deeds/", {"box": "sign"})):
            with self.subTest(url=url):
                counts = []
                for n in (2, 6):
                    add(n)
                    self.get(url, **params)
                    with CaptureQueriesContext(connection) as q:
                        rows = self.get(url, **params)["results"]
                    self.assertGreaterEqual(len(rows), n)
                    counts.append(len(q))
                self.assertLessEqual(counts[1], counts[0] + 1)
