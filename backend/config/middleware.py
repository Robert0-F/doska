import logging
import uuid

from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.accounts.models import Membership
from config.logfiles import log_context

logger = logging.getLogger("doska")


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = uuid.uuid4().hex[:12]
        user = getattr(request, "user", None)
        user_id = user.id if user is not None and getattr(user, "is_authenticated", False) else None
        organization_id = None
        if user_id is not None:
            organization_id = (
                Membership.objects.filter(user_id=user_id)
                .values_list("organization_id", flat=True)
                .first()
            )
        token = log_context.set({
            "request_id": request.request_id,
            "user_id": user_id,
            "organization_id": organization_id,
        })
        try:
            response = self.get_response(request)
        finally:
            log_context.reset(token)
        response["X-Request-Id"] = request.request_id
        return response


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        return response
    request = context.get("request")
    request_id = getattr(request, "request_id", "-")
    user = getattr(request, "user", None)
    user_id = user.id if user is not None and getattr(user, "is_authenticated", False) else None
    logger.exception(
        "request_id=%s user=%s method=%s path=%s",
        request_id,
        user_id,
        getattr(request, "method", ""),
        getattr(request, "path", ""),
    )
    return Response(
        {"detail": "Не удалось выполнить действие", "request_id": request_id},
        status=500,
    )
