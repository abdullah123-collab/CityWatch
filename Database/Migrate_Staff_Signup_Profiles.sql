/*
    Allow Staff to self-register with department, email and password, then
    complete their profile after signing in.

    Run only after Migrate_Departments_And_Staff_Accounts.sql and after taking
    and verifying a restorable CityWatch backup. This migration changes column
    metadata only; it does not delete Staff, accounts, or password hashes.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() <> N'CityWatch'
    THROW 51120, 'Run this migration in the CityWatch database.', 1;

IF OBJECT_ID('dbo.Department', 'U') IS NULL
   OR OBJECT_ID('dbo.Staff', 'U') IS NULL
   OR OBJECT_ID('dbo.Auth_Account', 'U') IS NULL
    THROW 51121, 'Required CityWatch tables are missing.', 1;

IF COALESCE(IS_ROLEMEMBER(N'db_owner'), 0) <> 1
   AND COALESCE(IS_SRVROLEMEMBER(N'sysadmin'), 0) <> 1
    THROW 51122, 'Run this migration as a CityWatch database owner or SQL Server sysadmin.', 1;

IF COL_LENGTH('dbo.Department', 'is_active') IS NULL
   OR COL_LENGTH('dbo.Auth_Account', 'password_reset_required') IS NULL
    THROW 51123, 'Run the department/account migration before this migration.', 1;

IF (SELECT COUNT(*) FROM dbo.Department) <> 5
   OR EXISTS
   (
       SELECT 1
       FROM dbo.Department
       WHERE is_active <> 1
          OR dept_name <> category
          OR category NOT IN
             ('Electricity', 'Roads & Infrastructure', 'Sanitation',
              'Waste Management', 'Water Issues')
   )
    THROW 51124, 'The five approved departments must be deployed before Staff profile changes.', 1;

IF EXISTS
(
    SELECT LOWER(email)
    FROM dbo.Staff
    WHERE email IS NOT NULL
    GROUP BY LOWER(email)
    HAVING COUNT(*) > 1
)
   OR EXISTS
(
    SELECT 1
    FROM dbo.Staff
    WHERE DATALENGTH(email) > 254
       OR DATALENGTH(full_name) > 50
       OR DATALENGTH(designation) > 50
)
    THROW 51125, 'Staff email or profile data must be reviewed before changing column definitions.', 1;

DECLARE @StaffCountBefore INT = (SELECT COUNT(*) FROM dbo.Staff);

BEGIN TRY
    BEGIN TRANSACTION;

    IF EXISTS
    (
        SELECT 1
        FROM sys.indexes AS i
        INNER JOIN sys.index_columns AS ic
            ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        INNER JOIN sys.columns AS c
            ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE i.object_id = OBJECT_ID('dbo.Staff')
          AND c.name = 'email'
          AND i.name <> 'UX_Staff_email'
          AND i.is_primary_key = 0
    )
        THROW 51126, 'Unexpected Staff email index; review the schema before migration.', 1;

    IF EXISTS
    (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.Staff')
          AND name = 'UX_Staff_email'
    )
        DROP INDEX UX_Staff_email ON dbo.Staff;

    ALTER TABLE dbo.Staff ALTER COLUMN full_name VARCHAR(50) NULL;
    ALTER TABLE dbo.Staff ALTER COLUMN designation VARCHAR(50) NULL;
    ALTER TABLE dbo.Staff ALTER COLUMN email VARCHAR(254) NULL;

    CREATE UNIQUE INDEX UX_Staff_email
        ON dbo.Staff(email)
        WHERE email IS NOT NULL;

    IF (SELECT COUNT(*) FROM dbo.Staff) <> @StaffCountBefore
        THROW 51127, 'Staff record count changed during profile migration.', 1;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;

SELECT
    c.name AS column_name,
    t.name AS data_type,
    c.max_length,
    c.is_nullable
FROM sys.columns AS c
INNER JOIN sys.types AS t ON t.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID('dbo.Staff')
  AND c.name IN ('full_name', 'designation', 'email')
ORDER BY c.column_id;

SELECT COUNT(*) AS staff_records_preserved
FROM dbo.Staff;
