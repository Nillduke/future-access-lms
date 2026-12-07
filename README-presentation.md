# Future Access LMS — local setup

The app currently runs locally at http://127.0.0.1:3090.

```powershell
cd D:\extras\nikhil\courses\python\courseapp
python -m pip install -r requirements.txt
python app.py
```

There is no public sign-up. Administrators create teacher and student accounts. On a fresh installation, run `python bootstrap_admin.py` from a trusted server console to create the first administrator. Teachers can edit the course description, create class groups, create and manage student accounts, assign students to classes, publish assignments, grade submissions, and schedule classes, events and webinars. Students see class-specific sessions only if enrolled; sessions marked for all students are visible to all. Existing lessons and assignments are shared across students and are not yet restricted by class. Due dates are informational. Progress is self-reported.

## Zoom setup

The LMS supports existing HTTPS meeting links without a Zoom API connection. To create, update, start and cancel Zoom meetings from the teacher schedule, create and activate a Server-to-Server OAuth app in Zoom Marketplace. Set the Account ID, Client ID, Client Secret and host user ID as environment variables in the process that starts Flask:

```powershell
$env:ZOOM_ACCOUNT_ID = "your-account-id"
$env:ZOOM_CLIENT_ID = "your-client-id"
$env:ZOOM_CLIENT_SECRET = "your-client-secret"
$env:ZOOM_HOST_ID = "your-host-user-id"
python app.py
```

Use the appropriate account-level scopes in Zoom for creating, reading, updating and deleting meetings. Add the corresponding webinar scopes only if webinar creation is needed. Zoom webinars also require the appropriate host license. Select only the scopes required by the enabled features. Never commit credentials or put them into the browser. Creating or cancelling a Zoom session changes the real Zoom account when a teacher submits the corresponding form. The app does not currently receive Zoom webhooks, so changes made directly in Zoom will not automatically sync into the LMS. Check Zoom before retrying a failed request: a network failure may occur after Zoom has performed the action.

## API

The following read-only JSON endpoints use the signed-in LMS session and enforce its role and enrollment restrictions:

- `GET /api/v1/course`
- `GET /api/v1/schedule`
- `GET /api/v1/assignments`
- `GET /api/v1/progress`
- `GET /api/v1/students` (teacher only)

These endpoints are intended for the local application; they are not yet a standalone API-key or OAuth service. Mutations are currently performed through the LMS forms with CSRF tokens.

## Data and deployment

Accounts, assignments, submissions, progress, course details, classes, enrollment and events are stored in `lms.sqlite3`. Back it up together with `.session-key` while the app is stopped; keep both private. The built-in server binds to localhost only. This is not yet ready for public production hosting. Before deployment it needs a production server, HTTPS and secure cookies, a proper administration and permission model, password recovery, login throttling, backups, database migration planning, monitoring, and a security review. Zoom integration has been tested with mocked responses only, not against a real account. Course content, assignments and progress are currently single-course and shared across all students rather than separated by class. Notifications, attendance, recording management and automatic Zoom synchronization are not implemented. Homework attachments are stored under homework_uploads; back up that directory along with the database and session key. Before production use, add file scanning and a suitable storage and retention policy.

## Homework and Python practice

Students can submit text, code, or up to five attachments per assignment. Each attachment may be up to 5 MB and must use .py, .txt, .pdf, .docx, .zip or .ipynb. Adding a file or resubmitting preserves previous attachments but clears any existing grade and feedback. Only the submitting student and teachers can download those files.

The Python editor uses the bundled Pyodide runtime in a disposable browser worker. Each run gets a fresh environment and stops after 30 seconds. Provide input lines in the editor for programs that call input(). Lesson examples include a Try this code button. Tkinter desktop windows and arbitrary server-installed packages are unavailable in this browser environment; files created during a run are temporary.

## In-app Zoom calls

For calls inside the LMS, create a Zoom General app with Meeting SDK enabled and allow the LMS origin in that app's domain allow list. Configure `ZOOM_SDK_CLIENT_ID` and `ZOOM_SDK_CLIENT_SECRET` on the server in addition to the `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID`, `ZOOM_CLIENT_SECRET`, and `ZOOM_HOST_ID` already used for API calls. The host-token endpoint needs the appropriate Zoom user-token scope; meeting and webinar read scopes are also required to retrieve the session information. Keep both secrets server-side and never commit them. The web meeting view uses Zoom-hosted SDK assets and requires browser internet access. Only Zoom sessions created through the LMS are supported in this view. Registration-required sessions, attendance syncing, and users joining as independently authenticated Zoom users are not yet supported. A real Zoom account, enabled SDK app, correct domain allow list, and meeting permissions are required for end-to-end testing. Zoom may require app review for external accounts. See https://developers.zoom.us/docs/meeting-sdk/get-credentials/ and https://developers.zoom.us/docs/meeting-sdk/auth/.

## MySQL database

Set MYSQL_DATABASE, MYSQL_USER and MYSQL_PASSWORD to use MySQL. MYSQL_HOST defaults to 127.0.0.1 and MYSQL_PORT to 3306. MYSQL_CONNECT_TIMEOUT, MYSQL_READ_TIMEOUT and MYSQL_WRITE_TIMEOUT default to 10, 30 and 30 seconds. Connections are opened per request and closed afterward; writes are not retried automatically. Without MYSQL_DATABASE the existing local SQLite database remains available for development and migration.

To migrate, stop all LMS processes, back up the SQLite database and homework_uploads, create an empty MySQL database, configure the environment, and run `python migrate_sqlite_to_mysql.py /path/to/lms.sqlite3`. The tool refuses non-empty targets and retains the SQLite source. The uploaded files and session key must be retained separately. Back up MySQL and uploads regularly. Do not expose MySQL publicly.

## Profile and two-factor authentication

Users can update their name and password and enable an authenticator app from Profile & Security. Enabling 2FA shows eight one-use recovery codes once; store them securely. Password and 2FA changes invalidate other signed-in sessions. The app limits failed attempts per account and rejects reused authenticator codes. Authenticator secrets are encrypted using a key derived from `.session-key`. Back up that file securely alongside the MySQL database: losing or changing it also makes existing 2FA secrets unreadable. Keep clocks synchronized for time-based codes. HTTPS and secure cookies are required before public access. The application still needs a production security review, automated backups, and password/account recovery procedures.

## Administration and course assignments

The administrator creates teacher and student accounts, courses and batches; assigns people to courses and students to teachers; enrolls students in batches; and manages the schedule. On upgrade, the earliest existing teacher becomes the administrator and existing users retain access to the original Python course. On a fresh install, use the private server-console bootstrap command to create the first administrator. Only administrators can create accounts or change assignments. Assign teachers and students to the Python course, then assign students to their teachers before publishing teacher-created assignments. Removing a student from a course also removes their enrollments in that course's batches. New courses are records only until curriculum content is added. Teacher-created assignments are visible to assigned students; administrators can review all assignments.

## SMTP email

Administrators can connect an existing SMTP account under Email settings and send an individual message. Enter the provider host, port, STARTTLS or SSL/TLS, username, password or app password, and permitted sender address. The SMTP password is encrypted with a key derived from `.session-key`; back up that file securely. Saving settings or sending requires administrator reauthentication and an authenticator code if enabled. The SMTP host must resolve to public addresses, and connections use a 15-second timeout and certificate verification. No automatic email notifications or delivery queue are implemented. The SMTP provider must allow outbound connections and the selected sender. Sending success means the SMTP server accepted the message; delivery is not guaranteed.

## Course images and TinyMCE

New courses require a feature image. Existing courses are unchanged and can be given an image through Administration. Images uploaded to course content are re-encoded and stored in the private `content_uploads` directory on the LMS server; back it up along with the database and `.session-key`. Administrators can connect Tiny Cloud under Editor settings, add their production and local origins to the Tiny account, and select premium plugins included in their subscription. Without a valid Tiny Cloud API key, content fields remain plain text. Premium features and some plugin-specific services need the relevant TinyMCE subscription and configuration. HTML is sanitized before display and not all advanced plugin output is supported. Python code, program input, homework code, profile bio and plain-text email fields remain plain text.

## GitHub repository status

Administrators can open GitHub settings to configure a repository and branch and check their read-only status. Public repositories do not require a token. For a private repository, use a fine-grained GitHub token with read access to repository metadata and contents. Tokens are encrypted using the server session key, which must be backed up securely. GitHub settings do not change the checkout remote and do not push, pull, or deploy.

## Course timelines

Administrators can manage reusable durations under Course timelines, including days, weeks, months and years. New courses require an active timeline; existing courses remain unchanged until a timeline is selected. Archiving prevents new selections while preserving the option on existing courses. Editing an option updates its display wherever it is used. This duration is informational and does not create class dates or schedules.
