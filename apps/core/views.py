from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext as _


def health(request):
    """
    Load balancer va Docker healthcheck shu manzilni tekshiradi.
    Baza javob bermasa 503 qaytadi va nosoz konteyner qayta ishga tushiriladi.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False

    status = 200 if db_ok else 503
    return JsonResponse(
        {
            "status": "ok" if db_ok else "error",
            "database": db_ok,
            "version": settings.APP_VERSION,
        },
        status=status,
    )


def csrf_failure(request, reason=""):
    """
    Forma eskirganda (sahifa uzoq ochiq turgan yoki boshqa oynada tizimga
    kirilgan bo'lsa) texnik "CSRF" xatosi o'rniga tushunarli sahifa.
    """
    return render(request, "403_csrf.html", status=403)


def _error_page(request, code, heading, text, plain_template):
    """
    Tizimga kirgan foydalanuvchi uchun xato sahifasi odatdagi layout ichida
    (chap menyu bilan) chiqadi; kirmagan foydalanuvchiga oddiy sahifa.
    """
    user = getattr(request, "user", None)
    context = {"code": code, "heading": heading, "text": text}
    if user is not None and user.is_authenticated:
        if getattr(request, "company", None) is not None:
            return render(request, "errors/app_error.html", context, status=code)
        if user.is_superuser:
            return render(request, "errors/panel_error.html", context, status=code)
    return render(request, plain_template, context, status=code)


def permission_denied(request, exception=None):
    return _error_page(
        request,
        403,
        _("Ruxsat yo'q"),
        _("Bu sahifa yoki amal uchun sizda ruxsat yo'q. Kerak bo'lsa, menejerga murojaat qiling."),
        "403.html",
    )


def page_not_found(request, exception=None):
    return _error_page(
        request,
        404,
        _("Sahifa topilmadi"),
        _("Bunday sahifa yo'q yoki u o'chirilgan. Manzilni tekshiring."),
        "404.html",
    )
