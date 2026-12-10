from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from django.views.generic import ListView

from apps.core.mixins import PermissionMixin, SafePaginationMixin, SortableMixin

from .models import Stock, StockMovement


class StockListView(SafePaginationMixin, SortableMixin, PermissionMixin, ListView):
    permission = "stock.view"
    template_name = "inventory/stock_list.html"
    context_object_name = "rows"
    paginate_by = 50
    sort_fields = {
        "sku": "product__sku",
        "product": ("product__name", "location__code"),
        "warehouse": ("location__warehouse__name", "location__code"),
        "location": ("location__code", "product__name"),
        "qty": "quantity",
    }
    default_sort = "product"

    def get_queryset(self):
        qs = (
            Stock.objects.filter(location__warehouse__in=self.request.user.allowed_warehouses())
            .exclude(quantity=0)
            .select_related("product", "location__warehouse")
            .order_by("product__name", "location__code")
        )
        warehouse = self.request.GET.get("warehouse")
        if warehouse:
            qs = qs.filter(location__warehouse_id=warehouse)
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(
                Q(product__name__icontains=search)
                | Q(product__sku__icontains=search)
                | Q(location__code__icontains=search)
            )
        if not self.by_location:
            return self.group_by_product(qs)
        return self.sort_queryset(qs)

    # Tovar kartalari uchun saralash variantlari
    GROUP_SORTS = {
        "product": (_("Nomi bo'yicha"), lambda g: (g["product"].name.lower(),), False),
        "-total": (_("Qoldiq: ko'pdan kamga"), lambda g: (g["total"],), True),
        "total": (_("Qoldiq: kamdan ko'pga"), lambda g: (g["total"],), False),
        "-places": (_("Joylar soni bo'yicha"), lambda g: (g["places"],), True),
    }

    @property
    def by_location(self):
        """?view=joy — har bir joy alohida qatorda (eski jadval). Aks holda tovar kartalari."""
        return self.request.GET.get("view") == "joy"

    def get_paginate_by(self, queryset):
        return 50 if self.by_location else 24

    def current_sort(self):
        if self.by_location:
            return super().current_sort()
        raw = self.request.GET.get("sort", "")
        return raw if raw in self.GROUP_SORTS else "product"

    def warehouse_tones(self):
        """Har bir omborga doimiy rang (0..3) — barcha kartalarda bir xil bo'lsin."""
        warehouses = self.request.user.allowed_warehouses().order_by("pk")
        return {w.name: i % 4 for i, w in enumerate(warehouses)}

    def group_by_product(self, qs):
        """
        Bir tovar bir nechta joyda tursa ham bitta kartaga yig'iladi: jami qoldiq,
        omborlar bo'yicha taqsimot va joylar ro'yxati (ko'pidan kamiga).
        """
        tones = self.warehouse_tones()
        groups = {}
        for row in qs.order_by():
            g = groups.setdefault(
                row.product_id,
                {"product": row.product, "total": 0, "warehouses": {}, "locations": []},
            )
            g["total"] += row.quantity
            wh = row.location.warehouse.name
            g["warehouses"][wh] = g["warehouses"].get(wh, 0) + row.quantity
            g["locations"].append((row.location.code, wh, row.quantity, tones.get(wh, 0)))
        result = []
        for g in groups.values():
            g["places"] = len(g["locations"])
            g["locations"].sort(key=lambda loc: -loc[2])
            g["split"] = [
                (name, qty, round(qty / g["total"] * 100) if g["total"] else 0, tones.get(name, 0))
                for name, qty in sorted(g["warehouses"].items(), key=lambda kv: -kv[1])
            ]
            result.append(g)
        _label, key, reverse = self.GROUP_SORTS[self.current_sort()]
        result.sort(key=key, reverse=reverse)
        return result

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["warehouses"] = self.request.user.allowed_warehouses()
        context["by_location"] = self.by_location
        context["group_sorts"] = [(key, item[0]) for key, item in self.GROUP_SORTS.items()]
        context["legend"] = list(self.warehouse_tones().items())
        return context


class MovementListView(SafePaginationMixin, SortableMixin, PermissionMixin, ListView):
    permission = "stock.view"
    template_name = "inventory/movement_list.html"
    context_object_name = "movements"
    paginate_by = 50
    sort_fields = {
        "date": "created_at",
        "product": "product__name",
        "location": ("location__warehouse__name", "location__code"),
        "reason": "reason",
        "document": "document_number",
        "qty": "quantity",
        "author": ("created_by__first_name", "created_by__last_name"),
    }
    default_sort = "-date"

    def get_queryset(self):
        # company bo'yicha filtr (company, created_at) indeksini ishga tushiradi
        qs = StockMovement.objects.filter(
            company=self.request.company,
            location__warehouse__in=self.request.user.allowed_warehouses(),
        ).select_related("product", "location__warehouse", "created_by")
        reason = self.request.GET.get("reason")
        if reason:
            qs = qs.filter(reason=reason)
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(
                Q(product__name__icontains=search)
                | Q(product__sku__icontains=search)
                | Q(document_number__icontains=search)
            )
        return self.sort_queryset(qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reasons"] = StockMovement.Reason.choices
        return context
