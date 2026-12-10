from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_company
from apps.inventory.models import Stock
from apps.warehouses.models import Location, Warehouse


class StockCardsTests(TestCase):
    """Qoldiqlar: bir tovar bir nechta joyda bo'lsa ham bitta kartada chiqadi."""

    def setUp(self):
        self.d = make_company()
        company = self.d["company"]
        other = Warehouse.objects.create(company=company, name="Ikkinchi")
        loc_c = Location.objects.create(company=company, warehouse=other, code="C-01")
        for location, qty in ((self.d["loc_a"], 10), (self.d["loc_b"], 30), (loc_c, 60)):
            Stock.objects.create(
                company=company, product=self.d["product"], location=location, quantity=Decimal(qty)
            )
        self.client.force_login(self.d["manager"])
        self.url = reverse("inventory:stock")

    def test_one_card_per_product(self):
        page = self.client.get(self.url)
        groups = list(page.context["rows"])
        self.assertEqual(len(groups), 1)
        g = groups[0]
        self.assertEqual(g["total"], Decimal(100))
        self.assertEqual(g["places"], 3)
        # Omborlar ko'pidan kamiga, foizlari bilan
        self.assertEqual(
            [(name, pct) for name, _q, pct, _t in g["split"]], [("Ikkinchi", 60), ("Asosiy", 40)]
        )
        self.assertEqual(g["locations"][0][0], "C-01")

    def test_location_view_keeps_rows(self):
        page = self.client.get(self.url, {"view": "joy"})
        self.assertEqual(len(page.context["rows"]), 3)
