"""Xodimni o'chirish (faolsizlantirish) va tahrirlash qoidalari (API: /api/v1/employees/)."""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from rest_framework.test import APIClient

from main.models import Directorate, Employee, Order, Rank
from main.testing import make_department, make_employee, make_goal, make_org, make_region

User = get_user_model()
BOSS_PERMS = ["main.view_employee", "main.delete_employee", "main.change_employee"]
URL = "/api/v1/employees/"


def api_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class EmployeeRemovalTests(TestCase):
    def setUp(self):
        self.org = make_org("worker")
        self.region = make_region()
        self.dep = make_department(self.org, self.region)
        self.boss_user, self.boss = make_employee(self.org, self.region, perms=BOSS_PERMS, first="Boss", last="Rahbar")
        self.t_user, self.target = make_employee(
            self.org, self.region, self.dep, first="Sardor", last="Egamberdiyev", password="secret-pass-1",
        )
        self.api = api_for(self.boss_user)

    def _delete(self, employee, api=None):
        return (api or self.api).delete(f"{URL}{employee.id}/")

    def test_delete_clears_org_fields_but_keeps_record(self):
        self.assertEqual(self._delete(self.target).status_code, 204)
        emp = Employee.objects.get(pk=self.target.pk)          # bazadan o'chmaydi
        self.assertFalse(User.objects.get(pk=self.t_user.pk).is_active)
        for field in ("organization", "department", "directorate", "division", "rank", "region"):
            self.assertIsNone(getattr(emp, field), field)

    def test_deleted_employee_cannot_login(self):
        self.assertTrue(Client().login(username=self.t_user.username, password="secret-pass-1"))
        self._delete(self.target)
        self.assertFalse(Client().login(username=self.t_user.username, password="secret-pass-1"))

    def test_deleted_employee_is_hidden_from_list(self):
        def names():
            data = self.api.get(URL, {"organization": self.org.id}).json()
            return str(data["results"] if "results" in data else data)
        self.assertIn("Egamberdiyev", names())
        self._delete(self.target)
        self.assertNotIn("Egamberdiyev", names())

    def test_cannot_delete_yourself(self):
        self.assertEqual(self._delete(self.boss).status_code, 400)
        self.assertTrue(User.objects.get(pk=self.boss_user.pk).is_active)

    def test_delete_requires_permission(self):
        user, _ = make_employee(self.org, self.region)           # ruxsatsiz
        self.assertEqual(self._delete(self.target, api_for(user)).status_code, 403)
        self.assertTrue(User.objects.get(pk=self.t_user.pk).is_active)

    def test_cannot_delete_employee_of_other_organization(self):
        other = make_org("worker")
        _, stranger = make_employee(other, make_region())
        self.assertIn(self._delete(stranger).status_code, (403, 404))
        self.assertTrue(User.objects.get(pk=stranger.user_id).is_active)

    def test_order_snapshot_survives_deletion(self):
        goal = make_goal(self.org)
        order = Order.objects.create(sender=self.target, goal=goal, status="viewed")
        self.assertEqual(order.sender_organization_id, self.org.id)
        self._delete(self.target)
        order.refresh_from_db()
        self.assertEqual(order.sender_id, self.target.id)                # xodim bog'lanishi saqlanadi
        self.assertEqual(order.sender_organization_id, self.org.id)      # "surat" saqlanadi
        self.assertEqual(order.sender_region_id, self.region.id)


class EmployeeUpdateTests(TestCase):
    def setUp(self):
        self.org = make_org("worker")
        self.region = make_region()
        self.boss_user, _ = make_employee(self.org, self.region, perms=BOSS_PERMS)
        _, self.target = make_employee(self.org, self.region, first="Eski", last="Ism")
        self.api = api_for(self.boss_user)

    def _update(self, **extra):
        data = {"first_name": "Yangi", "last_name": "Ismi", "pinfl": ""}
        data.update(extra)
        return self.api.patch(f"{URL}{self.target.id}/", data, format="json")

    def _first_name(self):
        return Employee.objects.get(pk=self.target.pk).first_name

    def test_partial_update_without_pinfl_keeps_it(self):
        self.target.pinfl = "22222222222222"
        self.target.save()
        response = self.api.patch(f"{URL}{self.target.id}/", {"first_name": "Yangi"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        emp = Employee.objects.get(pk=self.target.pk)
        self.assertEqual((emp.first_name, emp.pinfl), ("Yangi", "22222222222222"))

    def test_blank_pinfl_rejected(self):
        self.assertEqual(self._update(pinfl="").status_code, 400)
        self.assertEqual(self._first_name(), "Eski")

    def test_valid_pinfl_saved(self):
        self._update(pinfl="12345678901234")
        self.assertEqual(Employee.objects.get(pk=self.target.pk).pinfl, "12345678901234")

    def test_bad_pinfl_rejected(self):
        for bad in ("123", "abcdefghijklmn", "123456789012345"):
            response = self._update(first_name="Boshqa", pinfl=bad)
            self.assertEqual(response.status_code, 400, bad)
            self.assertEqual(self._first_name(), "Eski", bad)

    def test_duplicate_pinfl_rejected(self):
        make_employee(self.org, self.region, pinfl="11111111111111")
        self.assertEqual(self._update(first_name="Boshqa", pinfl="11111111111111").status_code, 400)
        self.assertEqual(self._first_name(), "Eski")

    def test_names_required(self):
        self.assertEqual(self._update(first_name="").status_code, 400)
        self.assertEqual(self._first_name(), "Eski")


class EmployeeRegionSaveTests(TestCase):
    """Tahrirlashda hudud: bo'limning hududi bo'lsa o'sha olinadi (hududi bo'sh xodimga ham), bo'lmasa tanlangani saqlanadi."""

    def setUp(self):
        self.org = make_org("worker")
        self.r1, self.r2 = make_region("Toshkent"), make_region("Samarqand")
        self.admin_user, _ = make_employee(self.org, self.r1, perms=BOSS_PERMS + ["main.all_region"], last="Admin")
        _, self.target = make_employee(self.org, None, first="Hududsiz", last="Xodim")
        Employee.objects.filter(pk=self.target.pk).update(region=None)

    def _patch(self, user, **data):
        return api_for(user).patch(f"{URL}{self.target.id}/", data, format="json")

    def _region(self):
        return Employee.objects.get(pk=self.target.pk).region_id

    def test_same_department_fills_missing_region(self):
        dep = make_department(self.org, self.r2)
        Employee.objects.filter(pk=self.target.pk).update(department=dep, region=None)
        r = self._patch(self.admin_user, region=self.r2.id, department=dep.id)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._region(), self.r2.id)

    def test_region_without_department_is_saved(self):
        r = self._patch(self.admin_user, region=self.r2.id, department=None)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._region(), self.r2.id)

    def test_department_without_region_keeps_chosen_region(self):
        dep = make_department(self.org, None)
        r = self._patch(self.admin_user, region=self.r1.id, department=dep.id)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._region(), self.r1.id)

    def test_department_region_wins(self):
        dep = make_department(self.org, self.r2)
        r = self._patch(self.admin_user, region=self.r1.id, department=dep.id)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._region(), self.r2.id)

    def test_region_limited_user_cannot_pick_other_region(self):
        boss, _ = make_employee(self.org, self.r1, perms=BOSS_PERMS, last="Cheklangan")
        Employee.objects.filter(pk=self.target.pk).update(region=self.r1)
        r = self._patch(boss, region=self.r2.id, department=None)
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(self._region(), self.r1.id)


class EmployeeRegionScopeTests(TestCase):
    """Xodimlar ro'yxati: all_region bo'lmasa faqat o'z hududi; all_region bo'lsa tashkilotning hamma hududi."""

    def setUp(self):
        self.org = make_org("worker")
        self.r1, self.r2 = make_region("Toshkent"), make_region("Samarqand")
        _, self.same_region = make_employee(self.org, self.r1, first="Bir", last="Hududdosh")
        _, self.other_region = make_employee(self.org, self.r2, first="Boshqa", last="Hudud")

    def ids(self, user):
        r = api_for(user).get(URL, {"page_size": 100})
        self.assertEqual(r.status_code, 200, r.data)
        return {e["id"] for e in r.data["results"]}

    def test_region_limited_manager_sees_only_own_region(self):
        user, me = make_employee(self.org, self.r1, perms=["main.view_employee"], first="Men", last="Menejer")
        self.assertEqual(self.ids(user), {me.id, self.same_region.id})

    def test_all_region_sees_every_region_of_the_organization(self):
        user, me = make_employee(self.org, self.r1, perms=["main.view_employee", "main.all_region"], last="Hamma")
        self.assertEqual(self.ids(user), {me.id, self.same_region.id, self.other_region.id})

    def test_organization_scope_still_applies_with_all_region(self):
        other_org = make_org("client")
        _, outsider = make_employee(other_org, self.r1, first="Tashqi", last="Tashkilot")
        user, me = make_employee(self.org, self.r1, perms=["main.view_employee", "main.all_region"], last="Hamma")
        self.assertNotIn(outsider.id, self.ids(user))
        both, me2 = make_employee(self.org, self.r1, perms=["main.view_employee", "main.all_region", "main.all_organization"], last="Admin")
        self.assertIn(outsider.id, self.ids(both))


class EmployeeOrganizationChangeTests(TestCase):
    """Tahrirlashda tashkilotni o'zgartirish: faqat superuser/all_organization; eski bo'lim tozalanadi."""

    def setUp(self):
        self.org, self.other_org = make_org("worker"), make_org("client")
        self.region = make_region()
        self.dep = make_department(self.org, self.region)
        self.new_dep = make_department(self.other_org, self.region)
        _, self.target = make_employee(self.org, self.region, self.dep, first="Sardor", last="Ko'chuvchi")

    def patch(self, user, body):
        return api_for(user).patch(f"{URL}{self.target.id}/", body, format="json")

    def test_all_organization_can_move_employee_to_another_organization(self):
        admin, _ = make_employee(self.org, self.region, perms=["main.change_employee", "main.view_employee", "main.all_organization"], last="Admin")
        r = self.patch(admin, {"organization": self.other_org.id})
        self.assertEqual(r.status_code, 200, r.data)
        self.target.refresh_from_db()
        self.assertEqual(self.target.organization_id, self.other_org.id)
        self.assertIsNone(self.target.department_id)        # eski tashkilotning bo'limi qolmaydi

    def test_move_with_new_department(self):
        admin, _ = make_employee(self.org, self.region, perms=["main.change_employee", "main.view_employee", "main.all_organization"], last="Admin")
        r = self.patch(admin, {"organization": self.other_org.id, "department": self.new_dep.id})
        self.assertEqual(r.status_code, 200, r.data)
        self.target.refresh_from_db()
        self.assertEqual((self.target.organization_id, self.target.department_id), (self.other_org.id, self.new_dep.id))

    def test_department_of_wrong_organization_is_rejected(self):
        admin, _ = make_employee(self.org, self.region, perms=["main.change_employee", "main.view_employee", "main.all_organization"], last="Admin")
        r = self.patch(admin, {"department": self.new_dep.id})      # tashkilot o'zgartirilmagan, bo'lim boshqasiniki
        self.assertEqual(r.status_code, 400)

    def test_without_all_organization_cannot_change_organization(self):
        boss, _ = make_employee(self.org, self.region, perms=["main.change_employee", "main.view_employee"], last="Rahbar")
        r = self.patch(boss, {"organization": self.other_org.id})
        self.assertEqual(r.status_code, 400)
        self.assertIn("organization", r.data)
        self.target.refresh_from_db()
        self.assertEqual(self.target.organization_id, self.org.id)

    def test_same_organization_is_a_noop(self):
        boss, _ = make_employee(self.org, self.region, perms=["main.change_employee", "main.view_employee"], last="Rahbar")
        r = self.patch(boss, {"organization": self.org.id, "phone": "+998901234567"})
        self.assertEqual(r.status_code, 200, r.data)


class EmployeeActivationTests(TestCase):
    """Ishdan ketgan xodimni qaytarish: faqat 'Barcha tashkilotlar' huquqi bilan, tashkilot va hudud majburiy."""

    def setUp(self):
        self.org = make_org("worker")
        self.region = make_region()
        self.other_org = make_org("worker")
        self.other_region = make_region()
        self.boss_user, _ = make_employee(
            self.org, self.region, perms=BOSS_PERMS + ["main.all_organization", "main.all_region"], first="Boss",
        )
        self.t_user, self.target = make_employee(
            self.org, self.region, make_department(self.org, self.region), first="Sardor", last="Qaytgan", pinfl="12345678901234",
        )
        self.api = api_for(self.boss_user)
        self.api.delete(f"{URL}{self.target.id}/")          # ishdan ketdi

    def _inactive_names(self, api=None):
        data = (api or self.api).get(URL, {"status": "inactive"}).json()
        return [r["full_name"] for r in data["results"]]

    def _activate(self, body, api=None):
        return (api or self.api).post(f"{URL}{self.target.id}/activate/", body, format="json")

    def test_inactive_list_shows_only_inactive_with_flag(self):
        data = self.api.get(URL, {"status": "inactive"}).json()["results"]
        self.assertEqual([r["id"] for r in data], [self.target.id])
        self.assertFalse(data[0]["is_active"])
        active = self.api.get(URL).json()["results"]
        self.assertNotIn(self.target.id, [r["id"] for r in active])
        self.assertTrue(all(r["is_active"] for r in active))

    def test_without_all_organization_activates_only_into_own_organization(self):
        user, _ = make_employee(self.org, self.region, perms=BOSS_PERMS)
        self.assertEqual(len(self._inactive_names(api_for(user))), 1)
        response = self._activate({"organization": self.other_org.id, "region": self.region.id}, api_for(user))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("organization", response.json())
        self.assertFalse(User.objects.get(pk=self.t_user.pk).is_active)
        ok = self._activate({"organization": self.org.id, "region": self.region.id}, api_for(user))
        self.assertEqual(ok.status_code, 200, ok.content)

    def test_activation_requires_organization_and_region(self):
        for body in ({}, {"organization": self.org.id}, {"region": self.region.id}, {"organization": 0, "region": 0}):
            response = self._activate(body)
            self.assertEqual(response.status_code, 400, body)
        self.assertFalse(User.objects.get(pk=self.t_user.pk).is_active)

    def test_activation_sets_org_and_region(self):
        response = self._activate({"organization": self.other_org.id, "region": self.other_region.id})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["is_active"])
        emp = Employee.objects.get(pk=self.target.pk)
        self.assertEqual((emp.organization_id, emp.region_id), (self.other_org.id, self.other_region.id))
        self.assertTrue(User.objects.get(pk=self.t_user.pk).is_active)
        self.assertEqual(self._inactive_names(), [])
        self.assertEqual(self._activate({"organization": self.org.id, "region": self.region.id}).status_code, 400)  # allaqachon faol

    def test_activation_needs_permission(self):
        # o'chirish huquqi bor, tahrirlash huquqi yo'q — faolsizlarni ko'rmaydi va faollashtira olmaydi
        user, _ = make_employee(self.org, self.region, perms=["main.view_employee", "main.delete_employee", "main.all_organization"])
        self.assertEqual(self._inactive_names(api_for(user)), [])
        self.assertEqual(self._activate({"organization": self.org.id, "region": self.region.id}, api_for(user)).status_code, 403)

    def test_editor_without_delete_can_activate(self):
        user, _ = make_employee(self.org, self.region, perms=["main.view_employee", "main.change_employee", "main.all_organization"])
        self.assertEqual(len(self._inactive_names(api_for(user))), 1)
        response = self._activate({"organization": self.org.id, "region": self.region.id}, api_for(user))
        self.assertEqual(response.status_code, 200, response.content)

    def test_other_region_not_allowed_without_all_region(self):
        user, _ = make_employee(self.org, self.region, perms=BOSS_PERMS + ["main.all_organization"])
        response = self._activate({"organization": self.org.id, "region": self.other_region.id}, api_for(user))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.get(pk=self.t_user.pk).is_active)
        ok = self._activate({"organization": self.org.id, "region": self.region.id}, api_for(user))
        self.assertEqual(ok.status_code, 200)

    def test_activation_with_department_and_rank(self):
        dep = make_department(self.other_org, self.other_region)
        directorate = Directorate.objects.create(name="Boshqarma", department=dep)
        rank = Rank.objects.create(name="Mutaxassis")
        response = self._activate({"organization": self.other_org.id, "region": self.other_region.id,
                                   "department": dep.id, "directorate": directorate.id, "rank": rank.id})
        self.assertEqual(response.status_code, 200, response.content)
        emp = Employee.objects.get(pk=self.target.pk)
        self.assertEqual((emp.organization_id, emp.region_id, emp.department_id, emp.directorate_id, emp.rank_id),
                         (self.other_org.id, self.other_region.id, dep.id, directorate.id, rank.id))

    def test_activation_rejects_mismatching_department(self):
        foreign = make_department(self.org, self.region)                       # boshqa tashkilot bo'limi
        wrong_region = make_department(self.other_org, self.region)            # boshqa hudud bo'limi
        for dep in (foreign, wrong_region):
            response = self._activate({"organization": self.other_org.id, "region": self.other_region.id, "department": dep.id})
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(User.objects.get(pk=self.t_user.pk).is_active)
