#!/bin/sh
# Run by the `setup` service in docker-compose.yml. Safe to run again.
set -eu
sql() { psql "$YTAC_DATABASE_URL" -q -o /dev/null -v ON_ERROR_STOP=1 "$@"; }
sql -c 'CREATE EXTENSION IF NOT EXISTS pg_search CASCADE'
ytac init --create-views
sql -f translation.sql
sql -f sample_data.sql
ytac refresh
echo "Ready: http://127.0.0.1:8081 (log in as demo / demo)"
