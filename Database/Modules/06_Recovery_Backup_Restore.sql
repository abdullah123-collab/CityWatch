/*
    Module 6 — Database recovery, backup, and restore

    This file performs metadata reads only. Backup and restore statements are
    intentionally commented out: no backup/restore operation has been run.
    Do not execute those commands without explicit approval, an approved
    backup destination, and an isolated recovery target.
*/
USE CityWatch;
GO

SELECT
    name,
    recovery_model_desc,
    state_desc,
    page_verify_option_desc
FROM sys.databases
WHERE name = DB_NAME();
GO

SELECT TOP (20)
    backup_start_date,
    backup_finish_date,
    type AS backup_type,
    is_copy_only,
    has_backup_checksums
FROM msdb.dbo.backupset
WHERE database_name = DB_NAME()
ORDER BY backup_finish_date DESC;
GO

/*
    Approved full backup example (replace the placeholder with an approved,
    access-controlled destination):

    BACKUP DATABASE [CityWatch]
    TO DISK = N'<approved-backup-path>\CityWatch_full.bak'
    WITH COPY_ONLY, CHECKSUM, STATS = 10;

    Validate media without restoring:

    RESTORE VERIFYONLY
    FROM DISK = N'<approved-backup-path>\CityWatch_full.bak'
    WITH CHECKSUM;

    Recovery rehearsal requires an isolated target and logical file names
    obtained from RESTORE FILELISTONLY. Never restore over the source database:

    RESTORE FILELISTONLY
    FROM DISK = N'<approved-backup-path>\CityWatch_full.bak';

    RESTORE DATABASE [CityWatch_RecoveryLab]
    FROM DISK = N'<approved-backup-path>\CityWatch_full.bak'
    WITH MOVE N'<logical-data-name>' TO N'<lab-path>\CityWatch_RecoveryLab.mdf',
         MOVE N'<logical-log-name>' TO N'<lab-path>\CityWatch_RecoveryLab_log.ldf',
         RECOVERY, CHECKSUM, STATS = 10;
*/
