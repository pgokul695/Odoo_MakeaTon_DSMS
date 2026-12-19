# Backup and Recovery Guide (Phase 9)

## Included Data
- **PostgreSQL Database**: All tenant, operational, financial, learning, and audit records (`pg_dump --format=custom`).
- **Private Document Storage**: Uploaded learner/vehicle documents under `backend/storage/` (`tar -czf`).
- **Checksums**: SHA-256 manifest (`SHA256SUMS`) generated per backup.

## Creating a Backup
```sh
DATABASE_URL='postgresql://driving_school:PASSWORD@localhost:5432/driving_school' \
STORAGE_DIR=backend/storage \
BACKUP_DIR=/var/backups/firstgear \
./scripts/backup.sh
```

## Restoring to an Isolated Target Database
Never overwrite an active production database directly during verification. Restore into a separate database first:
```sh
TARGET_DATABASE_URL='postgresql://driving_school_test:PASSWORD@localhost:5432/driving_school_restore_verify' \
TARGET_STORAGE_DIR=/tmp/firstgear_restore_verify \
./scripts/restore.sh /var/backups/firstgear/20261219T000000Z
```
After restoration, verify record counts (`schools`, `users`, `enrollments`, `invoices`) and check that restored documents match `SHA256SUMS`.

## Retention & Security
- Store backups outside the repository (`backups/` is gitignored) with `0700` permissions and encrypted off-host storage in production.
- Secrets (`.env`, `/etc/firstgear/*.env`) are excluded from application backups and managed separately.
