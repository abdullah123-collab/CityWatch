/*
    CityWatch ordered database-object deployment
    Apply after 01_Database_Schema.sql in the approved CityWatch database.

    This script is additive/idempotent for its programmable objects and index.
    It does not drop tables, columns, indexes, or rows.

    Expected schema prerequisites, defined by 01_Database_Schema.sql:
      - dbo.Complaint, Department, Staff, Citizen, Location, Complaint_History
      - dbo.Audit_Log with operation_type, table_name, record_id,
        action_details, and action_by
      - dbo.Auth_Account
      - dbo.Staff.active_cases

    Automated escalation raises Low -> Medium -> High. Critical remains a
    valid manually selected priority and is never escalated further.
    Overdue escalation is manual. SQL Server Agent is NOT used.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() <> N'CityWatch'
    THROW 51033, 'Run this deployment script in the CityWatch database.', 1;

IF OBJECT_ID('dbo.Complaint', 'U') IS NULL
   OR OBJECT_ID('dbo.Department', 'U') IS NULL
   OR OBJECT_ID('dbo.Staff', 'U') IS NULL
   OR OBJECT_ID('dbo.Citizen', 'U') IS NULL
   OR OBJECT_ID('dbo.Location', 'U') IS NULL
   OR OBJECT_ID('dbo.Complaint_History', 'U') IS NULL
   OR OBJECT_ID('dbo.Audit_Log', 'U') IS NULL
   OR OBJECT_ID('dbo.Auth_Account', 'U') IS NULL
   OR OBJECT_ID('dbo.Auth_Session', 'U') IS NULL
   OR OBJECT_ID('dbo.Complaint_Attachment', 'U') IS NULL
   OR OBJECT_ID('dbo.Feedback', 'U') IS NULL
BEGIN
    THROW 51000, 'Required CityWatch tables are missing. Verify the approved schema before applying this script.', 1;
END;

DECLARE @MissingRequiredColumn NVARCHAR(300);

SELECT TOP (1)
    @MissingRequiredColumn = CONCAT(N'dbo.', expected.table_name, N'.', expected.column_name)
FROM
(
    VALUES
        (N'Complaint', N'complaint_id'),
        (N'Complaint', N'citizen_id'),
        (N'Complaint', N'dept_id'),
        (N'Complaint', N'location_id'),
        (N'Complaint', N'staff_id'),
        (N'Complaint', N'title'),
        (N'Complaint', N'description'),
        (N'Complaint', N'category'),
        (N'Complaint', N'priority'),
        (N'Complaint', N'status'),
        (N'Complaint', N'submitted_at'),
        (N'Complaint', N'resolved_at'),
        (N'Department', N'dept_id'),
        (N'Department', N'dept_name'),
        (N'Department', N'category'),
        (N'Department', N'is_active'),
        (N'Staff', N'staff_id'),
        (N'Staff', N'dept_id'),
        (N'Staff', N'full_name'),
        (N'Staff', N'designation'),
        (N'Staff', N'email'),
        (N'Staff', N'active_cases'),
        (N'Citizen', N'citizen_id'),
        (N'Citizen', N'full_name'),
        (N'Citizen', N'email'),
        (N'Location', N'location_id'),
        (N'Location', N'area_name'),
        (N'Location', N'city'),
        (N'Location', N'district'),
        (N'Location', N'pincode'),
        (N'Complaint_History', N'complaint_id'),
        (N'Complaint_History', N'staff_id'),
        (N'Complaint_History', N'old_status'),
        (N'Complaint_History', N'new_status'),
        (N'Complaint_History', N'remarks'),
        (N'Audit_Log', N'operation_type'),
        (N'Audit_Log', N'table_name'),
        (N'Audit_Log', N'record_id'),
        (N'Audit_Log', N'action_details'),
        (N'Audit_Log', N'action_by'),
        (N'Auth_Account', N'staff_id'),
        (N'Auth_Account', N'is_active'),
        (N'Auth_Account', N'password_reset_required'),
        (N'Auth_Session', N'session_id'),
        (N'Auth_Session', N'account_id'),
        (N'Auth_Session', N'token_hash'),
        (N'Auth_Session', N'expires_at'),
        (N'Auth_Session', N'revoked_at'),
        (N'Complaint_Attachment', N'attachment_id'),
        (N'Complaint_Attachment', N'complaint_id'),
        (N'Complaint_Attachment', N'file_name'),
        (N'Complaint_Attachment', N'file_data'),
        (N'Complaint_Attachment', N'mime_type'),
        (N'Complaint_Attachment', N'file_size'),
        (N'Complaint_Attachment', N'uploaded_at'),
        (N'Feedback', N'feedback_id'),
        (N'Feedback', N'complaint_id'),
        (N'Feedback', N'citizen_id'),
        (N'Feedback', N'rating'),
        (N'Feedback', N'comments'),
        (N'Feedback', N'submitted_at')
) AS expected(table_name, column_name)
LEFT JOIN sys.tables AS t
    ON t.name = expected.table_name
   AND t.schema_id = SCHEMA_ID(N'dbo')
LEFT JOIN sys.columns AS c
    ON c.object_id = t.object_id
   AND c.name = expected.column_name
WHERE c.column_id IS NULL
ORDER BY expected.table_name, expected.column_name;

IF @MissingRequiredColumn IS NOT NULL
BEGIN
    DECLARE @MissingColumnError NVARCHAR(2048) =
        CONCAT(N'Required CityWatch column is missing: ', @MissingRequiredColumn, N'.');
    THROW 51031, @MissingColumnError, 1;
END;

DECLARE @MismatchedRequiredColumn NVARCHAR(300);

SELECT TOP (1)
    @MismatchedRequiredColumn = CONCAT(
        N'dbo.', expected.table_name, N'.', expected.column_name,
        N' (expected ', expected.type_name, N'(',
        CASE WHEN expected.max_length = -1 THEN N'MAX'
             ELSE CONVERT(NVARCHAR(10), expected.max_length) END, N')')
FROM
(
    VALUES
        (N'Complaint', N'complaint_id', N'int', 4),
        (N'Complaint', N'title', N'varchar', 50),
        (N'Complaint', N'description', N'varchar', -1),
        (N'Complaint', N'category', N'varchar', 50),
        (N'Complaint', N'priority', N'varchar', 10),
        (N'Complaint', N'status', N'varchar', 20),
        (N'Complaint', N'submitted_at', N'datetime2', 8),
        (N'Complaint', N'resolved_at', N'datetime2', 8),
        (N'Citizen', N'full_name', N'varchar', 50),
        (N'Citizen', N'email', N'varchar', 254),
        (N'Department', N'dept_name', N'varchar', 50),
        (N'Staff', N'full_name', N'varchar', 50),
        (N'Staff', N'designation', N'varchar', 50),
        (N'Staff', N'email', N'varchar', 254),
        (N'Staff', N'staff_id', N'int', 4),
        (N'Staff', N'active_cases', N'int', 4),
        (N'Citizen', N'citizen_id', N'int', 4),
        (N'Department', N'dept_id', N'int', 4),
        (N'Location', N'location_id', N'int', 4),
        (N'Location', N'area_name', N'varchar', 50),
        (N'Location', N'city', N'varchar', 30),
        (N'Location', N'district', N'varchar', 30),
        (N'Location', N'pincode', N'varchar', 10),
        (N'Complaint_History', N'remarks', N'varchar', 2000),
        (N'Audit_Log', N'action_details', N'varchar', 2000),
        (N'Audit_Log', N'action_by', N'varchar', 50),
        (N'Auth_Account', N'is_active', N'bit', 1),
        (N'Auth_Session', N'session_id', N'bigint', 8),
        (N'Auth_Session', N'token_hash', N'varbinary', 32),
        (N'Auth_Session', N'expires_at', N'datetime2', 8),
        (N'Auth_Session', N'revoked_at', N'datetime2', 8),
        (N'Complaint_Attachment', N'file_name', N'varchar', 50),
        (N'Complaint_Attachment', N'file_data', N'varbinary', -1),
        (N'Complaint_Attachment', N'mime_type', N'varchar', 100),
        (N'Complaint_Attachment', N'file_size', N'int', 4),
        (N'Complaint_Attachment', N'uploaded_at', N'datetime2', 8),
        (N'Feedback', N'rating', N'int', 4),
        (N'Feedback', N'comments', N'varchar', 1000),
        (N'Feedback', N'submitted_at', N'datetime2', 8)
) AS expected(table_name, column_name, type_name, max_length)
LEFT JOIN sys.tables AS t
    ON t.name = expected.table_name
   AND t.schema_id = SCHEMA_ID(N'dbo')
LEFT JOIN sys.columns AS c
    ON c.object_id = t.object_id
   AND c.name = expected.column_name
LEFT JOIN sys.types AS typ
    ON typ.user_type_id = c.user_type_id
WHERE c.column_id IS NULL
   OR typ.name <> expected.type_name
   OR c.max_length <> expected.max_length
ORDER BY expected.table_name, expected.column_name;

IF @MismatchedRequiredColumn IS NOT NULL
BEGIN
    DECLARE @MismatchedColumnError NVARCHAR(2048) =
        CONCAT(N'CityWatch column has an incompatible type: ',
               @MismatchedRequiredColumn, N'.');
    THROW 51039, @MismatchedColumnError, 1;
END;

DECLARE @MissingRequiredConstraint NVARCHAR(300);

SELECT TOP (1)
    @MissingRequiredConstraint = CONCAT(
        N'dbo.', expected.table_name, N'.', expected.constraint_name)
FROM
(
    VALUES
        (N'Complaint', N'FK_Complaint_Citizen', 'F'),
        (N'Complaint', N'FK_Complaint_Department', 'F'),
        (N'Complaint', N'FK_Complaint_Location', 'F'),
        (N'Complaint', N'FK_Complaint_Staff', 'F'),
        (N'Staff', N'FK_Staff_Department', 'F'),
        (N'Department', N'CK_Department_Approved', 'C'),
        (N'Complaint_History', N'FK_Complaint_History_Complaint', 'F'),
        (N'Complaint_History', N'FK_Complaint_History_Staff', 'F'),
        (N'Auth_Account', N'FK_Auth_Account_citizen', 'F'),
        (N'Auth_Account', N'FK_Auth_Account_staff', 'F'),
        (N'Feedback', N'FK_Feedback_Complaint_Citizen', 'F'),
        (N'Auth_Session', N'FK_Auth_Session_account', 'F'),
        (N'Complaint_Attachment', N'FK_Complaint_Attachment_Complaint', 'F'),
        (N'Complaint', N'CK_Complaint_priority', 'C'),
        (N'Complaint', N'CK_Complaint_status', 'C'),
        (N'Citizen', N'CK_Citizen_phone', 'C'),
        (N'Department', N'CK_Department_contact_phone', 'C'),
        (N'Staff', N'CK_Staff_phone', 'C'),
        (N'Staff', N'CK_Staff_active_cases', 'C'),
        (N'Complaint_History', N'CK_Complaint_History_old_status', 'C'),
        (N'Complaint_History', N'CK_Complaint_History_new_status', 'C'),
        (N'Audit_Log', N'CK_Audit_Log_operation_type', 'C'),
        (N'Auth_Account', N'CK_Auth_Account_role', 'C'),
        (N'Auth_Account', N'CK_Auth_Account_owner', 'C'),
        (N'Complaint_Attachment', N'CK_Complaint_Attachment_file_size', 'C'),
        (N'Complaint_Attachment', N'CK_Complaint_Attachment_mime_type', 'C'),
        (N'Feedback', N'CK_Feedback_Rating', 'C'),
        (N'Feedback', N'UQ_Feedback_Complaint_Citizen', 'UQ'),
        (N'Complaint', N'UQ_Complaint_Id_Citizen', 'UQ')
) AS expected(table_name, constraint_name, object_type)
LEFT JOIN sys.objects AS o
    ON o.parent_object_id = OBJECT_ID(CONCAT(N'dbo.', expected.table_name))
   AND o.name = expected.constraint_name
   AND o.type = expected.object_type
WHERE o.object_id IS NULL
ORDER BY expected.table_name, expected.constraint_name;

IF @MissingRequiredConstraint IS NOT NULL
BEGIN
    DECLARE @MissingConstraintError NVARCHAR(2048) =
        CONCAT(N'Required CityWatch constraint is missing: ',
               @MissingRequiredConstraint, N'.');
    THROW 51040, @MissingConstraintError, 1;
END;

IF NOT EXISTS
(
    SELECT 1
    FROM sys.columns AS c
    INNER JOIN sys.types AS t ON t.user_type_id = c.user_type_id
    WHERE c.object_id = OBJECT_ID(N'dbo.Audit_Log')
      AND c.name = N'action_by'
      AND t.name = N'varchar'
      AND c.max_length = 50
)
    THROW 51032, 'dbo.Audit_Log.action_by must be VARCHAR(50).', 1;
GO

/* FUNCTIONS */
CREATE OR ALTER FUNCTION dbo.fn_ResolutionDays
(
    @SubmittedAt DATETIME,
    @ResolvedAt DATETIME
)
RETURNS INT
AS
BEGIN
    IF @SubmittedAt IS NULL OR @ResolvedAt IS NULL
        RETURN NULL;

    RETURN DATEDIFF(DAY, CONVERT(DATE, @SubmittedAt), CONVERT(DATE, @ResolvedAt));
END;
GO

CREATE OR ALTER FUNCTION dbo.fn_IsOverdue
(
    @SubmittedAt DATETIME,
    @Status VARCHAR(20),
    @OverdueDays INT
)
RETURNS BIT
AS
BEGIN
    RETURN CONVERT(BIT, CASE
        WHEN @SubmittedAt IS NOT NULL
         AND @OverdueDays > 0
         AND @Status IN ('Pending', 'In Progress')
         AND DATEDIFF(DAY, CONVERT(DATE, @SubmittedAt), CONVERT(DATE, SYSDATETIME())) >= @OverdueDays
        THEN 1 ELSE 0 END);
END;
GO

CREATE OR ALTER FUNCTION dbo.fn_StaffWorkload
(
    @StaffId INT
)
RETURNS @Workload TABLE
(
    staff_id INT,
    full_name VARCHAR(100),
    designation VARCHAR(80),
    dept_id INT,
    dept_name VARCHAR(100),
    active_cases INT,
    total_assigned INT,
    pending_count INT,
    resolved_count INT,
    rejected_count INT
)
AS
BEGIN
    INSERT INTO @Workload
    SELECT
        s.staff_id,
        s.full_name,
        s.designation,
        s.dept_id,
        d.dept_name,
        COUNT(CASE WHEN c.status = 'In Progress' THEN 1 END),
        COUNT(c.complaint_id),
        COUNT(CASE WHEN c.status = 'Pending' THEN 1 END),
        COUNT(CASE WHEN c.status = 'Resolved' THEN 1 END),
        COUNT(CASE WHEN c.status = 'Rejected' THEN 1 END)
    FROM dbo.Staff AS s
    INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
    LEFT JOIN dbo.Complaint AS c ON c.staff_id = s.staff_id
    WHERE @StaffId IS NULL OR s.staff_id = @StaffId
    GROUP BY s.staff_id, s.full_name, s.designation, s.dept_id, d.dept_name;

    RETURN;
END;
GO

CREATE OR ALTER FUNCTION dbo.fn_ComplaintsByDept
(
    @DeptId INT
)
RETURNS TABLE
AS
RETURN
(
    SELECT
        c.complaint_id,
        c.citizen_id,
        c.dept_id,
        d.dept_name,
        c.location_id,
        c.staff_id,
        c.title,
        c.category,
        c.priority,
        c.status,
        c.submitted_at,
        c.resolved_at
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
    WHERE @DeptId IS NULL OR c.dept_id = @DeptId
);
GO

/* VIEWS */
CREATE OR ALTER VIEW dbo.vw_PendingComplaints
AS
    SELECT
        c.complaint_id, c.citizen_id, c.dept_id, d.dept_name,
        c.location_id, l.area_name, l.city, l.district, l.pincode,
        c.staff_id, s.full_name AS assigned_staff,
        c.title, c.description, c.category, c.priority, c.status, c.submitted_at
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
    INNER JOIN dbo.Location AS l ON l.location_id = c.location_id
    LEFT JOIN dbo.Staff AS s ON s.staff_id = c.staff_id
    WHERE c.status = 'Pending';
GO

CREATE OR ALTER VIEW dbo.vw_DepartmentComplaintReport
AS
    SELECT
        d.dept_id,
        d.dept_name,
        d.category,
        COUNT(c.complaint_id) AS complaint_count,
        SUM(CASE WHEN c.status = 'Pending' THEN 1 ELSE 0 END) AS pending_count,
        SUM(CASE WHEN c.status = 'In Progress' THEN 1 ELSE 0 END) AS in_progress_count,
        SUM(CASE WHEN c.status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_count,
        SUM(CASE WHEN c.status = 'Rejected' THEN 1 ELSE 0 END) AS rejected_count,
        AVG(CASE WHEN c.status = 'Resolved'
                 THEN CONVERT(DECIMAL(10,2), dbo.fn_ResolutionDays(c.submitted_at, c.resolved_at)) END)
            AS average_resolution_days
    FROM dbo.Department AS d
    LEFT JOIN dbo.Complaint AS c ON c.dept_id = d.dept_id
    WHERE d.is_active = 1
    GROUP BY d.dept_id, d.dept_name, d.category;
GO

CREATE OR ALTER VIEW dbo.vw_StaffWorkload
AS
    SELECT
        w.staff_id, w.full_name, w.designation, s.email,
        w.dept_id, w.dept_name, w.active_cases,
        s.active_cases AS stored_active_cases,
        w.total_assigned, w.pending_count, w.resolved_count, w.rejected_count,
        a.is_active
    FROM dbo.fn_StaffWorkload(NULL) AS w
    INNER JOIN dbo.Staff AS s ON s.staff_id = w.staff_id
    LEFT JOIN dbo.Auth_Account AS a ON a.staff_id = w.staff_id;
GO

CREATE OR ALTER VIEW dbo.vw_ComplaintDetails
AS
    SELECT
        c.complaint_id, c.citizen_id,
        cit.full_name AS citizen_name, cit.email AS citizen_email,
        c.dept_id, d.dept_name AS department,
        c.location_id, l.area_name, l.city, l.district, l.pincode,
        c.staff_id, s.full_name AS assigned_staff,
        c.title, c.description, c.category, c.priority, c.status,
        c.submitted_at, c.resolved_at
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Citizen AS cit ON cit.citizen_id = c.citizen_id
    INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
    INNER JOIN dbo.Location AS l ON l.location_id = c.location_id
    LEFT JOIN dbo.Staff AS s ON s.staff_id = c.staff_id;
GO

/* STORED PROCEDURES */
CREATE OR ALTER PROCEDURE dbo.sp_AssignComplaint
    @ComplaintId INT,
    @StaffId INT,
    @AdminName NVARCHAR(100)
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE
        @OldStaffId INT,
        @OldStatus VARCHAR(20),
        @ComplaintDeptId INT,
        @StaffDeptId INT,
        @StaffName VARCHAR(100),
        @StaffAccountActive BIT,
        @ActiveCases INT,
        @HistoryRemarks NVARCHAR(2000);

    BEGIN TRY
        BEGIN TRANSACTION;

        SELECT
            @OldStaffId = staff_id,
            @OldStatus = status,
            @ComplaintDeptId = dept_id
        FROM dbo.Complaint WITH (UPDLOCK, HOLDLOCK)
        WHERE complaint_id = @ComplaintId;

        IF @OldStatus IS NULL
            THROW 51001, 'Complaint does not exist.', 1;

        IF @OldStatus NOT IN ('Pending', 'In Progress')
            THROW 51002, 'Only pending or in-progress complaints can be assigned.', 1;

        SELECT
            @StaffDeptId = s.dept_id,
            @StaffName = COALESCE(s.full_name, CONCAT('Staff #', s.staff_id)),
            @StaffAccountActive = a.is_active
        FROM dbo.Staff AS s WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN dbo.Auth_Account AS a
            ON a.staff_id = s.staff_id
           AND a.account_type = 'Staff'
           AND a.role_name = 'Staff'
        WHERE s.staff_id = @StaffId;

        IF @StaffName IS NULL
            THROW 51003, 'Staff member does not exist.', 1;
        IF ISNULL(@StaffAccountActive, 0) <> 1
            THROW 51034, 'Complaint assignments require an active Staff account.', 1;

        IF @StaffDeptId <> @ComplaintDeptId
            THROW 51004, 'Staff member must belong to the complaint department.', 1;

        IF NULLIF(LTRIM(RTRIM(@AdminName)), N'') IS NULL
            THROW 51006, 'Administrator name is required for complaint assignment.', 1;
        IF LEN(@AdminName + N'#') - 1 > 50
           OR DATALENGTH(CONVERT(VARCHAR(MAX), @AdminName)) > 50
            THROW 51007, 'Administrator name must be 50 characters or fewer.', 1;

        IF @OldStaffId = @StaffId AND @OldStatus = 'In Progress'
        BEGIN
            COMMIT TRANSACTION;
            SELECT @StaffId AS staff_id, @StaffName AS staff_name;
            RETURN;
        END;

        SELECT @ActiveCases = COUNT(*)
        FROM dbo.Complaint
        WHERE staff_id = @StaffId
          AND status = 'In Progress'
          AND complaint_id <> @ComplaintId;

        IF @ActiveCases >= 5
            THROW 51005, 'Staff member has reached the five-complaint capacity.', 1;

        SET @HistoryRemarks = CONCAT(N'Assigned to ', @StaffName,
                                     N' by administrator ', @AdminName, N'.');

        EXEC sys.sp_set_session_context
            @key = N'CityWatchHistoryRemarks', @value = @HistoryRemarks, @read_only = 0;
        EXEC sys.sp_set_session_context
            @key = N'CityWatchAuditActor', @value = @AdminName, @read_only = 0;

        UPDATE dbo.Complaint
        SET staff_id = @StaffId, status = 'In Progress'
        WHERE complaint_id = @ComplaintId;

        INSERT INTO dbo.Audit_Log
            (operation_type, table_name, record_id, action_details, action_by)
        VALUES
            ('UPDATE', 'Complaint', @ComplaintId,
             LEFT(CONCAT('Assigned from staff #',
                 COALESCE(CONVERT(VARCHAR(12), @OldStaffId), 'unassigned'),
                 ' to ', @StaffName, ' by administrator.'), 1000),
             @AdminName);

        UPDATE s
        SET active_cases = counts.active_cases
        FROM dbo.Staff AS s
        CROSS APPLY
        (
            SELECT COUNT(*) AS active_cases
            FROM dbo.Complaint AS c
            WHERE c.staff_id = s.staff_id AND c.status = 'In Progress'
        ) AS counts
        WHERE s.staff_id IN (@OldStaffId, @StaffId);

        EXEC sys.sp_set_session_context @key = N'CityWatchHistoryRemarks', @value = NULL;
        EXEC sys.sp_set_session_context @key = N'CityWatchAuditActor', @value = NULL;

        COMMIT TRANSACTION;
        SELECT @StaffId AS staff_id, @StaffName AS staff_name;
    END TRY
    BEGIN CATCH
        EXEC sys.sp_set_session_context @key = N'CityWatchHistoryRemarks', @value = NULL;
        EXEC sys.sp_set_session_context @key = N'CityWatchAuditActor', @value = NULL;
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH;
END;
GO

/*
    FastAPI authorizes Staff/Admin using the signed application session; the
    application uses a shared SQL login, so SQL Server cannot identify users.
    Staff requests pass their staff_id. NULL is reserved for backend-authorized
    administrator requests.
*/
CREATE OR ALTER PROCEDURE dbo.sp_UpdateComplaintStatus
    @ComplaintId INT,
    @StaffId INT = NULL,
    @NewStatus VARCHAR(20),
    @Remarks NVARCHAR(2000),
    @ActorName NVARCHAR(100) = NULL
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE
        @OldStatus VARCHAR(20),
        @AssignedStaffId INT,
        @ComplaintDeptId INT,
        @AssignedStaffActive BIT,
        @ActiveCases INT,
        @IsReopen BIT = 0,
        @AuditActor NVARCHAR(100);

    IF @NewStatus NOT IN ('Pending', 'In Progress', 'Resolved', 'Rejected')
        THROW 51010, 'Invalid complaint status.', 1;
    IF NULLIF(LTRIM(RTRIM(@Remarks)), N'') IS NULL
        THROW 51011, 'Remarks are required for a status update.', 1;
    IF @ActorName IS NOT NULL
       AND
       (
           LEN(@ActorName + N'#') - 1 > 50
           OR DATALENGTH(CONVERT(VARCHAR(MAX), @ActorName)) > 50
       )
        THROW 51018, 'Actor name must be 50 characters or fewer.', 1;

    BEGIN TRY
        BEGIN TRANSACTION;

        SELECT
            @OldStatus = status,
            @AssignedStaffId = staff_id,
            @ComplaintDeptId = dept_id
        FROM dbo.Complaint WITH (UPDLOCK, HOLDLOCK)
        WHERE complaint_id = @ComplaintId;

        IF @OldStatus IS NULL
            THROW 51013, 'Complaint does not exist.', 1;
        IF @StaffId IS NOT NULL
           AND (@AssignedStaffId IS NULL OR @AssignedStaffId <> @StaffId)
            THROW 51014, 'Complaint is not assigned to this staff member.', 1;
        IF @StaffId IS NOT NULL
           AND NOT EXISTS
           (
               SELECT 1
               FROM dbo.Staff AS s
               WHERE s.staff_id = @StaffId
                 AND s.dept_id = @ComplaintDeptId
           )
            THROW 51038, 'Staff may only update complaints in their own department.', 1;
        IF @OldStatus = @NewStatus
            THROW 51015, 'Complaint already has the requested status.', 1;

        IF @OldStatus IN ('Resolved', 'Rejected') AND @NewStatus NOT IN ('Resolved', 'Rejected')
        BEGIN
            IF @StaffId IS NOT NULL
                THROW 51016, 'Only an application-authorized administrator can reopen a closed complaint.', 1;
            SET @IsReopen = 1;
        END
        ELSE IF NOT
        (
            (@OldStatus = 'Pending' AND @NewStatus IN ('In Progress', 'Rejected'))
            OR (@OldStatus = 'In Progress' AND @NewStatus IN ('Resolved', 'Rejected'))
        )
            THROW 51017, 'The requested complaint status transition is not allowed.', 1;

        IF @NewStatus = 'In Progress' AND @OldStatus <> 'In Progress'
        BEGIN
            IF @AssignedStaffId IS NULL
                THROW 51035, 'Assign the complaint to an active staff member before starting work.', 1;

            SELECT @AssignedStaffActive = a.is_active
            FROM dbo.Staff AS s WITH (UPDLOCK, HOLDLOCK)
            LEFT JOIN dbo.Auth_Account AS a
                ON a.staff_id = s.staff_id
               AND a.account_type = 'Staff'
               AND a.role_name = 'Staff'
            WHERE s.staff_id = @AssignedStaffId;

            IF ISNULL(@AssignedStaffActive, 0) <> 1
                THROW 51036, 'Starting work requires an active Staff account assignment.', 1;

            SELECT @ActiveCases = COUNT(*)
            FROM dbo.Complaint WITH (UPDLOCK, HOLDLOCK)
            WHERE staff_id = @AssignedStaffId
              AND status = 'In Progress'
              AND complaint_id <> @ComplaintId;

            IF @ActiveCases >= 5
                THROW 51037, 'The assigned staff member has reached the five-complaint capacity.', 1;
        END;

        SET @AuditActor = COALESCE(@ActorName,
            CASE WHEN @StaffId IS NULL THEN N'Admin'
                 ELSE CONCAT(N'Staff #', @StaffId) END);

        EXEC sys.sp_set_session_context
            @key = N'CityWatchHistoryRemarks', @value = @Remarks, @read_only = 0;
        EXEC sys.sp_set_session_context
            @key = N'CityWatchAuditActor', @value = @AuditActor, @read_only = 0;

        UPDATE dbo.Complaint
        SET status = @NewStatus
        WHERE complaint_id = @ComplaintId;

        UPDATE s
        SET active_cases = counts.active_cases
        FROM dbo.Staff AS s
        CROSS APPLY
        (
            SELECT COUNT(*) AS active_cases
            FROM dbo.Complaint AS c
            WHERE c.staff_id = s.staff_id AND c.status = 'In Progress'
        ) AS counts
        WHERE s.staff_id = @AssignedStaffId;

        EXEC sys.sp_set_session_context @key = N'CityWatchHistoryRemarks', @value = NULL;
        EXEC sys.sp_set_session_context @key = N'CityWatchAuditActor', @value = NULL;

        COMMIT TRANSACTION;
        SELECT @ComplaintId AS complaint_id,
               @OldStatus AS old_status,
               @NewStatus AS new_status,
               @IsReopen AS reopened;
    END TRY
    BEGIN CATCH
        EXEC sys.sp_set_session_context @key = N'CityWatchHistoryRemarks', @value = NULL;
        EXEC sys.sp_set_session_context @key = N'CityWatchAuditActor', @value = NULL;
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE dbo.sp_ResolveComplaint
    @ComplaintId INT,
    @StaffId INT,
    @Remarks NVARCHAR(2000),
    @ResultMessage NVARCHAR(200) OUTPUT
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;

    BEGIN TRY
        EXEC dbo.sp_UpdateComplaintStatus
            @ComplaintId = @ComplaintId,
            @NewStatus = 'Resolved',
            @Remarks = @Remarks,
            @StaffId = @StaffId,
            @ActorName = NULL;

        SET @ResultMessage = N'Complaint resolved successfully.';
    END TRY
    BEGIN CATCH
        SET @ResultMessage = LEFT(ERROR_MESSAGE(), 200);
        THROW;
    END CATCH;
END;
GO

CREATE OR ALTER PROCEDURE dbo.sp_DeptReport
    @DeptId INT = NULL
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    SELECT dept_id, dept_name, category, complaint_count,
           pending_count, in_progress_count, resolved_count,
           rejected_count, average_resolution_days
    FROM dbo.vw_DepartmentComplaintReport
    WHERE (@DeptId IS NULL OR dept_id = @DeptId)
    ORDER BY dept_name;
END;
GO

CREATE OR ALTER PROCEDURE dbo.sp_EscalateOverdue
    @OverdueDays INT = 7,
    @BatchSize INT = 500
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @OverdueDays < 1 OR @OverdueDays > 3650
        THROW 51020, 'OverdueDays must be between 1 and 3650.', 1;
    IF @BatchSize < 1 OR @BatchSize > 10000
        THROW 51021, 'BatchSize must be between 1 and 10000.', 1;

    DECLARE @Today DATE = CONVERT(DATE, SYSDATETIME());
    DECLARE @OverdueBefore DATETIME = DATEADD(DAY, 1 - @OverdueDays, CONVERT(DATETIME, @Today));
    DECLARE @Escalated TABLE
    (
        complaint_id INT NOT NULL,
        old_priority VARCHAR(10) NOT NULL,
        new_priority VARCHAR(10) NOT NULL
    );

    BEGIN TRY
        BEGIN TRANSACTION;

        ;WITH overdue AS
        (
            SELECT TOP (@BatchSize) c.complaint_id
            FROM dbo.Complaint AS c WITH (UPDLOCK, READPAST, ROWLOCK)
            WHERE c.status IN ('Pending', 'In Progress')
              AND c.submitted_at < @OverdueBefore
              AND c.priority IN ('Low', 'Medium')
              AND dbo.fn_IsOverdue(c.submitted_at, c.status, @OverdueDays) = 1
            ORDER BY c.submitted_at, c.complaint_id
        )
        UPDATE c
        SET priority = CASE c.priority
            WHEN 'Low' THEN 'Medium'
            WHEN 'Medium' THEN 'High'
            ELSE c.priority
        END
        OUTPUT inserted.complaint_id, deleted.priority, inserted.priority
        INTO @Escalated (complaint_id, old_priority, new_priority)
        FROM dbo.Complaint AS c
        INNER JOIN overdue AS o ON o.complaint_id = c.complaint_id;

        INSERT INTO dbo.Audit_Log
            (operation_type, table_name, record_id, action_details, action_by)
        SELECT
            'UPDATE', 'Complaint', complaint_id,
            LEFT(CONCAT('Overdue priority escalated from ', old_priority,
                        ' to ', new_priority, '.'), 1000),
            'Manual Run'
        FROM @Escalated;

        COMMIT TRANSACTION;
        SELECT COUNT(*) AS escalated_count FROM @Escalated;
    END TRY
    BEGIN CATCH
        IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH;
END;
GO

/* TRIGGERS */
CREATE OR ALTER TRIGGER dbo.TR_Complaint_StatusAudit
ON dbo.Complaint
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @AuditActor NVARCHAR(4000) =
        TRY_CONVERT(NVARCHAR(4000), SESSION_CONTEXT(N'CityWatchAuditActor'));

    IF @AuditActor IS NOT NULL
       AND
       (
           LEN(@AuditActor + N'#') - 1 > 50
           OR DATALENGTH(CONVERT(VARCHAR(MAX), @AuditActor)) > 50
       )
       AND EXISTS
       (
           SELECT 1
           FROM inserted AS i
           INNER JOIN deleted AS d ON d.complaint_id = i.complaint_id
           WHERE i.status <> d.status
       )
        THROW 51030, 'Audit actor name must be 50 characters or fewer.', 1;

    INSERT INTO dbo.Complaint_History
        (complaint_id, staff_id, old_status, new_status, remarks)
    SELECT
        i.complaint_id,
        i.staff_id,
        d.status,
        i.status,
        LEFT(COALESCE(
            TRY_CONVERT(NVARCHAR(2000), SESSION_CONTEXT(N'CityWatchHistoryRemarks')),
            CONCAT(N'Status changed to ', i.status, N'.')
        ), 2000)
    FROM inserted AS i
    INNER JOIN deleted AS d ON d.complaint_id = i.complaint_id
    WHERE i.status <> d.status;

    INSERT INTO dbo.Audit_Log
        (operation_type, table_name, record_id, action_details, action_by)
    SELECT
        'UPDATE',
        'Complaint',
        i.complaint_id,
        LEFT(CONCAT(
            'Status changed from ', d.status, ' to ', i.status, '. ',
            COALESCE(TRY_CONVERT(NVARCHAR(900), SESSION_CONTEXT(N'CityWatchHistoryRemarks')), N'')
        ), 1000),
        LEFT(COALESCE(
            @AuditActor,
            N'SQL trigger'
        ), 50)
    FROM inserted AS i
    INNER JOIN deleted AS d ON d.complaint_id = i.complaint_id
    WHERE i.status <> d.status;
END;
GO

CREATE OR ALTER TRIGGER dbo.TR_Complaint_ResolvedAt
ON dbo.Complaint
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE c
    SET resolved_at = CASE
        WHEN i.status = 'Resolved' AND d.status <> 'Resolved' THEN GETDATE()
        WHEN i.status <> 'Resolved' AND d.status = 'Resolved' THEN NULL
        ELSE d.resolved_at
    END
    FROM dbo.Complaint AS c
    INNER JOIN inserted AS i ON i.complaint_id = c.complaint_id
    INNER JOIN deleted AS d ON d.complaint_id = i.complaint_id
    WHERE i.status <> d.status;
END;
GO

CREATE OR ALTER TRIGGER dbo.TR_Staff_DepartmentCapacity
ON dbo.Staff
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS
    (
        SELECT 1
        FROM inserted AS i
        LEFT JOIN deleted AS d ON d.staff_id = i.staff_id
        WHERE d.staff_id IS NULL OR d.dept_id <> i.dept_id
    )
        RETURN;

    DECLARE @LockedDepartments INT;
    SELECT @LockedDepartments = COUNT(*)
    FROM dbo.Department AS d WITH (UPDLOCK, HOLDLOCK)
    INNER JOIN inserted AS i ON i.dept_id = d.dept_id;

    IF EXISTS
    (
        SELECT 1
        FROM inserted AS i
        INNER JOIN dbo.Department AS d ON d.dept_id = i.dept_id
        WHERE d.is_active <> 1
    )
        THROW 51072, 'Staff must belong to an active department.', 1;

    IF EXISTS
    (
        SELECT s.dept_id
        FROM dbo.Staff AS s
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE a.account_type = 'Staff'
          AND a.role_name = 'Staff'
          AND a.is_active = 1
        GROUP BY s.dept_id
        HAVING COUNT(*) > 2
    )
        THROW 51073, 'A department cannot have more than two active Staff accounts.', 1;
END;
GO

CREATE OR ALTER TRIGGER dbo.TR_Auth_Account_StaffCapacity
ON dbo.Auth_Account
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT EXISTS
    (
        SELECT 1
        FROM inserted
        WHERE account_type = 'Staff'
          AND role_name = 'Staff'
          AND is_active = 1
    )
        RETURN;

    DECLARE @LockedDepartments INT;
    SELECT @LockedDepartments = COUNT(*)
    FROM dbo.Department AS d WITH (UPDLOCK, HOLDLOCK)
    INNER JOIN dbo.Staff AS s ON s.dept_id = d.dept_id
    INNER JOIN inserted AS i ON i.staff_id = s.staff_id
    WHERE i.account_type = 'Staff'
      AND i.role_name = 'Staff'
      AND i.is_active = 1;

    IF EXISTS
    (
        SELECT 1
        FROM dbo.Staff AS s
        INNER JOIN dbo.Department AS d ON d.dept_id = s.dept_id
        INNER JOIN inserted AS i ON i.staff_id = s.staff_id
        WHERE i.account_type = 'Staff'
          AND i.role_name = 'Staff'
          AND i.is_active = 1
          AND d.is_active <> 1
    )
        THROW 51072, 'Staff accounts must belong to an active department.', 1;

    IF EXISTS
    (
        SELECT s.dept_id
        FROM dbo.Staff AS s
        INNER JOIN dbo.Auth_Account AS a ON a.staff_id = s.staff_id
        WHERE a.account_type = 'Staff'
          AND a.role_name = 'Staff'
          AND a.is_active = 1
        GROUP BY s.dept_id
        HAVING COUNT(*) > 2
    )
        THROW 51073, 'A department cannot have more than two active Staff accounts.', 1;
END;
GO

CREATE OR ALTER TRIGGER dbo.TR_Department_ApprovedList
ON dbo.Department
AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;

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
        THROW 51074, 'CityWatch must retain exactly the five approved active departments.', 1;
END;
GO

/* INDEX */
IF NOT EXISTS
(
    SELECT 1 FROM sys.indexes
    WHERE object_id = OBJECT_ID('dbo.Complaint')
      AND name = 'IX_Complaint_Status_SubmittedAt_P2'
)
BEGIN
    CREATE NONCLUSTERED INDEX IX_Complaint_Status_SubmittedAt_P2
        ON dbo.Complaint(status, submitted_at, complaint_id);
END;
GO

/* DATABASE ROLES AND PERMISSIONS */
IF DATABASE_PRINCIPAL_ID('CityWatch_Admin') IS NULL
    CREATE ROLE CityWatch_Admin AUTHORIZATION dbo;
IF DATABASE_PRINCIPAL_ID('CityWatch_Staff') IS NULL
    CREATE ROLE CityWatch_Staff AUTHORIZATION dbo;
IF DATABASE_PRINCIPAL_ID('CityWatch_Citizen') IS NULL
    CREATE ROLE CityWatch_Citizen AUTHORIZATION dbo;
IF DATABASE_PRINCIPAL_ID('CityWatch_Application') IS NULL
    CREATE ROLE CityWatch_Application AUTHORIZATION dbo;
GO

/*
    The web backend uses one shared SQL identity. This role grants the
    repository's required access; it does not identify a Citizen, Staff, or
    Admin. FastAPI remains responsible for per-user role and ownership checks.
    Add the approved application database principal to this role separately;
    this script deliberately does not create or map a SQL login/user.
*/
GRANT SELECT ON OBJECT::dbo.Citizen TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Location TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Department TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Staff TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Complaint TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Complaint_History TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Complaint_Attachment TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Feedback TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Audit_Log TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Auth_Account TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.Auth_Session TO CityWatch_Application;

GRANT INSERT ON OBJECT::dbo.Audit_Log TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Citizen TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Location TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Department TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Staff TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Auth_Account TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Complaint TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Complaint_History TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Complaint_Attachment TO CityWatch_Application;
GRANT INSERT ON OBJECT::dbo.Feedback TO CityWatch_Application;
GRANT UPDATE ON OBJECT::dbo.Auth_Account TO CityWatch_Application;

GRANT SELECT ON OBJECT::dbo.vw_PendingComplaints TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.vw_DepartmentComplaintReport TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.vw_StaffWorkload TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.vw_ComplaintDetails TO CityWatch_Application;
GRANT EXECUTE ON OBJECT::dbo.sp_AssignComplaint TO CityWatch_Application;
GRANT EXECUTE ON OBJECT::dbo.sp_UpdateComplaintStatus TO CityWatch_Application;
GRANT EXECUTE ON OBJECT::dbo.sp_ResolveComplaint TO CityWatch_Application;
GRANT EXECUTE ON OBJECT::dbo.sp_DeptReport TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.fn_StaffWorkload TO CityWatch_Application;
GRANT SELECT ON OBJECT::dbo.fn_ComplaintsByDept TO CityWatch_Application;

GRANT SELECT ON OBJECT::dbo.vw_PendingComplaints TO CityWatch_Staff;
GRANT SELECT ON OBJECT::dbo.vw_ComplaintDetails TO CityWatch_Staff;
GRANT SELECT ON OBJECT::dbo.vw_StaffWorkload TO CityWatch_Staff;
GRANT EXECUTE ON OBJECT::dbo.sp_UpdateComplaintStatus TO CityWatch_Staff;
GRANT EXECUTE ON OBJECT::dbo.sp_ResolveComplaint TO CityWatch_Staff;
GRANT SELECT ON OBJECT::dbo.fn_StaffWorkload TO CityWatch_Staff;
GRANT SELECT ON OBJECT::dbo.fn_ComplaintsByDept TO CityWatch_Staff;

GRANT SELECT ON OBJECT::dbo.vw_PendingComplaints TO CityWatch_Admin;
GRANT SELECT ON OBJECT::dbo.vw_DepartmentComplaintReport TO CityWatch_Admin;
GRANT SELECT ON OBJECT::dbo.vw_StaffWorkload TO CityWatch_Admin;
GRANT SELECT ON OBJECT::dbo.vw_ComplaintDetails TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.sp_AssignComplaint TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.sp_UpdateComplaintStatus TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.sp_ResolveComplaint TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.sp_DeptReport TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.sp_EscalateOverdue TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.fn_ResolutionDays TO CityWatch_Admin;
GRANT EXECUTE ON OBJECT::dbo.fn_IsOverdue TO CityWatch_Admin;
GRANT SELECT ON OBJECT::dbo.fn_StaffWorkload TO CityWatch_Admin;
GRANT SELECT ON OBJECT::dbo.fn_ComplaintsByDept TO CityWatch_Admin;
GO

/*
    CityWatch_Citizen intentionally receives no direct table/view grants.
    The current app uses a shared SQL connection and enforces citizen ownership
    in the application layer. Do not grant broad complaint SELECT permissions.
*/

PRINT 'CityWatch P2 database objects created or updated. SQL Server Agent was not used.';
GO

/* POST-DEPLOYMENT VERIFICATION */
DECLARE @MissingFeatureObject NVARCHAR(256);

SELECT TOP (1)
    @MissingFeatureObject = expected.object_name
FROM
(
    VALUES
        (N'dbo.fn_ResolutionDays', 'FN'),
        (N'dbo.fn_IsOverdue', 'FN'),
        (N'dbo.fn_StaffWorkload', 'TF'),
        (N'dbo.fn_ComplaintsByDept', 'IF'),
        (N'dbo.vw_PendingComplaints', 'V'),
        (N'dbo.vw_DepartmentComplaintReport', 'V'),
        (N'dbo.vw_StaffWorkload', 'V'),
        (N'dbo.vw_ComplaintDetails', 'V'),
        (N'dbo.sp_AssignComplaint', 'P'),
        (N'dbo.sp_UpdateComplaintStatus', 'P'),
        (N'dbo.sp_ResolveComplaint', 'P'),
        (N'dbo.sp_DeptReport', 'P'),
        (N'dbo.sp_EscalateOverdue', 'P'),
        (N'dbo.TR_Complaint_StatusAudit', 'TR'),
        (N'dbo.TR_Complaint_ResolvedAt', 'TR'),
        (N'dbo.TR_Staff_DepartmentCapacity', 'TR'),
        (N'dbo.TR_Auth_Account_StaffCapacity', 'TR'),
        (N'dbo.TR_Department_ApprovedList', 'TR')
) AS expected(object_name, object_type)
WHERE OBJECT_ID(expected.object_name, expected.object_type) IS NULL
ORDER BY expected.object_name;

IF @MissingFeatureObject IS NOT NULL
BEGIN
    DECLARE @MissingObjectError NVARCHAR(2048) =
        CONCAT(N'Deployment verification failed; missing object: ',
               @MissingFeatureObject, N'.');
    THROW 51041, @MissingObjectError, 1;
END;

IF DATABASE_PRINCIPAL_ID(N'CityWatch_Admin') IS NULL
   OR DATABASE_PRINCIPAL_ID(N'CityWatch_Staff') IS NULL
   OR DATABASE_PRINCIPAL_ID(N'CityWatch_Citizen') IS NULL
   OR DATABASE_PRINCIPAL_ID(N'CityWatch_Application') IS NULL
    THROW 51042, 'Deployment verification failed; a CityWatch database role is missing.', 1;

DECLARE @MissingRequiredIndex SYSNAME;

SELECT TOP (1)
    @MissingRequiredIndex = expected.index_name
FROM
(
    VALUES
        (N'dbo.Staff', N'UX_Staff_email'),
        (N'dbo.Department', N'UX_Department_Category'),
        (N'dbo.Auth_Account', N'UX_Auth_Account_citizen'),
        (N'dbo.Auth_Account', N'UX_Auth_Account_staff'),
        (N'dbo.Auth_Session', N'UX_Auth_Session_token_hash'),
        (N'dbo.Auth_Session', N'IX_Auth_Session_active'),
        (N'dbo.Complaint', N'IX_Complaint_Status_SubmittedAt_P2')
) AS expected(table_name, index_name)
LEFT JOIN sys.indexes AS i
    ON i.object_id = OBJECT_ID(expected.table_name)
   AND i.name = expected.index_name
   AND i.is_disabled = 0
WHERE i.index_id IS NULL
ORDER BY expected.index_name;

IF @MissingRequiredIndex IS NOT NULL
BEGIN
    DECLARE @MissingIndexError NVARCHAR(2048) =
        CONCAT(N'Deployment verification failed; required index is missing: ',
               @MissingRequiredIndex, N'.');
    THROW 51044, @MissingIndexError, 1;
END;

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
    THROW 51045, 'Deployment verification failed; the five approved departments are not present.', 1;

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes AS i
    WHERE i.object_id = OBJECT_ID(N'dbo.Complaint')
      AND i.name = N'IX_Complaint_Status_SubmittedAt_P2'
      AND i.type = 2
      AND i.is_disabled = 0
      AND (SELECT COUNT(*) FROM sys.index_columns AS ic
           WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id) = 3
      AND COL_NAME(i.object_id, (SELECT column_id FROM sys.index_columns
          WHERE object_id = i.object_id AND index_id = i.index_id AND index_column_id = 1)) = N'status'
      AND COL_NAME(i.object_id, (SELECT column_id FROM sys.index_columns
          WHERE object_id = i.object_id AND index_id = i.index_id AND index_column_id = 2)) = N'submitted_at'
      AND COL_NAME(i.object_id, (SELECT column_id FROM sys.index_columns
          WHERE object_id = i.object_id AND index_id = i.index_id AND index_column_id = 3)) = N'complaint_id'
)
    THROW 51043, 'Deployment verification failed; complaint workflow index is missing or incompatible.', 1;

SELECT
    s.name AS schema_name,
    o.name AS object_name,
    o.type_desc
FROM sys.objects AS o
INNER JOIN sys.schemas AS s ON s.schema_id = o.schema_id
WHERE o.name IN
(
    N'fn_ResolutionDays', N'fn_IsOverdue', N'fn_StaffWorkload',
    N'fn_ComplaintsByDept', N'vw_PendingComplaints',
    N'vw_DepartmentComplaintReport', N'vw_StaffWorkload',
    N'vw_ComplaintDetails', N'sp_AssignComplaint',
    N'sp_UpdateComplaintStatus', N'sp_ResolveComplaint',
    N'sp_DeptReport', N'sp_EscalateOverdue',
    N'TR_Complaint_StatusAudit', N'TR_Complaint_ResolvedAt',
    N'TR_Staff_DepartmentCapacity', N'TR_Auth_Account_StaffCapacity',
    N'TR_Department_ApprovedList'
)
ORDER BY o.type_desc, o.name;

SELECT
    role_principal.name AS role_name,
    OBJECT_SCHEMA_NAME(permission.major_id) AS schema_name,
    OBJECT_NAME(permission.major_id) AS object_name,
    permission.permission_name,
    permission.state_desc
FROM sys.database_permissions AS permission
INNER JOIN sys.database_principals AS role_principal
    ON role_principal.principal_id = permission.grantee_principal_id
WHERE role_principal.name IN
    (N'CityWatch_Admin', N'CityWatch_Staff', N'CityWatch_Citizen',
     N'CityWatch_Application')
ORDER BY role_principal.name, schema_name, object_name, permission.permission_name;

PRINT 'CityWatch deployment verification completed successfully.';
GO


/*
 AUTHENTICATION SQL USED BY THE PYTHON BACKEND
 ------------------------------------------------
 The backend validates input and hashes passwords with bcrypt before these
 parameterized statements are executed through pyodbc. Never pass a raw password
 into SQL Server and never create an account with a plain-text password.

 Citizen sign-up (Python supplies @PasswordHash):
*/
-- DECLARE @CitizenId INT, @AccountId INT;
-- INSERT INTO dbo.Citizen (full_name, email, phone, address)
-- OUTPUT INSERTED.citizen_id
-- VALUES (@FullName, @Email, @Phone, @Address);
-- INSERT INTO dbo.Auth_Account (account_type, citizen_id, password_hash, role_name, is_active)
-- OUTPUT INSERTED.account_id
-- VALUES ('Citizen', @CitizenId, @PasswordHash, 'Citizen', 1);

-- Staff/Admin account provisioning (restricted admin workflow):
-- INSERT INTO dbo.Staff (dept_id, full_name, designation, email, phone)
-- OUTPUT INSERTED.staff_id
-- VALUES (@DepartmentId, @FullName, @Designation, @Email, @Phone);
-- INSERT INTO dbo.Auth_Account (account_type, staff_id, password_hash, role_name, is_active)
-- OUTPUT INSERTED.account_id
-- VALUES ('Staff', @StaffId, @PasswordHash, @RoleName, 1);
-- @RoleName is controlled by backend authorization; public staff sign-up cannot grant Admin.

-- Citizen login lookup:
-- SELECT TOP 1 a.account_id, a.password_hash, a.is_active,
--        c.citizen_id, c.full_name, c.email, c.phone, c.address
-- FROM dbo.Auth_Account AS a
-- INNER JOIN dbo.Citizen AS c ON c.citizen_id = a.citizen_id
-- WHERE c.email = @Email AND a.account_type = 'Citizen';
-- Backend verifies the submitted password against password_hash using bcrypt.

-- Staff/Admin login lookup:
-- SELECT TOP 1 a.account_id, a.password_hash, a.role_name, a.is_active,
--        s.staff_id, s.full_name, s.email, s.designation, s.active_cases,
--        d.dept_id, d.dept_name
-- FROM dbo.Auth_Account AS a
-- INNER JOIN dbo.Staff AS s ON s.staff_id = a.staff_id
-- LEFT JOIN dbo.Department AS d ON d.dept_id = s.dept_id
-- WHERE (s.staff_id = @StaffId OR LOWER(s.email) = LOWER(@Email))
--   AND a.account_type = 'Staff';

-- Audit log insert shape used by repositories:
-- INSERT INTO dbo.Audit_Log (table_name, operation_type, record_id, action_details, action_by)
-- VALUES (@TableName, @OperationType, @RecordId, @ActionDetails, @Actor);

-- Session table is available for token-hash persistence/revocation. The current
-- request lifecycle primarily uses signed cookies; live SQL session revocation
-- must not be assumed unless the backend session integration is enabled.
