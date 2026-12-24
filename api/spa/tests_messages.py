"""api/spa/messages.py — "Xabarlar": ro'yxatlar, hujjat, E-IMZO bilan tasdiqlashni boshlash, flash, sonlar, holat."""
import base64
import shutil
import tempfile

import pymupdf
from django.contrib import messages as dj_messages
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from main.models import Deed, DeedConsent
from main.testing import make_employee, make_org, make_region

BASE = "/api/v1/spa/messages"
MEDIA = tempfile.mkdtemp(prefix="msg-tests-")


def pdf_bytes():
    doc = pymupdf.open()
    page = doc.new_page()
    for i in range(40):
        page.insert_text((72, 72 + i * 16), f"Test qatori {i} — dalolatnoma matni")
    data = doc.tobytes()
    doc.close()
    return data


@override_settings(MEDIA_ROOT=MEDIA, CONTEXT_CACHE_SECONDS=0)
class MessagesSpaTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.client_org = make_org("client")
        self.worker_org = make_org("worker")
        region = make_region()
        self.creator_user, self.creator = make_employee(self.client_org, region, perms=["main.add_deed"], last="Yaratuvchi")
        self.signer_user, self.signer = make_employee(self.client_org, region, last="Imzolovchi")
        self.agree_user, self.agreer = make_employee(self.worker_org, region, last="Kelishuvchi")
        self.other_user, self.other = make_employee(self.client_org, region, last="Begona")

        self.deed = Deed(user=self.creator, sender=self.signer, organization=self.client_org, status="act")
        self.deed.file.save("t.pdf", ContentFile(pdf_bytes()), save=False)
        self.deed.save()
        self.consent = DeedConsent.objects.create(deed=self.deed, employee=self.agreer)

        self.done = Deed(user=self.creator, sender=self.signer, organization=self.client_org, status="svod",
                         status_sender="approved")
        self.done.file.save("d.pdf", ContentFile(pdf_bytes()), save=False)
        self.done.save()

    def api(self, user):
        c = APIClient()
        c.force_login(user)
        return c

    def codes(self, user, box):
        r = self.api(user).get(f"{BASE}/deeds/", {"box": box})
        self.assertEqual(r.status_code, 200, r.data)
        return [d["id"] for d in r.data["results"]]

    # ---------- ro'yxatlar (contact_user / contact / contact_agrement va arxivlar) ----------

    def test_boxes_match_legacy_querysets(self):
        self.assertEqual(self.codes(self.creator_user, "send"), [self.deed.id])
        self.assertEqual(self.codes(self.creator_user, "send_archive"), [self.done.id])
        self.assertEqual(self.codes(self.signer_user, "sign"), [self.deed.id])
        self.assertEqual(self.codes(self.signer_user, "sign_archive"), [self.done.id])
        self.assertEqual(self.codes(self.agree_user, "agree"), [self.deed.id])
        self.assertEqual(self.codes(self.agree_user, "agree_archive"), [])
        self.assertEqual(self.codes(self.other_user, "sign"), [])

    def test_rejected_boxes_split_from_signed_and_open(self):
        rej = Deed(user=self.creator, sender=self.signer, organization=self.client_org, status="svod",
                   status_sender="rejected")
        rej.file.save("r.pdf", ContentFile(pdf_bytes()), save=False)
        rej.save()
        DeedConsent.objects.create(deed=rej, employee=self.agreer, status="rejected")
        self.assertEqual(self.codes(self.creator_user, "send_rejected"), [rej.id])
        self.assertEqual(self.codes(self.creator_user, "send_archive"), [self.done.id])
        self.assertEqual(self.codes(self.creator_user, "send"), [self.deed.id])
        self.assertEqual(self.codes(self.signer_user, "sign_rejected"), [rej.id])
        self.assertEqual(self.codes(self.signer_user, "sign_archive"), [self.done.id])
        self.assertEqual(self.codes(self.signer_user, "sign"), [self.deed.id])
        self.assertEqual(self.codes(self.agree_user, "agree_rejected"), [rej.id])
        self.assertEqual(self.codes(self.agree_user, "agree_archive"), [])
        self.assertEqual(self.codes(self.agree_user, "agree"), [self.deed.id])
        self.assertEqual(self.codes(self.other_user, "sign_rejected"), [])

    def test_unknown_box_is_400(self):
        self.assertEqual(self.api(self.creator_user).get(f"{BASE}/deeds/", {"box": "x"}).status_code, 400)

    def test_list_has_status_modal_details(self):
        row = self.api(self.creator_user).get(f"{BASE}/deeds/", {"box": "send"}).data["results"][0]
        self.assertEqual(row["sender_info"]["full_name"], self.signer.full_name)
        self.assertEqual(row["user_info"]["organization_name"], self.client_org.name)
        self.assertEqual([c["employee"] for c in row["consents"]], [self.agreer.id])
        self.assertTrue(row["can_manage_consents"])

    def test_detail_only_for_participants(self):
        self.assertEqual(self.api(self.agree_user).get(f"{BASE}/deeds/{self.deed.id}/").status_code, 200)
        self.assertEqual(self.api(self.other_user).get(f"{BASE}/deeds/{self.deed.id}/").status_code, 404)

    def test_counts(self):
        r = self.api(self.signer_user).get(f"{BASE}/counts/")
        self.assertEqual(r.data, {"sign": 1, "agree": 0})
        r = self.api(self.agree_user).get(f"{BASE}/counts/")
        self.assertEqual(r.data, {"sign": 0, "agree": 1})

    # ---------- E-IMZO bilan tasdiqlash ----------

    def test_approve_start_sets_pending_session(self):
        c = self.api(self.signer_user)
        r = c.post(f"{BASE}/deeds/{self.deed.id}/approve/", {"message": "ok", "return_to": "/messages/sign?eimzo=1"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["redirect"], "/sso/start/approve/")
        pending = c.session["PENDING_APPROVE"]
        self.assertEqual(pending["deed_id"], self.deed.id)
        self.assertEqual(pending["role"], "sender")
        self.assertEqual(pending["message"], "ok")
        self.assertTrue(pending["redirect_url"].endswith("/app/messages/sign?eimzo=1"))

    def test_eimzo_return_brings_user_back_to_spa_and_approves(self):
        c = self.api(self.signer_user)
        c.post(f"{BASE}/deeds/{self.deed.id}/approve/", {"return_to": "/messages/sign?eimzo=1"}, format="json")
        # sso_start_approve E-IMZO ga yo'naltiradi; bu yerda uning sessiyaga yozadiganini takrorlaymiz
        import time
        s = c.session
        s["PENDING_EIMZO"] = {"doc": f"deed-{self.deed.id}-sender-{self.signer.id}", "redirect_url": "/", "ts": int(time.time())}
        s.save()
        from unittest import mock
        with mock.patch("main.sso_views.sign_pdf_inplace"), mock.patch("main.sso_views.deed_to_pdf_bytes", return_value=pdf_bytes()):
            r = c.get("/sso/eimzo-return/", {"doc": f"deed-{self.deed.id}-sender-{self.signer.id}"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].endswith("/messages/sign?eimzo=1"))
        self.deed.refresh_from_db()
        self.assertEqual(self.deed.status_sender, "approved")
        flash = c.get(f"{BASE}/flash/").data
        self.assertIn({"text": "Hujjat muvaffaqiyatli imzolandi", "tone": "success"}, flash)
        self.assertEqual(c.get(f"{BASE}/flash/").data, [])

    def test_approve_start_rules(self):
        url = f"{BASE}/deeds/{self.deed.id}/approve/"
        self.assertEqual(self.api(self.other_user).post(url, {}, format="json").status_code, 403)
        self.assertEqual(self.api(self.signer_user).post(url, {"return_to": "https://evil.example/"}, format="json").status_code, 400)
        self.assertEqual(self.api(self.signer_user).post(f"{BASE}/deeds/{self.done.id}/approve/", {}, format="json").status_code, 400)

    def test_flash_reads_django_messages(self):
        # SSO oqimi (sso_start_approve) xabar qoldiradi → SPA o'qiydi (sessiya orqali)
        self.client.force_login(self.signer_user)
        self.client.get("/sso/start/approve/")                          # kutilayotgan tasdiqlash yo'q: xabar qoldiradi
        flash = self.client.get(f"{BASE}/flash/").json()
        self.assertEqual([m["text"] for m in flash], ["Tasdiqlash topilmadi"])
        self.assertEqual(self.client.get(f"{BASE}/flash/").json(), [])  # bir marta o'qiladi
        self.assertEqual(dj_messages.SUCCESS, 25)

    # ---------- yaratish oynasi va tahrirlash ro'yxatlari ----------

    def test_create_form_lists(self):
        c = self.api(self.creator_user)
        orgs = {o["id"] for o in c.get(f"{BASE}/organizations/").data}
        self.assertTrue({self.client_org.id, self.worker_org.id} <= orgs)
        ids = [e["id"] for e in c.get(f"{BASE}/employees/", {"organization": self.client_org.id}).json()["results"]]
        self.assertIn(self.signer.id, ids)
        workers = [e["id"] for e in c.get(f"{BASE}/workers/").json()["results"]]
        self.assertEqual(workers, [self.agreer.id])
        agreements = [e["id"] for e in c.get(f"{BASE}/agreements/", {"org_id": self.worker_org.id}).json()]
        self.assertIn(self.agreer.id, agreements)

    def test_edit_options_only_for_creator(self):
        r = self.api(self.creator_user).get(f"{BASE}/deeds/{self.deed.id}/edit-options/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.signer.id, [e["id"] for e in r.data["sender"]])
        self.assertEqual(r.data["selected_agreements"], [self.agreer.id])
        self.assertEqual(self.api(self.signer_user).get(f"{BASE}/deeds/{self.deed.id}/edit-options/").status_code, 403)

    def test_edit_options_document_mirror_creation(self):
        # Dalolatnoma: imzolovchi — xizmat ko'rsatuvchining vakili (283 / hududdagi 298-bo'lim), ikkinchi imzolovchi —
        # tashkilot vakili (hujjat tashkiloti, hujjat hududi). O'chirilgan ikkinchi imzolovchi va kelishuvchi ro'yxatda
        # qoladi, saqlashda kelishuvchi tushib qolmaydi
        from unittest import mock
        from main.models import Department
        region = self.creator.region
        other_region = make_region()
        dep283 = Department.objects.create(id=283, name="Rahbariyat", organization=self.worker_org, region=other_region)
        dep298 = Department.objects.create(id=298, name="Hudud rahbariyati", organization=self.worker_org, region=region)
        dep298_far = Department.objects.create(name="Boshqa", organization=self.worker_org, region=other_region)
        _, boss = make_employee(self.worker_org, other_region, department=dep283, last="Rahbar")
        _, local_boss = make_employee(self.worker_org, region, department=dep298, last="HududRahbari")
        _, far_worker = make_employee(self.worker_org, other_region, department=dep298_far, last="UzoqIshchi")
        _, far_client = make_employee(self.client_org, other_region, last="UzoqMijoz")
        rep_user, rep = make_employee(self.client_org, region, last="EskiVakil")
        gone_user, gone = make_employee(self.worker_org, region, last="Ketgan")
        deed = Deed(user=self.creator, sender=boss, receiver=rep, organization=self.client_org, user_region=region,
                    status="document", body="<p>matn</p>", user_edit=True)
        deed.file.save("e.pdf", ContentFile(pdf_bytes()), save=False)
        deed.save()
        DeedConsent.objects.create(deed=deed, employee=gone)
        for u, e in ((rep_user, rep), (gone_user, gone)):
            u.is_active = False
            u.save()
            e.organization = None
            e.save()

        r = self.api(self.creator_user).get(f"{BASE}/deeds/{deed.id}/edit-options/")
        self.assertEqual(r.status_code, 200)
        senders = {e["id"] for e in r.data["sender"]}
        receivers = {e["id"] for e in r.data["receiver"]}
        self.assertEqual(senders, {boss.id, local_boss.id})
        # matndagi vakillar jadvali uchun: hujjat tashkiloti/hududi va xodimlarning tashkiloti/hududi
        self.assertEqual((r.data["organization_id"], r.data["region_id"]), (self.client_org.id, region.id))
        row = next(e for e in r.data["sender"] if e["id"] == local_boss.id)
        self.assertEqual((row["organization_id"], row["region_id"]), (self.worker_org.id, region.id))
        self.assertTrue({self.signer.id, self.other.id, rep.id} <= receivers)
        self.assertFalse({far_client.id, far_worker.id, self.agreer.id} & receivers)
        self.assertIn(gone.id, {e["id"] for e in r.data["agreements"]})

        with mock.patch("api.views.deed_to_pdf_bytes", return_value=pdf_bytes()), \
                mock.patch("api.views.add_text_watermark_pdf_bytes", side_effect=lambda b, *a, **k: b):
            bad = self.api(self.creator_user).patch(
                f"/api/v1/deeds/{deed.id}/", {"receiver": far_client.id, "body": "<p>x</p>"}, format="json")
            self.assertEqual(bad.status_code, 400)
            r = self.api(self.creator_user).patch(
                f"/api/v1/deeds/{deed.id}/",
                {"sender": local_boss.id, "receiver": self.signer.id, "body": "<p>yangi</p>",
                 "agreements": [gone.id, self.other.id, far_worker.id]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        deed.refresh_from_db()
        self.assertEqual((deed.sender_id, deed.receiver_id), (local_boss.id, self.signer.id))
        # o'chirilgan (avval tanlangan) kelishuvchi qoladi; ro'yxatda yo'q tashkilot xodimi qo'shilmaydi
        self.assertEqual(set(DeedConsent.objects.filter(deed=deed).values_list("employee_id", flat=True)),
                         {gone.id, self.other.id})

    def _edit_deed(self, status, sender, **kw):
        deed = Deed(user=self.creator, sender=sender, organization=kw.pop("organization", self.client_org),
                    user_region=self.creator.region, status=status, body="<p>matn</p>", user_edit=True, **kw)
        deed.file.save(f"{status}.pdf", ContentFile(pdf_bytes()), save=False)
        deed.save()
        r = self.api(self.creator_user).get(f"{BASE}/deeds/{deed.id}/edit-options/")
        self.assertEqual(r.status_code, 200)
        ids = lambda key: {e["id"] for e in r.data[key]}
        return deed, ids("sender"), ids("receiver"), ids("agreements")

    def test_edit_options_act_like_creation(self):
        # Akt: imzolovchi — hujjat tashkiloti, hudud bo'yicha; kelishuvchilar tanlanmaydi (faqat borlari)
        other_org = make_org("client")
        _, outsider = make_employee(other_org, self.creator.region, last="BoshqaTashkilot")
        _, far = make_employee(self.client_org, make_region(), last="BoshqaViloyat")
        _, senders, receivers, agreements = self._edit_deed("act", self.signer)
        self.assertTrue({self.signer.id, self.other.id, self.creator.id} <= senders)
        self.assertFalse({outsider.id, far.id, self.agreer.id} & senders)
        self.assertEqual(receivers, set())
        self.assertEqual(agreements, set())

    def test_edit_options_svod_reestr_service_like_creation(self):
        from main.models import Department
        region = self.creator.region
        dep283 = Department.objects.create(id=283, name="Rahbariyat", organization=self.worker_org, region=region)
        _, boss = make_employee(self.worker_org, region, department=dep283, last="Rahbar")
        _, ivs = make_employee(self.worker_org, region, last="IVS")
        other_org = make_org("client")
        _, outsider = make_employee(other_org, region, last="Begona")

        # Svod: imzolovchi — 283-bo'lim; kelishuvchilar — hujjat va yaratuvchi tashkilotlari
        _, senders, _, agreements = self._edit_deed("svod", boss)
        self.assertEqual(senders, {boss.id})
        self.assertTrue({self.signer.id, self.other.id} <= agreements)
        self.assertFalse({outsider.id, ivs.id} & agreements)

        # Reestr: yaratuvchi tashkiloti (imzolovchi ham, kelishuvchilar ham)
        _, senders, _, agreements = self._edit_deed("reestr", self.signer, organization=other_org)
        self.assertTrue({self.signer.id, self.creator.id} <= senders)
        self.assertNotIn(outsider.id, senders)
        self.assertEqual(senders, agreements)

        # Sarf material: xizmat ko'rsatuvchi xodimlari
        _, senders, _, agreements = self._edit_deed("service", ivs)
        self.assertTrue({ivs.id, boss.id, self.agreer.id} <= senders)
        self.assertNotIn(self.signer.id, senders)
        self.assertEqual(senders, agreements)

    def test_edit_act_keeps_auto_consents(self):
        # Akt tahrirlanganda kelishuvchilar yuborilmasa — avtomatik qo'shilganlari o'zgarmaydi
        from unittest import mock
        deed, *_ = self._edit_deed("act", self.signer)
        DeedConsent.objects.create(deed=deed, employee=self.agreer, status="approved")
        with mock.patch("api.views.deed_to_pdf_bytes", return_value=pdf_bytes()), \
                mock.patch("api.views.add_text_watermark_pdf_bytes", side_effect=lambda b, *a, **k: b):
            r = self.api(self.creator_user).patch(
                f"/api/v1/deeds/{deed.id}/", {"sender": self.other.id, "body": "<p>yangi</p>"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(DeedConsent.objects.filter(deed=deed, employee=self.agreer).exists())

    def test_edit_encoded_body(self):
        # Sayt tahrirlangan matnni Base64 da yuboradi; server ochib, tozalab saqlaydi
        from unittest import mock
        deed, *_ = self._edit_deed("act", self.signer)
        url = f"/api/v1/deeds/{deed.id}/"
        enc = base64.b64encode("<p>Янги матн — o‘zgardi</p><script>alert(1)</script>".encode()).decode()
        with mock.patch("api.views.deed_to_pdf_bytes", return_value=pdf_bytes()), \
                mock.patch("api.views.add_text_watermark_pdf_bytes", side_effect=lambda b, *a, **k: b):
            r = self.api(self.creator_user).patch(url, {"sender": self.other.id, "body_encoded": enc}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        deed.refresh_from_db()
        self.assertIn("<p>Янги матн — o‘zgardi</p>", deed.body)
        self.assertNotIn("<script", deed.body)
        # buzuq yoki bo'sh matn hujjatni o'zgartirmaydi
        before = deed.body
        for bad in ("a", ""):
            r = self.api(self.creator_user).patch(url, {"body_encoded": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        deed.refresh_from_db()
        self.assertEqual(deed.body, before)

    # ---------- kelishuvchi qo'shish ----------

    def test_signer_and_consenter_can_add_consents_until_signed(self):
        # yaratuvchi, imzolovchi va kelishuvchi — hujjat imzolanmaguncha qo'sha oladi; begona — yo'q
        for user in (self.creator_user, self.signer_user, self.agree_user):
            row = self.api(user).get(f"{BASE}/deeds/{self.deed.id}/").data
            self.assertTrue(row["can_add_consents"], user)
            r = self.api(user).get(f"/api/v1/deeds/{self.deed.id}/consent-candidates/")
            self.assertEqual(r.status_code, 200, user)
        # imzolangan hujjatda hech kim qo'sha olmaydi
        row = self.api(self.signer_user).get(f"{BASE}/deeds/{self.done.id}/").data
        self.assertFalse(row["can_add_consents"])
        r = self.api(self.signer_user).post(
            f"/api/v1/deeds/{self.done.id}/consents/", {"employees": [self.other.id]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_consent_candidates_scope(self):
        # hamma uchun bir xil: IVS (worker) xodimlari hammasi + o'z tashkilotining o'z hududidagilar
        region = self.creator.region
        other_region = make_region()
        third_org = make_org("client")
        _, c_same = make_employee(self.client_org, region, last="MijozShuHudud")
        _, c_other = make_employee(self.client_org, other_region, last="MijozBoshqaHudud")
        _, t3 = make_employee(third_org, region, last="Aloqasiz")
        _, w_same = make_employee(self.worker_org, region, last="IVSShuHudud")
        _, w_other = make_employee(self.worker_org, other_region, last="IVSBoshqaHudud")
        url = f"/api/v1/deeds/{self.deed.id}/consent-candidates/"

        def ids(user):
            return {e["id"] for e in self.api(user).get(url, {"page_size": 100}).data["results"]}

        for user in (self.creator_user, self.signer_user, self.agree_user):
            ok = ids(user)
            self.assertIn(w_same.id, ok, user)
            self.assertIn(w_other.id, ok, user)                # IVS: hududdan qat'i nazar
            self.assertNotIn(t3.id, ok, user)                  # boshqa mijoz tashkiloti chiqmaydi
        for user in (self.creator_user, self.signer_user):     # mijoz tashkiloti: faqat o'z hududi
            self.assertIn(c_same.id, ids(user))
            self.assertNotIn(c_other.id, ids(user))
        r = self.api(self.signer_user).post(f"/api/v1/deeds/{self.deed.id}/consents/", {"employees": [c_other.id, t3.id]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api(self.signer_user).post(f"/api/v1/deeds/{self.deed.id}/consents/", {"employees": [w_other.id]}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_consent_candidates_use_deed_organization(self):
        # imzolovchi IVS xodimi bo'lsa ham: hujjatning (mijoz) tashkiloti va hududi xodimlari chiqadi
        region = self.creator.region
        _, c_same = make_employee(self.client_org, region, last="MijozShuHudud")
        _, c_other = make_employee(self.client_org, make_region(), last="MijozBoshqaHudud")
        w_user, w = make_employee(self.worker_org, region, last="IVSImzolovchi")
        deed = Deed(user=self.creator, sender=w, organization=self.client_org, user_region=region, status="act")
        deed.file.save("t3.pdf", ContentFile(pdf_bytes()), save=False)
        deed.save()
        r = self.api(w_user).get(f"/api/v1/deeds/{deed.id}/consent-candidates/", {"page_size": 100})
        ids = {e["id"] for e in r.data["results"]}
        self.assertIn(c_same.id, ids)
        self.assertNotIn(c_other.id, ids)

    def test_consent_candidates_only_participating_orgs(self):
        # IVS qatnashmasa — IVS xodimlari chiqmaydi; imzolovchi boshqa mijoz tashkilotidan bo'lsa — uning xodimlari (hudud bo'yicha) chiqadi
        region = self.creator.region
        third_org = make_org("client")
        fourth_org = make_org("client")
        s3_user, s3 = make_employee(third_org, region, last="UchinchiImzolovchi")
        _, t_same = make_employee(third_org, region, last="UchinchiShuHudud")
        _, t_other = make_employee(third_org, make_region(), last="UchinchiBoshqaHudud")
        _, f4 = make_employee(fourth_org, region, last="Aloqasiz")
        _, ivs = make_employee(self.worker_org, region, last="IVSXodim")
        deed = Deed(user=self.creator, sender=s3, organization=self.client_org, user_region=region, status="act")
        deed.file.save("t4.pdf", ContentFile(pdf_bytes()), save=False)
        deed.save()
        for user in (self.creator_user, s3_user):
            r = self.api(user).get(f"/api/v1/deeds/{deed.id}/consent-candidates/", {"page_size": 100})
            ids = {e["id"] for e in r.data["results"]}
            self.assertIn(t_same.id, ids, user)
            self.assertNotIn(t_other.id, ids, user)
            self.assertNotIn(f4.id, ids, user)
            self.assertNotIn(ivs.id, ids, user)

    def test_linked_organizations_share_employees(self):
        # Aslida bitta tashkilot (bog'langan): biri tanlansa — ikkalasining xodimlari chiqadi; bog'lanmagani chiqmaydi
        region = self.creator.region
        twin = make_org("client")
        stranger = make_org("client")
        self.client_org.linked.add(twin)
        _, t_emp = make_employee(twin, region, last="Egizak")
        _, s_emp = make_employee(stranger, region, last="Aloqasiz")
        for org in (self.client_org, twin):
            r = self.api(self.creator_user).get(f"{BASE}/employees/", {"organization": org.id})
            ids = {e["id"] for e in r.json()["results"]}
            self.assertEqual({self.signer.id, self.creator.id, t_emp.id} <= ids, True, org)
            self.assertNotIn(s_emp.id, ids, org)
        # kelishuvchi nomzodlari: hujjat tashkiloti bilan bog'langan tashkilot xodimlari ham chiqadi
        r = self.api(self.creator_user).get(f"/api/v1/deeds/{self.deed.id}/consent-candidates/", {"page_size": 100})
        ids = {e["id"] for e in r.data["results"]}
        self.assertIn(t_emp.id, ids)
        self.assertNotIn(s_emp.id, ids)
        # bog'lanish olib tashlansa — avvalgi holat
        self.client_org.linked.clear()
        r = self.api(self.creator_user).get(f"{BASE}/employees/", {"organization": self.client_org.id})
        self.assertNotIn(t_emp.id, {e["id"] for e in r.json()["results"]})

    def test_signer_adds_consent(self):
        r = self.api(self.signer_user).post(
            f"/api/v1/deeds/{self.deed.id}/consents/", {"employees": [self.other.id]}, format="json")
        self.assertIn(r.status_code, (200, 201))
        self.assertTrue(DeedConsent.objects.filter(deed=self.deed, employee=self.other).exists())

    def test_adder_removes_own_consent(self):
        """Kelishuvchini qo'shgan xodim o'zi qo'shganini olib tashlay oladi; boshqasinikini — yo'q; yaratuvchi — hammasini."""
        r = self.api(self.signer_user).post(
            f"/api/v1/deeds/{self.deed.id}/consents/", {"employees": [self.other.id]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        mine = DeedConsent.objects.get(deed=self.deed, employee=self.other)
        self.assertEqual(mine.added_by_id, self.signer.id)

        rows = {c["id"]: c for c in self.api(self.signer_user).get(f"{BASE}/deeds/{self.deed.id}/").json()["consents"]}
        self.assertTrue(rows[mine.id]["can_remove"])
        self.assertFalse(rows[self.consent.id]["can_remove"])      # yaratuvchi qo'shgan
        rows = {c["id"]: c for c in self.api(self.creator_user).get(f"{BASE}/deeds/{self.deed.id}/").json()["consents"]}
        self.assertTrue(rows[mine.id]["can_remove"] and rows[self.consent.id]["can_remove"])

        # boshqa kelishuvchi va imzolovchi o'zi qo'shmaganini o'chira olmaydi
        self.assertEqual(self.api(self.agree_user).delete(f"/api/v1/deed-consents/{mine.id}/").status_code, 403)
        self.assertEqual(self.api(self.signer_user).delete(f"/api/v1/deed-consents/{self.consent.id}/").status_code, 403)

        # javob bergan kelishuvchini qo'shgan odam ham o'chira olmaydi
        DeedConsent.objects.filter(pk=mine.pk).update(status="approved")
        self.assertEqual(self.api(self.signer_user).delete(f"/api/v1/deed-consents/{mine.id}/").status_code, 400)
        DeedConsent.objects.filter(pk=mine.pk).update(status="viewed")

        self.assertEqual(self.api(self.signer_user).delete(f"/api/v1/deed-consents/{mine.id}/").status_code, 204)
        self.assertEqual(self.api(self.creator_user).delete(f"/api/v1/deed-consents/{self.consent.id}/").status_code, 204)
        self.assertFalse(DeedConsent.objects.filter(deed=self.deed).exists())

    # ---------- o'chirish ----------

    def test_creator_deletes_unsigned_deed_with_files(self):
        url = f"/api/v1/deeds/{self.deed.id}/"
        row = self.api(self.creator_user).get(f"{BASE}/deeds/{self.deed.id}/").data
        self.assertTrue(row["can_delete"])
        self.assertFalse(row["can_edit"])  # matnsiz PDF: faqat o'chirish
        storage, name = self.deed.file.storage, self.deed.file.name
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api(self.creator_user).delete(url)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Deed.objects.filter(pk=self.deed.id).exists())
        self.assertFalse(DeedConsent.objects.filter(pk=self.consent.pk).exists())
        self.assertFalse(storage.exists(name))

    def test_delete_rules(self):
        url = f"/api/v1/deeds/{self.deed.id}/"
        self.assertEqual(self.api(self.signer_user).delete(url).status_code, 403)    # yaratuvchi emas
        self.assertEqual(self.api(self.other_user).delete(url).status_code, 404)     # hujjat ko'rinmaydi
        self.assertEqual(self.api(self.creator_user).delete(f"/api/v1/deeds/{self.done.id}/").status_code, 403)
        for fields in ({"user_edit": False}, {"user_edit": True, "status_sender": "rejected"},
                       {"status_sender": "viewed", "receiver": self.agreer, "status_receiver": "approved"}):
            Deed.objects.filter(pk=self.deed.id).update(**fields)
            self.assertEqual(self.api(self.creator_user).delete(url).status_code, 403, fields)
        self.assertEqual(Deed.objects.count(), 2)

    # ---------- deed_status ----------

    def test_public_status_by_code(self):
        r = APIClient().get(f"{BASE}/status/{self.deed.code}/{self.deed.id}/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("body", r.data)
        self.assertEqual(r.data["sender_info"]["full_name"], self.signer.full_name)
        self.assertEqual(APIClient().get(f"{BASE}/status/WRONG/{self.deed.id}/").status_code, 404)
