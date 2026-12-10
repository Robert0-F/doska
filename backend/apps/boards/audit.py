import logging

from config.logfiles import log_context

logger = logging.getLogger("doska")


def record_audit(
    *,
    action: str,
    message: str,
    actor=None,
    organization=None,
    object_type: str = "",
    object_id="",
    payload=None,
) -> None:
    from .models import AuditEvent

    data = dict(payload or {})
    data.pop("password", None)
    if actor is not None and not getattr(actor, "is_authenticated", True):
        actor = None
    AuditEvent.objects.create(
        organization=organization,
        actor=actor,
        action=action,
        object_type=object_type,
        object_id=str(object_id or ""),
        message=message[:300],
        payload=data,
    )
    ctx = log_context.get()
    logger.info(
        message[:300],
        extra={
            "organization_id": organization.id if organization is not None else ctx.get("organization_id"),
            "user_id": actor.id if actor is not None else ctx.get("user_id"),
            "request_id": ctx.get("request_id") or "",
        },
    )
