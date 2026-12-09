/*
    Upgrade the legacy CityWatch schema currently installed to the schema
    required by Database/02_Database_Features.sql.

    Run only against an existing CityWatch database after taking a full,
    restorable backup. The migration preserves table rows and stops if the
    observed legacy shape or stored data does not match its preconditions.
    Run with db_owner/sysadmin rights. If a batch fails, its catch block rolls
    back the whole migration; do not continue after a reported error.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() <> N'CityWatch'
    THROW 51100, 'Run this migration in the CityWatch database.', 1;

IF COL_LENGTH(N'dbo.Audit_Log', N'action_type') IS NULL
   OR COL_LENGTH(N'dbo.Audit_Log', N'action_at') IS NULL
   OR COL_LENGTH(N'dbo.Audit_Log', N'operation_type') IS NOT NULL
   OR COL_LENGTH(N'dbo.Complaint_Attachment', N'file_path') IS NULL
   OR COL_LENGTH(N'dbo.Complaint_Attachment', N'file_data') IS NOT NULL
    THROW 51101, 'The database does not match the supported legacy CityWatch schema.', 1;

IF COALESCE(IS_ROLEMEMBER(N'db_owner'), 0) <> 1
   AND COALESCE(IS_SRVROLEMEMBER(N'sysadmin'), 0) <> 1
    THROW 51105, 'Run this migration as a CityWatch database owner or SQL Server sysadmin.', 1;

BEGIN TRY
BEGIN TRANSACTION;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.Citizen
        WHERE DATALENGTH(full_name) > 50
           OR DATALENGTH(email) > 254
           OR LEN(LTRIM(RTRIM(phone))) NOT BETWEEN 7 AND 20
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Department
        WHERE DATALENGTH(dept_name) > 50
           OR LEN(LTRIM(RTRIM(contact_phone))) NOT BETWEEN 7 AND 20
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Staff
        WHERE DATALENGTH(full_name) > 50
           OR DATALENGTH(designation) > 50
           OR LEN(LTRIM(RTRIM(phone))) NOT BETWEEN 7 AND 20
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Location
        WHERE DATALENGTH(area_name) > 50
           OR DATALENGTH(city) > 30
           OR DATALENGTH(district) > 30
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Complaint
        WHERE DATALENGTH(title) > 50
           OR DATALENGTH(category) > 50
           OR description IS NULL
           OR submitted_at IS NULL
           OR status NOT IN ('Pending', 'In Progress', 'Resolved', 'Rejected')
           OR priority NOT IN ('Low', 'Medium', 'High', 'Critical')
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Complaint_History
        WHERE DATALENGTH(CONVERT(VARCHAR(MAX), remarks)) > 2000
           OR changed_at IS NULL
           OR old_status NOT IN ('None', 'New', 'Pending', 'In Progress', 'Resolved', 'Rejected')
           OR new_status NOT IN ('Pending', 'In Progress', 'Resolved', 'Rejected')
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Feedback
        WHERE rating NOT BETWEEN 1 AND 5
           OR submitted_at IS NULL
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Auth_Session
        WHERE DATALENGTH(token_hash) <> 32
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Audit_Log
        WHERE action_type NOT IN ('INSERT', 'UPDATE', 'DELETE', 'LOGIN')
           OR table_name IS NULL
           OR DATALENGTH(table_name) > 50
           OR action_details IS NULL
           OR action_by IS NULL
           OR DATALENGTH(action_by) > 50
           OR action_at IS NULL
    )
       OR EXISTS
    (
        SELECT 1
        FROM dbo.Complaint_Attachment
    )
        THROW 51102, 'Legacy data requires manual review before schema migration.', 1;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.Feedback AS f
        INNER JOIN dbo.Complaint AS c ON c.complaint_id = f.complaint_id
        WHERE c.citizen_id <> f.citizen_id
    )
       OR EXISTS
    (
        SELECT complaint_id, citizen_id
        FROM dbo.Feedback
        GROUP BY complaint_id, citizen_id
        HAVING COUNT(*) > 1
    )
        THROW 51103, 'Feedback ownership or uniqueness must be reviewed before migration.', 1;

    ALTER TABLE dbo.Audit_Log DROP CONSTRAINT CK_Audit_Log_action_type;

    EXEC sys.sp_rename N'dbo.Audit_Log.audit_id', N'log_id', N'COLUMN';
    EXEC sys.sp_rename N'dbo.Audit_Log.action_type', N'operation_type', N'COLUMN';
    EXEC sys.sp_rename N'dbo.Audit_Log.action_at', N'logged_at', N'COLUMN';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO

BEGIN TRY
    IF @@TRANCOUNT = 0
        THROW 51106, 'Migration transaction is not active; stop after the earlier batch error.', 1;

ALTER TABLE dbo.Citizen ALTER COLUMN full_name VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Citizen ALTER COLUMN email VARCHAR(254) NOT NULL;

ALTER TABLE dbo.Location ALTER COLUMN area_name VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Location ALTER COLUMN city VARCHAR(30) NOT NULL;
ALTER TABLE dbo.Location ALTER COLUMN district VARCHAR(30) NOT NULL;

ALTER TABLE dbo.Department ALTER COLUMN dept_name VARCHAR(50) NOT NULL;

ALTER TABLE dbo.Staff ALTER COLUMN full_name VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Staff ALTER COLUMN designation VARCHAR(50) NOT NULL;

ALTER TABLE dbo.Complaint ALTER COLUMN title VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Complaint ALTER COLUMN description VARCHAR(MAX) NOT NULL;
ALTER TABLE dbo.Complaint ALTER COLUMN category VARCHAR(50) NOT NULL;

ALTER TABLE dbo.Complaint DROP CONSTRAINT DF__Complaint__submi__6A30C649;
ALTER TABLE dbo.Feedback DROP CONSTRAINT DF_Feedback_submitted_at;
ALTER TABLE dbo.Complaint_Attachment DROP CONSTRAINT DF__Complaint__uploa__114A936A;
ALTER TABLE dbo.Audit_Log DROP CONSTRAINT DF_Audit_Log_action_at;
DROP INDEX UX_Auth_Session_token_hash ON dbo.Auth_Session;
DROP INDEX IX_Auth_Session_active ON dbo.Auth_Session;

ALTER TABLE dbo.Complaint ALTER COLUMN submitted_at DATETIME2(7) NOT NULL;
ALTER TABLE dbo.Complaint ALTER COLUMN resolved_at DATETIME2(7) NULL;

ALTER TABLE dbo.Complaint_History ALTER COLUMN remarks VARCHAR(2000) NULL;
UPDATE dbo.Complaint_History
SET old_status = 'New'
WHERE old_status = 'None';

ALTER TABLE dbo.Feedback ALTER COLUMN comments VARCHAR(1000) NULL;
ALTER TABLE dbo.Feedback ALTER COLUMN submitted_at DATETIME2(7) NOT NULL;
ALTER TABLE dbo.Feedback ADD CONSTRAINT DF_Feedback_submitted_at
    DEFAULT SYSDATETIME() FOR submitted_at;

ALTER TABLE dbo.Audit_Log ALTER COLUMN operation_type VARCHAR(20) NOT NULL;
ALTER TABLE dbo.Audit_Log ALTER COLUMN table_name VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Audit_Log ALTER COLUMN action_details VARCHAR(2000) NOT NULL;
ALTER TABLE dbo.Audit_Log ALTER COLUMN action_by VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Audit_Log ALTER COLUMN logged_at DATETIME2(7) NOT NULL;
ALTER TABLE dbo.Audit_Log ADD CONSTRAINT DF_Audit_Log_logged_at
    DEFAULT SYSDATETIME() FOR logged_at;

ALTER TABLE dbo.Auth_Session ALTER COLUMN token_hash VARBINARY(32) NOT NULL;
ALTER TABLE dbo.Auth_Session ALTER COLUMN expires_at DATETIME2(7) NOT NULL;
ALTER TABLE dbo.Auth_Session ALTER COLUMN revoked_at DATETIME2(7) NULL;
CREATE UNIQUE INDEX UX_Auth_Session_token_hash ON dbo.Auth_Session(token_hash);
CREATE INDEX IX_Auth_Session_active
    ON dbo.Auth_Session(account_id, expires_at, revoked_at);

ALTER TABLE dbo.Complaint_Attachment ALTER COLUMN file_name VARCHAR(50) NOT NULL;
ALTER TABLE dbo.Complaint_Attachment ALTER COLUMN uploaded_at DATETIME2(7) NOT NULL;
ALTER TABLE dbo.Complaint ADD CONSTRAINT DF_Complaint_submitted_at
    DEFAULT SYSDATETIME() FOR submitted_at;
ALTER TABLE dbo.Complaint_Attachment ADD CONSTRAINT DF_Complaint_Attachment_uploaded_at
    DEFAULT SYSDATETIME() FOR uploaded_at;
ALTER TABLE dbo.Complaint_Attachment ALTER COLUMN stored_name VARCHAR(255) NULL;
ALTER TABLE dbo.Complaint_Attachment ALTER COLUMN file_path VARCHAR(500) NULL;
ALTER TABLE dbo.Complaint_Attachment ADD file_data VARBINARY(MAX) NOT NULL;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO

BEGIN TRY
    IF @@TRANCOUNT = 0
        THROW 51107, 'Migration transaction is not active; stop after the earlier batch error.', 1;

ALTER TABLE dbo.Complaint DROP CONSTRAINT fk_comp_citizen;
ALTER TABLE dbo.Complaint DROP CONSTRAINT fk_comp_dept;
ALTER TABLE dbo.Complaint DROP CONSTRAINT fk_comp_location;
ALTER TABLE dbo.Complaint DROP CONSTRAINT fk_comp_staff;
ALTER TABLE dbo.Staff DROP CONSTRAINT fk_staff_dept;
ALTER TABLE dbo.Complaint_History DROP CONSTRAINT fk_hist_complaint;
ALTER TABLE dbo.Complaint_History DROP CONSTRAINT fk_hist_staff;
ALTER TABLE dbo.Feedback DROP CONSTRAINT FK_Feedback_Citizen;
ALTER TABLE dbo.Feedback DROP CONSTRAINT FK_Feedback_Complaint;
ALTER TABLE dbo.Complaint_Attachment DROP CONSTRAINT FK_Complaint_Attachment;
ALTER TABLE dbo.Feedback DROP CONSTRAINT CK_Feedback_rating;

ALTER TABLE dbo.Complaint ADD CONSTRAINT UQ_Complaint_Id_Citizen
    UNIQUE (complaint_id, citizen_id);

ALTER TABLE dbo.Complaint ADD CONSTRAINT FK_Complaint_Citizen
    FOREIGN KEY (citizen_id) REFERENCES dbo.Citizen(citizen_id);
ALTER TABLE dbo.Complaint ADD CONSTRAINT FK_Complaint_Department
    FOREIGN KEY (dept_id) REFERENCES dbo.Department(dept_id);
ALTER TABLE dbo.Complaint ADD CONSTRAINT FK_Complaint_Location
    FOREIGN KEY (location_id) REFERENCES dbo.Location(location_id);
ALTER TABLE dbo.Complaint ADD CONSTRAINT FK_Complaint_Staff
    FOREIGN KEY (staff_id) REFERENCES dbo.Staff(staff_id);
ALTER TABLE dbo.Staff ADD CONSTRAINT FK_Staff_Department
    FOREIGN KEY (dept_id) REFERENCES dbo.Department(dept_id);
ALTER TABLE dbo.Complaint_History ADD CONSTRAINT FK_Complaint_History_Complaint
    FOREIGN KEY (complaint_id) REFERENCES dbo.Complaint(complaint_id) ON DELETE CASCADE;
ALTER TABLE dbo.Complaint_History ADD CONSTRAINT FK_Complaint_History_Staff
    FOREIGN KEY (staff_id) REFERENCES dbo.Staff(staff_id) ON DELETE SET NULL;
ALTER TABLE dbo.Feedback ADD CONSTRAINT FK_Feedback_Complaint_Citizen
    FOREIGN KEY (complaint_id, citizen_id)
    REFERENCES dbo.Complaint(complaint_id, citizen_id);
ALTER TABLE dbo.Complaint_Attachment ADD CONSTRAINT FK_Complaint_Attachment_Complaint
    FOREIGN KEY (complaint_id) REFERENCES dbo.Complaint(complaint_id) ON DELETE CASCADE;

-- Keep existing formatted contact values; the application validates new entries.
ALTER TABLE dbo.Citizen ADD CONSTRAINT CK_Citizen_phone
    CHECK (LEN(LTRIM(RTRIM(phone))) BETWEEN 7 AND 20);
ALTER TABLE dbo.Department ADD CONSTRAINT CK_Department_contact_phone
    CHECK (contact_phone IS NULL OR LEN(LTRIM(RTRIM(contact_phone))) BETWEEN 7 AND 20);
ALTER TABLE dbo.Staff ADD CONSTRAINT CK_Staff_phone
    CHECK (phone IS NULL OR LEN(LTRIM(RTRIM(phone))) BETWEEN 7 AND 20);
ALTER TABLE dbo.Complaint_History ADD CONSTRAINT CK_Complaint_History_old_status
    CHECK (old_status IN ('New', 'Pending', 'In Progress', 'Resolved', 'Rejected'));
ALTER TABLE dbo.Complaint_History ADD CONSTRAINT CK_Complaint_History_new_status
    CHECK (new_status IN ('Pending', 'In Progress', 'Resolved', 'Rejected'));
ALTER TABLE dbo.Audit_Log ADD CONSTRAINT CK_Audit_Log_operation_type
    CHECK (operation_type IN ('INSERT', 'UPDATE', 'DELETE', 'LOGIN'));
ALTER TABLE dbo.Complaint_Attachment ADD CONSTRAINT CK_Complaint_Attachment_file_size
    CHECK (file_size BETWEEN 1 AND 5242880 AND DATALENGTH(file_data) = file_size);
ALTER TABLE dbo.Complaint_Attachment ADD CONSTRAINT CK_Complaint_Attachment_mime_type
    CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp'));
ALTER TABLE dbo.Feedback ADD CONSTRAINT CK_Feedback_Rating
    CHECK (rating BETWEEN 1 AND 5);

DECLARE @StaffEmailConstraint SYSNAME;
SELECT @StaffEmailConstraint = kc.name
FROM sys.key_constraints AS kc
INNER JOIN sys.index_columns AS ic
    ON ic.object_id = kc.parent_object_id
   AND ic.index_id = kc.unique_index_id
   AND ic.key_ordinal = 1
WHERE kc.parent_object_id = OBJECT_ID(N'dbo.Staff')
  AND kc.type = 'UQ'
  AND COL_NAME(ic.object_id, ic.column_id) = N'email';

IF @StaffEmailConstraint IS NULL
    THROW 51104, 'The legacy unique staff email constraint was not found.', 1;

DECLARE @DropStaffEmailConstraintSql NVARCHAR(MAX) =
    N'ALTER TABLE dbo.Staff DROP CONSTRAINT ' + QUOTENAME(@StaffEmailConstraint);
EXEC sys.sp_executesql @DropStaffEmailConstraintSql;

CREATE UNIQUE INDEX UX_Staff_email
    ON dbo.Staff(email)
    WHERE email IS NOT NULL;

ALTER TABLE dbo.Feedback ADD CONSTRAINT UQ_Feedback_Complaint_Citizen
    UNIQUE (complaint_id, citizen_id);

COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
