"""Texnikalar Excel: "Joylashuvi" ustuni texnikaning manzilini (address) chiqaradi."""
from io import BytesIO

from django.test import TestCase
from openpyxl import load_workbook
from rest_framework.test import APIClient

from main.models import Technics
from main.testing import make_employee, make_org, make_region

URL = "/api/v1/export/technics.xlsx"


class TechnicsXlsxTests(TestCase):
    def setUp(self):
        org = make_org("worker")
        self.user, self.emp = make_employee(org, make_region(), superuser=True)  # doira (Liable, hudud) bu testga aloqasiz
        self.client = APIClient()
        self.client.force_login(self.user)

    def test_address_column(self):
        Technics.objects.create(name="Kompyuter", employee=self.emp, region=self.emp.region, address="3-qavat, 305-xona")
        Technics.objects.create(name="Printer", employee=self.emp, region=self.emp.region)

        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(BytesIO(r.content))["Technics"]
        rows = list(ws.iter_rows(values_only=True))
        col = rows[0].index("Joylashuvi")
        by_name = {row[rows[0].index("Name")]: row[col] for row in rows[1:]}
        self.assertEqual(by_name["Kompyuter"], "3-qavat, 305-xona")
        self.assertIn(by_name["Printer"], ("", None))
