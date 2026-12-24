"""Kirim-chiqim Excel: "Boshlang'ich" ustuni va oxirida jami summa qatori."""
from io import BytesIO

from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from main.models import Material, MaterialMovement
from main.testing import make_employee, make_org, make_region

URL = "/api/v1/export/material-report.xlsx"


class MaterialReportXlsxTests(TestCase):
    def setUp(self):
        org = make_org("worker")
        self.user, self.emp = make_employee(org, make_region(), perms=["main.view_material"])
        self.client = APIClient()
        self.client.force_login(self.user)
        # joriy qoldiq 10, davrda kirim 4 -> boshlang'ich 6; narx 100
        a = Material.objects.create(name="A material", organization=org, employee=self.emp, number=10, price=100)
        MaterialMovement.objects.create(material=a, income=4, status="created")
        # joriy qoldiq 5, davrda chiqim 2 -> boshlang'ich 7; narx 200
        b = Material.objects.create(name="B material", organization=org, employee=self.emp, number=5, price=200)
        MaterialMovement.objects.create(material=b, outcome=2, status="order")

    def sheet(self):
        today = timezone.localdate()
        r = self.client.get(URL, {"employee": self.emp.id, "date1": today.replace(day=1).isoformat(), "date2": today.isoformat()})
        self.assertEqual(r.status_code, 200)
        return load_workbook(BytesIO(r.content))["Umumiy"]

    def test_initial_column_sits_between_unit_and_income(self):
        ws = self.sheet()
        self.assertEqual([c.value for c in ws[2]], ["T/r", "Nomi", "Kodi", "Narxi", "Birligi", "Boshlang'ich", "Kirim", "Chiqim", "Qoldiq"])
        # A material: soni (yuqorida) va summa (pastda)
        self.assertEqual([c.value for c in ws[3]][5:], [6, 4, 0, 10])
        self.assertEqual([c.value for c in ws[4]][5:], [600, 400, 0, 1000])
        self.assertEqual([c.value for c in ws[5]][5:], [7, 0, 2, 5])
        self.assertEqual([c.value for c in ws[6]][5:], [1400, 0, 400, 1000])

    def test_linked_responsible_person_in_report(self):
        """Materiallar sahifasidagidek: biriktirilgan moddiy javobgar (sherigi) kirim-chiqimda ham tanlanadi."""
        from main.models import MaterialUser
        _, partner = make_employee(self.emp.organization, self.emp.region, last="Sherik")
        Material.objects.create(name="C material", organization=self.emp.organization, employee=partner, number=3, price=10)
        today = timezone.localdate()
        params = {"employee": partner.id, "date1": today.replace(day=1).isoformat(), "date2": today.isoformat()}
        self.assertEqual(self.client.get("/api/v1/materials/report/", params).status_code, 403)

        MaterialUser.objects.create(sender=partner).receiver.add(self.emp)
        ids = [e["id"] for e in self.client.get("/api/v1/materials/report/employees/").json()]
        self.assertEqual(sorted(ids), sorted([self.emp.id, partner.id]))
        r = self.client.get("/api/v1/materials/report/", params)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([row["name"] for row in r.json()["results"]], ["C material"])
        self.assertEqual(self.client.get(URL, params).status_code, 200)

    def test_order_movement_shows_act(self):
        """Ariza orqali berilgan materialda ariza raqami va hujjati (akt/talabnoma) chiqadi; rad etilgani va qaytarishda — yo'q."""
        from main.models import Deed, Order
        mat = Material.objects.get(name="B material")
        with_act, without = (Order.objects.create(sender=self.emp) for _ in range(2))
        for status, sender_status in (("act", "approved"), ("act", "rejected"), ("petition", "approved")):
            deed = Deed.objects.create(status=status, status_sender=sender_status, sender=self.emp, file="deed/a.pdf")
            deed.orders.add(with_act)
        MaterialMovement.objects.create(material=mat, outcome=1, status="order", body=f"Ariza #{with_act.id} orqali berildi")
        MaterialMovement.objects.create(material=mat, income=1, status="order", body=f"Ariza #{with_act.id} - ortiqcha qaytarildi")
        MaterialMovement.objects.create(material=mat, outcome=1, status="order", body=f"Ariza #{without.id} orqali berildi")
        rows = self.client.get("/api/v1/materials/report/", {"employee": self.emp.id}).json()["results"]
        moves = next(r for r in rows if r["id"] == mat.id)["movements"]
        self.assertEqual([m["order_id"] for m in moves], [None, with_act.id, with_act.id, without.id])
        self.assertEqual([[a["type"] for a in m["acts"]] for m in moves], [[], ["Akt", "Talabnoma"], [], []])
        self.assertEqual([m["status_display"] for m in moves],
                         ["Ariza orqali berildi", "Ariza orqali berildi", "Omborga qaytarildi", "Ariza orqali berildi"])
        self.assertTrue(moves[1]["acts"][0]["signed"])
        self.assertTrue(moves[1]["acts"][0]["file"].endswith("deed/a.pdf"))

    def test_total_sum_row_at_the_end(self):
        ws = self.sheet()
        last = ws.max_row
        self.assertEqual(ws.cell(last, 1).value, "Jami summa")
        self.assertEqual([c.value for c in ws[last]][5:], [2000, 400, 400, 2000])
