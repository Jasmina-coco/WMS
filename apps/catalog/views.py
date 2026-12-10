from collections import Counter

from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.core.mixins import CompanyScopedMixin, SafePaginationMixin, SortableMixin
from apps.inventory.models import Stock, StockMovement

from .forms import CategoryForm, ProductForm
from .models import Category, Product


class ProductListView(SafePaginationMixin, SortableMixin, CompanyScopedMixin, ListView):
    model = Product
    permission = "products.view"
    template_name = "catalog/product_list.html"
    paginate_by = 24  # kartalar 2/3/4 ustunda teng qatorlar bo'lishi uchun
    sort_fields = {
        "sku": "sku",
        "name": "name",
        "category": "category__name",
        "qty": "total_qty",
        "min": "min_stock",
    }
    default_sort = "name"
    LEVELS = {
        "ok": _("Yetarli"),
        "low": _("Kam qolgan"),
        "out": _("Tugagan"),
    }

    def get_queryset(self):
        qs = (
            super()
            .get_queryset()
            .select_related("category")
            .annotate(
                total_qty=Coalesce(Sum("stock__quantity"), Value(0), output_field=DecimalField())
            )
            # Qoldiq darajasi: tugagan / kam qolgan (minimaldan past) / yetarli
            .annotate(
                level=Case(
                    When(total_qty__lte=0, then=Value("out")),
                    When(min_stock__gt=0, total_qty__lt=F("min_stock"), then=Value("low")),
                    default=Value("ok"),
                )
            )
        )
        search = self.request.GET.get("q", "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(sku__icontains=search) | Q(barcode=search))
        category = self.request.GET.get("category")
        if category:
            qs = qs.filter(category_id=category)
        # Yorliqlardagi sonlar holat filtri qo'llanishidan oldingi ro'yxat bo'yicha
        self.level_counts = Counter(qs.order_by().values_list("level", flat=True))
        level = self.request.GET.get("level")
        if level in self.LEVELS:
            qs = qs.filter(level=level)
        return self.sort_queryset(qs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Category.objects.for_company(self.request.company)
        counts = self.level_counts
        context["levels"] = [(key, label, counts.get(key, 0)) for key, label in self.LEVELS.items()]
        context["level_total"] = sum(counts.values())
        context["sort_options"] = [
            ("name", _("Nomi bo'yicha")),
            ("qty", _("Qoldiq: kamdan ko'pga")),
            ("-qty", _("Qoldiq: ko'pdan kamga")),
            ("category", _("Kategoriya bo'yicha")),
        ]
        for product in context["object_list"]:
            product.fill = self.fill_percent(product)
            product.shortage = max(product.min_stock - product.total_qty, 0)
        return context

    @staticmethod
    def fill_percent(product):
        """
        Kartadagi chiziq uzunligi (%). Minimalning 4 baravari "to'la" deb olinadi:
        minimal chegarasi chiziqning chorak qismiga to'g'ri keladi.
        """
        if product.total_qty <= 0:
            return 0
        if not product.min_stock:
            return 100
        return min(100, max(4, round(product.total_qty / (product.min_stock * 4) * 100)))


class ProductDetailView(CompanyScopedMixin, DetailView):
    model = Product
    permission = "products.view"
    template_name = "catalog/product_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        warehouses = self.request.user.allowed_warehouses()
        context["stock"] = (
            Stock.objects.filter(product=self.object, location__warehouse__in=warehouses)
            .exclude(quantity=0)
            .select_related("location__warehouse")
        )
        context["movements"] = StockMovement.objects.filter(
            product=self.object, location__warehouse__in=warehouses
        ).select_related("location__warehouse", "created_by")[:20]
        return context


class ProductFormMixin(CompanyScopedMixin):
    title = _("Tovar")
    model = Product
    form_class = ProductForm
    permission = "products.edit"
    template_name = "form_page.html"
    success_url = reverse_lazy("catalog:products")


class ProductCreateView(ProductFormMixin, CreateView):
    pass


class ProductUpdateView(ProductFormMixin, UpdateView):
    pass


class CategoryListView(CompanyScopedMixin, ListView):
    model = Category
    permission = "products.view"
    template_name = "catalog/category_list.html"


class CategoryFormMixin(CompanyScopedMixin):
    title = _("Kategoriya")
    model = Category
    form_class = CategoryForm
    permission = "products.edit"
    template_name = "form_page.html"
    success_url = reverse_lazy("catalog:categories")


class CategoryCreateView(CategoryFormMixin, CreateView):
    pass


class CategoryUpdateView(CategoryFormMixin, UpdateView):
    pass
