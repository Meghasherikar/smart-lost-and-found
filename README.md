# Smart Lost & Found Management System (Python / Flask / MySQL 8)

A complete full-stack campus **Smart Lost & Found Management System** built with **Python**, **Flask**, **Flask-SQLAlchemy**, **Flask-Login**, **Flask-Bcrypt**, **MySQL 8**, **Leaflet.js**, **Chart.js**, **qrcode**, and **Pillow**.

---

## Implemented Modules & Features

1. **Authentication & Role-Based Access Control**
   - Registration, login, logout, profile management, and password change.
   - BCrypt password hashing (`Flask-Bcrypt`) and session management (`Flask-Login`).
   - `USER` and `ADMIN` roles with account enable/disable enforcement and protected `/admin` routes.
2. **User Dashboard & Sidebar Navigation**
   - Real-time KPI cards (Total reported items, Lost items, Found items, Potential matches, Returned/Claimed items), Recent notifications, and Recent reports.
   - Working navigation for Dashboard, Browse Items, Report Lost Item, Report Found Item, AI Matches, Live Map, My Reports & Claims, Notifications, Profile, Admin Dashboard, and Logout.
3. **Lost & Found Reporting + Secure File Uploads**
   - Dedicated Lost Item (`/report/lost`) and Found Item (`/report/found`) forms with photo upload, browser GPS capture, and interactive map pin selection.
   - Image validation with Pillow and safe filenames stored under `uploads/`.
4. **Browse & Search**
   - Search by keyword (title, description, brand, colour, location), filter by category, LOST/FOUND, status, and date range, plus Grid and List view toggles.
   - Public views protect private ownership details (`distinctive_features` and private user contact info).
5. **Weighted Rule-Based Smart Matching Engine (100-Point Scale)**
   - Compares `LOST` reports against `FOUND` reports (never comparing a report with itself or `LOST` vs `LOST`):
     - Category similarity: **30 points**
     - Title, description & feature-word similarity: **25 points**
     - Brand similarity: **15 points**
     - Colour similarity: **15 points**
     - Haversine geospatial distance: **10 points**
     - Report date proximity: **5 points**
   - Match levels: `HIGH` (70–100), `MEDIUM` (45–69), `WEAK` (20–44), below 20 not recommended.
   - Displays match percentage, reasons, matched/unmatched attributes, and triggers in-app notifications for `HIGH` matches.
6. **Duplicate Detection**
   - Compares new submissions against same-category reports; warns the user when similarity is **75 or above**, allows submission if genuinely different, and logs a `DuplicateFlag` record for administrator review.
7. **QR Code Recovery Tags**
   - Generates unique QR identifiers (`SLF-<id>-<token>`) and PNG images via `qrcode` + `Pillow`.
   - View, download, print physical tag, or scan/validate QR code to open the item page.
8. **Live Geospatial Map (Leaflet.js)**
   - Red markers for `LOST` items, green markers for `FOUND` items, browser GPS centering with graceful permission-denial handling, manual location selection, zoom/fit controls, and clickable item popups.
9. **Claim Verification & Status Workflow**
   - Ownership claim form with secret-detail answers, explanation, and proof image upload; prevents self-claiming.
   - Server-validated lifecycle transitions: `OPEN → MATCHED → CLAIM_PENDING → CLAIMED → RETURNED → CLOSED` with full `item_status_history` timeline.
10. **In-App Notifications & Admin Control Center**
    - Notification bell, unread counter, dropdown, mark read / mark all read.
    - Admin Dashboard with 8 KPI cards, 4 Chart.js charts (Category, Status, Lost vs Found, Monthly Reports), claim approvals/rejections, duplicate flag review, user enable/disable, item management, activity logs, and notification management.

---

## Project Structure

```text
Smart-Lost-and-Found-Management/
├── app/
│   ├── __init__.py
│   ├── extensions.py
│   ├── models.py
│   ├── routes/
│   │   ├── admin.py
│   │   ├── auth.py
│   │   ├── claims.py
│   │   ├── items.py
│   │   ├── notifications.py
│   │   └── pages.py
│   ├── services/
│   │   ├── duplicate_service.py
│   │   ├── matching_service.py
│   │   ├── qr_service.py
│   │   ├── seed_service.py
│   │   └── status_service.py
│   ├── static/
│   │   ├── css/style.css
│   │   └── js/common.js
│   ├── templates/
│   │   ├── admin.html
│   │   ├── base.html
│   │   ├── browse.html
│   │   ├── dashboard.html
│   │   ├── item_detail.html
│   │   ├── item_not_found.html
│   │   ├── login.html
│   │   ├── map.html
│   │   ├── matches.html
│   │   ├── my_reports.html
│   │   ├── notifications.html
│   │   ├── profile.html
│   │   ├── register.html
│   │   └── report_form.html
│   └── utils/
│       ├── constants.py
│       ├── files.py
│       └── security.py
├── migrations/
│   ├── migrate.py
│   └── schema_mysql.sql
├── tests/
│   └── test_app.py
├── uploads/
├── config.py
├── run.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## Running on Windows & VS Code

### 1. Create and Activate the Virtual Environment

Open a PowerShell terminal in VS Code inside the project folder and run:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

*(If PowerShell blocks script activation, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

### 2. Configure `.env` for MySQL 8

Copy `.env.example` to `.env` and fill in your MySQL credentials and a new database name (so any existing database such as `smart_lost_found` remains untouched):

```env
SECRET_KEY=replace-with-a-random-secret-key
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_DATABASE=smart_lost_found_v2
MYSQL_USERNAME=root
MYSQL_PASSWORD=your_mysql_password
```

### 3. Initialize / Migrate the Database Safely

Run the non-destructive migration helper (this creates the new database if missing and creates/updates tables safely without dropping anything):

```powershell
python -m migrations.migrate
```

### 4. Start the Application

```powershell
python run.py
```

Open **http://127.0.0.1:5000** in your browser.

### 5. Default Accounts & Creating an Administrator Account

When starting with an empty database, `run.py` seeds initial accounts if they do not already exist:
- **Admin**: `admin@smartlostfound.local` / `Admin123!`
- **Student User**: `user@smartlostfound.local` / `User123!`

To create an additional administrator account securely from PowerShell:

```powershell
python -c "from run import app; from app.extensions import db, bcrypt; from app.models import User; app.app_context().push(); u=User(name='Campus Admin', email='newadmin@campus.edu', password_hash=bcrypt.generate_password_hash('StrongPass123!').decode(), role='ADMIN', enabled=True); db.session.add(u); db.session.commit(); print('Created admin:', u.email)"
```

### 6. Run Automated Tests

```powershell
python -m pytest -v
```

---

## Troubleshooting

- **`Access denied for user 'root'@'localhost'`**: Check `MYSQL_USERNAME` and `MYSQL_PASSWORD` in `.env`.
- **`Can't connect to MySQL server`**: Ensure the MySQL 8 service is running in Windows Services (`services.msc` -> `MySQL80` or `MySQL84`).
- **`Execution of scripts is disabled` on `.venv\Scripts\Activate.ps1`**: Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` in PowerShell.
- **Port 5000 already in use**: Set `FLASK_PORT=5050` in `.env` and restart `python run.py`.
