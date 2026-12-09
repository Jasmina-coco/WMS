from django.db.models import Q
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
        return self.sort_queryset(qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["warehouses"] = self.request.user.allowed_warehouses()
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
