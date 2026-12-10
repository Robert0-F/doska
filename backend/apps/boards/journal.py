from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Membership
from config.logfiles import list_log_days, read_day

from .models import AuditEvent


def _day_text(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat") and not hasattr(value, "hour"):
        return value.isoformat()
    if hasattr(value, "date"):
        return value.date().isoformat()
    return str(value)[:10]


def journal_payload(organization, day) -> dict:
    start = timezone.make_aware(datetime.combine(day, time.min))
    end = start + timedelta(days=1)
    entries: list[dict] = []
    events = (
        AuditEvent.objects.filter(organization=organization, created_at__gte=start, created_at__lt=end)
        .select_related("actor")
    )
    for event in events:
        actor = ""
        if event.actor_id:
            actor = event.actor.display_name or event.actor.username
        entries.append({
            "time": timezone.localtime(event.created_at).isoformat(),
            "level": "warning" if event.action == "login_failed" else "info",
            "message": event.message,
            "actor": actor,
            "request_id": "",
            "traceback": "",
        })
    for row in read_day(settings.LOG_DIR, day.isoformat()):
        if row.get("organization_id") != organization.id:
            continue
        level = str(row.get("level") or "").upper()
        if level not in ("ERROR", "CRITICAL"):
            continue
        entries.append({
            "time": row.get("time") or "",
            "level": "critical" if level == "CRITICAL" else "error",
            "message": row.get("message") or "",
            "actor": "",
            "request_id": row.get("request_id") or "",
            "traceback": row.get("traceback") or "",
        })
    entries.sort(key=lambda item: item["time"], reverse=True)
    return {"date": day.isoformat(), "entries": entries}


class JournalView(APIView):
    def get(self, request):
        membership = Membership.objects.filter(user=request.user).select_related("organization").first()
        if membership is None or not membership.is_admin:
            return Response({"detail": "Журнал открывает администратор организации"}, status=403)
        organization = membership.organization
        zone = timezone.get_current_timezone()
        audit_days = {
            text
            for text in (
                _day_text(item)
                for item in AuditEvent.objects.filter(organization=organization)
                .annotate(day=TruncDate("created_at", tzinfo=zone))
                .values_list("day", flat=True)
                .distinct()
            )
            if text
        }
        file_days = set()
        for stamp in list_log_days(settings.LOG_DIR):
            for row in read_day(settings.LOG_DIR, stamp):
                if row.get("organization_id") == organization.id and str(row.get("level") or "").upper() in ("ERROR", "CRITICAL"):
                    file_days.add(stamp)
                    break
        today = timezone.localdate()
        dates = sorted(audit_days | file_days | {today.isoformat()}, reverse=True)
        raw_day = str(request.query_params.get("date") or today.isoformat())
        try:
            day = datetime.strptime(raw_day, "%Y-%m-%d").date()
        except ValueError:
            return Response({"detail": "Некорректная дата"}, status=400)
        payload = journal_payload(organization, day)
        payload["dates"] = dates
        return Response(payload)
