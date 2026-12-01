from django import forms
from django.utils.translation import gettext_lazy as _

from .formatting import plain_qty

EMPTY_CHOICE_LABEL = _("— tanlang —")


class QuantityInput(forms.NumberInput):
    """
    Miqdor maydoni. Bazadagi 50.000 ni "50" qilib ko'rsatadi — aks holda
    brauzer uni o'zbek/rus tilida "50,000" deb chiqarib, ellik ming bo'lib ko'rinardi.
    """

    def __init__(self, attrs=None):
        base = {"step": "any", "min": "0", "inputmode": "decimal"}
        base.update(attrs or {})
        super().__init__(base)

    def format_value(self, value):
        if value is None or value == "":
            return None
        return plain_qty(value)


def tidy_choice_labels(form):
    """Tanlov maydonlaridagi "---------" o'rniga tushunarli "— tanlang —"."""
    for field in form.fields.values():
        if isinstance(field, forms.ModelMultipleChoiceField):
            continue
        if isinstance(field, forms.ModelChoiceField):
            if field.empty_label is not None:
                field.empty_label = EMPTY_CHOICE_LABEL
        elif isinstance(field, forms.ChoiceField):
            choices = list(field.choices)
            if choices and choices[0][0] in ("", None) and str(choices[0][1]).startswith("---"):
                field.choices = [("", EMPTY_CHOICE_LABEL)] + choices[1:]


class TidyFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tidy_choice_labels(self)


class CompanyModelForm(TidyFormMixin, forms.ModelForm):
    """
    Formadagi tanlov maydonlari (ombor, kategoriya, tovar...) faqat joriy
    kompaniyaning yozuvlarini ko'rsatishi kerak. Bu forma ularni avtomatik
    filtrlaydi — aks holda select ichida boshqa kompaniyaning ombori chiqib qolardi.
    """

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        for field in self.fields.values():
            queryset = getattr(field, "queryset", None)
            if queryset is not None and hasattr(queryset.model, "company"):
                field.queryset = queryset.filter(company=company)
