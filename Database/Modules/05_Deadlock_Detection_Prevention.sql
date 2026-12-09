/*
    Module 5 — Deadlock detection and prevention

    Two-session deadlock demonstration (use an isolated training database):
    1. Use the query below to find two existing complaint IDs.
    2. Put those same IDs into both session blocks.
    3. Run Session 1, then start Session 2 within its 5-second wait.
    4. SQL Server selects a deadlock victim (error 1205); both blocks contain
       only reads and locks, so they do not change complaint data.
    In SSMS, inspect the system_health Extended Events session for the
    xml_deadlock_report event and its deadlock graph.
*/
USE CityWatch;
GO

SELECT TOP (2) complaint_id
FROM dbo.Complaint
ORDER BY complaint_id;
GO

/*
SESSION 1 — set both IDs from the query above
*/
DECLARE @FirstComplaintId INT = 1;
DECLARE @SecondComplaintId INT = 2;
SET DEADLOCK_PRIORITY LOW;
BEGIN TRANSACTION;

SELECT complaint_id
FROM dbo.Complaint WITH (UPDLOCK, ROWLOCK)
WHERE complaint_id = @FirstComplaintId;

WAITFOR DELAY '00:00:05';

SELECT complaint_id
FROM dbo.Complaint WITH (UPDLOCK, ROWLOCK)
WHERE complaint_id = @SecondComplaintId;

COMMIT TRANSACTION;
GO

/*
SESSION 2 — reverse the IDs from Session 1
*/
DECLARE @FirstComplaintId INT = 2;
DECLARE @SecondComplaintId INT = 1;
BEGIN TRANSACTION;

SELECT complaint_id
FROM dbo.Complaint WITH (UPDLOCK, ROWLOCK)
WHERE complaint_id = @FirstComplaintId;

WAITFOR DELAY '00:00:05';

SELECT complaint_id
FROM dbo.Complaint WITH (UPDLOCK, ROWLOCK)
WHERE complaint_id = @SecondComplaintId;

COMMIT TRANSACTION;
GO

/*
    Prevention: every workflow should acquire locks in the same order,
    such as ascending complaint_id, and keep transactions short. SQL Server
    deadlock priority changes victim selection; it does not prevent deadlocks.
*/
