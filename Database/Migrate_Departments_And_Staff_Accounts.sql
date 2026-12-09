/*
    Consolidate CityWatch's active departments and staff-account rules.

    Run in the CityWatch database after confirming a restorable backup. The
    migration is transactional and safe to rerun after a successful deployment.
    Obsolete department rows are permanently deleted after their Staff and
    Complaint references are reassigned. Their contact details are not retained.
    Existing Staff/Admin accounts and password hashes are preserved.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() <> N'CityWatch'
    THROW 51060, 'Run this migration in the CityWatch database.', 1;

IF OBJECT_ID('dbo.Department', 'U') IS NULL
   OR OBJECT_ID('dbo.Staff', 'U') IS NULL
   OR OBJECT_ID('dbo.Complaint', 'U') IS NULL
   OR OBJECT_ID('dbo.Auth_Account', 'U') IS NULL
   OR OBJECT_ID('dbo.sp_AssignComplaint', 'P') IS NULL
    THROW 51061, 'Required CityWatch tables or assignment procedure are missing.', 1;

IF COALESCE(IS_ROLEMEMBER(N'db_owner'), 0) <> 1
   AND COALESCE(IS_SRVROLEMEMBER(N'sysadmin'), 0) <> 1
    THROW 51074, 'Run this migration as a CityWatch database owner or SQL Server sysadmin.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    IF COL_LENGTH('dbo.Department', 'is_active') IS NULL
        ALTER TABLE dbo.Department
        ADD is_active BIT NOT NULL
            CONSTRAINT DF_Department_is_active DEFAULT (1) WITH VALUES;

    IF COL_LENGTH('dbo.Auth_Account', 'password_reset_required') IS NULL
        ALTER TABLE dbo.Auth_Account
        ADD password_reset_required BIT NOT NULL
            CONSTRAINT DF_Auth_Account_password_reset_required DEFAULT (0) WITH VALUES;

    DECLARE @StaffCountBefore INT = (SELECT COUNT(*) FROM dbo.Staff);
    DECLARE @ComplaintCountBefore INT = (SELECT COUNT(*) FROM dbo.Complaint);
    DECLARE @AccountCountBefore INT = (SELECT COUNT(*) FROM dbo.Auth_Account);
    DECLARE @AlreadyMigrated BIT = 0;

    IF (SELECT COUNT(*) FROM dbo.Department) = 5
       AND NOT EXISTS (
            SELECT 1
            FROM dbo.Department
            WHERE is_active <> 1
               OR dept_name <> category
               OR category NOT IN (
                   'Electricity', 'Roads & Infrastructure', 'Sanitation',
                   'Waste Management', 'Water Issues'
               )
       )
       AND NOT EXISTS (
            SELECT category
            FROM (VALUES
                ('Electricity'), ('Roads & Infrastructure'), ('Sanitation'),
                ('Waste Management'), ('Water Issues')
            ) AS approved(category)
            EXCEPT
            SELECT category FROM dbo.Department
       )
        SET @AlreadyMigrated = 1;

    IF @AlreadyMigrated = 0
    BEGIN
    IF (SELECT COUNT(*) FROM dbo.Department) <> 9
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 1)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 2)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 3)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 4)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 5)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 6)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 7)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 8)
       OR NOT EXISTS (SELECT 1 FROM dbo.Department WHERE dept_id = 9)
        THROW 51062, 'Department rows do not match the reviewed nine-row migration mapping.', 1;

    IF (SELECT COUNT(*) FROM dbo.Complaint) <> 21
        THROW 51063, 'Complaint count changed from the reviewed mapping; migration stopped.', 1;

    IF (
        SELECT COUNT(*)
        FROM dbo.Auth_Account
        WHERE account_type = 'Staff' AND role_name = 'Staff' AND is_active = 1
    ) <> 5
        THROW 51064, 'Active Staff account count changed from the reviewed mapping; migration stopped.', 1;

    IF (
        SELECT COUNT(*)
        FROM dbo.Auth_Account
        WHERE account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1
    ) <> 2
       OR NOT EXISTS (
            SELECT 1 FROM dbo.Auth_Account
            WHERE account_id = 5 AND staff_id = 5
              AND account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1
       )
       OR NOT EXISTS (
            SELECT 1 FROM dbo.Auth_Account
            WHERE account_id = 26 AND staff_id = 6
              AND account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1
       )
        THROW 51065, 'Admin accounts do not match the explicitly approved account mapping.', 1;

    IF (
        SELECT COUNT(*)
        FROM dbo.Complaint
        WHERE dept_id = 1 AND category = 'Road Maintenance'
    ) <> 4
       OR (
        SELECT COUNT(*)
        FROM dbo.Complaint
        WHERE dept_id = 1 AND category = 'Road Maintenance'
          AND status = 'In Progress' AND staff_id = 1
    ) <> 2
       OR (
        SELECT COUNT(*)
        FROM dbo.Complaint
        WHERE dept_id = 1 AND category = 'Road Maintenance'
          AND status = 'Pending' AND staff_id IS NULL
    ) <> 1
       OR (
        SELECT COUNT(*)
        FROM dbo.Complaint
        WHERE dept_id = 1 AND category = 'Road Maintenance'
          AND status = 'Resolved' AND staff_id = 1
    ) <> 1
        THROW 51066, 'Road complaint records differ from the approved four-complaint mapping.', 1;

    IF NOT EXISTS (
        SELECT 1
        FROM dbo.Staff AS s
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE s.staff_id = 2 AND s.dept_id = 2
          AND a.account_type = 'Staff' AND a.role_name = 'Staff' AND a.is_active = 1
    )
       OR NOT EXISTS (
        SELECT 1
        FROM dbo.Staff AS s
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE s.staff_id = 7 AND s.dept_id = 2
          AND a.account_type = 'Staff' AND a.role_name = 'Staff' AND a.is_active = 1
    )
        THROW 51067, 'Approved Roads & Infrastructure staff assignments are unavailable.', 1;

    IF EXISTS (SELECT 1 FROM dbo.Staff WHERE dept_id = 9)
        THROW 51071, 'The Parks department has Staff records; review before deleting it.', 1;

    IF EXISTS (SELECT 1 FROM dbo.Complaint WHERE dept_id = 9)
        THROW 51072, 'The Parks department has complaints; review and map them before deleting it.', 1;

    DECLARE @RoadComplaintIds TABLE (complaint_id INT PRIMARY KEY);
    INSERT INTO @RoadComplaintIds (complaint_id)
    SELECT complaint_id
    FROM dbo.Complaint
    WHERE dept_id = 1 AND category = 'Road Maintenance';

    DECLARE @DeletedDepartmentIds TABLE (dept_id INT NOT NULL PRIMARY KEY);

    UPDATE dbo.Department
    SET dept_name = 'Waste Management', category = 'Waste Management', is_active = 1
    WHERE dept_id = 1;

    UPDATE dbo.Department
    SET dept_name = 'Roads & Infrastructure', category = 'Roads & Infrastructure', is_active = 1
    WHERE dept_id = 2;

    UPDATE dbo.Department
    SET dept_name = 'Water Issues', category = 'Water Issues', is_active = 1
    WHERE dept_id = 3;

    UPDATE dbo.Department
    SET dept_name = 'Electricity', category = 'Electricity', is_active = 1
    WHERE dept_id = 4;

    UPDATE dbo.Department
    SET dept_name = 'Sanitation', category = 'Sanitation', is_active = 1
    WHERE dept_id = 8;

    UPDATE dbo.Staff
    SET dept_id = CASE dept_id
        WHEN 5 THEN 3
        WHEN 6 THEN 2
        WHEN 7 THEN 4
    END
    WHERE dept_id IN (5, 6, 7);

    UPDATE dbo.Complaint
    SET dept_id = CASE dept_id
        WHEN 5 THEN 3
        WHEN 6 THEN 2
        WHEN 7 THEN 4
    END
    WHERE dept_id IN (5, 6, 7);

    UPDATE dbo.Complaint
    SET dept_id = 2
    WHERE dept_id = 1 AND category = 'Road Maintenance';

    UPDATE c
    SET category = d.category
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
    WHERE d.is_active = 1;

    DELETE FROM dbo.Department
    OUTPUT DELETED.dept_id INTO @DeletedDepartmentIds (dept_id)
    WHERE dept_id IN (5, 6, 7, 9);

    IF (SELECT COUNT(*) FROM @DeletedDepartmentIds) <> 4
        THROW 51073, 'The four obsolete department rows were not all deleted.', 1;

    DECLARE @Assignments TABLE
    (
        row_num INT NOT NULL,
        complaint_id INT NOT NULL,
        staff_id INT NOT NULL
    );

    ;WITH ranked_road_complaints AS
    (
        SELECT
            c.complaint_id,
            ROW_NUMBER() OVER (ORDER BY c.complaint_id) AS row_num
        FROM dbo.Complaint AS c
        INNER JOIN @RoadComplaintIds AS roads ON roads.complaint_id = c.complaint_id
        WHERE c.dept_id = 2
          AND c.status = 'In Progress'
          AND c.staff_id = 1
    )
    INSERT INTO @Assignments (row_num, complaint_id, staff_id)
    SELECT
        row_num,
        complaint_id,
        CASE row_num
            WHEN 1 THEN 2
            WHEN 2 THEN 7
        END
    FROM ranked_road_complaints;

    IF (SELECT COUNT(*) FROM @Assignments) <> 2
        THROW 51068, 'The two approved in-progress road complaints could not be identified.', 1;

    DECLARE @ComplaintId INT;
    DECLARE @StaffId INT;
    DECLARE assignment_cursor CURSOR LOCAL FAST_FORWARD FOR
        SELECT complaint_id, staff_id
        FROM @Assignments
        ORDER BY row_num;

    OPEN assignment_cursor;
    FETCH NEXT FROM assignment_cursor INTO @ComplaintId, @StaffId;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        EXEC dbo.sp_AssignComplaint
            @ComplaintId = @ComplaintId,
            @StaffId = @StaffId,
            @AdminName = N'CityWatch data migration';
        FETCH NEXT FROM assignment_cursor INTO @ComplaintId, @StaffId;
    END;
    CLOSE assignment_cursor;
    DEALLOCATE assignment_cursor;

    IF (
        SELECT COUNT(*)
        FROM dbo.Auth_Account
        WHERE account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1
    ) <> 2
        THROW 51069, 'The active Admin account records were not preserved.', 1;

    IF EXISTS (
        SELECT 1 FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID('dbo.Department')
          AND name = 'CK_Department_ActiveCategory'
    )
        ALTER TABLE dbo.Department
        DROP CONSTRAINT CK_Department_ActiveCategory;

    IF EXISTS (
        SELECT 1 FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID('dbo.Department')
          AND name = 'CK_Department_Approved'
    )
        ALTER TABLE dbo.Department
        DROP CONSTRAINT CK_Department_Approved;

    ALTER TABLE dbo.Department WITH CHECK
        ADD CONSTRAINT CK_Department_Approved
        CHECK (
            dept_name = category
            AND category IN (
                'Electricity', 'Roads & Infrastructure', 'Sanitation',
                'Waste Management', 'Water Issues'
            )
        );

    IF NOT EXISTS (
        SELECT 1 FROM sys.check_constraints
        WHERE parent_object_id = OBJECT_ID('dbo.Complaint')
          AND name = 'CK_Complaint_Category'
    )
        ALTER TABLE dbo.Complaint WITH CHECK
        ADD CONSTRAINT CK_Complaint_Category
        CHECK (category IN (
            'Electricity', 'Roads & Infrastructure', 'Sanitation',
            'Waste Management', 'Water Issues'
        ));

    IF EXISTS (
        SELECT 1 FROM sys.indexes
        WHERE object_id = OBJECT_ID('dbo.Department')
          AND name IN ('UX_Department_ActiveCategory', 'UX_Department_Category')
    )
    BEGIN
        IF EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE object_id = OBJECT_ID('dbo.Department')
              AND name = 'UX_Department_ActiveCategory'
        )
            DROP INDEX UX_Department_ActiveCategory ON dbo.Department;
        IF EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE object_id = OBJECT_ID('dbo.Department')
              AND name = 'UX_Department_Category'
        )
            DROP INDEX UX_Department_Category ON dbo.Department;
    END;

    CREATE UNIQUE INDEX UX_Department_Category
        ON dbo.Department(category);

    IF (SELECT COUNT(*) FROM dbo.Department) <> 5
       OR EXISTS (
            SELECT 1 FROM dbo.Department
            WHERE is_active <> 1
              OR dept_name <> category
              OR category NOT IN (
                  'Electricity', 'Roads & Infrastructure', 'Sanitation',
                  'Waste Management', 'Water Issues'
              )
       )
       OR EXISTS (
            SELECT 1
            FROM dbo.Complaint AS c
            INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
            WHERE d.is_active = 0 OR c.category <> d.category
       )
       OR EXISTS (
            SELECT 1
            FROM dbo.Staff AS s
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE d.is_active = 0
       )
       OR EXISTS (
            SELECT s.dept_id
            FROM dbo.Staff AS s
            INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
            WHERE a.account_type = 'Staff'
              AND a.role_name = 'Staff'
              AND a.is_active = 1
            GROUP BY s.dept_id
            HAVING COUNT(*) > 2
       )
        THROW 51070, 'Department/category migration verification failed.', 1;

    INSERT INTO dbo.Audit_Log
        (table_name, operation_type, record_id, action_details, action_by)
    VALUES
        ('Department', 'UPDATE', 1, 'Consolidated active department list to five approved service categories.', 'Admin migration');

    INSERT INTO dbo.Audit_Log
        (table_name, operation_type, record_id, action_details, action_by)
    SELECT
        'Department',
        'DELETE',
        dept_id,
        'Permanently deleted obsolete department after reassigning related Staff and Complaints.',
        'Admin migration'
    FROM @DeletedDepartmentIds;
    END;

    IF (SELECT COUNT(*) FROM dbo.Department) <> 5
       OR EXISTS (
            SELECT 1 FROM dbo.Department
            WHERE is_active <> 1
               OR dept_name <> category
               OR category NOT IN (
                   'Electricity', 'Roads & Infrastructure', 'Sanitation',
                   'Waste Management', 'Water Issues'
               )
       )
       OR EXISTS (
            SELECT category
            FROM (VALUES
                ('Electricity'), ('Roads & Infrastructure'), ('Sanitation'),
                ('Waste Management'), ('Water Issues')
            ) AS approved(category)
            EXCEPT
            SELECT category FROM dbo.Department
       )
       OR EXISTS (
            SELECT 1
            FROM dbo.Complaint AS c
            INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
            WHERE c.category <> d.category OR d.is_active <> 1
       )
       OR EXISTS (
            SELECT 1
            FROM dbo.Staff AS s
            INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
            WHERE d.is_active <> 1
       )
       OR (SELECT COUNT(*) FROM dbo.Staff) <> @StaffCountBefore
       OR (SELECT COUNT(*) FROM dbo.Complaint) <> @ComplaintCountBefore
       OR (SELECT COUNT(*) FROM dbo.Auth_Account) <> @AccountCountBefore
       OR (
            SELECT COUNT(*)
            FROM dbo.Auth_Account
            WHERE account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1
       ) <> 2
        THROW 51075, 'Final department or account-preservation verification failed.', 1;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;

SELECT dept_id, dept_name, category, is_active
FROM dbo.Department
ORDER BY dept_id;

SELECT
    d.dept_name,
    SUM(CASE WHEN a.is_active = 1 THEN 1 ELSE 0 END) AS active_staff_accounts
FROM dbo.Department AS d
LEFT JOIN dbo.Staff AS s ON s.dept_id = d.dept_id
LEFT JOIN dbo.Auth_Account AS a
    ON a.staff_id = s.staff_id
   AND a.account_type = 'Staff'
   AND a.role_name = 'Staff'
WHERE d.is_active = 1
GROUP BY d.dept_name
ORDER BY d.dept_name;

SELECT
    SUM(CASE WHEN account_type = 'Staff' AND role_name = 'Admin' AND is_active = 1 THEN 1 ELSE 0 END)
        AS active_admin_accounts,
    SUM(CASE WHEN account_type = 'Staff' AND role_name = 'Staff' AND is_active = 1 THEN 1 ELSE 0 END)
        AS active_staff_accounts
FROM dbo.Auth_Account;
