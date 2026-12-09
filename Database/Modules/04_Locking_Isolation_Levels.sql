/*
    Module 4 — Locking and isolation levels

    Dirty-read demonstration (use an isolated training database):
    1. Set @ComplaintId to an existing row in both sessions.
    2. Start Session 1. During its 15-second wait, run Session 2.
    3. NOLOCK may show the temporary priority; the later read shows the
       original value after Session 1 rolls back.
*/
USE CityWatch;
GO

/*
SESSION 1
*/
DECLARE @ComplaintId INT = 1; -- Replace with an existing complaint_id.
DECLARE @OriginalPriority VARCHAR(10);
DECLARE @TemporaryPriority VARCHAR(10);

SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    SELECT @OriginalPriority = priority
    FROM dbo.Complaint WITH (UPDLOCK, ROWLOCK)
    WHERE complaint_id = @ComplaintId;

    IF @OriginalPriority IS NULL
        THROW 51110, 'The selected complaint does not exist.', 1;

    SET @TemporaryPriority =
        CASE WHEN @OriginalPriority = 'Critical' THEN 'Low' ELSE 'Critical' END;

    UPDATE dbo.Complaint
    SET priority = @TemporaryPriority
    WHERE complaint_id = @ComplaintId;

    WAITFOR DELAY '00:00:15';
    ROLLBACK TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO

/*
SESSION 2 — run during Session 1's wait, then repeat after it finishes
*/
DECLARE @ComplaintId INT = 1; -- Use the same existing complaint_id.

SELECT complaint_id, priority AS possible_dirty_read
FROM dbo.Complaint WITH (NOLOCK)
WHERE complaint_id = @ComplaintId;

WAITFOR DELAY '00:00:16';

SELECT complaint_id, priority AS committed_value
FROM dbo.Complaint
WHERE complaint_id = @ComplaintId;
GO

/*
    Isolation-level comparison:
    READ UNCOMMITTED permits dirty reads; READ COMMITTED prevents them;
    REPEATABLE READ retains read locks until transaction end; SERIALIZABLE
    also protects qualifying key ranges against phantoms.
*/
