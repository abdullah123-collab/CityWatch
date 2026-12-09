/*
    Module 7 — Stored procedures
    Run after 02_Database_Features.sql in an approved training database.
    The default example is read-only. Mutating examples remain comments.
*/
USE CityWatch;
GO

SELECT
    SCHEMA_NAME(schema_id) AS schema_name,
    name AS procedure_name,
    create_date,
    modify_date
FROM sys.procedures
WHERE schema_id = SCHEMA_ID(N'dbo')
  AND name IN
  (
      N'sp_AssignComplaint',
      N'sp_UpdateComplaintStatus',
      N'sp_ResolveComplaint',
      N'sp_DeptReport',
      N'sp_EscalateOverdue'
  )
ORDER BY name;
GO

EXEC dbo.sp_DeptReport @DeptId = NULL;
GO

/*
    Mutating examples — review IDs and effects before deliberate execution.
    Assignment and status changes write complaint history and audit records.
    Overdue escalation is manual; do not schedule it with SQL Server Agent.

    EXEC dbo.sp_AssignComplaint
        @ComplaintId = <existing-complaint-id>,
        @StaffId = <active-staff-id>,
        @AdminName = N'Approved Admin';

    EXEC dbo.sp_UpdateComplaintStatus
        @ComplaintId = <existing-complaint-id>,
        @StaffId = <assigned-staff-id>,
        @NewStatus = 'In Progress',
        @Remarks = N'Work started',
        @ActorName = N'Assigned Staff';

    EXEC dbo.sp_EscalateOverdue @OverdueDays = 7, @BatchSize = 100;
*/
