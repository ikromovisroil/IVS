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

    def test_total_sum_row_at_the_end(self):
        ws = self.sheet()
        last = ws.max_row
        self.assertEqual(ws.cell(last, 1).value, "Jami summa")
        self.assertEqual([c.value for c in ws[last]][5:], [2000, 400, 400, 2000])
