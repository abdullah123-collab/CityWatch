/*
    Module 2 — ACID and transaction processing

    This example performs a temporary priority update and audit insert inside
    one transaction, displays the uncommitted changes, then rolls both back.
    Use an isolated CityWatch training database. Do not remove the ROLLBACK or
    substitute COMMIT when testing against any shared database.
*/
USE CityWatch;
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @ComplaintId INT =
(
    SELECT TOP (1) complaint_id
    FROM dbo.Complaint
    ORDER BY complaint_id
);

IF @ComplaintId IS NULL
    THROW 51100, 'Create a training complaint before running this example.', 1;

DECLARE @OriginalPriority VARCHAR(10);
DECLARE @TemporaryPriority VARCHAR(10);
DECLARE @AuditMarker VARCHAR(100) =
    CONCAT('Temporary ADBMS transaction demonstration ',
           CONVERT(VARCHAR(36), NEWID()));

SELECT @OriginalPriority = priority
FROM dbo.Complaint
WHERE complaint_id = @ComplaintId;

SET @TemporaryPriority =
    CASE WHEN @OriginalPriority = 'Critical' THEN 'Low' ELSE 'Critical' END;

BEGIN TRY
    BEGIN TRANSACTION;

    UPDATE dbo.Complaint
    SET priority = @TemporaryPriority
    WHERE complaint_id = @ComplaintId;

    INSERT INTO dbo.Audit_Log
        (operation_type, table_name, record_id, action_details, action_by)
    VALUES
        ('UPDATE', 'Complaint', @ComplaintId,
         @AuditMarker, 'ADBMS Demo');

    SELECT c.complaint_id, c.priority, a.action_by, a.action_details
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Audit_Log AS a
        ON a.record_id = c.complaint_id
       AND a.table_name = 'Complaint'
       AND a.action_details = @AuditMarker
    WHERE c.complaint_id = @ComplaintId;

    ROLLBACK TRANSACTION;

    SELECT
        @ComplaintId AS complaint_id,
        @OriginalPriority AS priority_after_rollback,
        CASE WHEN EXISTS
        (
            SELECT 1
            FROM dbo.Audit_Log
            WHERE record_id = @ComplaintId
              AND table_name = 'Complaint'
              AND action_details = @AuditMarker
        ) THEN 1 ELSE 0 END AS temporary_audit_row_remains;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO
