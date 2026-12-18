"""
Xodim boshqa tashkilot/bo'lim/lavozimga ko'chganda eski ariza va hujjatlarda O'SHA PAYTDAGI ma'lumot qolishi
("surat"), yangi arizalarda — yangisi.

    ./venv/Scripts/python.exe manage.py test main.tests.test_structure_snapshots
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from api.deed_scope import scope_deeds
from main.models import (
    Deed, DeedConsent, Directorate, Division, Goal, Order, OrderMaterial, Rank, order_receiver_rank_name,
    order_sender_rank_name,
)
from main.order_views import order_deed_context
from main.testing import make_department, make_employee, make_org, make_region


class StructureSnapshotTests(TestCase):
    def setUp(self):
        self.region = make_region()
        self.atm = make_org("worker")
        self.old_org = make_org("client", "Vazirlik")
        self.new_org = make_org("client", "AT markazi")
        self.old_dep = make_department(self.old_org, self.region, "Eski departament")
        self.new_dep = make_department(self.new_org, self.region, "Yangi departament")
        self.old_dir = Directorate.objects.create(department=self.old_dep, name="Eski boshqarma")
        self.old_div = Division.objects.create(directorate=self.old_dir, name="Eski bo'lim")
        self.new_dir = Directorate.objects.create(department=self.new_dep, name="Yangi boshqarma")
        self.new_div = Division.objects.create(directorate=self.new_dir, name="Yangi bo'lim")
        self.old_rank = Rank.objects.create(name="Bosh mutaxassis")
        self.new_rank = Rank.objects.create(name="Bo'lim boshlig'i")
        self.worker_rank = Rank.objects.create(name="Muhandis")

        _, self.emp = make_employee(self.old_org, self.region, last="Ko'chuvchi")
        self.emp.division, self.emp.rank = self.old_div, self.old_rank
        self.emp.save()
        self.worker_user, self.worker = make_employee(self.atm, self.region, last="Ijrochi")
        self.worker.rank = self.worker_rank
        self.worker.save()
        self.goal = Goal.objects.create(name="Nosozlik", organization=self.atm)

    def move(self):
        """Xodim boshqa tashkilotga, boshqa lavozimga o'tadi."""
        self.emp.division, self.emp.rank = self.new_div, self.new_rank
        self.emp.save()
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.organization_id, self.new_org.id)

    # ── Ariza ──
    def test_order_keeps_structure_after_sender_moves(self):
        order = Order.objects.create(goal=self.goal, sender=self.emp)
        self.move()
        order.message_sender = "qayta saqlash"
        order.save()
        order = Order.objects.get(pk=order.pk)
        self.assertEqual(order.sender_organization_at, self.old_org)
        self.assertEqual(order.sender_department_at, self.old_dep)
        self.assertEqual(order.sender_directorate_at, self.old_dir)
        self.assertEqual(order.sender_division_at, self.old_div)
        self.assertEqual(order.sender_rank_at, self.old_rank)

        new = Order.objects.create(goal=self.goal, sender=self.emp)
        self.assertEqual(
            (new.sender_organization_at, new.sender_department_at, new.sender_directorate_at,
             new.sender_division_at, new.sender_rank_at),
            (self.new_org, self.new_dep, self.new_dir, self.new_div, self.new_rank),
        )

    def test_legacy_order_is_not_filled_with_current_data(self):
        """Eski arizada (faqat tashkilot/bo'lim surati bor) qayta saqlash hozirgi lavozimni yozib qo'ymaydi."""
        order = Order.objects.create(goal=self.goal, sender=self.emp)
        Order.objects.filter(pk=order.pk).update(sender_directorate=None, sender_division=None, sender_rank=None)
        self.move()
        order = Order.objects.get(pk=order.pk)
        order.save()
        order.refresh_from_db()
        self.assertIsNone(order.sender_rank_id)
        self.assertIsNone(order.sender_rank_at)
        self.assertEqual(order.sender_organization_at, self.old_org)

    def test_receiver_rank_snapshot(self):
        order = Order.objects.create(goal=self.goal, sender=self.emp)
        order.receiver = self.worker
        order.status = "process"
        order.save()
        self.worker.rank = self.new_rank
        self.worker.save()
        order.refresh_from_db()
        self.assertEqual(order.receiver_rank_at, self.worker_rank)

        _, other = make_employee(self.atm, self.region, last="Boshqa ijrochi")
        other.rank = self.old_rank
        other.save()
        order.receiver = other
        order.save(update_fields=["receiver"])
        order.refresh_from_db()
        self.assertEqual(order.receiver_rank_id, self.old_rank.id)

    def test_report_rank_expressions_use_snapshot(self):
        order = Order.objects.create(goal=self.goal, sender=self.emp, receiver=self.worker, status="finished")
        OrderMaterial.objects.create(order=order, number=1)
        self.move()
        self.worker.rank = self.new_rank
        self.worker.save()
        row = OrderMaterial.objects.filter(order=order).annotate(
            s=order_sender_rank_name(), r=order_receiver_rank_name()).values("s", "r").get()
        self.assertEqual(row, {"s": self.old_rank.name, "r": self.worker_rank.name})

    def test_akt_signers_from_order_time_organization(self):
        order = Order.objects.create(goal=self.goal, sender=self.emp, receiver=self.worker, status="finished")
        _, colleague = make_employee(self.old_org, self.region, last="Hamkasb")
        self.move()
        order = Order.objects.get(pk=order.pk)
        ids = set(order_deed_context(order)["employees"].values_list("id", flat=True))
        self.assertIn(colleague.id, ids)
        self.assertNotIn(self.emp.id, ids)

    # ── Hujjat ──
    def test_deed_signer_and_consent_keep_organization(self):
        _, creator = make_employee(self.atm, self.region, last="Yaratuvchi")
        deed = Deed.objects.create(user=creator, sender=self.emp, organization=self.old_org, status="act")
        DeedConsent.objects.bulk_create([DeedConsent(deed=deed, employee=self.emp)])
        self.move()

        deed = Deed.objects.get(pk=deed.pk)
        deed.user_edit = False
        deed.save(update_fields=["user_edit"])
        deed.refresh_from_db()
        self.assertEqual(deed.sender_organization_at, self.old_org)
        self.assertEqual(deed.sender_rank_at, self.old_rank)
        consent = deed.deedconsent_set.get()
        self.assertEqual(consent.organization_at, self.old_org)
        self.assertEqual(consent.rank_at, self.old_rank)

        # Imzolovchi almashtirilsa — yangi imzolovchining hozirgi ma'lumoti
        _, new_signer = make_employee(self.new_org, self.region, last="Yangi imzolovchi")
        deed.sender = new_signer
        deed.save(update_fields=["sender"])
        deed.refresh_from_db()
        self.assertEqual(deed.sender_organization_id, self.new_org.id)

    def test_documents_search_scope_follows_document_time_organization(self):
        _, creator = make_employee(self.atm, self.region, last="Yaratuvchi")
        deed = Deed.objects.create(user=creator, sender=self.emp, organization=self.old_org, status="act")
        old_viewer, _ = make_employee(self.old_org, self.region, last="Eski hamkasb")
        new_viewer, _ = make_employee(self.new_org, self.region, last="Yangi hamkasb")
        self.move()
        self.assertTrue(scope_deeds(Deed.objects.all(), old_viewer).filter(pk=deed.pk).exists())
        self.assertFalse(scope_deeds(Deed.objects.all(), new_viewer).filter(pk=deed.pk).exists())

        # Surati yo'q eski hujjat — xodimning hozirgi tashkiloti bo'yicha (avvalgidek)
        Deed.objects.filter(pk=deed.pk).update(sender_organization=None, sender_rank=None)
        self.assertTrue(scope_deeds(Deed.objects.all(), new_viewer).filter(pk=deed.pk).exists())

    def test_admin_pages_open(self):
        admin_user, _ = make_employee(superuser=True)
        self.client.force_login(admin_user)
        order = Order.objects.create(goal=self.goal, sender=self.emp)
        deed = Deed.objects.create(user=self.worker, sender=self.emp, organization=self.old_org, status="act")
        consent = DeedConsent.objects.create(deed=deed, employee=self.emp)
        for url in (f"/ivc_service_admin_panel/main/order/{order.pk}/change/",
                    f"/ivc_service_admin_panel/main/deed/{deed.pk}/change/",
                    f"/ivc_service_admin_panel/main/deedconsent/{consent.pk}/change/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, 'name="sender_rank"' if "deedconsent" not in url else 'name="rank"')

    def test_admin_can_fix_order_snapshot(self):
        admin_user, _ = make_employee(superuser=True)
        self.client.force_login(admin_user)
        order = Order.objects.create(goal=self.goal, sender=self.emp)
        url = f"/ivc_service_admin_panel/main/order/{order.pk}/change/"
        form = self.client.get(url).context["adminform"].form
        data = {k: v for k, v in form.initial.items() if v is not None and not isinstance(v, (list, tuple))}
        data.update({
            "goal": self.goal.pk, "sender": self.emp.pk, "status": "viewed",
            "sender_organization": self.old_org.pk, "sender_region": self.region.pk,
            "sender_department": self.old_dep.pk, "sender_rank": self.new_rank.pk,
            "materials-TOTAL_FORMS": 0, "materials-INITIAL_FORMS": 0, "_save": "1",
        })
        data = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in data.items()}
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["adminform"].form.errors)
        order.refresh_from_db()
        self.assertEqual(order.sender_rank_id, self.new_rank.id)
        self.assertEqual(order.sender_department_id, self.old_dep.id)
        self.assertIsNone(order.sender_directorate_id)     # formada bo'sh qoldirildi
        self.assertLessEqual(order.date_creat, timezone.now())


class BackfillMigrationTests(TestCase):
    """0112: eski yozuvlar faqat xodim ko'chmagani aniq bo'lsa to'ldiriladi, aks holda bo'sh qoladi."""

    def run_backfill(self):
        import importlib
        from django.apps import apps
        importlib.import_module("main.migrations.0112_backfill_structure_snapshots").backfill(apps, None)

    def test_backfill_only_when_not_moved(self):
        region = make_region()
        org_a, org_b = make_org("client"), make_org("client")
        dep_a, dep_b = make_department(org_a, region), make_department(org_b, region)
        rank = Rank.objects.create(name="Mutaxassis")
        _, stay = make_employee(org_a, region, dep_a, last="Qolgan")
        _, moved = make_employee(org_a, region, dep_a, last="Ketgan")
        for e in (stay, moved):
            e.rank = rank
            e.save()
        goal = Goal.objects.create(name="Nosozlik", organization=make_org("worker"))
        o_stay = Order.objects.create(goal=goal, sender=stay)
        o_moved = Order.objects.create(goal=goal, sender=moved)
        d_stay = Deed.objects.create(sender=stay, organization=org_a, status="act")
        d_moved = Deed.objects.create(sender=moved, organization=org_a, status="act")
        c_moved = DeedConsent.objects.create(deed=d_moved, employee=moved)
        # Surati yo'q eski holat
        Order.objects.update(sender_directorate=None, sender_division=None, sender_rank=None)
        Deed.objects.update(sender_organization=None, sender_rank=None)
        DeedConsent.objects.update(organization=None, rank=None)
        # Hujjatlar xodim ko'chishidan aniq oldin yaratilgan (Windows soati aniqligi past — sanalar teng chiqmasin)
        earlier = timezone.now() - timedelta(days=1)
        Deed.objects.update(date_creat=earlier)
        DeedConsent.objects.update(date_creat=earlier)

        moved.department = dep_b
        moved.save()
        self.run_backfill()

        o_stay.refresh_from_db(); o_moved.refresh_from_db()
        d_stay.refresh_from_db(); d_moved.refresh_from_db(); c_moved.refresh_from_db()
        self.assertEqual(o_stay.sender_rank_id, rank.id)
        self.assertIsNone(o_moved.sender_rank_id)
        self.assertEqual(d_stay.sender_organization_id, org_a.id)
        self.assertIsNone(d_moved.sender_organization_id)
        self.assertIsNone(c_moved.organization_id)
