from collections import defaultdict
from decimal import Decimal

from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils.translation import gettext_lazy as _

from apps.catalog.models import Product
from apps.core.formatting import qty_with_unit
from apps.core.forms import CompanyModelForm, QuantityInput, TidyFormMixin, tidy_choice_labels
from apps.warehouses.models import Location

from . import services
from .models import Attachment, Document, DocumentLine, StockCount

MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024


class DocumentForm(CompanyModelForm):
    note = forms.CharField(
        label=_("Izoh"),
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2, "maxlength": 1000}),
    )

    def __init__(self, *args, kind, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        allowed = user.allowed_warehouses().filter(is_active=True)
        self.fields["warehouse"].queryset = allowed

        if kind == Document.Kind.TRANSFER:
            self.fields["dest_warehouse"].queryset = allowed
            self.fields["dest_warehouse"].required = True
            del self.fields["partner"]
        else:
            del self.fields["dest_warehouse"]
            self.fields["partner"].label = (
                _("Yetkazib beruvchi") if kind == Document.Kind.RECEIPT else _("Mijoz / manzil")
            )

    class Meta:
        model = Document
        fields = ["warehouse", "dest_warehouse", "partner", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}


class LocationSelect(forms.Select):
    """Har bir yacheykaga omborini yozadi: ro'yxat tanlangan omborga qarab saralanadi."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if instance is not None:
            option["attrs"]["data-warehouse"] = instance.warehouse_id
        return option


class LineForm(TidyFormMixin, forms.ModelForm):
    class Meta:
        model = DocumentLine
        fields = ["product", "location", "to_location", "quantity"]
        widgets = {
            "location": LocationSelect,
            "to_location": LocationSelect,
            "quantity": QuantityInput,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Jadvalda maydon yonida <label> yo'q — ekran o'quvchi dasturlar uchun nom beramiz
        labels = {
            "product": _("Tovar"),
            "location": _("Joy"),
            "to_location": _("Qayerga"),
            "quantity": _("Miqdor"),
        }
        for name, label in labels.items():
            if name in self.fields:
                self.fields[name].widget.attrs["aria-label"] = label


class BaseLineFormSet(BaseInlineFormSet):
    """
    Qatorlar jadvali. Tanlovlardagi tovar va joylar faqat shu kompaniyaniki
    va faqat xodimga ruxsat berilgan omborlarniki bo'ladi.
    """

    def __init__(self, *args, company, user, kind, **kwargs):
        self.company = company
        self.user = user
        self.kind = kind
        super().__init__(*args, **kwargs)

    def _construct_form(self, i, **kwargs):
        form = super()._construct_form(i, **kwargs)
        self._limit_choices(form)
        return form

    @property
    def empty_form(self):
        form = super().empty_form
        self._limit_choices(form)
        return form

    def _limit_choices(self, form):
        locations = Location.objects.filter(
            warehouse__in=self.user.allowed_warehouses(), is_active=True
        ).select_related("warehouse")
        form.fields["product"].queryset = Product.objects.for_company(self.company).filter(
            is_active=True
        )
        form.fields["location"].queryset = locations
        if self.kind == Document.Kind.TRANSFER:
            form.fields["to_location"].queryset = locations
            form.fields["to_location"].required = True
        else:
            del form.fields["to_location"]
        tidy_choice_labels(form)

    def save_new(self, form, commit=True):
        form.instance.company = self.company
        return super().save_new(form, commit=commit)

    def clean(self):
        super().clean()
        filled = [
            f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE", False)
        ]
        if not filled:
            raise forms.ValidationError(_("Kamida bitta qator kiriting."))

    def check_against(self, header):
        """
        Qatorlarni hujjat sarlavhasi bilan solishtiradi — xato tasdiqlashda emas,
        saqlashning o'zida chiqsin:
          * yacheyka tanlangan omborga tegishli bo'lsin;
          * ko'chirishda "qayerga" qabul qiluvchi omborda va "qayerdan"dan farqli bo'lsin;
          * chiqim va ko'chirishda yacheykada yetarli qoldiq bo'lsin.
        Xatolar tegishli qatorning tegishli maydoniga yoziladi. Hammasi to'g'ri bo'lsa True.
        """
        warehouse = header.get("warehouse")
        dest = header.get("dest_warehouse")
        is_transfer = self.kind == Document.Kind.TRANSFER
        takes_stock = self.kind in (Document.Kind.SHIPMENT, Document.Kind.TRANSFER)
        needed = defaultdict(Decimal)
        first_form = {}
        ok = True

        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if not data or data.get("DELETE"):
                continue
            product = data.get("product")
            location = data.get("location")
            to_location = data.get("to_location")
            quantity = data.get("quantity")

            if location and warehouse and location.warehouse_id != warehouse.pk:
                form.add_error(
                    "location",
                    _("Bu yacheyka «%(warehouse)s» omboriga tegishli emas.")
                    % {"warehouse": warehouse.name},
                )
                ok = False
                continue
            if is_transfer and to_location:
                if dest and to_location.warehouse_id != dest.pk:
                    form.add_error(
                        "to_location",
                        _("Bu yacheyka «%(warehouse)s» omboriga tegishli emas.")
                        % {"warehouse": dest.name},
                    )
                    ok = False
                    continue
                if location and to_location.pk == location.pk:
                    form.add_error(
                        "to_location", _("Tovar olinadigan va qo'yiladigan joy bir xil bo'lmasin.")
                    )
                    ok = False
                    continue
            if product and quantity and not product.accepts_quantity(quantity):
                form.add_error("quantity", services.whole_unit_error(product))
                ok = False
                continue
            if takes_stock and product and location and quantity:
                key = (product.pk, location.pk)
                needed[key] += quantity
                first_form.setdefault(key, (form, product, location))

        for key, quantity in needed.items():
            form, product, location = first_form[key]
            available = services.available_quantity(product, location)
            if quantity > available:
                reserved = services.reserved_quantity(product, location)
                if reserved > 0:
                    message = _(
                        "%(location)s yacheykasida bo'sh qoldiq %(have)s (yana %(reserved)s "
                        "boshqa chiqimlar uchun terilmoqda), siz %(need)s kiritdingiz."
                    )
                elif available > 0:
                    message = _(
                        "%(location)s yacheykasida faqat %(have)s bor, siz %(need)s kiritdingiz."
                    )
                else:
                    message = _("%(location)s yacheykasida bu tovar yo'q.")
                form.add_error(
                    "quantity",
                    message
                    % {
                        "location": location.code,
                        "have": qty_with_unit(max(available, Decimal("0")), product),
                        "reserved": qty_with_unit(reserved, product),
                        "need": qty_with_unit(quantity, product),
                    },
                )
                ok = False
        return ok


LineFormSet = inlineformset_factory(
    Document,
    DocumentLine,
    form=LineForm,
    formset=BaseLineFormSet,
    extra=1,
    can_delete=True,
)


class AttachmentForm(forms.ModelForm):
    class Meta:
        model = Attachment
        fields = ["file"]
        widgets = {
            "file": forms.ClearableFileInput(attrs={"aria-label": _("Biriktiriladigan fayl")})
        }
        error_messages = {"file": {"required": _("Avval faylni tanlang.")}}

    def clean_file(self):
        file = self.cleaned_data["file"]
        if file.size > MAX_ATTACHMENT_SIZE:
            raise forms.ValidationError(_("Fayl hajmi 10 MB dan oshmasin."))
        return file


class StockCountForm(TidyFormMixin, forms.ModelForm):
    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = user.allowed_warehouses().filter(is_active=True)

    class Meta:
        model = StockCount
        fields = ["warehouse", "zone"]

    def clean(self):
        cleaned = super().clean()
        warehouse = cleaned.get("warehouse")
        if warehouse:
            existing = services.overlapping_open_count(warehouse, cleaned.get("zone"))
            if existing:
                raise forms.ValidationError(services.open_count_error(existing))
        return cleaned


class CountExtraLineForm(TidyFormMixin, forms.Form):
    """Sanoqda tizimda yo'q, lekin joyida topilgan tovarni qo'shish uchun."""

    product = forms.ModelChoiceField(label=_("Tovar"), queryset=Product.objects.none())
    location = forms.ModelChoiceField(label=_("Joy"), queryset=Location.objects.none())
    counted_quantity = forms.DecimalField(
        label=_("Sanalgan miqdor"),
        min_value=0,
        widget=QuantityInput,
        error_messages={"min_value": _("Miqdor manfiy bo'lishi mumkin emas.")},
    )

    def __init__(self, *args, count, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.for_company(count.company)
        locations = Location.objects.filter(warehouse=count.warehouse)
        if count.zone:
            locations = locations.filter(zone__iexact=count.zone)
        self.fields["location"].queryset = locations.filter(is_active=True)

    def clean(self):
        data = super().clean()
        product, quantity = data.get("product"), data.get("counted_quantity")
        if product and quantity is not None and not product.accepts_quantity(quantity):
            self.add_error("counted_quantity", services.whole_unit_error(product))
        return data
