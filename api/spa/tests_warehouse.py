"""api/spa/warehouse.py — "Ombor": texnikalar ro'yxati/statistikasi/kartasi, Texnikalarim, qurilmalar, savat."""
import shutil
import tempfile
from decimal import Decimal

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from main.models import (Category, Deed, Group, Liable, Material, MaterialCategory, MaterialMovement, Order, OrderMaterial,
                         Structure, StructureCategory, Technics, Unit)
from main.testing import grant, make_department, make_employee, make_org, make_region

BASE = "/api/v1/spa/warehouse"
MEDIA = tempfile.mkdtemp(prefix="warehouse-tests-")


@override_settings(MEDIA_ROOT=MEDIA, CONTEXT_CACHE_SECONDS=0)
class WarehouseSpaTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.org = make_org("client")
        self.other_org = make_org("client")
        self.region = make_region()
        self.dep = make_department(self.org, self.region)
        group = Group.objects.create(name="Kompyuter")
        self.cat = Category.objects.create(name="Noutbuk", group=group)
        self.cat2 = Category.objects.create(name="Printer", group=group)

        self.viewer_user, self.viewer = make_employee(
            self.org, self.region, perms=["main.view_technics"], last="Ko'ruvchi")
        Liable.objects.create(employee=self.viewer).categorys.add(self.cat)
        self.owner_user, self.owner = make_employee(self.org, self.region, department=self.dep, last="Egasi", first="Sardor")
        self.plain_user, self.plain = make_employee(self.org, self.region, last="Oddiy")

        def tex(name, cat, org=None, **kw):
            return Technics.objects.create(name=name, category=cat, group=group, organization=org or self.org,
                                           region=self.region, **kw)

        self.t1 = tex("Lenovo T14", self.cat, employee=self.owner, status="active", serial="SN-1")
        self.t2 = tex("Dell 5420", self.cat, status="free")
        self.t3 = tex("HP M404", self.cat2, status="repair")                     # Liable da yo'q kategoriya
        self.t4 = tex("Begona", self.cat, org=self.other_org, status="active")   # boshqa tashkilot
        self.t5 = tex("O'chirilgan", self.cat, status="free", is_active=False)

        scat = StructureCategory.objects.create(name="Monitor")
        self.s1 = Structure.objects.create(name="Dell P2422H", category=scat, organization=self.org, region=self.region,
                                           technics=self.t1)

    def api(self, user):
        c = APIClient()
        c.force_login(user)
        return c

    # ── texnikalar ──

    def test_list_scope_and_devices(self):
        r = self.api(self.viewer_user).get(f"{BASE}/technics/")
        self.assertEqual(r.status_code, 200)
        names = [x["name"] for x in r.data["results"]]
        self.assertCountEqual(names, ["Lenovo T14", "Dell 5420"])  # Liable kategoriyasi, o'z tashkiloti, faol
        row = next(x for x in r.data["results"] if x["id"] == self.t1.id)
        self.assertEqual(row["extra_devices"][0]["category_name"], "Monitor")
        self.assertEqual(row["employee_name"], self.owner.full_name)

    def test_service_history(self):
        """Texnikaning xizmat tarixi: bajarilgan arizalar, material, kim bergan/yopgan va akt; bekor qilingani — yo'q."""
        org = self.org
        mat = Material.objects.create(name="DDR4 8GB", organization=org, employee=self.viewer, number=5, price=10)
        done = Order.objects.create(technics=self.t1, sender=self.owner, receiver=self.plain, status="finished",
                                    message_sender="Sekin ishlayapti")
        OrderMaterial.objects.create(order=done, material=mat, number=2)
        OrderMaterial.objects.create(order=done, material=mat, number=3, given=0)     # berilmagan — chiqmaydi
        Order.objects.create(technics=self.t1, sender=self.owner, status="canceled")
        Order.objects.create(technics=self.t1, sender=self.owner, status="process", receiver=self.plain)
        Order.objects.create(technics=self.t2, sender=self.owner, status="finished", receiver=self.plain)
        for state in ("approved", "rejected"):
            Deed.objects.create(status="act", sender=self.owner, status_sender=state, file="deed/a.pdf").orders.add(done)

        r = self.api(self.viewer_user).get(f"{BASE}/technics/{self.t1.id}/history/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x["id"] for x in r.data["results"]], [done.id])
        row = r.data["results"][0]
        self.assertEqual((row["sender"]["name"], row["receiver"]["name"]), (self.owner.full_name, self.plain.full_name))
        self.assertEqual([(m["name"], m["number"]) for m in row["materials"]], [("DDR4 8GB", 2)])
        self.assertEqual([a["signed"] for a in row["acts"]], [True])
        self.assertIsNotNone(row["date_finished"])

        # Doira: boshqa tashkilot, begona kategoriya — 404; view_technics yo'q — 403
        for tex in (self.t3, self.t4, self.t5):
            self.assertEqual(self.api(self.viewer_user).get(f"{BASE}/technics/{tex.id}/history/").status_code, 404)
        self.assertEqual(self.api(self.owner_user).get(f"{BASE}/technics/{self.t1.id}/history/").status_code, 403)

    def test_list_includes_employees_without_technics(self):
        r = self.api(self.viewer_user).get(f"{BASE}/technics/")
        without = [e["id"] for e in r.data["employees_without_technics"]]
        self.assertIn(self.plain.id, without)
        self.assertIn(self.viewer.id, without)
        self.assertNotIn(self.owner.id, without)  # faol texnikasi bor
        # begona tashkilot xodimi ko'rinmaydi
        _, foreign = make_employee(self.other_org, self.region, last="Begona")
        self.assertNotIn(foreign.id, without)
        # texnikaga oid filtr/qidiruv yoki keyingi sahifa bo'lsa — ro'yxat chiqmaydi
        self.assertEqual(self.api(self.viewer_user).get(f"{BASE}/technics/", {"status": "free"}).data["employees_without_technics"], [])
        r = self.api(self.viewer_user).get(f"{BASE}/technics/", {"page_size": 1})
        self.assertNotIn("employees_without_technics", r.data)
        # qidiruv xodim F.I.O bo'yicha
        r = self.api(self.viewer_user).get(f"{BASE}/technics/", {"search": "oddiy"})
        self.assertEqual([e["id"] for e in r.data["employees_without_technics"]], [self.plain.id])

    def test_search_by_employee_name(self):
        r = self.api(self.viewer_user).get(f"{BASE}/technics/", {"search": "egasi sardor"})
        self.assertEqual([x["id"] for x in r.data["results"]], [self.t1.id])
        r = self.api(self.viewer_user).get(f"{BASE}/technics/", {"search": "SN-1"})
        self.assertEqual([x["id"] for x in r.data["results"]], [self.t1.id])

    def test_stats(self):
        r = self.api(self.viewer_user).get(f"{BASE}/technics/stats/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, {"total": 2, "active": 1, "free": 1, "repair": 0, "defect": 0})
        r = self.api(self.viewer_user).get(f"{BASE}/technics/stats/", {"status": "free"})
        self.assertEqual(r.data["total"], 1)

    def test_list_requires_view_technics(self):
        self.assertEqual(self.api(self.plain_user).get(f"{BASE}/technics/").status_code, 403)
        self.assertEqual(self.api(self.plain_user).get(f"{BASE}/technics/stats/").status_code, 403)

    def test_card_for_any_user(self):
        r = self.api(self.plain_user).get(f"{BASE}/technics/{self.t3.id}/card/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["name"], "HP M404")
        self.assertEqual(self.api(self.plain_user).get(f"{BASE}/technics/{self.t5.id}/card/").status_code, 404)

    def test_mine(self):
        r = self.api(self.owner_user).get(f"{BASE}/technics/mine/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x["id"] for x in r.data["results"]], [self.t1.id])
        self.assertFalse(r.data["is_boss"])

    def test_mine_boss_sees_department(self):
        boss_user, boss = make_employee(self.org, self.region, department=self.dep, perms=["main.boss_employee"], last="Boss")
        self.t2.department = self.dep
        self.t2.save()
        r = self.api(boss_user).get(f"{BASE}/technics/mine/")
        self.assertTrue(r.data["is_boss"])
        # t1 egasining bo'limi orqali (Technics.save) shu bo'limga tushadi
        self.assertCountEqual([x["id"] for x in r.data["results"]], [self.t1.id, self.t2.id])
        without = [e["id"] for e in r.data["employees_without_technics"]]
        self.assertIn(boss.id, without)
        self.assertNotIn(self.owner.id, without)

    def test_mine_stats(self):
        boss_user, _ = make_employee(self.org, self.region, department=self.dep, perms=["main.boss_employee"], last="Boss")
        Technics.objects.filter(pk__in=[self.t2.pk, self.t3.pk, self.t5.pk]).update(department=self.dep)   # t5 — o'chirilgan
        Structure.objects.create(name="LG", category=self.s1.category, technics=self.t1)
        Structure.objects.create(name="Eski", category=self.s1.category, technics=self.t1, is_active=False)
        Structure.objects.create(name="Kategoriyasiz", technics=self.t2)
        s = self.api(boss_user).get(f"{BASE}/technics/mine/").data["stats"]
        self.assertEqual(s["total"], 3)
        self.assertEqual(s["categories"], [{"name": "Noutbuk", "count": 2}, {"name": "Printer", "count": 1}])
        self.assertEqual(s["devices"], [{"name": "Monitor", "count": 2}, {"name": None, "count": 1}])

        # Oddiy xodim — faqat o'ziniki
        s = self.api(self.owner_user).get(f"{BASE}/technics/mine/").data["stats"]
        self.assertEqual((s["total"], s["categories"]), (1, [{"name": "Noutbuk", "count": 1}]))
        self.assertEqual(self.api(self.plain_user).get(f"{BASE}/technics/mine/").data["stats"]["total"], 0)

    # ── qo'shimcha qurilmalar ──

    def test_structures_list(self):
        self.assertEqual(self.api(self.viewer_user).get(f"{BASE}/structures/").status_code, 403)
        user = grant(self.viewer_user, "main.change_technics")
        r = self.api(user).get(f"{BASE}/structures/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["results"][0]["technics_employee_name"], self.owner.full_name)
        self.assertEqual(r.data["results"][0]["technics_serial"], "SN-1")

    def test_structures_stats_counts_by_status(self):
        self.assertEqual(self.api(self.viewer_user).get(f"{BASE}/structures/stats/").status_code, 403)
        user = grant(self.viewer_user, "main.change_technics")
        r = self.api(user).get(f"{BASE}/structures/stats/")
        self.assertEqual(r.status_code, 200, r.data)
        listed = self.api(user).get(f"{BASE}/structures/").data["count"]
        self.assertEqual(r.data["total"], listed)
        self.assertEqual(r.data["total"], r.data["active"] + r.data["free"] + r.data["repair"] + r.data["defect"])
        only_free = self.api(user).get(f"{BASE}/structures/stats/", {"status": "free"}).data
        self.assertEqual(only_free["total"], only_free["free"])

    def test_org_employees(self):
        r = self.api(self.viewer_user).get(f"{BASE}/employees/", {"organization": self.org.id})
        ids = [e["id"] for e in r.json()["results"]]
        self.assertIn(self.owner.id, ids)

    def test_pinfl_bridge(self):
        self.assertEqual(self.api(self.viewer_user).post(f"{BASE}/employees/pinfl/", {"pinfl": "1"}).status_code, 403)
        user = grant(self.viewer_user, "main.add_employee")
        self.owner.pinfl = "12345678901234"
        self.owner.save()
        r = self.api(user).post(f"{BASE}/employees/pinfl/", {"pinfl": "12345678901234"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("allaqachon", r.data["detail"])

    # ── materiallar ──

    def _materials(self):
        unit = Unit.objects.create(name="dona")
        shop_user, shop = make_employee(self.org, self.region, perms=[
            "main.view_material", "main.shop_employee", "main.all_material_employee"], last="Omborchi")
        recv_user, recv = make_employee(self.org, self.region, perms=["main.shop_employee"], last="Oluvchi")
        mat = Material.objects.create(organization=self.org, employee=shop, unit=unit, name="Kabel", code="100",
                                      number=10, price=Decimal("1500"))
        Material.objects.create(organization=self.org, employee=recv, unit=unit, name="Toner", code="200",
                                number=2, price=Decimal("100"))
        return shop_user, shop, recv, mat

    def test_material_employees_and_summary(self):
        shop_user, shop, recv, mat = self._materials()
        r = self.api(shop_user).get(f"{BASE}/materials/employees/")
        self.assertCountEqual([e["id"] for e in r.data], [shop.id, recv.id])
        r = self.api(shop_user).get(f"{BASE}/materials/summary/", {"employee": shop.id})
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(Decimal(r.data["total_sum"]), Decimal("15000"))
        self.assertEqual(self.api(self.plain_user).get(f"{BASE}/materials/summary/").status_code, 403)

    def test_basket_flow(self):
        shop_user, shop, recv, mat = self._materials()
        c = self.api(shop_user)
        r = c.post(f"{BASE}/materials/basket/", {"material_id": mat.id, "number": 3}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        r = c.get(f"{BASE}/materials/basket/")
        self.assertEqual(r.data["count"], 1)
        row = r.data["results"][0]
        self.assertEqual((row["number"], Decimal(row["total_sum"])), (3, Decimal("4500")))

        r = c.post(f"{BASE}/materials/basket/assign/", {"employee": recv.id, "body": "Test"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        mat.refresh_from_db()
        self.assertEqual(mat.number, 7)
        self.assertEqual(Material.objects.get(employee=recv, code="100").number, 3)
        self.assertEqual(c.get(f"{BASE}/materials/basket/").data["count"], 0)

        # bo'sh savatni biriktirish — xato
        r = c.post(f"{BASE}/materials/basket/assign/", {"employee": recv.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_material_categories_crud(self):
        manager_user, _ = make_employee(self.org, self.region, last="Menejer", perms=[
            "main.view_material", "main.add_material", "main.change_material", "main.delete_material"])
        viewer_user, _ = make_employee(self.org, self.region, last="Faqat", perms=["main.view_material"])
        mgr, view = self.api(manager_user), self.api(viewer_user)
        URL = f"{BASE}/materials/categories/"

        # qo'shish: faqat add_material; ichma-ich 3 darajagacha
        self.assertEqual(view.post(URL, {"name": "A"}, format="json").status_code, 403)
        a = mgr.post(URL, {"name": "Kompyuter"}, format="json")
        self.assertEqual(a.status_code, 201, a.data)
        b = mgr.post(URL, {"name": "Kabel", "parent": a.data["id"]}, format="json")
        c = mgr.post(URL, {"name": "UTP", "parent": b.data["id"]}, format="json")
        self.assertEqual((b.status_code, c.status_code), (201, 201))
        self.assertEqual(mgr.post(URL, {"name": "4-daraja", "parent": c.data["id"]}, format="json").status_code, 400)
        self.assertEqual(mgr.post(URL, {"name": "kompyuter"}, format="json").status_code, 400)          # bir xil nom (katta-kichik harf farqsiz)
        self.assertEqual(mgr.post(URL, {"name": " "}, format="json").status_code, 400)
        foreign = MaterialCategory.objects.create(organization=self.other_org, name="Begona")
        self.assertEqual(mgr.post(URL, {"name": "X", "parent": foreign.id}, format="json").status_code, 400)

        # ro'yxat: o'z tashkiloti, daraxt uchun parent bilan; boshqa tashkilot ko'rinmaydi
        data = view.get(URL).data
        names = {r["name"]: r for r in data["results"]}
        self.assertNotIn("Begona", names)
        self.assertEqual(names["UTP"]["parent"], b.data["id"])
        self.assertEqual((names["Kompyuter"]["children"], names["Kompyuter"]["editable"]), (1, True))
        self.assertEqual((data["can_add"], data["can_change"], data["can_delete"]), (False, False, False))

        # tahrirlash: nomi, ko'chirish, aylana yo'q
        d = f"{URL}{b.data['id']}/"
        self.assertEqual(view.patch(d, {"name": "Z"}, format="json").status_code, 403)
        self.assertEqual(mgr.patch(d, {"name": "Kabellar"}, format="json").status_code, 200)
        self.assertEqual(MaterialCategory.objects.get(pk=b.data["id"]).name, "Kabellar")
        self.assertEqual(mgr.patch(f"{URL}{a.data['id']}/", {"parent": c.data["id"]}, format="json").status_code, 400)   # o'z avlodi ichiga
        self.assertEqual(mgr.patch(f"{URL}{foreign.id}/", {"name": "Hack"}, format="json").status_code, 404)             # boshqa tashkilot

        # o'chirish: ichkisi yoki materiali bor bo'lsa mumkin emas
        self.assertEqual(view.delete(d).status_code, 403)
        self.assertEqual(mgr.delete(d).status_code, 400)                                  # ichki kategoriyasi bor
        unit = Unit.objects.create(name="dona")
        m = Material.objects.create(organization=self.org, category_id=c.data["id"], name="UTP kabel", unit=unit, number=1)
        r = mgr.delete(f"{URL}{c.data['id']}/")
        self.assertEqual(r.status_code, 400)                                              # materiali bor
        self.assertIn("1 ta material", str(r.data))
        m.category = None
        m.save()
        self.assertEqual(mgr.delete(f"{URL}{c.data['id']}/").status_code, 204)
        self.assertEqual(mgr.delete(d).status_code, 204)

    def test_materials_category_filter_includes_children(self):
        shop_user, shop, recv, mat = self._materials()
        root = MaterialCategory.objects.create(organization=self.org, name="Kompyuter")
        child = MaterialCategory.objects.create(organization=self.org, name="Kabellar", parent=root)
        other = MaterialCategory.objects.create(organization=self.org, name="Boshqa")
        mat.category = child
        mat.save()
        Material.objects.filter(employee=shop).exclude(pk=mat.pk).update(category=other)
        c = self.api(shop_user)

        def codes(cat):
            r = c.get("/api/v1/materials/", {"employee": shop.id, "category": cat.id, "page_size": 50})
            self.assertEqual(r.status_code, 200, r.data)
            return [m["id"] for m in r.data["results"]]
        self.assertEqual(codes(child), [mat.id])
        self.assertEqual(codes(root), [mat.id])             # ota — ichki kategoriyasi bilan
        self.assertNotIn(mat.id, codes(other))

    def test_basket_assign_copies_category_to_receiver(self):
        shop_user, shop, recv, mat = self._materials()
        cat = MaterialCategory.objects.create(organization=self.org, name="Kabellar")
        mat.category = cat
        mat.save()
        c = self.api(shop_user)
        c.post(f"{BASE}/materials/basket/", {"material_id": mat.id, "number": 3}, format="json")
        self.assertEqual(c.post(f"{BASE}/materials/basket/assign/", {"employee": recv.id}, format="json").status_code, 200)
        # oluvchida material yo'q edi — yangi yaratiladi, kategoriya bilan
        self.assertEqual(Material.objects.get(employee=recv, code="100").category_id, cat.id)

        # oluvchida kategoriyasiz material bor bo'lsa — kategoriya to'ldiriladi, bor bo'lsa o'zgarmaydi
        other = MaterialCategory.objects.create(organization=self.org, name="Boshqa")
        existing = Material.objects.get(employee=recv, code="100")
        existing.category = None
        existing.save()
        c.post(f"{BASE}/materials/basket/", {"material_id": mat.id, "number": 1}, format="json")
        c.post(f"{BASE}/materials/basket/assign/", {"employee": recv.id}, format="json")
        existing.refresh_from_db()
        self.assertEqual((existing.number, existing.category_id), (4, cat.id))
        existing.category = other
        existing.save()
        c.post(f"{BASE}/materials/basket/", {"material_id": mat.id, "number": 1}, format="json")
        c.post(f"{BASE}/materials/basket/assign/", {"employee": recv.id}, format="json")
        existing.refresh_from_db()
        self.assertEqual((existing.number, existing.category_id), (5, other.id))

    def test_material_code_is_unique_per_employee(self):
        shop_user, shop, recv, mat = self._materials()
        unit = mat.unit
        grant(shop_user, "main.add_material", "main.change_material")
        grant(recv.user, "main.add_material")
        c = self.api(shop_user)
        url = "/api/v1/materials/"
        # shu xodimda "100" kodi bor (mat) — yana yaratib bo'lmaydi
        r = c.post(url, {"name": "Boshqa kabel", "code": "100", "number": 1, "unit": unit.id}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("code", r.data)
        # boshqa kod yoki kodsiz — mumkin (kodsiz materiallar bir nechta bo'la oladi)
        for body in ({"name": "A", "code": "101"}, {"name": "B"}, {"name": "C"}):
            r = c.post(url, {**body, "number": 1, "unit": unit.id}, format="json")
            self.assertEqual(r.status_code, 201, r.data)
        # boshqa xodimda xuddi shu kod bo'la oladi
        r = self.api(recv.user).post(url, {"name": "Kabel", "code": "100", "number": 1, "unit": unit.id}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        # tahrirlash: o'zining kodini saqlash mumkin, boshqa materialning kodiga o'zgartirib bo'lmaydi
        other = Material.objects.get(employee=shop, code="101")
        self.assertEqual(c.patch(f"{url}{other.id}/", {"code": "101", "name": "A2"}, format="json").status_code, 200)
        self.assertEqual(c.patch(f"{url}{other.id}/", {"code": "100"}, format="json").status_code, 400)
        # o'chirilgan (faol emas) materialning kodi bloklamaydi
        Material.objects.filter(pk=mat.pk).update(is_active=False)
        self.assertEqual(c.patch(f"{url}{other.id}/", {"code": "100"}, format="json").status_code, 200)

    def test_material_search_by_name_code_and_price(self):
        shop_user, shop, recv, mat = self._materials()
        c = self.api(shop_user)

        def found(text):
            r = c.get("/api/v1/materials/", {"search": text, "page_size": 50})
            self.assertEqual(r.status_code, 200, r.data)
            return sorted(m["name"] for m in r.data["results"])

        self.assertEqual(found("kab"), ["Kabel"])      # nomi
        self.assertEqual(found("200"), ["Toner"])      # kodi
        self.assertEqual(found("1500"), ["Kabel"])     # narxi
        self.assertEqual(found("15"), ["Kabel"])       # narxning boshi
        self.assertEqual(found("1500,00"), ["Kabel"])  # vergul bilan
        self.assertEqual(found("100"), ["Kabel", "Toner"])  # Kabel kodi, Toner narxi
        self.assertEqual(found("kabel 1500"), ["Kabel"])    # so'zlar birgalikda
        self.assertEqual(found("kabel 100.0"), [])
        self.assertEqual(found("999"), [])
        r = c.get(f"{BASE}/materials/summary/", {"search": "1500"})  # jami ham shu qidiruvdan
        self.assertEqual(r.data["count"], 1)

    def test_material_list_is_ordered_by_1c_code(self):
        shop_user, shop, recv, mat = self._materials()
        unit = mat.unit
        for code in ("20", "3", "100", "", None):
            Material.objects.create(organization=self.org, employee=shop, unit=unit, name=f"M-{code}", code=code,
                                    number=1, price=Decimal("1"))
        r = self.api(shop_user).get("/api/v1/materials/", {"employee": shop.id, "page_size": 50})
        self.assertEqual(r.status_code, 200, r.data)
        codes = [m["code"] or "" for m in r.data["results"]]
        # katta kod tepada (100 > 20 > 3, son bo'yicha), kodsizlar oxirida
        numeric = [c for c in codes if c]
        self.assertEqual(numeric, sorted(numeric, key=lambda c: (len(c), c), reverse=True))
        self.assertEqual(codes[len(numeric):], [""] * (len(codes) - len(numeric)))
        self.assertLess(numeric.index("100"), numeric.index("20"))
        self.assertLess(numeric.index("20"), numeric.index("3"))

    def test_material_code_up_to_20_chars(self):
        shop_user, shop, recv, mat = self._materials()
        grant(shop_user, "main.add_material")
        r = self.api(shop_user).post("/api/v1/materials/", {"name": "Uzun kodli", "code": "1" * 20, "number": 1, "unit": mat.unit.id}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        r = self.api(shop_user).post("/api/v1/materials/", {"name": "Juda uzun", "code": "1" * 21, "number": 1, "unit": mat.unit.id}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_basket_delete_and_permissions(self):
        shop_user, shop, recv, mat = self._materials()
        mv = MaterialMovement.objects.create(material=mat, user=shop, employee=None, status="assigned", outcome=1)
        self.assertEqual(self.api(self.viewer_user).get(f"{BASE}/materials/basket/").status_code, 403)
        self.assertEqual(self.api(self.viewer_user).post(f"{BASE}/materials/basket/{mv.id}/delete/").status_code, 403)
        r = self.api(shop_user).post(f"{BASE}/materials/basket/{mv.id}/delete/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(MaterialMovement.objects.filter(pk=mv.pk).exists())
