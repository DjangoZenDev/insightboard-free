from .models import AuditLog


def log_action(request, action, detail="", project=None):
    """Log a user action to the audit trail."""
    ip_address = None
    if request:
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded_for:
            ip_address = forwarded_for.split(",")[0].strip()
        else:
            ip_address = request.META.get("REMOTE_ADDR")

    AuditLog.objects.create(
        user=request.user,
        action=action,
        detail=detail,
        ip_address=ip_address,
        project=project,
    )
