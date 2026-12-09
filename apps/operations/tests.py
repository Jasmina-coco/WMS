from decimal import Decimal

from django.test import TestCase

from apps.core.testing import make_company
from apps.inventory.models import Stock, StockMovement
from apps.inventory.services import StockError, change_stock, quantity_at
from apps.warehouses.models import Location, Warehouse

from . import services
from .models import Document, DocumentLine, StockCount


class StockServiceTests(TestCase):
    def setUp(self):
        self.d = make_company()

    def test_receipt_increases_stock_and_writes_journal(self):
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=10,
            reason="receipt",
            user=self.d["manager"],
        )
        self.assertEqual(quantity_at(self.d["product"], self.d["loc_a"]), Decimal("10"))
        movement = StockMovement.objects.get()
        self.assertEqual(movement.balance_after, Decimal("10"))

    def test_cannot_go_negative(self):
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=3,
            reason="receipt",
            user=self.d["manager"],
        )
        with self.assertRaises(StockError):
            change_stock(
                product=self.d["product"],
                location=self.d["loc_a"],
                delta=-5,
                reason="shipment",
                user=self.d["manager"],
            )
        self.assertEqual(quantity_at(self.d["product"], self.d["loc_a"]), Decimal("3"))


class DocumentFlowTests(TestCase):
    def setUp(self):
        self.d = make_company()
        self.user = self.d["manager"]

    def make_doc(self, kind, quantity, location=None, to_location=None, **extra):
        doc = Document.objects.create(
            company=self.d["company"],
            kind=kind,
            warehouse=self.d["warehouse"],
            created_by=self.user,
            **extra,
        )
        DocumentLine.objects.create(
            company=self.d["company"],
            document=doc,
            product=self.d["product"],
            location=location or self.d["loc_a"],
            to_location=to_location,
            quantity=quantity,
        )
        return doc

    def stock(self, location):
        return quantity_at(self.d["product"], location)

    def test_receipt_then_shipment(self):
        receipt = self.make_doc("receipt", 20)
        services.confirm(receipt, self.user)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, "done")
        self.assertTrue(receipt.number.startswith("KR-"))

        shipment = self.make_doc("shipment", 8)
        services.confirm(shipment, self.user)  # terish boshlandi
        self.assertEqual(self.stock(self.d["loc_a"]), Decimal("20"))
        services.confirm(shipment, self.user)  # jo'natildi
        self.assertEqual(self.stock(self.d["loc_a"]), Decimal("12"))

    def test_shipment_without_stock_fails_and_changes_nothing(self):
        shipment = self.make_doc("shipment", 5)
        with self.assertRaises(StockError):
            services.confirm(shipment, self.user)
        shipment.refresh_from_db()
        self.assertEqual(shipment.status, "draft")

    def test_transfer_moves_between_locations(self):
        services.confirm(self.make_doc("receipt", 10), self.user)
        transfer = self.make_doc(
            "transfer", 4, to_location=self.d["loc_b"], dest_warehouse=self.d["warehouse"]
        )
        services.confirm(transfer, self.user)
        self.assertEqual(self.stock(self.d["loc_a"]), Decimal("6"))
        self.assertEqual(self.stock(self.d["loc_b"]), Decimal("4"))

    def test_line_location_must_belong_to_document_warehouse(self):
        other = Warehouse.objects.create(company=self.d["company"], name="Boshqa")
        foreign = Location.objects.create(company=self.d["company"], warehouse=other, code="X-1")
        receipt = self.make_doc("receipt", 1, location=foreign)
        with self.assertRaises(StockError):
            services.confirm(receipt, self.user)

    def test_done_document_cannot_be_cancelled(self):
        receipt = self.make_doc("receipt", 1)
        services.confirm(receipt, self.user)
        with self.assertRaises(StockError):
            services.cancel(receipt, self.user)

    def test_stock_count_fixes_difference(self):
        services.confirm(self.make_doc("receipt", 10), self.user)
        count = services.open_count(
            company=self.d["company"], warehouse=self.d["warehouse"], zone="", user=self.user
        )
        line = count.lines.get()
        self.assertEqual(line.system_quantity, Decimal("10"))

        line.counted_quantity = Decimal("7")
        line.save()
        services.finish_count(count, self.user)

        self.assertEqual(self.stock(self.d["loc_a"]), Decimal("7"))
        self.assertEqual(Stock.objects.get().quantity, Decimal("7"))
        self.assertEqual(StockMovement.objects.filter(reason="count").get().quantity, Decimal("-3"))


class DocumentFormValidationTests(TestCase):
    """Xatolar tasdiqlashda emas, hujjatni saqlashning o'zida chiqishi kerak."""

    def setUp(self):
        self.d = make_company()
        self.other_wh = Warehouse.objects.create(company=self.d["company"], name="Ikkinchi")
        self.other_loc = Location.objects.create(
            company=self.d["company"], warehouse=self.other_wh, code="B-01"
        )
        self.client.force_login(self.d["manager"])

    def post(self, kind, location, quantity="5", to_location=None, dest=None):
        data = {
            "warehouse": self.d["warehouse"].pk,
            "partner": "Test",
            "note": "",
            "lines-TOTAL_FORMS": "1",
            "lines-INITIAL_FORMS": "0",
            "lines-MIN_NUM_FORMS": "0",
            "lines-MAX_NUM_FORMS": "1000",
            "lines-0-product": self.d["product"].pk,
            "lines-0-location": location.pk,
            "lines-0-quantity": quantity,
        }
        if kind == "transfer":
            data["dest_warehouse"] = (dest or self.d["warehouse"]).pk
            data["lines-0-to_location"] = to_location.pk
        return self.client.post(f"/app/docs/{kind}/new/", data)

    def test_receipt_rejects_location_of_other_warehouse(self):
        response = self.post("receipt", self.other_loc)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "omboriga tegishli emas")
        self.assertFalse(Document.objects.exists())

    def test_receipt_with_own_location_is_saved(self):
        response = self.post("receipt", self.d["loc_a"])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Document.objects.count(), 1)

    def test_transfer_rejects_same_location(self):
        response = self.post("transfer", self.d["loc_a"], to_location=self.d["loc_a"])
        self.assertContains(response, "bir xil bo")
        self.assertFalse(Document.objects.exists())

    def test_shipment_rejects_more_than_stock_with_unit(self):
        self.d["product"].unit = "kg"
        self.d["product"].save()
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=77,
            reason="receipt",
            user=self.d["manager"],
        )
        response = self.post("shipment", self.d["loc_a"], quantity="1000")
        self.assertContains(response, "77 kg")
        self.assertContains(response, "1000 kg")
        self.assertNotContains(response, "77.000")
        self.assertFalse(Document.objects.exists())

    def test_location_options_carry_warehouse(self):
        response = self.client.get("/app/docs/receipt/new/")
        self.assertContains(response, f'data-warehouse="{self.other_wh.pk}"')
        self.assertNotContains(response, "---------")


class DocumentActionMessageTests(TestCase):
    def setUp(self):
        self.d = make_company()
        self.user = self.d["manager"]
        self.client.force_login(self.user)
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=10,
            reason="receipt",
            user=self.user,
        )

    def make(self, kind, **extra):
        doc = Document.objects.create(
            company=self.d["company"],
            kind=kind,
            warehouse=self.d["warehouse"],
            created_by=self.user,
            **extra,
        )
        DocumentLine.objects.create(
            company=self.d["company"],
            document=doc,
            product=self.d["product"],
            location=self.d["loc_a"],
            to_location=self.d["loc_b"] if kind == "transfer" else None,
            quantity=Decimal("2"),
        )
        return doc

    def test_start_picking_says_picking_started(self):
        doc = self.make("shipment")
        response = self.client.post(f"/app/docs/shipment/{doc.pk}/confirm/", follow=True)
        self.assertContains(response, "Terish boshlandi")
        doc.refresh_from_db()
        self.assertEqual(doc.status, "picking")

    def test_transfer_draft_has_cancel_button_and_can_be_cancelled(self):
        doc = self.make("transfer", dest_warehouse=self.d["warehouse"])
        page = self.client.get(f"/app/docs/transfer/{doc.pk}/")
        self.assertContains(page, f"/app/docs/transfer/{doc.pk}/cancel/")
        self.client.post(f"/app/docs/transfer/{doc.pk}/cancel/")
        doc.refresh_from_db()
        self.assertEqual(doc.status, "cancelled")


class CountFormTests(TestCase):
    def setUp(self):
        self.d = make_company()
        self.client.force_login(self.d["manager"])
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=5,
            reason="receipt",
            user=self.d["manager"],
        )
        self.count = services.open_count(
            company=self.d["company"],
            warehouse=self.d["warehouse"],
            zone="",
            user=self.d["manager"],
        )
        self.line = self.count.lines.get()

    def test_negative_count_is_rejected_not_silently_zeroed(self):
        response = self.client.post(
            f"/app/docs/counts/{self.count.pk}/",
            {"action": "save", f"counted_{self.line.pk}": "-3"},
            follow=True,
        )
        self.assertContains(response, "Hech narsa saqlanmadi")
        self.line.refresh_from_db()
        self.assertIsNone(self.line.counted_quantity)

    def test_valid_count_is_saved(self):
        self.client.post(
            f"/app/docs/counts/{self.count.pk}/",
            {"action": "save", f"counted_{self.line.pk}": "4"},
        )
        self.line.refresh_from_db()
        self.assertEqual(self.line.counted_quantity, Decimal("4"))

    def test_fraction_rejected_for_piece_product(self):
        response = self.client.post(
            f"/app/docs/counts/{self.count.pk}/",
            {"action": "save", f"counted_{self.line.pk}": "4.5"},
            follow=True,
        )
        self.assertContains(response, "Hech narsa saqlanmadi")
        self.line.refresh_from_db()
        self.assertIsNone(self.line.counted_quantity)


class ReportRound2Tests(TestCase):
    """Ikkinchi test hisobotidagi xatolar qaytmasligi uchun."""

    def setUp(self):
        self.d = make_company()
        self.user = self.d["manager"]
        self.client.force_login(self.user)
        self.d["product"].unit = "kg"
        self.d["product"].save()
        change_stock(
            product=self.d["product"],
            location=self.d["loc_a"],
            delta=77,
            reason="receipt",
            user=self.user,
        )

    def shipment(self, quantity):
        doc = Document.objects.create(
            company=self.d["company"],
            kind="shipment",
            warehouse=self.d["warehouse"],
            created_by=self.user,
        )
        DocumentLine.objects.create(
            company=self.d["company"],
            document=doc,
            product=self.d["product"],
            location=self.d["loc_a"],
            quantity=Decimal(quantity),
        )
        return doc

    def test_picking_reserves_stock_for_second_shipment(self):
        first, second = self.shipment("70"), self.shipment("70")
        services.confirm(first, self.user)
        with self.assertRaises(StockError) as error:
            services.confirm(second, self.user)
        self.assertIn("terilmoqda", str(error.exception))
        second.refresh_from_db()
        self.assertEqual(second.status, "draft")

    def test_whole_units_reject_fractions(self):
        piece = self.d["product"].__class__.objects.create(
            company=self.d["company"], sku="P-2", name="Baton", unit="pcs"
        )
        self.assertFalse(piece.accepts_quantity(Decimal("0.5")))
        self.assertTrue(piece.accepts_quantity(Decimal("2")))
        self.assertTrue(self.d["product"].accepts_quantity(Decimal("0.5")))

    def test_location_with_stock_cannot_be_deactivated(self):
        from apps.warehouses.forms import LocationForm

        loc = self.d["loc_a"]
        form = LocationForm(
            data={"warehouse": loc.warehouse_id, "zone": "", "code": loc.code},
            instance=loc,
            company=self.d["company"],
        )
        self.assertFalse(form.is_valid())
        self.assertIn("is_active", form.errors)

    def test_inactive_location_not_offered_for_receipt(self):
        self.d["loc_b"].is_active = False
        self.d["loc_b"].save()
        page = self.client.get("/app/docs/receipt/new/")
        self.assertNotContains(page, f'value="{self.d["loc_b"].pk}"')

    def test_dashboard_used_locations_never_exceed_total(self):
        self.d["loc_a"].__class__.objects.filter(pk=self.d["loc_a"].pk).update(is_active=False)
        from apps.reports.dashboard import summary_cards

        cards = {
            c["key"]: c for c in summary_cards(self.d["company"], self.user.allowed_warehouses())
        }
        self.assertLessEqual(cards["locations"]["sub"], cards["locations"]["value"])

    def test_author_can_cancel_own_draft_without_cancel_permission(self):
        from apps.core.testing import make_worker

        worker = make_worker(self.d, ["transfers.view", "transfers.create"], username="ombor_bobur")
        doc = Document.objects.create(
            company=self.d["company"],
            kind="transfer",
            warehouse=self.d["warehouse"],
            dest_warehouse=self.d["warehouse"],
            created_by=worker,
        )
        self.client.force_login(worker)
        page = self.client.get(f"/app/docs/transfer/{doc.pk}/")
        self.assertContains(page, f"/app/docs/transfer/{doc.pk}/cancel/")
        self.client.post(f"/app/docs/transfer/{doc.pk}/cancel/")
        doc.refresh_from_db()
        self.assertEqual(doc.status, "cancelled")

    def test_other_users_draft_needs_cancel_permission(self):
        from apps.core.testing import make_worker

        worker = make_worker(
            self.d, ["transfers.view", "transfers.create"], username="ombor_sardor"
        )
        doc = Document.objects.create(
            company=self.d["company"],
            kind="transfer",
            warehouse=self.d["warehouse"],
            dest_warehouse=self.d["warehouse"],
            created_by=self.user,
        )
        self.client.force_login(worker)
        response = self.client.post(f"/app/docs/transfer/{doc.pk}/cancel/")
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Ruxsat yo", status_code=403)

    def test_bad_page_number_shows_nearest_page(self):
        self.assertEqual(self.client.get("/app/stock/?page=999").status_code, 200)
        self.assertEqual(self.client.get("/app/stock/?page=abc").status_code, 200)

    def test_long_note_is_limited(self):
        response = self.client.post(
            "/app/docs/receipt/new/",
            {
                "warehouse": self.d["warehouse"].pk,
                "partner": "X",
                "note": "a" * 5000,
                "lines-TOTAL_FORMS": "1",
                "lines-INITIAL_FORMS": "0",
                "lines-MIN_NUM_FORMS": "0",
                "lines-MAX_NUM_FORMS": "1000",
                "lines-0-product": self.d["product"].pk,
                "lines-0-location": self.d["loc_a"].pk,
                "lines-0-quantity": "1",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(kind="receipt").exists())

    def test_movements_show_warehouse(self):
        page = self.client.get("/app/stock/movements/")
        self.assertContains(page, f"{self.d['warehouse'].name} / <strong>A-01</strong>")


class SortableListTests(TestCase):
    def setUp(self):
        self.d = make_company()
        self.client.force_login(self.d["manager"])
        for partner in ("Beta", "Alfa", "Gamma"):
            Document.objects.create(
                company=self.d["company"],
                kind="receipt",
                warehouse=self.d["warehouse"],
                partner=partner,
                created_by=self.d["manager"],
            )

    def partners(self, query):
        page = self.client.get("/app/docs/receipt/" + query)
        self.assertEqual(page.status_code, 200)
        return [d.partner for d in page.context["documents"]]

    def test_sort_by_partner_both_ways(self):
        self.assertEqual(self.partners("?sort=partner"), ["Alfa", "Beta", "Gamma"])
        self.assertEqual(self.partners("?sort=-partner"), ["Gamma", "Beta", "Alfa"])

    def test_unknown_sort_falls_back_to_newest_first(self):
        self.assertEqual(self.partners("?sort=company__name"), ["Gamma", "Alfa", "Beta"])

    def test_header_links_keep_filters_and_reset_page(self):
        page = self.client.get("/app/docs/receipt/?q=a&page=1&sort=partner")
        self.assertContains(page, 'aria-sort="ascending"')
        self.assertContains(page, 'href="?q=a&amp;sort=-partner"')
        # Strelka faqat tanlangan ustunda
        self.assertContains(page, 'class="lt-arrow"', count=1)

    def test_status_tabs_show_counts(self):
        page = self.client.get("/app/docs/receipt/")
        self.assertEqual(page.context["status_total"], 3)
        self.assertIn(
            ("draft", "Qoralama", 3), [(v, str(l), n) for v, l, n in page.context["statuses"]]
        )


class ReviewRound3Tests(TestCase):
    def setUp(self):
        self.d = make_company()
        self.client.force_login(self.d["manager"])

    def open(self, zone=""):
        return services.open_count(
            company=self.d["company"],
            warehouse=self.d["warehouse"],
            zone=zone,
            user=self.d["manager"],
        )

    def test_second_open_count_for_same_warehouse_is_blocked(self):
        first = self.open()
        response = self.client.post(
            "/app/docs/counts/new/", {"warehouse": self.d["warehouse"].pk, "zone": ""}
        )
        self.assertContains(response, first.number)
        self.assertEqual(StockCount.objects.filter(status="open").count(), 1)

    def test_zone_count_overlaps_with_whole_warehouse_count(self):
        self.open(zone="A")
        with self.assertRaises(StockError):
            self.open(zone="")
        with self.assertRaises(StockError):
            self.open(zone="a")

    def test_different_zones_can_be_counted_in_parallel(self):
        self.open(zone="A")
        self.open(zone="B")
        self.assertEqual(StockCount.objects.filter(status="open").count(), 2)

    def test_finished_count_allows_new_one(self):
        first = self.open()
        services.finish_count(first, self.d["manager"])
        self.open()

    def test_security_headers_and_breadcrumb(self):
        response = self.client.get("/app/docs/counts/")
        self.assertIn("script-src 'self'", response["Content-Security-Policy"])
        self.assertContains(response, 'class="crumbs"')
        self.assertContains(response, "Operatsiyalar")
        self.assertNotContains(response, "onclick=")

    def test_line_fields_have_accessible_names(self):
        response = self.client.get("/app/docs/receipt/new/")
        self.assertContains(response, 'aria-label="Tovar"')
        self.assertContains(response, 'aria-label="Miqdor"')
