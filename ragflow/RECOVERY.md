# RAGFlow 1.0.41 recovery guide

Applies to a personal 1.0.38 installation running 0.27.2 with platform MySQL, Elasticsearch and MinIO. A shared 1.0.40 installation needs a separate export and import plan.

## Before upgrading

Finish parsing, pause writes and scheduled imports, and take an independent backup of the database, app data and credentials. Keep the exact old chart and image versions. Reserve space for two additional copies of the index and objects, the other old volumes, SQL dumps, database growth and temporary files. The chart checks the application volume only. Check the MySQL volume separately.

## What changes during migration

RAGFlow upgrades through 1.0.0-rc1. Once the initial SQL and file backup has been checked and the time gate has passed, unfinished parsing in active knowledge bases is marked cancelled. The original documents stay in storage. After upgrade, filter for cancelled documents, select them and start parsing again. Verify each result. Reconfigure legacy Tag files and reselect the regional Base URL for Tongyi-Qianwen under Model providers if applicable.

Allow time for copying, verification and MySQL schema changes. A 2 GiB storage test on a development host took about five minutes without deliberate delays. Most of those files were unparsed. The number of database rows, index size and storage speed can matter more than total bytes. This is not a duration guarantee.

## When startup stalls

1. Do **not** uninstall, clear data, downgrade the image on the live database, or delete guard files. Uninstallation can remove the platform database even if files are retained.
2. Use the Olares console to inspect events and the current and previous logs of the failing container. A market timeout alone does not prove that migration stopped. Check whether bytes and logs are still advancing before taking action. Keep credentials and logs private.
3. For insufficient space, free unrelated storage or expand the volume. Do not remove application files. If only backup or working-copy preparation failed, the same worker may retry. If the whole pod is replaced, the preflight rechecks the source. Do not edit the source while migration runs. A verified but stale backup can be retained as vault/previous-<stamp>, with matching previous-<stamp> working copies under index and objects. Stop writers, check free space again and restart the pod before starting a new snapshot. Do not delete previous copies until recovery is verified. Missing SQL or bad hashes require investigation.
4. Once RC1 has started writing, an interrupted migration without a verified completion marker requires recovery. If final startup stopped before the migration completion log, preserve the same evidence and recover. A fresh installation can retry its first startup. A completed upgrade uses the resume path.
5. Keep the source instance stopped during recovery. Use an isolated target with a separate database. If the platform cannot stop the source, ask an operator to quiesce the workload before copying. Preserve the entire failed state, including appData, MySQL and the release Secret, outside the application lifecycle.

## Time limits and safe retries

- The bridge checks elapsed time from the metadata init in the current pod. At 30 minutes or more it waits without starting RC1 or cancelling jobs. Look for `Launch budget low`. Confirm `vault/started` exists, `logs/.rc-started` is absent and the old deployment is stopped. Stop and resume the application from the market. If it is still initializing and stop is unavailable, wait for the platform to stop it or ask the operator to restart only this pod after confirming no writes are in progress. Do not uninstall. A new pod checks the existing snapshot again. After the backup and working copies have been verified and committed, preflight can reuse the checksums if the manifest bytes and the complete local file inventory (paths, device, inode, size, mtime and ctime) match the verification record in vault/verified.sha256. A missing record or changed fingerprint triggers a full check. This shortcut assumes a stable local filesystem and no external changes. It cannot detect silent media corruption that leaves metadata unchanged. Always perform the full verification below for recovery.
- If repeated metadata scans or full verification still take 30 minutes, stop retrying and arrange a longer maintenance window with the platform operator. The elapsed time is a local estimate. It cannot read or extend the platform deadline. The tested Olares build may stop initialization after 60 minutes. An image pull, another pod replacement or a slow schema migration can consume the remaining time.
- Once `logs/.rc-started` exists, check the bridge logs and database activity. A live bridge reports waiting every minute. It has no 15-minute cutoff. Do not restart a healthy migration. If the process dies without writing `ok`, restore from the original snapshot. Do not use the RC1 SQL checkpoint to start the old release.
- The engine checks MySQL TCP availability before entering final migration. A successful connection cannot guarantee that authentication or a subsequent statement will succeed. If a schema change cannot be ruled out, preserve evidence and use the recovery procedure.

## Check progress without changing data

Use the workload view in the Olares console or set NS and POD to the application namespace and current pod name in an authorized Kubernetes shell. These commands only read status and logs. Do not post raw logs or backups publicly.

```sh
kubectl -n "$NS" get pod "$POD"
for c in verify-metadata preflight backup-db bridge engine; do
    kubectl -n "$NS" logs "$POD" -c "$c" --tail=25
done
kubectl -n "$NS" exec "$POD" -c preflight -- ls -1 /test
```

The pod can be Running while the application is still unready. The following directories are transient signals inside this pod. Never create them manually.

| Last signal | What to inspect next |
| --- | --- |
| None | Check scheduling, image pulls, verify-metadata and preflight. |
| planned | Check backup-db and available space on both filesystems. |
| sql-ready | Check preflight for snapshot or working copy errors. |
| copied | Check backup-db for the second dump. |
| checked | Check preflight for SQL consistency. |
| storage-ready | Check elastic, objects and bridge. Check the budget message before attempting a restart. |
| allow-rc | Check backup-db for the number of interrupted documents. |
| quiesced | Check bridge migration logs and database activity. Only legacy upgrades launch RC1. |
| rc-ok | Check backup-db for record counts and the RC1 checkpoint. |
| go | Check engine health and logs. Verify the application is Ready before resuming writes. |

For a restarted worker use `kubectl -n "$NS" logs "$POD" -c preflight --previous` with the affected container name. An idle preflight, backup-db or bridge worker after completion is expected. A normal restart skips the expensive operations. The first complete backup is valid only after verifying the manifest as shown below.

## Prepare an isolated recovery installation

An operator with access to the old chart, the storage host and the managed database is required. If you only have the app UI, keep the original installation and contact your Olares administrator. Do not send SQL files or credentials in public tickets.

1. Copy the archived personal 1.0.38 chart to a new chart directory with an unused short lowercase identifier, for example `rfrecover`. Use a distinct database identifier such as `rfrestore`. Never use a shared 1.0.40 package for this procedure.
2. In Chart.yaml and OlaresManifest.yaml match the directory name, chart name, metadata name, appid, workloadReplicas key, main entrance name and entrance hosts. Rename the Deployment and Service resources and the workload replica lookup to match. Keep the container name, image, internal paths and selectors consistent. Change the MySQL middleware username, database name and database lookup to the isolated database identifier. Check the rendered resources for any remaining reference to the original service, database or absolute source path. Do not replace the word ragflow globally.
3. Run `olares-cli chart lint ./rfrecover`. Package the directory with `tar -czf rfrecover-1.0.38.tgz rfrecover`. Upload in Market and install for the same user. Check that the generated namespace, app data, database endpoint and schema identify an independent target. The MySQL host can be shared, the schema and credentials must be separate. Record the original environment values and keep the target private.
4. Stop the target before restoring. If the archived release or operator access is unavailable, leave the source stopped and request assistance.

## Recover 0.27.2 from the pre-upgrade snapshot

The source is appData/vault/v0. It contains db.sql, SHA256.json, es, minio, infinity and redis. The separate vault/rc1.sql is a later database-only checkpoint and **must not** be used with 0.27.2. The chart does not copy the original private bootstrap password file or back up infrastructure secrets. Recover credentials from your separate backup.

Use a trusted Linux operator shell on the storage host. Set SNAP to the absolute path of the preserved v0 directory, and TARGET to the empty recovery instance's own appData path. Use a secured MySQL client option file for the recovery database and never type credentials into command arguments. Confirm all paths and the database identity first.

1. Install a clean, isolated copy of the original 1.0.38 chart, stop it, and confirm all of its pods have exited. Do not expose the target to clients during restoration. Match old storage credentials and configuration including the MCP setting. Use the new target's MySQL credentials, not the source's database endpoint or account.
2. Verify the entire snapshot before changing any target data. If the manifest or SQL is missing or any file differs, stop. Use a separate backup instead. Keep the checksum manifest with a trusted copy of the snapshot.

```sh
set -eu
test -n "$SNAP" && test -n "$TARGET"
python3 - "$SNAP" <<'PY'
from pathlib import Path
import hashlib, json, sys
root = Path(sys.argv[1])
files = json.loads((root / 'SHA256.json').read_text())
if not files.get('db.sql', [0])[0]:
    raise SystemExit('Missing SQL')
for name in ['es', 'minio', 'redis', 'infinity']:
    if not (root / name).is_dir():
        raise SystemExit('Missing directory ' + name)
seen = set()
for f in root.rglob('*'):
    if f.is_symlink():
        raise SystemExit('Unexpected symbolic link')
    if f.is_dir() or f == root / 'SHA256.json':
        continue
    if not f.is_file():
        raise SystemExit('Unexpected file type')
    k = str(f.relative_to(root))
    h = hashlib.sha256()
    with f.open('rb') as stream:
        for part in iter(lambda: stream.read(1048576), b''):
            h.update(part)
    if files.get(k) != [f.stat().st_size, h.hexdigest()]:
        raise SystemExit('Mismatch ' + k)
    seen.add(k)
if seen != set(files):
    raise SystemExit('Incomplete backup')
print('Verified', len(seen), 'files')
PY
```

3. On the **disposable recovery target only**, move the initial empty directories aside, copy the verified data and compare. These commands assume a local filesystem supporting ownership preservation.

```sh
set -eu
test "$(realpath "$TARGET")" != "$(realpath "$SNAP/../..")"
cd "$TARGET"
mkdir -m 0700 before-recovery
for d in es minio redis infinity; do
    test -d "$d" && test ! -L "$d" || exit 1
    mv "$d" before-recovery/
    cp -a "$SNAP/$d" .
    diff -qr "$SNAP/$d" "$d"
done
```

4. Confirm the recovery database contains no user data. The SQL dump replaces tables. Restrict the recovery login to the disposable database. Set CLIENT_FILE to the path of the protected client file and RECOVERY_DB to the target schema. If any check fails, stop.

```sh
set -eu
db() { mysql --defaults-extra-file="$CLIENT_FILE" --database="$RECOVERY_DB" "$@"; }
db -N -e 'SELECT DATABASE(), CURRENT_USER()'
test "$(db -N -e 'SELECT (SELECT COUNT(*) FROM document)+(SELECT COUNT(*) FROM knowledgebase)+(SELECT COUNT(*) FROM conversation)')" = 0
db < "$SNAP/db.sql"
db -N -e "SELECT value FROM system_settings WHERE name='mysql_migration.database.version'"
db -N -e 'SELECT COUNT(*) FROM knowledgebase; SELECT COUNT(*) FROM document; SELECT COUNT(*) FROM conversation'
```

5. Confirm the version is v0.27.2 and compare counts with the original inventory. Resume the isolated 1.0.38 installation. Log in with the old account, verify model access, download and hash original documents, check old conversations and retrieve known facts. Test the existing MCP key if enabled. Stop and resume again before switching users over. Do not reconnect both copies to the same database or storage.
6. If recovery fails, stop the target, retain the source snapshot and collect sanitized diagnostics. Start over with a new empty recovery target. Keep backups until verification and cutover are complete. There is no automatic database rollback.

## Cutover and retry

1. Keep the failed instance stopped. Use the verified 0.27.2 recovery copy as the source of truth and take another independent backup. Finish or cancel outstanding work. Keep only one instance open for writes.
2. To retry on that copy, build the corrected 1.0.41 chart with the same recovery identifiers. Include the new release Secret name and its lookup, Service, Deployment, workload name and every database reference. Keep the old recovery database and volume paths in place. Lint, upload and use Upgrade on the recovery instance. Recheck account access, counts, hashes, model settings, parsing, search and MCP after stop and resume.
3. Update clients and MCP settings to the recovered entrance. This does not transfer the original app identity. To retain the original address, ask an operator to restore the **whole** independent pre-upgrade platform backup to the original release in a maintenance window. Restore the original chart, database, storage and secrets as a consistent unit, verify 0.27.2 in isolation, then upgrade. Do not point the old image at the partially migrated database or merge the two installations. This identity-preserving platform restore was not tested here.
