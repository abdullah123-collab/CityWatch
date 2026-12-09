/*
    Module 3 — Concurrency and serializability

    Two-session exercise (use an isolated training database):
    1. Select an existing complaint_id and use the same value in both sessions.
    2. Run Session 1 first. Within its 15-second wait, run Session 2.
    3. Session 2's no-op update waits for the serializable reader to commit.
    Both transactions leave the complaint unchanged.
*/
USE CityWatch;
GO

/*
SESSION 1
*/
DECLARE @ComplaintId INT = 1; -- Replace with an existing complaint_id.
SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;
BEGIN TRANSACTION;

SELECT complaint_id, status, priority
FROM dbo.Complaint WITH (HOLDLOCK)
WHERE complaint_id = @ComplaintId;

WAITFOR DELAY '00:00:15';
COMMIT TRANSACTION;
GO

/*
SESSION 2 — run during Session 1's wait
*/
DECLARE @ComplaintId INT = 1; -- Use the same existing complaint_id.
BEGIN TRANSACTION;

UPDATE dbo.Complaint
SET priority = priority
WHERE complaint_id = @ComplaintId;

SELECT complaint_id, priority
FROM dbo.Complaint
WHERE complaint_id = @ComplaintId;

ROLLBACK TRANSACTION;
GO
