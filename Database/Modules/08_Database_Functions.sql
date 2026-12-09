/*
    Module 8 — Database functions
    Read-only function examples using CityWatch complaints and staff.
*/
USE CityWatch;
GO

SELECT
    complaint_id,
    status,
    submitted_at,
    resolved_at,
    dbo.fn_ResolutionDays(submitted_at, resolved_at) AS resolution_days,
    dbo.fn_IsOverdue(submitted_at, status, 7) AS is_overdue
FROM dbo.Complaint
ORDER BY submitted_at DESC;
GO

SELECT *
FROM dbo.fn_StaffWorkload(NULL)
ORDER BY dept_id, staff_id;
GO

SELECT *
FROM dbo.fn_ComplaintsByDept(NULL)
ORDER BY dept_id, submitted_at DESC;
GO
