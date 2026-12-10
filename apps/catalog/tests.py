from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Product
from apps.core.testing import make_company
from apps.inventory.models import Stock


class ProductListLevelTests(TestCase):
    """Tovarlar ro'yxati: qoldiq darajasi (yetarli / kam qolgan / tugagan) yorliqlari."""

    def setUp(self):
        self.d = make_company()
        company = self.d["company"]
        # P-1 — qoldig'i yo'q (tugagan)
        low = Product.objects.create(company=company, sku="P-2", name="Kam", min_stock=10)
        ok = Product.objects.create(company=company, sku="P-3", name="Yetarli", min_stock=5)
        for product, qty in ((low, 4), (ok, 50)):
            Stock.objects.create(
                company=company, product=product, location=self.d["loc_a"], quantity=Decimal(qty)
            )
        self.client.force_login(self.d["manager"])
        self.url = reverse("catalog:products")

    def test_counts_and_filter(self):
        page = self.client.get(self.url)
        levels = {key: n for key, _label, n in page.context["levels"]}
        self.assertEqual(levels, {"ok": 1, "low": 1, "out": 1})
        self.assertEqual(page.context["level_total"], 3)

        page = self.client.get(self.url, {"level": "low"})
        self.assertEqual([p.sku for p in page.context["object_list"]], ["P-2"])

    def test_card_fill_and_shortage(self):
        page = self.client.get(self.url, {"level": "low"})
        product = page.context["object_list"][0]
        self.assertEqual(product.shortage, Decimal(6))  # minimal 10, qoldiq 4
        self.assertEqual(product.fill, 10)  # 4 / (10 * 4)
        self.assertContains(page, "pc-card pc-low")

    def test_unknown_level_shows_all(self):
        page = self.client.get(self.url, {"level": "xyz"})
        self.assertEqual(len(page.context["object_list"]), 3)
