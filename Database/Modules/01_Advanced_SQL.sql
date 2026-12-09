/*
    Module 1 — Advanced SQL
    Read-only examples using the CityWatch schema.
    Run after 01_Database_Schema.sql and 02_Database_Features.sql.
*/
USE CityWatch;
GO

;WITH RankedComplaints AS
(
    SELECT
        c.complaint_id,
        c.dept_id,
        d.dept_name,
        c.title,
        c.status,
        c.priority,
        c.submitted_at,
        ROW_NUMBER() OVER
        (
            PARTITION BY c.dept_id
            ORDER BY c.submitted_at DESC, c.complaint_id DESC
        ) AS department_row
    FROM dbo.Complaint AS c
    INNER JOIN dbo.Department AS d ON d.dept_id = c.dept_id
)
SELECT
    dept_name,
    complaint_id,
    title,
    status,
    priority,
    submitted_at
FROM RankedComplaints
WHERE department_row <= 3
ORDER BY dept_name, submitted_at DESC;
GO

SELECT
    d.dept_name,
    COUNT(*) AS complaint_count,
    SUM(CASE WHEN c.status = 'Pending' THEN 1 ELSE 0 END) AS pending_count,
    SUM(CASE WHEN c.status = 'In Progress' THEN 1 ELSE 0 END) AS in_progress_count,
    SUM(CASE WHEN c.status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_count,
    AVG(CASE WHEN c.resolved_at IS NOT NULL
             THEN CONVERT(DECIMAL(10, 2),
                  DATEDIFF(HOUR, c.submitted_at, c.resolved_at) / 24.0)
        END) AS average_resolution_days
FROM dbo.Department AS d
LEFT JOIN dbo.Complaint AS c ON c.dept_id = d.dept_id
GROUP BY d.dept_id, d.dept_name
ORDER BY complaint_count DESC, d.dept_name;
GO
