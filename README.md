# Braces Practice Manager

A full-stack practice management system built for an orthodontic office (originally for **Braces on College**). Staff use it to manage patients, appointments, treatment plans, payments, clinical images and automated patient email from one web app.

![Python](https://img.shields.io/badge/python-3.11-blue) ![Flask](https://img.shields.io/badge/Flask-2.3-black) ![Supabase](https://img.shields.io/badge/DB-Supabase%20Postgres-3ECF8E) ![Auth0](https://img.shields.io/badge/auth-Auth0-EB5424) ![Stripe](https://img.shields.io/badge/payments-Stripe-635BFF)

## Features

**Patients**
- Patient records with contact details, insurance and emergency contacts
- Patient onboarding form
- Clinical assessments for each patient
- Dated, editable general notes
- Image gallery for clinical photos stored in Supabase Storage, with upload, captions, download and delete
- Live patient search

**Scheduling**
- Appointment booking and editing, with configurable appointment types
- Calendar view
- Dashboard with upcoming appointments and practice activity
- One-click appointment reminder emails sent through SendGrid

**Treatment and billing**
- Treatment plans with costs, linked to each patient
- Payment tracking for each treatment
- Saved card on file via Stripe SetupIntents, with payment status shown on the patient page

**Automation**
- Recurring email schedules that admins create, edit, pause, test and delete in the UI
- A secret-protected cron endpoint (`/cron/run-schedules`) that runs due schedules. It's built for Google Cloud Scheduler or any external cron, so nothing needs to run in the background between requests
- A log of every scheduled send

**Admin and security**
- Single sign-on through Auth0, with `admin` and `staff` roles. Accounts without a role are blocked
- Admin-only pages for settings and email schedules
- After login, Auth0 identities are exchanged for Supabase JWTs, so frontend database access goes through Supabase Row Level Security
- Postgres triggers keep audit logs of changes to patients, appointments and notes
- Customizable practice settings, such as the app name and dropdown lists, stored in the database

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11, Flask, Gunicorn |
| Database and storage | Supabase (PostgreSQL, Storage, Row Level Security) |
| Auth | Auth0 (OIDC) and Supabase JWTs |
| Payments | Stripe (SetupIntents, Stripe.js) |
| Email | SendGrid |
| Frontend | Jinja2 templates, vanilla JS, custom CSS |
| Deployment | Docker on Google Cloud Run (with Cloud Scheduler), or Render |

## Architecture

```
Browser ──► Flask (app.py) ──► Supabase Postgres / Storage
   │            │
   │            ├──► Auth0      (login, roles)
   │            ├──► Stripe     (SetupIntents, payment methods)
   │            └──► SendGrid   (reminders, scheduled email)
   │
   └──► Stripe.js (card entry; card data never touches the server)

Cloud Scheduler ──POST /cron/run-schedules (X-Cron-Secret)──► email_scheduler.py
```

## Getting started

### Prerequisites

- Python 3.11+
- Free or trial accounts with [Supabase](https://supabase.com), [Auth0](https://auth0.com), [Stripe](https://stripe.com) (test mode is fine) and [SendGrid](https://sendgrid.com)

### 1. Install

```bash
git clone https://github.com/mattallen26/braces-practice-manager.git
cd braces-practice-manager
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp env.example .env
```

Fill in `.env`. It's gitignored, so keys stay off GitHub.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Flask session signing key |
| `SUPABASE_URL`, `SUPABASE_KEY` | Supabase project URL and anon key |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-side access to storage and the scheduler (keep secret) |
| `SUPABASE_JWT_SECRET` | Signs Supabase JWTs issued after Auth0 login |
| `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, `AUTH0_CLIENT_SECRET` | Auth0 application credentials |
| `AUTH0_CALLBACK_URL`, `AUTH0_AUDIENCE` | Auth0 redirect URL and API audience |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY` | Stripe API keys |
| `SENDGRID_API_KEY`, `FROM_EMAIL` | SendGrid key and verified sender address |
| `CRON_SECRET` | Shared secret the cron endpoint checks |

### 3. Set up the database

Run these SQL files in the Supabase SQL editor:

| File | Creates |
|---|---|
| `supabase_settings_table.sql` | Practice settings |
| `create_assessment_table.sql`, `add_assessment_fields.sql`, `add_additional_assessment_fields.sql` | Patient assessments |
| `email_schedules_schema.sql`, `email_schedules_functions.sql` | Email scheduling and logs |
| `email_schedules_samples.sql` | Optional sample schedules |
| `simple_patients_logging.sql`, `simple_appointments_logging.sql`, `simple_general_notes_logging.sql` | Audit-log triggers |
| `performance_indexes.sql` | Indexes |
| `secure_rls_policies.sql` | Row Level Security policies. **Run this last**, after all tables exist. It replaces every existing policy on the app's tables |

The app also expects these core tables: `patients`, `appointments`, `treatments`, `payments` and `general_notes`. In Supabase Storage, create a bucket named `patient-images`.

See [`AUTH0_SUPABASE_JWT_SETUP.md`](AUTH0_SUPABASE_JWT_SETUP.md) for configuring Auth0 roles and the Supabase JWT exchange, and [`SETTINGS_SETUP.md`](SETTINGS_SETUP.md) for practice settings.

### 4. Run

```bash
python app.py
```

Then open <http://localhost:5001>. You'll be redirected to Auth0 to sign in. Every user needs an `admin` or `staff` role in Auth0. Anyone without one gets a 403 page. Role changes take effect the next time the user signs in.

## Deployment

**Google Cloud Run** (recommended)

```bash
gcloud run deploy braces-practice-manager --source . --region us-central1
```

Set the environment variables on the service. Then create a Cloud Scheduler job that sends a `POST` request to `/cron/run-schedules` with the header `X-Cron-Secret: <your CRON_SECRET>`.

**Render**

`render.yaml` and `Procfile` are included. Connect the repo, then add the environment variables in the Render dashboard.

For production, add your deployed URL to the Auth0 application's allowed callback and logout URLs, and update `AUTH0_CALLBACK_URL`.

## Project structure

```
app.py                  Flask app: routes, Supabase access, Stripe, SendGrid
auth0_auth.py           Auth0 login flow and decorators
auth0_jwt_handler.py    Exchanges Auth0 identities for Supabase JWTs
auth0_config.py         Auth0 settings loaded from the environment
email_scheduler.py      Runs due email schedules (called by cron)
templates/              Jinja2 pages: dashboard, patients, calendar, payments, settings…
static/                 CSS and Supabase client JS
*.sql                   Supabase schema, functions, triggers and indexes
Dockerfile              Container for Cloud Run
render.yaml, Procfile   Render deployment
```

## Security notes

- All credentials come from environment variables. None are committed.
- Card details are collected by Stripe.js and never reach this server.
- The cron endpoint rejects requests that don't include the shared secret.
- Patient data is sensitive health information. A real deployment needs Row Level Security on every table and HIPAA-appropriate hosting and agreements.
