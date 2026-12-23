# VERIDICT — Backup & Disaster Recovery

## Backup Procedure (Windows PowerShell)

```powershell
# Custom-format compressed PostgreSQL backup (preserves schema, data, triggers, extensions)
docker exec veridict-db pg_dump -U veridict -d veridict -Fc -f /tmp/veridict_backup.dump
docker cp veridict-db:/tmp/veridict_backup.dump .\veridict_backup.dump
docker exec veridict-db rm -f /tmp/veridict_backup.dump
```

## Verified Restore Drill

Never overwrite the live database before testing restore into a temporary database:

```powershell
docker cp .\veridict_backup.dump veridict-db:/tmp/veridict_restore.dump
docker exec veridict-db psql -U veridict -d postgres -c "CREATE DATABASE veridict_restore_test;"
docker exec veridict-db pg_restore -U veridict -d veridict_restore_test --no-owner /tmp/veridict_restore.dump
docker exec veridict-db psql -U veridict -d veridict_restore_test -c "SELECT count(*) FROM documents; SELECT count(*) FROM chunks; SELECT count(*) FROM schema_migrations;"
docker exec veridict-db psql -U veridict -d postgres -c "DROP DATABASE veridict_restore_test;"
docker exec veridict-db rm -f /tmp/veridict_restore.dump
```

## Recovery Evidence
- **Pre-hardening backup (`veridict_pre_hardening.dump`, `476,062` bytes)**: Restored cleanly (`docs=3, chunks=158, migrations=3`).
- **Post-`0004` backup (`veridict_post_mig_0004.dump`, `477,932` bytes)**: Restored cleanly (`tables=22, docs=3, chunks=158, migrations=4`).
- **Volume safety**: `veridict_pgdata` is mounted as `external: true` in `docker-compose.yml`. Never run `docker compose down -v`.

## Retention & RPO/RTO Notes
- Local workstation has no automated backup daemon (zero background services); take manual backups before migrations or major changes.
- In production: configure automated encrypted off-host WAL archiving + daily `pg_dump`, store backups encrypted in a separate account/region, and verify restore drills quarterly.
- **Encryption at rest**: Application TLS covers data in transit only; rely on BitLocker (local Windows) or cloud KMS-encrypted volumes/RDS for encryption at rest.
