def pending_badge(request):
    from django.conf import settings

    flags = {
        "demo_mode": getattr(settings, "DEMO_MODE", False),
        "allow_registration": getattr(settings, "ALLOW_REGISTRATION", True),
    }
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return flags
    from .services import pending_summary

    summary = pending_summary(user)
    return {
        **flags,
        "pending_count": summary["count"],
        "pending_overdue_total": summary["overdue_total"],
    }
