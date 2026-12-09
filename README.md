# CityWatch

CityWatch is a municipal civic complaint management system. Citizens can register and submit complaints, follow complaint progress, and provide feedback. Staff members handle assigned complaints, while administrators manage departments, staff, complaints, and system records.

## Technology stack

- **Backend:** Python, FastAPI, Uvicorn
- **Frontend:** Jinja2 server-rendered HTML, CSS, and vanilla JavaScript
- **Database:** Microsoft SQL Server with T-SQL and `pyodbc`
- **Authentication:** bcrypt password hashing and signed session cookies
- **Configuration:** environment variables / `.env`

> The supplied project is the Python/FastAPI application. It does not contain a separate React/Vite or Express application.

## Main portals

| Portal | URL (local) | Purpose |
|---|---|---|
| Citizen | `http://127.0.0.1:8000/` | Registration, login, complaint submission, tracking, profile and feedback |
| Staff | `http://127.0.0.1:8000/staff/` | Staff login, assigned complaints and complaint updates |
| Admin | `http://127.0.0.1:8000/admin/` | Administration of citizens, departments, staff, complaints and audit records |
| Health | `http://127.0.0.1:8000/health` | Application health and database configuration status |

## Project structure

```text
CityWatch/
├── README.md
├── WORKING.md
├── .env.example
├── .gitignore
├── requirements.txt
├── run.py
├── Database/
│   ├── 01_Database_Schema.sql
│   ├── 02_Database_Features.sql
│   ├── Migrate_Legacy_CityWatch.sql
│   ├── Migrate_Departments_And_Staff_Accounts.sql
│   ├── Migrate_Staff_Signup_Profiles.sql
│   ├── Deploy_CityWatch.sql
│   └── Modules/                 # Eight ADBMS learning modules
├── python_app/
│   ├── app/
│   │   ├── core/           # Configuration, security, database adapter, department rules
│   │   ├── repositories/   # Database queries and data access
│   │   ├── routers/        # Citizen, staff, admin and complaint routes
│   │   ├── templates/      # Jinja2 pages
│   │   └── static/         # CSS and static images
│   ├── migrate_attachments_to_sql.py
│   └── tests/               # Offline workflow regression tests
├── scripts/
│   └── manage_accounts.py
└── uploads/
```

## Setup

1. Install Python 3.11 or later.
2. Create and activate a virtual environment.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and configure the values for your environment. Do not commit `.env`.
5. Start the application:

   ```bash
   python run.py
   ```

6. Open `http://127.0.0.1:8000/`.

## Database setup

1. Open SQL Server Management Studio (SSMS).
2. For a **new, empty installation only**, open `Database/Deploy_CityWatch.sql`, enable SSMS SQLCMD Mode, and run it. The entry point runs the schema first and the idempotent database-object deployment second.
3. `Database/01_Database_Schema.sql` is fresh-install-only and creates the `CityWatch` database and tables. Do not run it over an existing installation.
4. For an existing database matching the legacy CityWatch schema (`Audit_Log.action_type`/`action_at` and path-based attachments), take a full restorable backup, then run `Database/Migrate_Legacy_CityWatch.sql` in `CityWatch` as `db_owner` or `sysadmin`. It preserves rows, checks for incompatible data, and maps legacy history status `None` to `New`. It retains existing formatted phone values; application validation still applies to new submissions. Do not use this migration for a different schema version.
5. For the reviewed existing nine-department CityWatch database only, confirm the already-deployed `dbo.sp_AssignComplaint` procedure, create and restore-test a full backup, then run `Database/Migrate_Departments_And_Staff_Accounts.sql` as `db_owner` or `sysadmin`. It adds the missing status columns, remaps Staff and Complaints before deleting the four obsolete department rows, preserves both active Admin accounts and all password hashes, and is safe to rerun after success. Do not run it on a fresh install or a different schema/data set.
6. After step 5, run `Database/Migrate_Staff_Signup_Profiles.sql` as `db_owner` or `sysadmin`. It makes Staff name/designation optional until profile completion and widens Staff email while preserving existing Staff rows and password hashes.
7. For an existing installation, run `Database/02_Database_Features.sql` after the required schema/data migrations. A new installation already runs it through `Deploy_CityWatch.sql`. It preflights the schema and verifies deployed objects, roles, permissions, department constraints and indexes.
8. Configure SQL Server connection settings in `.env`.
9. Keep `DB_ENABLED=false` until the SQL Server instance, database, ODBC driver, application login and permissions have been verified. A DBA must separately add the approved shared application database principal to `CityWatch_Application`; the deployment script does not create or map a login. Follow the approval requirements described in `WORKING.md`.

### Department and Staff accounts

The active department/category list is fixed to Electricity, Roads & Infrastructure, Sanitation, Waste Management, and Water Issues. Complaint categories are derived from the selected active department in the backend and constrained in SQL Server.

Staff can register at `/staff/signup` using only Department, Official Email and Password. The department choices are loaded from the database, and registration stores the bcrypt hash and selected department ID. Staff can sign in with their email or existing Staff ID, complete their name/phone/designation under Staff Profile, and change their password. Profile fields remain optional in the database until completed. Admin retains staff listing and activation controls; the database enforces at most two active Staff accounts per department.

**Important:** Do not run the fresh-install schema on an existing database. Other existing schema variants need their own reviewed migration and a backup first. Run deployment SQL with an authorized DBA identity; the application login is not a schema-migration identity.

**Current deployment status:** The configured existing database was inspected read-only and still has nine department rows. No full backup was found in the accessible SQL Server backup history, and the connected SQL identity is not authorized to run migrations. The department and profile migrations are prepared but have not been executed; do not treat the live database as migrated or enable the updated SQL-backed Staff flow until an authorized DBA has taken and verified a restorable backup, run the migrations and verified the results.

### Offline validation

From the repository root:

```powershell
python -m compileall -q python_app
python -m pytest -q
```

These tests use mocks/offline application configuration and do not require a SQL Server connection. They do not prove that the SQL scripts execute successfully on SQL Server.

### ADBMS modules

Run the scripts in `Database/Modules/` after a reviewed schema and feature deployment. Modules 3–5 contain explicit Session 1 / Session 2 instructions and should only be demonstrated in an isolated training database. The recovery module leaves backup and restore commands commented out. See [WORKING.md](WORKING.md) for the module list and safe execution guidance.

## Configuration

Important settings are documented in `.env.example`, including:

- `DB_ENABLED`
- `DB_SERVER`, `DB_PORT`, `DB_DATABASE`
- `DB_AUTH`, `DB_USER`, `DB_PASSWORD`
- `DB_ODBC_DRIVER`
- `SECRET_KEY`
- `DEMO_MODE`

The application defaults to database-disabled mode. Demo mode is intended for local demonstration only. Replace development secrets before deployment.

## Documentation

- `README.md`: project overview and setup.
- `WORKING.md`: application flow, backend, authentication, database tables, SQL deployment order, eight ADBMS modules, test evidence and current limitations.

## Security notes

- Never commit `.env`, database credentials, real user data, logs or local virtual environments.
- Passwords must be hashed by the backend; only bcrypt hashes belong in `Auth_Account.password_hash`.
- Do not expose demo accounts publicly.
- Use a dedicated, least-privilege SQL Server application identity.
- Review the database scripts and test them on a non-production database before deployment.
