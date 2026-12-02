from decimal import Decimal

from django import template
from django.utils.translation import gettext_lazy as _

from apps.core.formatting import plain_qty

register = template.Library()


@register.filter
def can(user, permission):
    """Shablonda: {% if user|can:"receipts.create" %} ... {% endif %}"""
    return user.is_authenticated and user.has_wms_perm(permission)


@register.filter
def qty(value):
    """Miqdorni ortiqcha nollarsiz ko'rsatadi: 12.500 -> 12.5, 3.000 -> 3"""
    return plain_qty(value)


@register.filter
def is_number(value):
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


@register.filter
def cell(value):
    """Hisobot katagi: sonlar ortiqcha nollarsiz va nuqta bilan (6.25, 6,25 emas)."""
    if is_number(value):
        return plain_qty(value)
    return value


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Filtrlarni saqlagan holda sahifa raqamini almashtirish uchun."""
    params = context["request"].GET.copy()
    for key, value in kwargs.items():
        params[key] = value
    return params.urlencode()


@register.inclusion_tag("_nav.html", takes_context=True)
def nav(context, url, label, icon, match="", namespace="", kind="", badge=None):
    """
    Chap menyudagi bitta band. Joriy sahifaga mos kelsa, "active" bo'ladi:
        {% nav u l "box" namespace="catalog" %}
        {% nav u l "grid" match="dashboard" %}
    """
    resolved = context["request"].resolver_match
    # Xato sahifalarida (masalan, 404) resolver_match bo'lmaydi
    url_name = getattr(resolved, "url_name", None)
    current_ns = getattr(resolved, "namespace", None)
    active = bool(
        (match and url_name in match.split(","))
        or (namespace and current_ns == namespace)
        or (kind and context.get("kind") == kind)
    )
    return {"url": url, "label": label, "icon": icon, "active": active, "badge": badge}


# Yuqori paneldagi "yo'l" (breadcrumb) uchun bo'lim nomi — chap menyudagi guruh bilan bir xil
SECTION_BY_NAMESPACE = {
    "operations": _("Operatsiyalar"),
    "inventory": _("Ombor"),
    "catalog": _("Ombor"),
    "warehouses": _("Ombor"),
}
SECTION_BY_URL_NAME = {
    "report": _("Tahlil"),
    "report_default": _("Tahlil"),
    "staff": _("Boshqaruv"),
    "staff_create": _("Boshqaruv"),
    "staff_edit": _("Boshqaruv"),
    "roles": _("Boshqaruv"),
    "role_create": _("Boshqaruv"),
    "role_edit": _("Boshqaruv"),
}


@register.simple_tag(takes_context=True)
def nav_section(context):
    resolved = getattr(context.get("request"), "resolver_match", None)
    if resolved is None:
        return ""
    return SECTION_BY_URL_NAME.get(resolved.url_name) or SECTION_BY_NAMESPACE.get(
        resolved.namespace, ""
    )
