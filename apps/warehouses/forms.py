from django import forms
from django.utils.translation import gettext_lazy as _

from apps.core.formatting import qty_with_unit
from apps.core.forms import CompanyModelForm
from apps.inventory.models import Stock

from .models import Location, Warehouse


def stock_in(*, locations=None, warehouse=None, limit=3):
    """Joyda (yoki omborda) qolgan tovarlar: "Banan — 77 kg, Non — 20 dona" ko'rinishida."""
    rows = Stock.objects.filter(quantity__gt=0).select_related("product")
    if locations is not None:
        rows = rows.filter(location__in=locations)
    if warehouse is not None:
        rows = rows.filter(location__warehouse=warehouse)
    rows = list(rows.order_by("product__name")[: limit + 1])
    if not rows:
        return ""
    text = ", ".join(
        f"{r.product.name} — {qty_with_unit(r.quantity, r.product)}" for r in rows[:limit]
    )
    return text + (" …" if len(rows) > limit else "")


class WarehouseForm(CompanyModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "address", "is_active"]

    def clean_is_active(self):
        active = self.cleaned_data["is_active"]
        if self.instance.pk and not active:
            items = stock_in(warehouse=self.instance)
            if items:
                raise forms.ValidationError(
                    _(
                        "Omborda hali tovar bor (%(items)s). Avval tovarlarni boshqa omborga "
                        "ko'chiring, keyin nofaol qiling."
                    )
                    % {"items": items}
                )
        return active

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        same = Warehouse.objects.for_company(self.company).filter(name__iexact=name)
        if self.instance.pk:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise forms.ValidationError(_("Bunday nomli ombor bor."))
        return name


class LocationForm(CompanyModelForm):
    class Meta:
        model = Location
        fields = ["warehouse", "zone", "code", "is_active"]

    def clean(self):
        data = super().clean()
        warehouse, code = data.get("warehouse"), data.get("code")
        if warehouse and code:
            data["code"] = code = code.strip().upper()
            same = Location.objects.filter(warehouse=warehouse, code=code)
            if self.instance.pk:
                same = same.exclude(pk=self.instance.pk)
            if same.exists():
                self.add_error("code", _("Bu omborda shunday kodli joy bor."))
        if self.instance.pk and data.get("is_active") is False:
            items = stock_in(locations=[self.instance])
            if items:
                self.add_error(
                    "is_active",
                    _(
                        "Bu yacheykada hali tovar bor (%(items)s). Avval tovarlarni boshqa "
                        "yacheykaga ko'chiring, keyin nofaol qiling."
                    )
                    % {"items": items},
                )
        if (
            self.instance.pk
            and data.get("warehouse")
            and data["warehouse"] != self.instance.warehouse
        ):
            if stock_in(locations=[self.instance]):
                self.add_error(
                    "warehouse",
                    _("Ichida tovar bor yacheykani boshqa omborga o'tkazib bo'lmaydi."),
                )
        return data
