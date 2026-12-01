from decimal import Decimal, InvalidOperation


def plain_qty(value):
    """Miqdorni ortiqcha nollarsiz yozadi: 12.500 -> "12.5", 3.000 -> "3", None -> "0"."""
    if value is None or value == "":
        return "0"
    try:
        text = f"{Decimal(value):f}"
    except (InvalidOperation, TypeError, ValueError):
        return str(value)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def qty_with_unit(value, product=None):
    """Foydalanuvchiga ko'rsatiladigan miqdor: "77 kg", "12.5 dona"."""
    text = plain_qty(value)
    unit = product.get_unit_display() if product is not None else ""
    return f"{text} {unit}".strip()
