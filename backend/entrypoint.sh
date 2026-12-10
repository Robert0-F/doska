#!/bin/sh
set -eu

mkdir -p "${LOG_DIR:-/data/logs}" "${MEDIA_ROOT:-/data/media}"

python manage.py migrate --noinput

if ! python manage.py shell -c "from apps.boards.models import Board; import sys; sys.exit(0 if Board.objects.exists() else 1)"; then
  python manage.py seed_workshop
fi

exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2 --threads 4 --timeout 60
