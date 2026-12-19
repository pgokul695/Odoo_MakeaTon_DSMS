#!/usr/bin/env bash
set -euo pipefail

# Restore FirstGear backup into an ISOLATED target database & storage directory.
# Usage: TARGET_DATABASE_URL=... TARGET_STORAGE_DIR=/tmp/restore_storage ./scripts/restore.sh ./backups/20261219T000000Z

BACKUP_PATH="${1:?Provide backup directory path}"
: "${TARGET_DATABASE_URL:?Set TARGET_DATABASE_URL pointing to a separate/disposable target database}"
TARGET_STORAGE_DIR="${TARGET_STORAGE_DIR:-/tmp/firstgear_restore_storage}"

(cd "${BACKUP_PATH}" && sha256sum -c SHA256SUMS)

PG_URL="${TARGET_DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="${PG_URL}" "${BACKUP_PATH}/database.dump"

if [ -f "${BACKUP_PATH}/documents.tar.gz" ]; then
  mkdir -p "${TARGET_STORAGE_DIR}"
  tar -xzf "${BACKUP_PATH}/documents.tar.gz" -C "${TARGET_STORAGE_DIR}"
fi

echo "Verified and restored backup from ${BACKUP_PATH} to target database and ${TARGET_STORAGE_DIR}"
