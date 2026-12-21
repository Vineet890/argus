# ARGUS — Backup & Disaster Recovery

## Backup Procedure (Windows PowerShell)

```powershell
# Custom-format compressed PostgreSQL backup (preserves schema, data, triggers, extensions)
docker exec argus-db pg_dump -U argus -d argus -Fc -f /tmp/argus_backup.dump
docker cp argus-db:/tmp/argus_backup.dump .\argus_backup.dump
docker exec argus-db rm -f /tmp/argus_backup.dump
```

## Verified Restore Drill

Never overwrite the live database before testing restore into a temporary database:

```powershell
docker cp .\argus_backup.dump argus-db:/tmp/argus_restore.dump
docker exec argus-db psql -U argus -d postgres -c "CREATE DATABASE argus_restore_test;"
docker exec argus-db pg_restore -U argus -d argus_restore_test --no-owner /tmp/argus_restore.dump
docker exec argus-db psql -U argus -d argus_restore_test -c "SELECT count(*) FROM documents; SELECT count(*) FROM chunks; SELECT count(*) FROM schema_migrations;"
docker exec argus-db psql -U argus -d postgres -c "DROP DATABASE argus_restore_test;"
docker exec argus-db rm -f /tmp/argus_restore.dump
```

## Recovery Evidence
- **Pre-hardening backup (`argus_pre_hardening.dump`, `476,062` bytes)**: Restored cleanly (`docs=3, chunks=158, migrations=3`).
- **Post-`0004` backup (`argus_post_mig_0004.dump`, `477,932` bytes)**: Restored cleanly (`tables=22, docs=3, chunks=158, migrations=4`).
- **Volume safety**: `argus_pgdata` is mounted as `external: true` in `docker-compose.yml`. Never run `docker compose down -v`.

## Retention & RPO/RTO Notes
- Local workstation has no automated backup daemon (zero background services); take manual backups before migrations or major changes.
- In production: configure automated encrypted off-host WAL archiving + daily `pg_dump`, store backups encrypted in a separate account/region, and verify restore drills quarterly.
- **Encryption at rest**: Application TLS covers data in transit only; rely on BitLocker (local Windows) or cloud KMS-encrypted volumes/RDS for encryption at rest.
