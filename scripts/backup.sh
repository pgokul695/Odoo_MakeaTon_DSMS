#!/usr/bin/env bash
set -euo pipefail

# Native backup script for FirstGear (PostgreSQL + private documents).
# Usage: DATABASE_URL=... STORAGE_DIR=backend/storage BACKUP_DIR=/var/backups/firstgear ./scripts/backup.sh

: "${DATABASE_URL:?Set DATABASE_URL (postgresql://...)}"
STORAGE_DIR="${STORAGE_DIR:-backend/storage}"
BACKUP_ROOT="${BACKUP_DIR:-./backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_ROOT}/${STAMP}"

mkdir -p "${OUT_DIR}"
chmod 700 "${OUT_DIR}"

PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
pg_dump --format=custom --no-owner --no-privileges --file="${OUT_DIR}/database.dump" "${PG_URL}"

if [ -d "${STORAGE_DIR}" ]; then
  tar -czf "${OUT_DIR}/documents.tar.gz" -C "${STORAGE_DIR}" .
fi

(cd "${OUT_DIR}" && sha256sum * > SHA256SUMS)
echo "Backup created at ${OUT_DIR}"
