"""Admin panel: arizalar ro'yxati (materiallar ID), surat maydonlarini tahrirlash, o'chirish qoidalari."""
from django.contrib import admin
from django.forms.models import model_to_dict
from django.test import RequestFactory, TestCase

from main.admin import OrderAdmin
from main.models import (Deed, Department, Employee, Goal, Material, MaterialMovement, Order, OrderMaterial,
                         Organization, Region)
from main.testing import make_employee, make_goal, make_org, make_region

ADMIN_ORDERS = "/ivc_service_admin_panel/main/order/"
ADMIN_ORGS = "/ivc_service_admin_panel/main/organization/"


class OrderAdminTests(TestCase):
    def setUp(self):
        self.org = make_org("client")
        self.worker = make_org("worker")
        self.region = make_region()
        self.su, self.su_emp = make_employee(self.org, self.region, superuser=True)
        _, self.sender = make_employee(self.org, None)          # hududi yo'q xodim
        self.goal = make_goal(self.worker)
        self.client.force_login(self.su)

    def test_list_shows_attached_material_ids(self):
        m1 = Material.objects.create(name="Kabel", employee=self.su_emp, number=10)
        m2 = Material.objects.create(name="Sichqoncha", employee=self.su_emp, number=10)
        with_materials = Order.objects.create(sender=self.sender, goal=self.goal)
        Order.objects.create(sender=self.sender, goal=self.goal)          # materialsiz
        OrderMaterial.objects.create(order=with_materials, material=m1, number=1)
        OrderMaterial.objects.create(order=with_materials, material=m2, number=2)
        response = self.client.get(ADMIN_ORDERS)
        self.assertContains(response, "Materiallar (ID)")
        self.assertContains(response, f"{m1.id}, {m2.id}")

    def test_snapshot_fields_editable_in_admin_form(self):
        order = Order.objects.create(sender=self.sender, goal=self.goal)
        self.assertIsNone(order.sender_region_id)
        model_admin = OrderAdmin(Order, admin.site)
        request = RequestFactory().post("/")
        request.user = self.su
        form_class = model_admin.get_form(request, order)
        data = {k: ("" if v is None else v) for k, v in model_to_dict(order).items() if k in form_class.base_fields}
        data.update({"sender_region": self.region.pk, "sender_organization": self.org.pk, "receiver_region": ""})
        form = form_class(data, instance=order)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        model_admin.save_model(request, form.save(commit=False), form, True)
        order.refresh_from_db()
        self.assertEqual(order.sender_region_id, self.region.pk)
        self.assertIsNone(order.receiver_region_id)

    def test_order_admin_page_has_snapshot_selects(self):
        order = Order.objects.create(sender=self.sender, goal=self.goal)
        response = self.client.get(f"{ADMIN_ORDERS}{order.pk}/change/")
        self.assertEqual(response.status_code, 200)
        for name in ("sender_region", "sender_department", "receiver_region", "sender_organization"):
            self.assertContains(response, f'name="{name}"')


class OrderAdminDeleteTests(TestCase):
    def setUp(self):
        org, worker = make_org("client"), make_org("worker")
        region = make_region()
        su, _ = make_employee(org, region, superuser=True)
        _, self.sender = make_employee(org, region)
        _, holder = make_employee(worker, region)
        self.goal = make_goal(worker)
        self.material = Material.objects.create(name="Kartrij", organization=worker, employee=holder, number=7)
        self.client.force_login(su)

    def _order(self, given=None):
        order = Order.objects.create(sender=self.sender, goal=self.goal, status="finished")
        OrderMaterial.objects.create(order=order, material=self.material, number=3, given=given)
        return order

    def test_delete_removes_order_and_materials_but_keeps_deed_and_stock(self):
        order = self._order(given=3)
        deed = Deed.objects.create(sender=self.sender, user=self.sender)
        deed.orders.add(order)
        url = f"{ADMIN_ORDERS}{order.pk}/delete/"
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {"post": "yes"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.assertFalse(OrderMaterial.objects.filter(order_id=order.pk).exists())
        self.assertTrue(Deed.objects.filter(pk=deed.pk).exists())
        self.material.refresh_from_db()
        self.assertEqual(self.material.number, 7)                     # ombor qoldig'i o'zgarmaydi
        self.assertContains(response, "Diqqat: berilgan 1 ta material ombor")

    def test_bulk_delete_action(self):
        a, b = self._order(), self._order()
        response = self.client.post(ADMIN_ORDERS, {
            "action": "delete_selected", "_selected_action": [a.pk, b.pk], "post": "yes",
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Order.objects.filter(pk__in=[a.pk, b.pk]).exists())
        self.assertNotContains(response, "Diqqat: berilgan 1 ta material ombor")     # berilgan material yo'q


class AdminDeletePermissionTests(TestCase):
    """Hujjat, xodim, ariza va material harakati admin panelda o'chiriladi."""

    def setUp(self):
        org = make_org("worker")
        self.su, _ = make_employee(org, make_region(), superuser=True)
        self.request = RequestFactory().get("/")
        self.request.user = self.su

    def _can_delete(self, model):
        return admin.site._registry[model].has_delete_permission(self.request)

    def test_deed_and_employee_can_be_deleted(self):
        self.assertTrue(self._can_delete(Deed))
        self.assertTrue(self._can_delete(Employee))

    def test_order_can_be_deleted_by_superuser(self):
        self.assertTrue(self._can_delete(Order))

    def test_order_delete_needs_permission_for_ordinary_staff(self):
        staff, _ = make_employee(make_org("worker"), make_region())
        staff.is_staff = True
        staff.save()
        request = RequestFactory().get("/")
        request.user = staff
        self.assertFalse(admin.site._registry[Order].has_delete_permission(request))

    def test_material_movement_can_be_deleted_by_superuser(self):
        self.assertTrue(self._can_delete(MaterialMovement))

    def test_reference_data_delete_only_superuser(self):
        staff, _ = make_employee(make_org("worker"), make_region())
        staff.is_staff = True
        staff.save()
        request = RequestFactory().get("/")
        request.user = staff
        for model in (Organization, Region, Department, Goal):
            self.assertTrue(self._can_delete(model), model)
            self.assertFalse(admin.site._registry[model].has_delete_permission(request), model)

    def test_linked_organization_is_deleted_and_employee_kept(self):
        org = make_org("client")
        _, emp = make_employee(org, make_region())
        self.client.force_login(self.su)
        response = self.client.post(f"{ADMIN_ORGS}{org.pk}/delete/", {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Organization.objects.filter(pk=org.pk).exists())
        emp.refresh_from_db()
        self.assertIsNone(emp.organization_id)

    def test_material_movement_delete_needs_permission_for_ordinary_staff(self):
        staff, _ = make_employee(make_org("worker"), make_region())
        staff.is_staff = True
        staff.save()
        request = RequestFactory().get("/")
        request.user = staff
        self.assertFalse(admin.site._registry[MaterialMovement].has_delete_permission(request))
