import json
import logging
import threading
import traceback
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path

log_context: ContextVar[dict] = ContextVar("doska_log_context", default={})


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = log_context.get()
        if not hasattr(record, "organization_id"):
            record.organization_id = ctx.get("organization_id")
        if not hasattr(record, "user_id"):
            record.user_id = ctx.get("user_id")
        if not getattr(record, "request_id", None):
            record.request_id = ctx.get("request_id") or ""
        return True


class DailyJsonHandler(logging.Handler):
    """Дописывает строку в файл текущего дня и не переименовывает его."""

    def __init__(self, directory: str, backupDays: int = 30):
        super().__init__()
        self.directory = Path(directory)
        self.backup_days = int(backupDays)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._purged_on = None

    def emit(self, record: logging.LogRecord) -> None:
        try:
            from django.utils import timezone

            day = timezone.localdate()
            payload = {
                "time": timezone.localtime().isoformat(),
                "level": record.levelname,
                "organization_id": getattr(record, "organization_id", None),
                "user_id": getattr(record, "user_id", None),
                "request_id": getattr(record, "request_id", "") or "",
                "message": record.getMessage(),
            }
            if record.levelno >= logging.ERROR and record.exc_info:
                payload["traceback"] = "".join(traceback.format_exception(*record.exc_info))
            line = json.dumps(payload, ensure_ascii=False) + "\n"
            path = self.directory / f"doska-{day.isoformat()}.log"
            with self._lock:
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
                if self._purged_on != day:
                    self._purge(day)
                    self._purged_on = day
        except Exception:
            self.handleError(record)

    def _purge(self, today) -> None:
        limit = today - timedelta(days=self.backup_days)
        for path in self.directory.glob("doska-*.log"):
            stamp = path.stem.removeprefix("doska-")
            try:
                year, month, day = (int(part) for part in stamp.split("-"))
            except ValueError:
                continue
            from datetime import date

            if date(year, month, day) < limit:
                path.unlink(missing_ok=True)


def read_day(directory: Path, day: str) -> list[dict]:
    path = directory / f"doska-{day}.log"
    if not path.exists():
        return []
    rows: list[dict] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def list_log_days(directory: Path) -> list[str]:
    days: list[str] = []
    for path in directory.glob("doska-*.log"):
        stamp = path.stem.removeprefix("doska-")
        if len(stamp) == 10 and stamp[4] == "-" and stamp[7] == "-":
            days.append(stamp)
    return days
