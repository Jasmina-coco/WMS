from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render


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
