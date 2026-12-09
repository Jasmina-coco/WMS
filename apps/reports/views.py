import csv
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext
from django.views.generic import TemplateView

from apps.core.mixins import CompanyRequiredMixin, PermissionMixin

from . import dashboard, queries


class DashboardView(CompanyRequiredMixin, TemplateView):
    """Bosh sahifa. Har bir xodim faqat ruxsati bor omborlar bo'yicha ma'lumotni ko'radi."""

    template_name = "reports/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        company = self.request.company
        warehouses = self.request.user.allowed_warehouses()
        flow, flow_totals = dashboard.monthly_flow(company, warehouses)
        pending = dashboard.pending(company, warehouses)

        context.update(
            today=timezone.localdate(),
            kpis=dashboard.daily_kpis(company, warehouses),
            cards=dashboard.summary_cards(company, warehouses),
            flow=flow,
            flow_totals=flow_totals,
            activity=dashboard.recent_activity(warehouses),
            top_products=dashboard.top_products(company, warehouses),
            pending=pending,
            pending_total=sum(pending.values()),
            has_warehouses=warehouses.exists(),
        )
        return context


def _period(request):
    """GET dan davrni o'qiydi, berilmagan bo'lsa — oxirgi 30 kun."""
    today = timezone.localdate()
    date_to = parse_date(request.GET.get("to", "") or "") or today
    date_from = parse_date(request.GET.get("from", "") or "") or (date_to - timedelta(days=30))
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    return date_from, date_to


def _plain(value):
    """Decimal("170").normalize() -> "170" (ilmiy yozuvsiz)."""
    return format(value, "f") if isinstance(value, Decimal) else value


def csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    # BOM — Excel o'zbek/rus harflarini to'g'ri ochishi uchun
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(header)
    # Decimal("170").normalize() matnda "1.7E+2" bo'lib qoladi — oddiy yozuvga o'giramiz
    writer.writerows([format(v, "f") if isinstance(v, Decimal) else v for v in row] for row in rows)
    return response


class ReportView(PermissionMixin, TemplateView):
    """
    Bitta view barcha hisobotlar uchun: `report` nomiga qarab kerakli
    so'rov bajariladi. ?export=csv bo'lsa — jadval fayl bo'lib yuklanadi.
    """

    permission = "reports.view"
    template_name = "reports/report.html"

    REPORTS = {
        "stock": gettext_lazy("Qoldiqlar"),
        "turnover": gettext_lazy("Tovar aylanmasi"),
        "low": gettext_lazy("Kam qolgan tovarlar"),
        "staff": gettext_lazy("Xodimlar faolligi"),
    }

    # Hisobot tanlash kartalari: (belgi, qisqa izoh)
    CARDS = {
        "stock": ("layers", gettext_lazy("Har bir joydagi joriy qoldiq")),
        "turnover": ("refresh", gettext_lazy("Davr ichida kirgan va chiqqan tovar")),
        "low": ("alert", gettext_lazy("Minimal miqdordan kam qolganlar")),
        "staff": ("users", gettext_lazy("Kim nechta hujjatni tasdiqlagan")),
    }

    # Qaysi ustunda ko'rgazmali chiziq chiziladi: {hisobot: {ustun: rang}}
    BARS = {
        "turnover": {2: "in", 3: "out"},
        "staff": {4: "in"},
    }

    def get(self, request, *args, **kwargs):
        report = kwargs.get("report", "stock")
        if report not in self.REPORTS:
            report = "stock"
        header, rows = self.build(report)
        sort = self.sort_rows(rows, len(header))

        if request.GET.get("export") == "csv":
            if not request.user.has_wms_perm("reports.export"):
                raise PermissionDenied
            filename = f"{report}_{date.today():%Y%m%d}.csv"
            return csv_response(filename, header, rows)

        date_from, date_to = _period(request)
        return self.render_to_response(
            self.get_context_data(
                report=report,
                reports=self.REPORTS,
                title=self.REPORTS[report],
                header=header,
                # (sarlavha, raqamli ustunmi) — raqamli ustunlar o'ngga tekislanadi
                columns=[
                    (label, bool(rows) and isinstance(rows[0][i], (int, Decimal)))
                    for i, label in enumerate(header)
                ],
                rows=rows,
                sort=sort,
                totals=self.totals(report, rows),
                cells=self.cells(report, rows),
                summary=self.summary(report, rows),
                cards=[(key, label, *self.CARDS[key]) for key, label in self.REPORTS.items()],
                presets=self.presets(date_to),
                date_from=date_from,
                date_to=date_to,
                uses_period=report in ("turnover", "staff"),
                uses_warehouse=report == "stock",
                warehouses=request.user.allowed_warehouses(),
            )
        )

    def sort_rows(self, rows, width):
        """
        ?sort=2 — 3-ustun bo'yicha o'sish tartibida, ?sort=-2 — kamayish.
        Noto'g'ri qiymat e'tiborsiz qoldiriladi. Qaytaradi: amaldagi sort qiymati.
        """
        raw = self.request.GET.get("sort", "")
        try:
            index = int(raw.lstrip("-"))
        except ValueError:
            return ""
        if not 0 <= index < width:
            return ""

        def key(row):
            value = row[index]
            if isinstance(value, (int, Decimal)):
                return (0, value, "")
            return (1, 0, str(value or "").lower())

        rows.sort(key=key, reverse=raw.startswith("-"))
        return raw

    def presets(self, date_to):
        """Tezkor davr tugmalari: oxirgi 7 / 30 / 90 kun (tugash sanasi saqlanadi)."""
        today = timezone.localdate()
        params = self.request.GET.copy()
        params.pop("export", None)
        result = []
        for days, label in ((7, _("7 kun")), (30, _("30 kun")), (90, _("90 kun"))):
            start = today - timedelta(days=days)
            params["from"], params["to"] = start.isoformat(), today.isoformat()
            active = self.request.GET.get("from") == start.isoformat() and date_to == today
            if not self.request.GET.get("from") and days == 30:
                active = True  # sukut bo'yicha davr — oxirgi 30 kun
            result.append((label, params.urlencode(), active))
        return result

    def cells(self, report, rows):
        """
        Jadval katakchalari: qiymat + raqamlimi + (kerak bo'lsa) chiziq uzunligi foizda.
        Kam qolgan tovarlarda "Qoldiq" ustuni minimalga nisbatan to'lish darajasini ko'rsatadi.
        """
        bars = self.BARS.get(report, {})
        peaks = {i: max((row[i] for row in rows), default=0) for i in bars}
        result = []
        for row in rows:
            line = []
            for i, value in enumerate(row):
                cell = {"v": value, "num": isinstance(value, (int, Decimal)), "pct": None}
                if i in bars and peaks[i]:
                    cell["pct"] = round(value / peaks[i] * 100)
                    cell["tone"] = bars[i]
                elif report == "low" and i == 2 and row[3]:
                    cell["pct"] = min(100, round(value / row[3] * 100))
                    cell["tone"] = "low"
                line.append(cell)
            result.append(line)
        return result

    def summary(self, report, rows):
        """Jadval ustidagi 3 ta qisqa xulosa: (sarlavha, qiymat, izoh)."""
        if not rows:
            return []
        if report == "stock":
            return [
                (_("Band joylar"), len({(r[0], r[1]) for r in rows}), _("ombor joylari")),
                (_("Tovar turlari"), len({r[2] for r in rows}), _("SKU")),
                (_("Omborlar"), len({r[0] for r in rows}), _("qoldig'i borlari")),
            ]
        if report == "turnover":
            top = max(rows, key=lambda r: r[4])
            return [
                (_("Harakatdagi tovarlar"), len(rows), _("SKU")),
                (_("Amallar soni"), sum(r[4] for r in rows), _("kirim va chiqim qatorlari")),
                (
                    _("Eng faol tovar"),
                    top[1],
                    ngettext("%(n)s ta amal", "%(n)s ta amal", top[4]) % {"n": top[4]},
                ),
            ]
        if report == "low":
            worst = min(rows, key=lambda r: r[2] / r[3] if r[3] else 1)
            share = round(worst[2] / worst[3] * 100) if worst[3] else 0
            # Turli birlikdagi tovarlarni qo'shib bo'lmaydi — eng ko'p yetishmaydiganini ko'rsatamiz
            most = max(rows, key=lambda r: r[4])
            return [
                (_("Kam qolgan tovarlar"), len(rows), _("to'ldirish kerak")),
                (_("Eng xavflisi"), worst[1], _("minimalning %(n)s%%") % {"n": share}),
                (
                    _("Eng ko'p yetishmaydi"),
                    most[1],
                    _("%(n)s birlik kam") % {"n": _plain(most[4])},
                ),
            ]
        top = max(rows, key=lambda r: r[4])
        return [
            (_("Tasdiqlangan hujjatlar"), sum(r[4] for r in rows), _("davr ichida")),
            (_("Faol xodimlar"), len(rows), _("kamida bitta hujjat")),
            (
                _("Eng faol xodim"),
                top[0],
                ngettext("%(n)s ta hujjat", "%(n)s ta hujjat", top[4]) % {"n": top[4]},
            ),
        ]

    def totals(self, report, rows):
        """Aylanma va xodimlar hisobotida raqamli ustunlar yig'indisi (oxirgi qator)."""
        if report not in ("turnover", "staff") or not rows:
            return None
        first = 2 if report == "turnover" else 1
        sums = [sum(row[i] for row in rows) for i in range(first, len(rows[0]))]
        return (
            [_("Jami")]
            + [""] * (first - 1)
            + [v.normalize() if isinstance(v, Decimal) else v for v in sums]
        )

    def build(self, report):
        request = self.request
        company = request.company
        warehouses = request.user.allowed_warehouses()
        date_from, date_to = _period(request)

        if report == "stock":
            data = queries.stock_by_location(warehouses, request.GET.get("warehouse"))
            header = [_("Ombor"), _("Joy"), _("SKU"), _("Tovar"), _("Miqdor"), _("Birlik")]
            rows = [
                [
                    s.location.warehouse.name,
                    s.location.code,
                    s.product.sku,
                    s.product.name,
                    s.quantity.normalize(),
                    s.product.get_unit_display(),
                ]
                for s in data
            ]
        elif report == "turnover":
            data = queries.turnover(company, warehouses, date_from, date_to)
            header = [_("SKU"), _("Tovar"), _("Kirdi"), _("Chiqdi"), _("Amallar soni")]
            rows = [
                [
                    r["product__sku"],
                    r["product__name"],
                    r["qty_in"].normalize(),
                    (-r["qty_out"]).normalize(),
                    r["operations"],
                ]
                for r in data
            ]
        elif report == "low":
            data = queries.low_stock(company, warehouses)
            header = [_("SKU"), _("Tovar"), _("Qoldiq"), _("Minimal"), _("Yetishmaydi")]
            rows = [
                [
                    p.sku,
                    p.name,
                    p.total.normalize(),
                    p.min_stock.normalize(),
                    (p.min_stock - p.total).normalize(),
                ]
                for p in data
            ]
        else:
            data = queries.staff_activity(company, date_from, date_to)
            header = [_("Xodim"), _("Kirim"), _("Chiqim"), _("Ko'chirish"), _("Jami")]
            rows = [
                [
                    " ".join(
                        filter(None, [r["confirmed_by__first_name"], r["confirmed_by__last_name"]])
                    )
                    or r["confirmed_by__username"],
                    r["receipts"],
                    r["shipments"],
                    r["transfers"],
                    r["total"],
                ]
                for r in data
            ]
        return header, rows
