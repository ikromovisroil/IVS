"""/api/v1/spa/reports/ — "Hisobotlar" bo'limi (api/spa/reports.py).

    .venv/Scripts/python.exe manage.py test api.spa.tests_reports
"""
import base64
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from main.testing import make_employee
from main.models import (
    Contract, Deed, Department, Goal, Liable, Material, Order, OrderMaterial, Organization, Rank, Region, Unit,
)

URL = "/api/v1/spa/reports/"


def make_emp(org, region, dep=None, rank=None, perms=(), last="Familiya"):
    user, emp = make_employee(org=org, region=region, department=dep, perms=perms, last=last)
    if rank:
        emp.rank = rank
        emp.save()
    return emp


@mock.patch("main.views.notify_deed_sender", lambda *a, **k: None)
@mock.patch("main.views.notify_deed_watchers", lambda *a, **k: None)
@mock.patch("main.views._save_deed_pdf", lambda deed: None)
class ReportsApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.region = Region.objects.create(name="Toshkent shahri")
        cls.atm = Organization.objects.create(name="ATM", type="worker")
        cls.client_org = Organization.objects.create(name="Mijoz", type="client", contract="12-sonli shartnoma")
        cls.dep283 = Department.objects.create(id=283, name="Rahbariyat", organization=cls.atm, region=cls.region)
        cls.rank = Rank.objects.create(name="Muhandis")

        cls.worker = make_emp(cls.atm, cls.region, rank=cls.rank, last="Ishchi",
                              perms=("main.shop_employee", "main.change_order", "main.material_service",
                                     "main.all_organization"))
        cls.boss = make_emp(cls.atm, cls.region, dep=cls.dep283, rank=cls.rank, last="Rahbar")
        cls.client_user = make_emp(cls.client_org, cls.region, last="Mijoz")

        # Dalolatnoma ruxsati: kamida bitta shartnoma biriktirilgan (Employee.can_make_document)
        liable = Liable.objects.create(employee=cls.worker)
        liable.contracts.add(Contract.objects.create(name="1.1. Kompyuterlar"))

        # Yakunlangan ariza + material (Svod uchun)
        unit = Unit.objects.create(name="dona")
        mat = Material.objects.create(name="Kartrij", code="1C-1", price=100, unit=unit, organization=cls.atm, employee=cls.worker)
        goal = Goal.objects.create(name="Nosozlik", organization=cls.atm)
        order = Order.objects.create(goal=goal, sender=cls.client_user, receiver=cls.worker, status="finished")
        Order.objects.filter(pk=order.pk).update(date_finished=timezone.now() - timedelta(days=1))
        OrderMaterial.objects.create(order=order, material=mat, number=3)

    def login(self, emp):
        self.client.force_login(emp.user)

    # ── dalolatnoma: kategoriyasiz shartnomalar ──
    def test_document_preview_unattached_contracts(self):
        liable = Liable.objects.get(employee=self.worker)
        bare = Contract.objects.create(name="2.7. Aloqa kanallarini ma'murlash")
        with_cat = Contract.objects.create(name="2.1. Serverlar")
        from main.models import Category
        with_cat.categories.add(Category.objects.create(name="Server"))
        liable.contracts.add(bare, with_cat)
        self.login(self.worker)
        r = self.client.get(f"{URL}data/document-preview/", {"unattached": 1})
        self.assertEqual(r.status_code, 200)
        got = r.json()["contracts"]
        # "1.1. Kompyuterlar" ham kategoriyasiz — ro'yxatda; kategoriyali "2.1" yo'q
        self.assertIn(str(bare.id), got)
        self.assertNotIn(str(with_cat.id), got)
        self.assertEqual(got[str(bare.id)]["count"], 0)
        self.assertEqual(got[str(bare.id)]["items"], [])

    # ── meta / ruxsatlar ──
    def test_meta_requires_login(self):
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_meta_permissions(self):
        self.login(self.worker)
        data = self.client.get(URL).json()
        self.assertEqual(data["reports"], {"document": True, "svod": True, "reestr": True, "akt": True, "service": True})
        self.assertEqual(data["employee"]["full_name"], self.worker.full_name)

        self.login(self.client_user)
        self.assertFalse(any(self.client.get(URL).json()["reports"].values()))

    def test_client_org_never_sees_reports_even_with_permissions(self):
        """Hisobotlar faqat worker (ATM/IVC) tashkilot xodimlariga: mijozga ruxsatlar berilgan bo'lsa ham yopiq."""
        perms = ("main.shop_employee", "main.report_employee", "main.change_order", "main.material_service")
        privileged = make_emp(self.client_org, self.region, last="Ruxsatli", perms=perms)
        self.login(privileged)
        self.assertFalse(any(self.client.get(URL).json()["reports"].values()))
        for kind in ("svod", "reestr", "akt", "service", "document"):
            self.assertEqual(self.client.get(f"{URL}{kind}/form/").status_code, 403, kind)
        for name in ("svod-materials", "reestr-materials", "akt-materials", "service-materials", "document-preview",
                     "departments", "signatories", "agreements"):
            self.assertEqual(self.client.get(f"{URL}data/{name}/").status_code, 403, name)

    def test_superuser_sees_reports_even_if_not_in_worker_org(self):
        admin = make_emp(self.client_org, self.region, last="Admin")
        admin.user.is_superuser = True
        admin.user.save()
        self.login(admin)
        reports = self.client.get(URL).json()["reports"]
        self.assertTrue(all(reports[k] for k in ("svod", "reestr", "akt", "service")))

    def test_worker_without_specific_permission_is_limited_per_report(self):
        only_akt = make_emp(self.atm, self.region, last="FaqatAkt", perms=("main.change_order",))
        self.login(only_akt)
        self.assertEqual(self.client.get(URL).json()["reports"],
                         {"document": False, "svod": False, "reestr": False, "akt": True, "service": False})
        self.assertEqual(self.client.get(f"{URL}data/svod-materials/").status_code, 403)

    def test_form_forbidden_without_permission(self):
        self.login(self.client_user)
        for kind in ("document", "svod", "reestr", "akt", "service"):
            self.assertEqual(self.client.get(f"{URL}{kind}/form/").status_code, 403, kind)
        self.assertEqual(self.client.get(f"{URL}nope/form/").status_code, 404)

    def test_linked_organizations_share_departments_and_signers(self):
        """Aslida bitta tashkilot (Organization.linked): biri tanlansa — ikkalasining bo'limlari va xodimlari chiqadi."""
        twin = Organization.objects.create(name="Mijoz (jamg'armasi)", type="client")
        stranger = Organization.objects.create(name="Begona", type="client")
        dep_a = Department.objects.create(name="A bo'lim", organization=self.client_org, region=self.region)
        dep_t = Department.objects.create(name="T bo'lim", organization=twin, region=self.region)
        dep_s = Department.objects.create(name="S bo'lim", organization=stranger, region=self.region)
        twin_emp = make_emp(twin, self.region, last="Egizak")
        stranger_emp = make_emp(stranger, self.region, last="Aloqasiz")
        self.login(self.worker)

        def check(org):
            deps = {d["id"] for d in self.client.get(f"{URL}data/departments/", {"organization": org.id}).json()["results"]}
            sig = {e["id"] for e in self.client.get(f"{URL}data/signatories/", {"organization": org.id}).json()}
            return deps, sig

        deps, sig = check(self.client_org)
        self.assertEqual({dep_a.id} & deps, {dep_a.id})
        self.assertNotIn(dep_t.id, deps)
        self.assertNotIn(twin_emp.id, sig)

        self.client_org.linked.add(twin)
        for org in (self.client_org, twin):
            deps, sig = check(org)
            self.assertTrue({dep_a.id, dep_t.id} <= deps, org)
            self.assertNotIn(dep_s.id, deps)
            self.assertIn(twin_emp.id, sig)
            self.assertIn(self.client_user.id, sig)
            self.assertNotIn(stranger_emp.id, sig)

    def test_svod_form_lists(self):
        self.login(self.worker)
        data = self.client.get(f"{URL}svod/form/").json()
        self.assertEqual([o["id"] for o in data["organizations"]], [self.client_org.id])  # ATM Svodga kirmaydi
        self.assertEqual([e["id"] for e in data["senders"]], [self.boss.id])  # department 283

    def test_service_form_period(self):
        self.login(self.worker)
        data = self.client.get(f"{URL}service/form/").json()
        self.assertEqual(data["my_org"]["id"], self.atm.id)
        self.assertIn(data["report_quarter"], ("I", "II", "III", "IV"))

    # ── eski AJAX funksiyalari ──
    def test_svod_materials_passthrough(self):
        self.login(self.worker)
        today = timezone.localdate()
        res = self.client.get(f"{URL}data/svod-materials/", {
            "organizations[]": [self.client_org.id], "region": self.region.id,
            "date1": (today - timedelta(days=10)).isoformat(), "date2": today.isoformat(),
        })
        self.assertEqual(res.status_code, 200)
        orgs = res.json()["organizations"]
        self.assertEqual(orgs[0]["organization_name"], "Mijoz")
        item = orgs[0]["regions"][0]["materials"][0]
        self.assertEqual((item["material__name"], item["total_number"], item["total_sum"]), ("Kartrij", 3.0, 300.0))

    def test_reestr_materials_include_executor_and_material_owner(self):
        self.login(self.worker)
        today = timezone.localdate()
        res = self.client.get(f"{URL}data/reestr-materials/", {
            "organization": self.client_org.id, "region": self.region.id,
            "date1": (today - timedelta(days=10)).isoformat(), "date2": today.isoformat(),
        })
        self.assertEqual(res.status_code, 200)
        item = res.json()[0]
        self.assertIn("Ishchi", item["receiver"])      # bajaruvchi
        self.assertIn("Ishchi", item["owner"])         # materialga moddiy-javobgar (Material.employee)
        self.assertEqual(item["owner_rank"], "Muhandis")

    # ── Ko'rish doirasi: tashkilot — all_organization, hudud — all_region ──
    def test_lists_follow_scope_permissions(self):
        """'Barcha tashkilotlar' yo'q — faqat o'z tashkiloti; 'Barcha hududlar' yo'q — faqat o'z hududi."""
        other_region = Region.objects.create(name="Samarqand")
        limited = make_emp(self.atm, self.region, last="Cheklangan", perms=("main.shop_employee", "main.change_order"))
        self.login(limited)
        for kind in ("reestr", "akt"):
            data = self.client.get(f"{URL}{kind}/form/").json()
            self.assertEqual([o["id"] for o in data["organizations"]], [self.atm.id], kind)
            self.assertEqual([r["id"] for r in data["regions"]], [self.region.id], kind)
        # Svod: hamma tashkilotni ko'rolmasa ham ro'yxat bo'sh qolmaydi — o'z tashkiloti
        self.assertEqual([o["id"] for o in self.client.get(f"{URL}svod/form/").json()["organizations"]], [self.atm.id])

        self.login(self.worker)  # all_organization bor, all_region yo'q
        data = self.client.get(f"{URL}reestr/form/").json()
        self.assertEqual({o["id"] for o in data["organizations"]}, {self.atm.id, self.client_org.id})
        self.assertEqual([r["id"] for r in data["regions"]], [self.region.id])
        self.assertNotIn(other_region.id, [r["id"] for r in data["regions"]])

    def test_data_and_submit_reject_out_of_scope(self):
        other_region = Region.objects.create(name="Samarqand")
        other_dep = Department.objects.create(name="Boshqa", organization=self.client_org, region=other_region)
        limited = make_emp(self.atm, self.region, last="Cheklangan", perms=("main.shop_employee", "main.change_order"))
        today = timezone.localdate()
        dates = {"date1": (today - timedelta(days=10)).isoformat(), "date2": today.isoformat()}

        self.login(limited)
        # boshqa tashkilot
        self.assertEqual(self.client.get(f"{URL}data/svod-materials/", {"organizations[]": [self.client_org.id], **dates}).status_code, 403)
        self.assertEqual(self.client.get(f"{URL}data/reestr-materials/", {"organization": self.client_org.id, **dates}).status_code, 403)
        self.assertEqual(self.client.get(f"{URL}data/departments/", {"organization": self.client_org.id}).status_code, 403)
        self.assertEqual(self.client.post(f"{URL}svod/submit/", {"organizations[]": [self.client_org.id]}).status_code, 403)
        # o'z tashkiloti — ruxsat
        self.assertEqual(self.client.get(f"{URL}data/departments/", {"organization": self.atm.id}).status_code, 200)

        self.login(self.worker)  # all_organization bor, all_region yo'q
        for region in ("all", other_region.id):
            res = self.client.get(f"{URL}data/svod-materials/", {"organizations[]": [self.client_org.id], "region": region, **dates})
            self.assertEqual(res.status_code, 403, region)
        self.assertEqual(self.client.get(f"{URL}data/departments/", {"organization": self.client_org.id, "all_regions": "1"}).status_code, 403)
        self.assertEqual(self.client.get(f"{URL}data/akt-materials/", {"organization": self.client_org.id, "department": other_dep.id, **dates}).status_code, 403)

        # Barcha hududlar ruxsati bilan — boshqa hudud ham ochiq
        full = make_emp(self.atm, self.region, last="Toliq",
                        perms=("main.shop_employee", "main.all_organization", "main.all_region"))
        self.login(full)
        self.assertEqual(self.client.get(f"{URL}data/svod-materials/", {"organizations[]": [self.client_org.id], "region": "all", **dates}).status_code, 200)
        self.assertEqual(self.client.get(f"{URL}data/departments/", {"organization": self.client_org.id, "region": other_region.id}).status_code, 200)

    def test_unknown_data_404(self):
        self.login(self.worker)
        self.assertEqual(self.client.get(f"{URL}data/nope/").status_code, 404)

    @mock.patch("main.ajax_views.html_to_pdf_bytes", return_value=b"%PDF-1.4 test")
    def test_pdf(self, _pdf):
        self.login(self.worker)
        res = self.client.post(f"{URL}pdf/", {"body_html": "<b>Salom</b>", "orientation": "Portrait", "filename": "svod"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/pdf")

    @mock.patch("main.ajax_views.html_to_pdf_bytes", return_value=b"%PDF-1.4 test")
    def test_pdf_encoded_body(self, pdf):
        """Matn imzolashga yuborishdagi kabi Base64 da keladi; ochilgach baribir tozalanadi."""
        self.login(self.worker)
        enc = base64.b64encode("<b>Oʻzbekiston</b><script>alert(1)</script>".encode()).decode()
        res = self.client.post(f"{URL}pdf/", {"body_encoded": enc, "orientation": "Landscape", "filename": "svod"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("<b>O‘zbekiston</b>", pdf.call_args.args[0])
        self.assertNotIn("<script", pdf.call_args.args[0])
        self.assertEqual(self.client.post(f"{URL}pdf/", {"body_encoded": "a"}).status_code, 400)

    # ── Imzolashga yuborish (main.views.*_post) ──
    def test_submit_error_message(self):
        self.login(self.worker)
        res = self.client.post(f"{URL}svod/submit/", {"organizations[]": [self.client_org.id]})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["detail"], "Imzolovchi xodim tanlanmadi yoki ruxsat etilmagan")
        self.assertFalse(Deed.objects.exists())

    def test_submit_creates_deed(self):
        self.login(self.worker)
        body = base64.b64encode("<div>Yakuniy hisobot</div>".encode()).decode()
        res = self.client.post(f"{URL}svod/submit/", {
            "organizations[]": [self.client_org.id], "sender": self.boss.id, "message": "izoh", "body_encoded": body,
        })
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["detail"], "Imzolashga yuborildi")
        deed = Deed.objects.get()
        self.assertEqual((deed.status, deed.sender_id, deed.organization_id), ("svod", self.boss.id, self.client_org.id))

    def test_submit_without_agreements_goes_to_signer(self):
        self.login(self.worker)
        body = base64.b64encode("<div>Svod</div>".encode()).decode()
        res = self.client.post(f"{URL}svod/submit/", {
            "organizations[]": [self.client_org.id], "sender": self.boss.id, "body_encoded": body,
        })
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(Deed.objects.get().sent_to_sign)

    def test_submit_with_agreements_waits_until_sent_to_sign(self):
        """EDO kabi: kelishuvchisi bor hujjat avval faqat kelishuvchilarga boradi, yaratuvchi keyin imzolovchiga yuboradi."""
        agreer = make_emp(self.atm, self.region, dep=self.dep283, last="Kelishuvchi")
        self.login(self.worker)
        body = base64.b64encode("<div>Svod</div>".encode()).decode()
        res = self.client.post(f"{URL}svod/submit/", {
            "organizations[]": [self.client_org.id], "sender": self.boss.id, "body_encoded": body,
            "agreements[]": [agreer.id],
        })
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(res.json()["detail"].startswith("Kelishuvchilarga yuborildi"))
        deed = Deed.objects.get()
        self.assertFalse(deed.sent_to_sign)

        msgs = "/api/v1/spa/messages/"
        # imzolovchi: ro'yxatda yo'q, ochib ham, imzolab ham, rad etib ham bo'lmaydi
        self.login(self.boss)
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "sign"}).json()["count"], 0)
        self.assertEqual(self.client.get(f"{msgs}counts/").json()["sign"], 0)
        self.assertEqual(self.client.get(f"/api/v1/deeds/{deed.id}/").status_code, 404)
        self.assertEqual(self.client.post(f"{msgs}deeds/{deed.id}/approve/", {"return_to": "/messages/sign"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/reject/", {"message": "yo'q"}).status_code, 400)
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/").status_code, 404)

        # kelishuvchi: hujjat unga keldi, lekin imzolashga yubora olmaydi
        self.login(agreer)
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "agree"}).json()["count"], 1)
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/").status_code, 400)

        # yaratuvchi istalgan paytda yuboradi (kelishuvchi hali kelishmagan bo'lsa ham)
        self.login(self.worker)
        self.assertTrue(self.client.get(f"{msgs}deeds/{deed.id}/").json()["can_send_to_sign"])
        res = self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["sent_to_sign"])
        self.assertFalse(res.json()["can_send_to_sign"])
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/").status_code, 400)
        deed.refresh_from_db()
        self.assertTrue(deed.sent_to_sign)
        self.assertIsNotNone(deed.date_sender_sent)

        self.login(self.boss)
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "sign"}).json()["count"], 1)
        self.assertEqual(self.client.get(f"/api/v1/deeds/{deed.id}/").status_code, 200)

    def test_send_to_sign_notifies_signer(self):
        from main.deed_flow import send_to_sign
        deed = Deed.objects.create(status="svod", sender=self.boss, user=self.worker, sender_sent=False)
        with mock.patch("main.push_views.notify_deed_sender") as notify, self.captureOnCommitCallbacks(execute=True):
            send_to_sign(deed.id, self.worker)
        notify.assert_called_once()

    def test_signing_blocked_until_sent(self):
        from main.deed_signing import SigningError, approve_as_signer
        deed = Deed.objects.create(status="svod", sender=self.boss, user=self.worker, sender_sent=False)
        with self.assertRaises(SigningError) as ctx:
            approve_as_signer(deed.id, self.boss, "sender")
        self.assertEqual(ctx.exception.code, "NOT_SENT")

    def test_svod_agreements_from_selected_organization_are_saved(self):
        """Svod formasida tanlangan tashkilot xodimi ham kelishuvchi bo'ladi (avval jimgina tushib qolardi)."""
        client_agreer = make_emp(self.client_org, self.region, last="Vazirlik")
        stranger = make_emp(Organization.objects.create(name="Begona", type="client"), self.region, last="Begona")
        self.login(self.worker)
        body = base64.b64encode("<div>Svod</div>".encode()).decode()
        data = {"organizations[]": [self.client_org.id], "sender": self.boss.id, "body_encoded": body}
        res = self.client.post(f"{URL}svod/submit/", {**data, "agreements[]": [stranger.id]})
        self.assertEqual(res.status_code, 400, res.content)
        self.assertFalse(Deed.objects.exists())

        res = self.client.post(f"{URL}svod/submit/", {**data, "agreements[]": [client_agreer.id]})
        self.assertEqual(res.status_code, 201, res.content)
        deed = Deed.objects.get()
        self.assertEqual(list(deed.deedconsent_set.values_list("employee_id", flat=True)), [client_agreer.id])
        self.assertFalse(deed.sender_sent)

    def test_akt_auto_consents_keep_order_time_organization(self):
        """Akt: ariza muallifi kelishuvchi bo'lib ariza paytidagi tashkiloti bilan yoziladi (keyin ko'chgan bo'lsa ham)."""
        signer = make_emp(self.client_org, self.region, last="Imzolovchi")
        author = self.client_user
        new_org = Organization.objects.create(name="Yangi joy", type="client")
        author.organization = new_org
        author.save()
        from main.models import MaterialUser
        MaterialUser.objects.create(sender=self.worker).receiver.add(self.worker)   # materiallar egasi — o'zi
        self.login(self.worker)
        day = timezone.localdate()
        res = self.client.post(f"{URL}akt/submit/", {
            "organization": self.client_org.id, "region": self.region.id, "sender": signer.id,
            "date1": (day - timedelta(days=3)).isoformat(), "date2": day.isoformat(),
            "body_encoded": base64.b64encode("<div>Akt</div>".encode()).decode(),
        })
        self.assertEqual(res.status_code, 201, res.content)
        consent = Deed.objects.get(status="act").deedconsent_set.get(employee=author)
        self.assertEqual(consent.organization_id, self.client_org.id)

    def test_send_to_each_signer_separately(self):
        """Har bir imzolovchiga alohida yuboriladi: birinchisiga yuborilsa ikkinchisi hali ko'rmaydi."""
        deed = Deed.objects.create(status="document", sender=self.boss, receiver=self.client_user, user=self.worker,
                                   sender_sent=False, receiver_sent=False)
        msgs = "/api/v1/spa/messages/"
        self.login(self.worker)
        self.assertEqual(self.client.get(f"{msgs}deeds/{deed.id}/").json()["send_roles"], ["sender", "receiver"])
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/", {"role": "boss"}).status_code, 400)
        with mock.patch("main.push_views.notify_deed_sender") as n_sender, \
                mock.patch("main.push_views.notify_deed_receiver") as n_receiver, \
                self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/", {"role": "receiver"})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["send_roles"], ["sender"])
        self.assertFalse(res.json()["sent_to_sign"])
        n_receiver.assert_called_once()
        n_sender.assert_not_called()
        self.assertEqual(self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/", {"role": "receiver"}).status_code, 400)

        self.login(self.client_user)        # vakilga yuborildi
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "sign"}).json()["count"], 1)
        self.login(self.boss)               # imzolovchiga hali yo'q
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "sign"}).json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/deeds/{deed.id}/").status_code, 404)

        self.login(self.worker)
        res = self.client.post(f"/api/v1/deeds/{deed.id}/send-to-sign/", {"role": "sender"})
        self.assertEqual(res.json()["send_roles"], [])
        self.assertTrue(res.json()["sent_to_sign"])
        self.login(self.boss)
        self.assertEqual(self.client.get(f"{msgs}deeds/", {"box": "sign"}).json()["count"], 1)

    def test_submit_forbidden(self):
        self.login(self.client_user)
        self.assertEqual(self.client.post(f"{URL}document/submit/", {}).status_code, 403)

    # ── Android: sessiyasiz, faqat JWT (Authorization: Bearer) ──
    def test_bearer_token_flow_for_android(self):
        from rest_framework_simplejwt.tokens import AccessToken

        auth = {"HTTP_AUTHORIZATION": f"Bearer {AccessToken.for_user(self.worker.user)}"}
        today = timezone.localdate()
        self.assertTrue(self.client.get(URL, **auth).json()["reports"]["svod"])
        self.assertEqual(self.client.get(f"{URL}svod/form/", **auth).status_code, 200)
        res = self.client.get(f"{URL}data/svod-materials/", {
            "organizations[]": [self.client_org.id], "region": self.region.id,
            "date1": (today - timedelta(days=10)).isoformat(), "date2": today.isoformat(),
        }, **auth)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["organizations"][0]["regions"][0]["materials"][0]["total_sum"], 300.0)
        body = base64.b64encode("<div>Yakuniy hisobot</div>".encode()).decode()
        res = self.client.post(f"{URL}svod/submit/", {
            "organizations[]": [self.client_org.id], "sender": self.boss.id, "body_encoded": body,
        }, **auth)
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Deed.objects.get().status, "svod")
