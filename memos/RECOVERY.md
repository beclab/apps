# Storage recovery for memos

Keep the application installed. Uninstalling can remove its database. If startup pauses, open the workload in Control Hub and save the logs for open-legacy-store, share-legacy-files and prepare-storage. Older Memos versions can reassign private files to UID 10001. Only this owner grants read access to group 1000 before the verified copy. Do not make attachments public. Redact secrets before sharing logs. Ask the system owner for help if the paths below are not accessible.

1. Stop writers, including older instances. If the interface cannot stop the application during initialization, ask the operator to pause the workload before changing files.
2. Back up application data and any database, keys and secrets together. Preserve hidden files and .memos-uid1000-v2. Work on a separate copy. Check memos under the application's Data directory (/new-data in the initializer).
3. If disk space is low, free space elsewhere. Allow for a full copy of the affected source plus the larger of 10% or 64 MiB. Keep extra space for backups. Do not delete partially migrated files to make room.
4. For access failures, check the path and its parents. UID 1000 must be able to read files and traverse directories. Restore only necessary permissions on a verified copy. Do not grant world write access or follow unexpected links.

## Legacy Cache conflict

The former Cache is mounted read-only at /old-data. Changes to file paths, size or timestamps can stop startup. Older markers without a fingerprint use the completion time as a first check.

1. Back up Cache and Data separately. Compare relative paths and SHA-256 hashes offline. Keep different versions of the same file under distinct names outside the live directories.
2. Choose the authoritative data and matching database. Reconcile edits on a copy, then restore that set to Data. For a partial import, restore the original source and matching pre-upgrade Data together. Do not mix components from different snapshots.
3. After a completed import, move the verified legacy files out of the monitored Cache paths into a private archive outside the application. Leave the Cache mount in place. Never remove a marker to force a second import.

## Interrupted directory replacement

Keep the .original, .ready, .partial and rollback-* directories together. Do not force a rename over live files. Restore a consistent pre-upgrade snapshot with its markers if the copies disagree and you cannot reconcile them. Original directories retained after repairs consume additional space. Archive them privately only after checking the application and backups.

## Verification

Resume the workload and check the initializer logs. Match assets to their attachment records in PostgreSQL. Check the host account, note links and downloads. Compare file hashes, restart once and repeat the checks. Keep your backup until verification succeeds.
