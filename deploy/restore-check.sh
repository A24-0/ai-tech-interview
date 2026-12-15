#!/bin/sh
set -eu
: "${1:?Specify a PostgreSQL dump}"
target="restore_check_$(date +%s)_$$"
createdb "$target"
trap 'dropdb "$target"' EXIT
pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d "$target" "$1"
psql -X -v ON_ERROR_STOP=1 -d "$target" -c 'SELECT version_num, (SELECT count(*) FROM accounts) AS accounts, (SELECT count(*) FROM questions) AS questions, (SELECT count(*) FROM code_tasks) AS tasks, (SELECT count(*) FROM reports) AS reports FROM alembic_version'
