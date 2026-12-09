/*
 CityWatch - Clean database schema
 SQL Server / T-SQL

 Run this file first in SQL Server Management Studio.
 It creates the CityWatch database if it does not already exist.
 This is a fresh-install schema; do not run over an existing production database
 without a backup and a reviewed migration plan.
*/
IF DB_ID(N'CityWatch') IS NULL
BEGIN
    CREATE DATABASE CityWatch;
END;
GO
USE CityWatch;
GO

IF EXISTS (SELECT 1 FROM sys.tables WHERE is_ms_shipped = 0)
    THROW 51050, 'CityWatch already contains user tables. Use an approved migration instead of the fresh-install schema.', 1;
GO

CREATE TABLE dbo.Citizen (
    citizen_id    INT IDENTITY(1,1) PRIMARY KEY,
    full_name     VARCHAR(50) NOT NULL,
    email         VARCHAR(254) NOT NULL UNIQUE,
    phone         VARCHAR(11) NOT NULL,
    address       VARCHAR(255) NULL,
    registered_at DATETIME2(7) NOT NULL
        CONSTRAINT DF_Citizen_registered_at DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Citizen_phone CHECK (
        LEN(phone) = 11 AND phone LIKE '03%' AND phone NOT LIKE '%[^0-9]%'
    )
);
GO

CREATE TABLE dbo.Location (
    location_id INT IDENTITY(1,1) PRIMARY KEY,
    area_name   VARCHAR(50) NOT NULL,
    city        VARCHAR(30) NOT NULL,
    district    VARCHAR(30) NOT NULL,
    pincode     VARCHAR(10) NOT NULL
);
GO

CREATE TABLE dbo.Department (
    dept_id       INT IDENTITY(1,1) PRIMARY KEY,
    dept_name     VARCHAR(50) NOT NULL,
    category      VARCHAR(50) NOT NULL,
    is_active     BIT NOT NULL
        CONSTRAINT DF_Department_is_active DEFAULT 1,
    contact_email VARCHAR(254) NULL,
    contact_phone VARCHAR(11) NULL
        CONSTRAINT CK_Department_contact_phone CHECK (
            contact_phone IS NULL OR (
                LEN(contact_phone) = 11 AND contact_phone LIKE '03%'
                AND contact_phone NOT LIKE '%[^0-9]%'
            )
        ),
    head_officer  VARCHAR(50) NULL,
    CONSTRAINT CK_Department_Approved
        CHECK (
            dept_name = category
            AND category IN (
                'Electricity', 'Roads & Infrastructure', 'Sanitation',
                'Waste Management', 'Water Issues'
            )
        )
);
GO

INSERT INTO dbo.Department (dept_name, category, is_active)
VALUES
    ('Electricity', 'Electricity', 1),
    ('Roads & Infrastructure', 'Roads & Infrastructure', 1),
    ('Sanitation', 'Sanitation', 1),
    ('Waste Management', 'Waste Management', 1),
    ('Water Issues', 'Water Issues', 1);
GO

CREATE UNIQUE INDEX UX_Department_Category
    ON dbo.Department(category);
GO

CREATE TABLE dbo.Staff (
    staff_id     INT IDENTITY(1,1) PRIMARY KEY,
    dept_id      INT NOT NULL,
    full_name    VARCHAR(50) NULL,
    designation  VARCHAR(50) NULL,
    email        VARCHAR(254) NULL,
    phone        VARCHAR(11) NULL,
    joined_at    DATETIME2(7) NOT NULL
        CONSTRAINT DF_Staff_joined_at DEFAULT SYSDATETIME(),
    active_cases INT NOT NULL
        CONSTRAINT DF_Staff_active_cases DEFAULT 0,
    CONSTRAINT FK_Staff_Department FOREIGN KEY (dept_id)
        REFERENCES dbo.Department(dept_id),
    CONSTRAINT CK_Staff_phone CHECK (
        phone IS NULL OR (
            LEN(phone) = 11 AND phone LIKE '03%' AND phone NOT LIKE '%[^0-9]%'
        )
    ),
    CONSTRAINT CK_Staff_active_cases CHECK (active_cases BETWEEN 0 AND 5)
);
GO

CREATE UNIQUE INDEX UX_Staff_email
    ON dbo.Staff(email)
    WHERE email IS NOT NULL;
GO


CREATE TABLE dbo.Complaint (
    complaint_id INT IDENTITY(1,1) PRIMARY KEY,
    citizen_id   INT NOT NULL,
    dept_id      INT NOT NULL,
    location_id  INT NOT NULL,
    staff_id     INT NULL,
    title        VARCHAR(50) NOT NULL,
    description  VARCHAR(MAX) NOT NULL,
    category     VARCHAR(50) NOT NULL,
    priority     VARCHAR(10) NOT NULL
        CONSTRAINT DF_Complaint_priority DEFAULT 'Medium',
    status       VARCHAR(20) NOT NULL
        CONSTRAINT DF_Complaint_status DEFAULT 'Pending',
    submitted_at DATETIME2(7) NOT NULL
        CONSTRAINT DF_Complaint_submitted_at DEFAULT SYSDATETIME(),
    resolved_at  DATETIME2(7) NULL,
    CONSTRAINT UQ_Complaint_Id_Citizen UNIQUE (complaint_id, citizen_id),
    CONSTRAINT FK_Complaint_Citizen FOREIGN KEY (citizen_id)
        REFERENCES dbo.Citizen(citizen_id),
    CONSTRAINT FK_Complaint_Department FOREIGN KEY (dept_id)
        REFERENCES dbo.Department(dept_id),
    CONSTRAINT FK_Complaint_Location FOREIGN KEY (location_id)
        REFERENCES dbo.Location(location_id),
    CONSTRAINT FK_Complaint_Staff FOREIGN KEY (staff_id)
        REFERENCES dbo.Staff(staff_id),
    CONSTRAINT CK_Complaint_priority
        CHECK (priority IN ('Low', 'Medium', 'High', 'Critical')),
    CONSTRAINT CK_Complaint_status
        CHECK (status IN ('Pending', 'In Progress', 'Resolved', 'Rejected')),
    CONSTRAINT CK_Complaint_Category
        CHECK (category IN (
            'Electricity', 'Roads & Infrastructure', 'Sanitation',
            'Waste Management', 'Water Issues'
        ))
);
GO

CREATE TABLE dbo.Complaint_History (
    history_id   INT IDENTITY(1,1) PRIMARY KEY,
    complaint_id INT NOT NULL,
    staff_id     INT NULL,
    old_status   VARCHAR(20) NOT NULL,
    new_status   VARCHAR(20) NOT NULL,
    remarks      VARCHAR(2000) NULL,
    changed_at   DATETIME2(7) NOT NULL
        CONSTRAINT DF_Complaint_History_changed_at DEFAULT SYSDATETIME(),
    CONSTRAINT FK_Complaint_History_Complaint FOREIGN KEY (complaint_id)
        REFERENCES dbo.Complaint(complaint_id) ON DELETE CASCADE,
    CONSTRAINT FK_Complaint_History_Staff FOREIGN KEY (staff_id)
        REFERENCES dbo.Staff(staff_id) ON DELETE SET NULL,
    CONSTRAINT CK_Complaint_History_old_status
        CHECK (old_status IN ('New', 'Pending', 'In Progress', 'Resolved', 'Rejected')),
    CONSTRAINT CK_Complaint_History_new_status
        CHECK (new_status IN ('Pending', 'In Progress', 'Resolved', 'Rejected'))
);
GO



CREATE TABLE dbo.Feedback (
    feedback_id  INT IDENTITY(1,1) PRIMARY KEY,
    complaint_id INT NOT NULL,
    citizen_id   INT NOT NULL,
    rating       INT NOT NULL,
    comments     VARCHAR(1000) NULL,
    submitted_at DATETIME2(7) NOT NULL
        CONSTRAINT DF_Feedback_submitted_at DEFAULT SYSDATETIME(),
    CONSTRAINT FK_Feedback_Complaint_Citizen
        FOREIGN KEY (complaint_id, citizen_id)
        REFERENCES dbo.Complaint(complaint_id, citizen_id),
    CONSTRAINT CK_Feedback_Rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT UQ_Feedback_Complaint_Citizen UNIQUE (complaint_id, citizen_id)
);
GO

CREATE TABLE dbo.Audit_Log (
    log_id         INT IDENTITY(1,1) PRIMARY KEY,
    operation_type VARCHAR(20) NOT NULL,
    table_name     VARCHAR(50) NOT NULL,
    record_id      INT NULL,
    action_details VARCHAR(2000) NOT NULL,
    action_by      VARCHAR(50) NOT NULL
        CONSTRAINT DF_Audit_Log_action_by DEFAULT 'System',
    logged_at      DATETIME2(7) NOT NULL
        CONSTRAINT DF_Audit_Log_logged_at DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Audit_Log_operation_type
        CHECK (operation_type IN ('INSERT', 'UPDATE', 'DELETE', 'LOGIN'))
);
GO

GO

GO
/*
 Authentication tables.
 Passwords are NEVER stored as plain text. Python hashes passwords with bcrypt
 and stores only the resulting hash in Auth_Account.password_hash.
*/
CREATE TABLE dbo.Auth_Account (
    account_id INT IDENTITY(1,1) PRIMARY KEY,
    account_type VARCHAR(20) NOT NULL,
    citizen_id INT NULL,
    staff_id INT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role_name VARCHAR(20) NOT NULL,
    is_active BIT NOT NULL CONSTRAINT DF_Auth_Account_is_active DEFAULT 1,
    password_reset_required BIT NOT NULL
        CONSTRAINT DF_Auth_Account_password_reset_required DEFAULT 0,
    created_at DATETIME2(7) NOT NULL CONSTRAINT DF_Auth_Account_created_at DEFAULT SYSDATETIME(),
    updated_at DATETIME2(7) NOT NULL CONSTRAINT DF_Auth_Account_updated_at DEFAULT SYSDATETIME(),
    CONSTRAINT CK_Auth_Account_type CHECK (account_type IN ('Citizen', 'Staff')),
    CONSTRAINT CK_Auth_Account_role CHECK (role_name IN ('Citizen', 'Staff', 'Admin')),
    CONSTRAINT CK_Auth_Account_owner CHECK (
        (account_type = 'Citizen' AND citizen_id IS NOT NULL AND staff_id IS NULL)
        OR (account_type = 'Staff' AND citizen_id IS NULL AND staff_id IS NOT NULL)
    ),
    CONSTRAINT FK_Auth_Account_citizen FOREIGN KEY (citizen_id) REFERENCES dbo.Citizen(citizen_id),
    CONSTRAINT FK_Auth_Account_staff FOREIGN KEY (staff_id) REFERENCES dbo.Staff(staff_id)
);
GO
CREATE UNIQUE INDEX UX_Auth_Account_citizen ON dbo.Auth_Account(citizen_id) WHERE citizen_id IS NOT NULL;
CREATE UNIQUE INDEX UX_Auth_Account_staff ON dbo.Auth_Account(staff_id) WHERE staff_id IS NOT NULL;
GO

CREATE TABLE dbo.Auth_Session (
    session_id BIGINT IDENTITY(1,1) PRIMARY KEY,
    account_id INT NOT NULL,
    token_hash VARBINARY(32) NOT NULL,
    expires_at DATETIME2(7) NOT NULL,
    revoked_at DATETIME2(7) NULL,
    created_at DATETIME2(7) NOT NULL CONSTRAINT DF_Auth_Session_created_at DEFAULT SYSDATETIME(),
    CONSTRAINT FK_Auth_Session_account FOREIGN KEY (account_id) REFERENCES dbo.Auth_Account(account_id)
);
GO
CREATE UNIQUE INDEX UX_Auth_Session_token_hash ON dbo.Auth_Session(token_hash);
CREATE INDEX IX_Auth_Session_active ON dbo.Auth_Session(account_id, expires_at, revoked_at);
GO

CREATE TABLE dbo.Complaint_Attachment (
    attachment_id INT IDENTITY(1,1) PRIMARY KEY,
    complaint_id INT NOT NULL,
    file_name VARCHAR(50) NOT NULL,
    file_data VARBINARY(MAX) NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    file_size INT NOT NULL,
    uploaded_at DATETIME2(7) NOT NULL CONSTRAINT DF_Complaint_Attachment_uploaded_at DEFAULT SYSDATETIME(),
    CONSTRAINT FK_Complaint_Attachment_Complaint FOREIGN KEY (complaint_id)
        REFERENCES dbo.Complaint(complaint_id) ON DELETE CASCADE,
    CONSTRAINT CK_Complaint_Attachment_file_size
        CHECK (file_size BETWEEN 1 AND 5242880 AND DATALENGTH(file_data) = file_size),
    CONSTRAINT CK_Complaint_Attachment_mime_type
        CHECK (mime_type IN ('application/pdf', 'image/jpeg', 'image/png', 'image/webp'))
);
GO

-- Supporting indexes used by complaint and attachment screens.
CREATE INDEX IX_Complaint_Citizen_SubmittedAt ON dbo.Complaint(citizen_id, submitted_at DESC);
CREATE INDEX IX_Complaint_Staff_Status ON dbo.Complaint(staff_id, status);
CREATE INDEX IX_Complaint_Department_SubmittedAt ON dbo.Complaint(dept_id, submitted_at DESC);
CREATE INDEX IX_Complaint_History_Complaint_ChangedAt ON dbo.Complaint_History(complaint_id, changed_at);
CREATE INDEX IX_Complaint_Attachment_Complaint ON dbo.Complaint_Attachment(complaint_id, uploaded_at);
GO
