# RuralConnect

**Tagline:** Connecting People. Creating Opportunities.  
**Mission:** Every person deserves an opportunity to work.

RuralConnect is a production-oriented, All-India employment and job connection platform built with **Python (Flask)**, **PostgreSQL**, **Bootstrap 5**, and a custom **Neumorphism (Soft UI)** design system. It connects educated job seekers, non-formally educated workers, daily-wage labourers, skilled tradespeople, and freshers with companies, factories, shops, contractors, farmers, hotels, and individual employers across all 28 Indian States and 8 Union Territories.

---

## Key Features

- **Inclusive Job Access:** Supports full-time, part-time, temporary, contract, seasonal, daily-wage, and weekly-wage work. Resumes and degrees are never mandatory for daily-wage or general labour roles.
- **Online Application + Direct Phone Calling:** Candidates can apply online with full status tracking (`Pending`, `Viewed`, `Shortlisted`, `Accepted`, `Rejected`, `Withdrawn`) or tap **Call Employer** (`tel:`) directly from mobile devices. Employers control phone visibility.
- **Dedicated Daily Wage Section:** Covers Agricultural Workers, Construction Workers, Factory Helpers, Drivers, Delivery Workers, Electricians, Plumbers, Painters, Carpenters, Welders, Housekeeping, General Labourers, Loading/Unloading, and Hotel Workers.
- **All-India Hierarchical Location Database:** `Country -> State/UT -> District -> Taluk/Tehsil -> Village/City` seeded across all 36 States and Union Territories with dependent dropdown filtering.
- **Multilingual Architecture:** Centralized JSON translation system (`translations/`) targeting 35 Indian languages. Ships with complete starter UI translations for **English (`en`)**, **Hindi (`hi`)**, and **Kannada (`kn`)**, starter navigation translations for **Tamil (`ta`)**, **Telugu (`te`)**, **Marathi (`mr`)**, **Bengali (`bn`)**, **Gujarati (`gu`)**, and **Punjabi (`pa`)**, and automatic English fallback while preserving URL search filters.
- **Role-Based Security & Verification:**
  - Three roles: `seeker`, `employer`, `admin` (public registration cannot create admin accounts).
  - Employer document verification workflow (`GST`, `Trade License`, `PAN`, `Udyam/MSME`, `Panchayat Letter`, `Masked Aadhaar`) reviewed by administrators.
  - Private document storage outside `static/` served only via access-controlled routes.
  - Rate limiting on login, registration, and password reset endpoints; CSRF protection; Werkzeug password hashing; security audit logs; account deletion workflow.
- **REST API Blueprint (`/api/...`):** Full JSON endpoints for auth, jobs, applications, saved jobs, profiles, locations, categories, notifications, complaints, and admin stats.

---

## Project Structure

```
RuralConnect/
├── app/
│   ├── __init__.py          # Flask application factory, CLI commands, error handlers
│   ├── extensions.py        # SQLAlchemy, Migrate, LoginManager, CSRF, Limiter
│   ├── models/              # User, Location, JobSeekerProfile, EmployerProfile, Job, Application, Notification, AuditLog, Complaint
│   ├── routes/              # auth, public, jobs, applications, seeker, employer, admin, api
│   ├── services/            # translation, job_search, verification, notifications, security, seeding
│   ├── templates/           # Neumorphic Jinja2 templates (public, auth, seeker, employer, admin)
│   └── static/              # css/neumorphism.css, js/main.js, images/logo.svg & favicon.svg
├── translations/            # registry.json + en.json, hi.json, kn.json, ta.json, te.json, mr.json, bn.json, gu.json, pa.json
├── migrations/              # Alembic database migrations
├── tests/                   # Automated pytest test suite
├── config.py                # Development, Testing, Production configurations
├── run.py                   # Application entry point (gunicorn run:app)
├── seed.py                  # Standalone idempotent All-India seeding script
├── requirements.txt
├── Procfile
├── render.yaml              # Render Blueprint (Web Service + PostgreSQL)
└── .env.example
```

---

## Local Setup (PostgreSQL)

1. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Set `DATABASE_URL` to your local PostgreSQL database `ruralconnect_db`:
   ```
   DATABASE_URL=postgresql://postgres:yourpassword@localhost:5432/ruralconnect_db
   SECRET_KEY=your-random-secret-key
   FLASK_ENV=development
   ```

4. **Run database migrations & seed India locations/categories/skills:**
   ```bash
   flask --app run.py db upgrade
   flask --app run.py seed-db
   ```

5. **Create an administrator account securely via CLI:**
   ```bash
   flask --app run.py create-admin
   ```

6. **Run the development server:**
   ```bash
   python run.py
   ```

---

## Running Automated Tests

```bash
pytest -v
```
Tests run against `TEST_DATABASE_URL` (PostgreSQL) if provided, or an isolated in-memory database during local unit testing.

---

## GitHub-to-Render Production Deployment

### 1. Push Code to GitHub
```bash
git init
git add .
git commit -m "Initial RuralConnect application"
git branch -M main
git remote add origin https://github.com/<your-username>/ruralconnect.git
git push -u origin main
```

### 2. Deploy Using Render Blueprint (`render.yaml`)
1. Sign in to [Render](https://render.com) and click **New + -> Blueprint**.
2. Connect your GitHub repository containing `render.yaml`.
3. Render automatically provisions:
   - **PostgreSQL database** (`ruralconnect-db` / `ruralconnect_db`)
   - **Web service** (`ruralconnect-web`) with:
     - Build Command: `pip install -r requirements.txt`
     - Pre-Deploy Command: `flask --app run.py db upgrade`
     - Start Command: `gunicorn run:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60`
     - Health Check Path: `/health`
     - Auto-generated `SECRET_KEY` and linked `DATABASE_URL` (`postgres://` is automatically normalized to `postgresql://` in `config.py`).

### 3. Initial Post-Deploy Setup (One-Time)
From the Render Web Service **Shell** tab:
```bash
flask --app run.py seed-db
flask --app run.py create-admin
```
Do **not** drop or recreate production tables during subsequent deploys; `flask --app run.py db upgrade` runs incremental migrations safely.

### 4. Render Persistent File Storage Note
Render's default container filesystem is **ephemeral**: local uploaded files (optional seeker resumes, photos, and employer verification documents stored under `UPLOAD_FOLDER`) do not persist across container restarts or redeployments on the free tier.
- **Recommended production options:**
  1. Attach a **Render Persistent Disk** and set `UPLOAD_FOLDER=/var/data/ruralconnect/uploads`, OR
  2. Integrate **Cloudflare R2 / AWS S3 / Backblaze B2** (using signed private URLs so private documents are never publicly exposed).
