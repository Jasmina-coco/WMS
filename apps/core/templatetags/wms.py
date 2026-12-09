from datetime import timedelta
from decimal import Decimal

from django import template
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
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
        if value in ("", None):
            params.pop(key, None)
        else:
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


@register.simple_tag(takes_context=True)
def sort_th(context, key, label, first="asc", css=""):
    """
    Saralanadigan ustun sarlavhasi. View SortableMixin ishlatmasa (kontekstda
    `sort` yo'q) oddiy sarlavha chiqadi — bitta shablon ikki joyda ishlatilsa ham bo'ladi.

        {% sort_th "date" _("Sana") first="desc" %}
    """
    css_attr = format_html(' class="{}"', css) if css else ""
    if "sort" not in context:
        return format_html("<th{}>{}</th>", css_attr, label)
    current = context.get("sort") or ""
    active = current.lstrip("-") == key
    if active:
        descending = current.startswith("-")
        next_sort = key if descending else f"-{key}"
        aria = "descending" if descending else "ascending"
        state = "desc" if descending else "asc"
    else:
        next_sort = f"-{key}" if first == "desc" else key
        aria, state = "none", ""
    params = context["request"].GET.copy()
    params["sort"] = next_sort
    params.pop("page", None)
    return format_html(
        '<th{} aria-sort="{}"><a class="th-sort{}" href="?{}">{}'
        '<span class="sort-ic" aria-hidden="true"></span></a></th>',
        css_attr,
        aria,
        f" is-{state}" if state else "",
        params.urlencode(),
        label,
    )


@register.filter
def day_label(value):
    """Ro'yxatdagi sana guruhi: "Bugun", "Kecha" yoki "9 dekabr, chorshanba"."""
    day = timezone.localtime(value).date()
    today = timezone.localdate()
    if day == today:
        return _("Bugun")
    if day == today - timedelta(days=1):
        return _("Kecha")
    fmt = "j E, l" if day.year == today.year else "j E Y, l"
    return date_format(day, fmt).lower()


@register.filter
def initials(user):
    """Avatar uchun bosh harflar: "Bobur Rahimov" -> "BR"."""
    if not user:
        return "?"
    parts = [p for p in (user.first_name, user.last_name) if p] or [user.username]
    return "".join(p[0] for p in parts[:2]).upper()


@register.filter
def tone(value, count=6):
    """Bir xil odam/narsa har doim bir xil rangda: 0..count-1."""
    try:
        return int(value) % int(count)
    except (TypeError, ValueError):
        return 0
