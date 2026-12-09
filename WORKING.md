# CityWatch — Working and Technical Documentation

This document describes the current CityWatch codebase and the verification performed in this worktree. The `python run.py` settings connect to `CityWatch` using server name `Abdullah-PC\\SQLEXPRESS`; SQL Server reports its instance name as `DESKTOP-QDJFKS0\\SQLEXPRESS`. Read-only inspection found nine department rows, 21 complaints, 12 Staff rows, 36 bcrypt-formatted account hashes, and two active Admin accounts. `Department.is_active` and `Auth_Account.password_reset_required` are missing; Staff `full_name` and `designation` are still `NOT NULL`. No full backup was found in accessible SQL Server backup history, and the connected SQL identity is neither `db_owner` nor `sysadmin`; no migration or database write was executed.

## 1. Application overview

CityWatch is a single Python web application built with FastAPI. It serves three role-based portals from one server:

- **Citizen portal:** account registration and login, complaint submission, complaint history/details, attachments, profile and feedback.
- **Staff portal:** staff login, assigned complaint listing, complaint details and status handling.
- **Admin portal:** management pages for citizens, departments, staff, complaints, feedback and audit records.

The pages are rendered on the server with Jinja2. Browser-side behavior uses HTML, CSS and vanilla JavaScript. There is no separate React/Vite frontend or Express backend in this supplied archive.

## 2. Runtime and request flow

```text
Browser
  |
  v
FastAPI application (python_app/app/main.py)
  |
  +--> Citizen router
  +--> Staff router
  +--> Admin router
  +--> Complaint details router
  |
  v
Core security / configuration / templates
  |
  v
Repository layer
  |
  v
Database adapter (pyodbc)
  |
  v
Microsoft SQL Server
```

### Main entry points

- `run.py`: starts Uvicorn and loads the FastAPI application from `python_app`.
- `python_app/app/main.py`: creates the FastAPI application, mounts static files, registers routers, applies security middleware and defines health endpoints.
- `python_app/app/routers/`: HTTP routes for citizen, staff, admin and complaint details.
- `python_app/app/repositories/`: SQL queries and data access logic.
- `python_app/app/core/`: application configuration, authentication/security helpers, database connection wrapper, templates and account-management helpers.
- `python_app/app/templates/`: Jinja2 HTML templates.
- `python_app/app/static/`: CSS and static images.

### Local addresses

- Citizen: `/`
- Staff: `/staff/`
- Admin: `/admin/`
- Health: `/health` and `/api/health`
- API documentation: `/api-docs` when debug mode is enabled.

## 3. Backend components

### Core

| File | Responsibility |
|---|---|
| `core/config.py` | Loads settings from environment variables and `.env`; configures database, session, demo and upload settings |
| `core/database.py` | Wraps `pyodbc`, parameterized queries, transactions and result conversion |
| `core/security.py` | Password hashing/verification, session and CSRF security helpers |
| `core/templates.py` | Configures Jinja2 templates |
| `core/demo_accounts.py` | Local demonstration accounts and data when demo mode is enabled |
| `core/account_manager.py` | Account creation, validation and account listing helpers |

### Routers

- `routers/citizen.py`: citizen registration, login, dashboard, profile, complaint submission and feedback-related routes.
- `routers/staff.py`: staff authentication, dashboard and staff complaint workflow.
- `routers/admin.py`: administrator authentication and management pages.
- `routers/complaint_details.py`: complaint detail and related API/download behavior.

### Repositories

- `auth_repository.py`: citizen and staff authentication, registration, password verification and audit writes.
- `complaint_repository.py`: complaint queries and complaint-related data operations.
- `admin_repository.py`: administrative data operations and staff-account provisioning.
- `mongo_repository.py`: optional MongoDB-backed complaint-detail functionality, controlled by configuration.

SQL values are passed as parameters through the database adapter. Do not build SQL statements by concatenating user-supplied values.

## 4. Authentication and account handling

### Citizen registration

1. The citizen submits name, email, phone, address and password through the registration form.
2. Backend validation checks required fields, email format, Pakistani mobile format (`03XXXXXXXXX`) and configured length limits.
3. The backend hashes the password using bcrypt.
4. A `Citizen` row is inserted.
5. The generated `citizen_id` is used to create an `Auth_Account` row with `account_type='Citizen'` and `role_name='Citizen'`.
6. The repository attempts to write an audit record.

The database stores the bcrypt hash, not the original password.

### Citizen login

1. The backend finds the citizen account by email and account type.
2. It checks that the account is active.
3. bcrypt verifies the submitted password against `password_hash`.
4. On success, the application establishes its signed session cookie and returns the citizen identity to the portal.

### Staff and admin login

Staff accounts are stored in `Staff` and `Auth_Account`. Public Staff registration at `/staff/signup` accepts only a selected approved Department, Official Email and Password. The backend checks email format/uniqueness, department membership and password strength, then creates the Staff and account rows in one transaction with a bcrypt hash. Staff may sign in with their official email or legacy Staff ID. Full Name, Phone and Designation are entered later in the authenticated Staff Profile; Department and Official Email are read-only there.

Public Staff registration always creates the `Staff` role and cannot grant Admin privileges. Admin continues to manage activation and view Staff records. Profile fields are nullable until completed, and Admin assignment/report screens handle incomplete profiles.

### Session and CSRF behavior

The application uses signed, timed cookies and CSRF validation for authenticated state-changing requests. The schema includes `Auth_Session` for hashed session-token storage and revocation, but the current request lifecycle does not use it for server-side revocation. SQL-backed Staff/Admin requests recheck that the account is active and that its role/password-reset state still matches the session.

Staff and Admin role authorization is performed by FastAPI using the signed application session. The current backend uses a shared SQL Server login, so SQL Server cannot distinguish the individual web user; stored procedures must not treat a caller-supplied role as authenticated identity. Direct SQL execution by that shared identity is not a substitute for the backend authorization boundary.

## 5. Database structure

The canonical fresh-install schema is `Database/01_Database_Schema.sql`. It contains the tables below.

| Table | Purpose |
|---|---|
| `Citizen` | Citizen profile and registration details |
| `Location` | Area, city, district and postal-code details used by complaints |
| `Department` | Five service departments, categories and contact details |
| `Staff` | Staff account's department, email and optional profile fields (`full_name`, `phone`, `designation`) |
| `Complaint` | Complaint title, description, category, priority, status, citizen, department, location and assigned staff |
| `Complaint_History` | Status changes and remarks over a complaint's lifecycle |
| `Complaint_Attachment` | Uploaded file metadata and binary file content |
| `Feedback` | Citizen rating and comments for a complaint |
| `Audit_Log` | Records application actions such as inserts, updates, deletes and logins |
| `Auth_Account` | Citizen/staff account type, owner reference, password hash, role, active state and forced-password-change flag |
| `Auth_Session` | Hashed session token, expiry and revocation timestamps |

### Main relationships

- One citizen can submit multiple complaints.
- Each complaint belongs to one citizen, department and location.
- A complaint may be assigned to a staff member.
- Each active department can have at most two active Staff accounts.
- Active department names and complaint categories are Electricity, Roads & Infrastructure, Sanitation, Waste Management, and Water Issues.
- A complaint can have multiple history entries and attachments.
- Feedback references both the complaint and the citizen who submitted it.
- An authentication account belongs to either a citizen or a staff member.
- An authentication session belongs to one authentication account.

The SQL schema includes primary keys, foreign keys, unique indexes, defaults and check constraints. It seeds the five approved departments, constrains department names/categories and complaint categories to that list, and prevents inserts/deletes/deactivation that would change the five-department set. The feature deployment enforces the two-active-Staff-per-department limit with database triggers. Complaint status is restricted to `Pending`, `In Progress`, `Resolved` or `Rejected`; priority is restricted to `Low`, `Medium`, `High` or `Critical`; attachment size is limited to 5 MB and MIME types are allow-listed.

## 6. SQL features

For a new, empty database, use `Database/Deploy_CityWatch.sql` in SSMS with SQLCMD Mode enabled. It includes `01_Database_Schema.sql` followed by `02_Database_Features.sql`. The schema is fresh-install-only and stops if CityWatch already contains user tables; do not run it against an existing installation. The feature script performs table/column/type/constraint preflight checks and post-deployment checks for the required objects, roles, permissions and indexes.

For the legacy schema variant with `Audit_Log.action_type`/`action_at` and path-based attachments, take a full restorable backup, then run `Database/Migrate_Legacy_CityWatch.sql` in `CityWatch` as `db_owner` or `sysadmin` before `02_Database_Features.sql`. It validates the existing data and schema, preserves rows, and maps legacy history `old_status='None'` entries to `New`. It retains existing formatted phone values; application validation still applies to new submissions. Do not use this migration for another schema version.

For the reviewed existing nine-department CityWatch database, confirm the existing `dbo.sp_AssignComplaint` procedure and a restore-tested backup, then run `Database/Migrate_Departments_And_Staff_Accounts.sql` as `db_owner` or `sysadmin`. It adds the missing `Department.is_active` and `Auth_Account.password_reset_required` columns with safe defaults, remaps Staff and Complaints before permanently deleting the four obsolete department rows/contact details, maps the four legacy Roads complaints and preserves the resolved complaint's historical Staff attribution. It preserves both active Admin accounts and all password hashes. The migration recognizes its completed five-department state and is safe to rerun after success.

After department consolidation, run `Database/Migrate_Staff_Signup_Profiles.sql` as `db_owner` or `sysadmin` before `02_Database_Features.sql`. It changes only Staff column metadata, allowing `full_name` and `designation` to remain empty until profile completion and widening `email` to 254 characters. It checks row counts and duplicate/oversized values and does not rewrite account credentials. Neither migration has been executed in this worktree because no restorable backup is recorded and the connected SQL identity is not `db_owner` or `sysadmin`.

The feature deployment uses `CREATE OR ALTER` for programmable objects and is intended to be rerunnable after the schema exists. It creates a `CityWatch_Application` role with repository-required SELECT/INSERT/UPDATE/EXECUTE permissions, but does not create or map a login. Run schema and feature deployment as an authorized DBA; the application login is not a schema-migration identity. After separate approval, a DBA must add the chosen shared application database principal to that role. The `CityWatch_Admin`, `CityWatch_Staff` and `CityWatch_Citizen` roles do not identify the corresponding web user; FastAPI enforces per-user authorization. The fresh-install schema itself is not rerunnable.

Procedures declared `WITH EXECUTE AS OWNER` require SQL Server to resolve the database owner. If those procedures fail with error 15404 for a stale Windows owner, a DBA must assign a valid database owner before the procedures can run.

The Staff Portal includes an email-or-ID login, self-registration, profile completion and password change. The profile does not expose a department-reassignment control; account department is set only at registration/admin provisioning. Staff complaint lists, details, attachment access and status updates are scoped to the Staff member's department, with active account/department state rechecked on protected requests and the SQL status procedure also checking assignment and department.

### Functions

The feature script includes database functions for:

- Calculating complaint resolution days.
- Checking whether an open complaint is overdue.
- Returning staff workload information.
- Returning complaints for a department.

### Views

The feature script defines views for:

- Pending complaints with department, location and staff details.
- Department complaint statistics.
- Staff workload and account status.
- Complaint details joined with citizen, department, location and staff information.

### Stored procedures

The feature script includes procedures for:

- Assigning complaints to staff.
- Updating complaint status under allowed transition rules.
- Resolving a complaint.
- Generating department reports.
- Escalating overdue complaint priorities in a controlled batch.

The escalation procedure promotes `Low` to `Medium` and `Medium` to `High`; `Critical` remains a valid manually selected priority and is not escalated further. Review its threshold and run it intentionally; it is not a harmless read-only query.

### Triggers

Complaint workflow triggers maintain complaint history and audit records when applicable status changes occur. The resolved timestamp is set when a complaint becomes resolved and cleared if it is reopened.

## 7. Authentication SQL details

The database does not authenticate a raw password by itself. The backend performs bcrypt hashing and verification.

### Sign-up data flow

For a citizen, the backend inserts the profile into `Citizen`, receives the generated ID, then inserts the account into `Auth_Account`. Staff registration inserts a Staff row containing the selected department and official email, then creates the linked `Auth_Account` in the same transaction. Staff profile information is saved later against the authenticated `staff_id`.

Relevant columns:

- `Auth_Account.account_type`: `Citizen` or `Staff`
- `Auth_Account.citizen_id`: citizen owner; otherwise `NULL`
- `Auth_Account.staff_id`: staff owner; otherwise `NULL`
- `Auth_Account.password_hash`: bcrypt hash
- `Auth_Account.role_name`: `Citizen`, `Staff` or `Admin`
- `Auth_Account.is_active`: account activation state

The SQL file contains commented parameterized examples of these operations and the corresponding citizen/staff login lookups.

### Login data flow

The backend retrieves the account and associated profile by email or staff ID. It checks `is_active` and calls bcrypt verification. A matching SQL row alone is not sufficient for successful login; the submitted password must match the stored hash.

## 8. Configuration and running

1. Install Python 3.11 or later.
2. Create a virtual environment and install `requirements.txt`.
3. Copy `.env.example` to `.env`.
4. Keep `DB_ENABLED=false` until SQL Server access is approved and verified.
5. Run `python run.py`.

Important database environment variables:

- `DB_ENABLED`
- `DB_SERVER`
- `DB_PORT`
- `DB_DATABASE`
- `DB_AUTH` (`windows` or `sql`)
- `DB_USER` and `DB_PASSWORD` when SQL authentication is selected
- `DB_ODBC_DRIVER`
- `DB_ENCRYPT`
- `DB_TRUST_SERVER_CERTIFICATE`
- `CITYWATCH_DB_APPLICATION_IDENTITY_VERIFIED`

The SQL Server ODBC driver must be installed on the machine running the application. The configured SQL identity should have only the permissions required by the application.

## 9. ADBMS modules

All eight standalone learning scripts are under `Database/Modules/`. Use them only after the CityWatch schema and feature objects exist, preferably in an isolated training database:

1. `01_Advanced_SQL.sql` — CTEs, window ranking, joins and aggregate reports.
2. `02_ACID_Transactions.sql` — transaction consistency and rollback using a temporary complaint update plus audit insert; the script rolls both back.
3. `03_Concurrency_Serializability.sql` — two-session serializable locking and blocking.
4. `04_Locking_Isolation_Levels.sql` — two-session dirty-read demonstration and isolation-level comparison; the writer rolls back.
5. `05_Deadlock_Detection_Prevention.sql` — two-session lock-order deadlock, victim detection and consistent-order prevention guidance.
6. `06_Recovery_Backup_Restore.sql` — read-only recovery metadata checks; backup/restore examples are comments only.
7. `07_Stored_Procedures.sql` — lists CityWatch procedures and runs the read-only department report; mutating calls are commented.
8. `08_Database_Functions.sql` — executes the deployed scalar and table-valued functions.

Modules 3–5 explicitly label Session 1 and Session 2. Run those two-session demonstrations only against a disposable training database with existing complaint IDs. Module 2 also performs writes inside a transaction before rollback; never remove its rollback or use it against production. The overdue escalation procedure remains manual and is not scheduled with SQL Server Agent.

## 9. Uploads and optional services

Complaint attachments are stored as `VARBINARY(MAX)` in `Complaint_Attachment`. The optional `python_app/migrate_attachments_to_sql.py` utility applies only to a legacy nullable `file_path`/`file_data` schema. It inspects the column metadata before querying attachment paths and exits without row changes when the current binary-only schema is detected. It is dry-run by default; writing requires its explicit `--apply` option and separate approval.

MongoDB support is optional and controlled by `MONGO_ENABLED` and the MongoDB settings. It must not be assumed to be active simply because the repository module exists.

## 10. Offline validation and important limitations

- Verified in this worktree: `python -m compileall -q python_app` completed; the latest `python -m pytest -q` run reported 27 passed; `git diff --check` passed. The test run emitted one Starlette deprecation warning about its `httpx` TestClient integration.
- Focused tests cover the three-input signup form, database-sourced departments, registration validation/duplicate rejection, bcrypt hash persistence without hash exposure, profile updates, password changes, department-scoped Staff access, offline portal rendering, Admin/Staff authorization, Staff-ID login routing, department-derived complaint categories, Staff capacity limits and complaint ownership/privacy.
- Read-only inspection of the configured `CityWatch` database confirmed the department rows and legacy assignments, 21 complaints, 12 Staff rows, five active Staff accounts and two active Admin accounts; all 36 account hashes had bcrypt prefixes. No plaintext credentials or hashes were displayed. The app's department query and Staff login fail against the current schema with the reported missing-column errors. The migrations and updated feature deployment were not executed.
- The connected SQL identity is neither `sysadmin` nor `db_owner`, and no full backup was found in SQL Server backup history. An authorized DBA must create and restore-test a backup, run the approved migrations and feature deployment, then verify the database before the updated application is used against this existing database.
- The fresh schema, feature deployment and both migrations passed SQL Server parse-only checks without execution. Parse-only validation does **not** prove successful deployment, permissions, triggers, or data persistence.
- The schema script is for a fresh installation. Existing installations require schema comparison, a reviewed migration and an approved backup before any deployment.
- The app's configuration defaults to `DB_ENABLED=false`; demo mode is for local demonstration, not production.
- Do not publish demo credentials, real credentials, user data, `.env`, logs or database backups.
- `Auth_Session` is not currently used for server-side revocation. SQL-backed Staff/Admin requests recheck account active state and role on each protected request.
- Run the application and perform manual role-based workflows after installing dependencies and configuring SQL Server.

## 11. Files to maintain

Project documentation:

- `README.md`
- `WORKING.md`

Database deployment entry point and component scripts:

- `Database/Deploy_CityWatch.sql` (SSMS SQLCMD Mode; fresh installs only)
- `Database/01_Database_Schema.sql`
- `Database/02_Database_Features.sql`
- `Database/Modules/01_Advanced_SQL.sql` through `08_Database_Functions.sql`

## 12. Submission and demonstration checklist

### Evidence to capture during the approved live demonstration

- Record the Python version, successful `compileall` result and pytest summary from the actual machine used.
- Keep the SQL static-check output separate from SQL Server execution evidence. Do not label static checks as a database test.
- After approval, capture the actual schema/deployment result and post-deployment verification query output from the approved test database. Do not fabricate screenshots or results.
- Demonstrate a citizen submission, Admin assignment/report, assigned Staff status update, citizen feedback, and the resulting audit/history entries using designated demo data.
- For concurrency, isolation and deadlock modules, capture both session windows and the observed blocking/deadlock result from an isolated training database.
- For backup/recovery, demonstrate only after separate approval and use an isolated restore target. No backup or restore has been performed here.

### Short presentation outline

1. CityWatch problem statement and Citizen/Staff/Admin workflows.
2. FastAPI/Jinja2 architecture, repositories, SQL Server adapter and signed-cookie roles.
3. Relational schema, constraints, complaint lifecycle, stored procedures, functions, views and triggers.
4. ADBMS modules: ACID, isolation, concurrency, deadlocks, recovery and safe manual escalation.
5. Offline test evidence, deployment preflight/postflight design, limitations and live demo.

### Deployment boundary

The prior database work was read-only inspection only. No migration, backup, restore, SQL login/user mapping or mutating module example has been performed. The configured environment previously reported `DB_ENABLED=True`, but the live database is still on the old schema; do not serve the updated SQL-backed Staff flows against it until an authorized DBA has completed and verified the deployment. For other environments, keep `DB_ENABLED=false` until the database schema, application identity and required permissions have been verified. A further live database operation requires the appropriate owner/DBA authorization.
