def pending_badge(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from .services import pending_summary

    summary = pending_summary(user)
    return {
        "pending_count": summary["count"],
        "pending_overdue_total": summary["overdue_total"],
    }
