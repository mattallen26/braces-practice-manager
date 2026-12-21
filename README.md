# Braces on College - Orthodontic Management System

A modern Flask application for orthodontic practice management, inspired by Alo Yoga's clean design aesthetic.

## Features

- **Staff Authentication**: Secure login system with role-based access
- **Patient Management**: Add, view, and manage patient records
- **Appointment Scheduling**: Schedule and track appointments
- **Staff Management**: Admin can manage staff accounts (admin only)
- **Modern UI**: Clean, responsive design inspired by Alo Yoga

## Setup Instructions

### 1. Supabase Setup

First, create a new project in [Supabase](https://supabase.com):

1. Go to https://supabase.com and create a new project
2. Once created, go to the SQL Editor in your Supabase dashboard
3. Copy and paste the contents of `supabase_tables.sql` into the SQL Editor
4. Run the SQL to create all tables and sample data
5. Go to Settings > API to get your project URL and anon key

### 2. Environment Variables

1. Copy `env.example` to `.env`:
   ```bash
   cp env.example .env
   ```

2. Update `.env` with your Supabase credentials:
   ```
   SUPABASE_URL=https://your-project-ref.supabase.co
   SUPABASE_KEY=your-anon-key-here
   SECRET_KEY=your-secret-key-here
   PORT=5000
   ```

### 3. Local Development

1. Create and activate virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Generate password hashes for default users:
   ```bash
   python3 generate_password.py
   ```
   Copy the generated hashes and update them in `supabase_tables.sql`

4. Run the application:
   ```bash
   python3 app.py
   ```

5. Visit http://localhost:5000

### 4. Default Login Credentials

After running the SQL setup, you can login with:

- **Admin**: admin@bracesoncollege.com / admin123
- **Doctor**: dr.smith@bracesoncollege.com / doctor123  
- **Staff**: jane@bracesoncollege.com / staff123

> **Note**: Change these passwords in production!

## Deployment to Render

1. Connect your GitHub repository to Render
2. Create a new Web Service
3. Use the following settings:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn --bind 0.0.0.0:$PORT app:app`
4. Add environment variables in Render dashboard:
   - `SUPABASE_URL`
   - `SUPABASE_KEY`
   - `SECRET_KEY`

## File Structure

```
bracesoncollege/
├── app.py                 # Main Flask application
├── requirements.txt       # Python dependencies
├── supabase_tables.sql    # Database schema and sample data
├── generate_password.py   # Helper to generate password hashes
├── static/
│   └── css/
│       └── main.css      # Alo Yoga inspired styles
├── templates/
│   ├── base.html         # Base template
│   ├── login.html        # Login page
│   ├── dashboard.html    # Main dashboard
│   ├── patients.html     # Patient list
│   ├── patient_form.html # Add patient form
│   ├── appointments.html # Appointments list
│   ├── appointment_form.html # Schedule appointment form
│   ├── staff.html        # Staff management (admin only)
│   └── staff_form.html   # Add staff form (admin only)
├── render.yaml           # Render deployment config
├── Procfile             # Process file for deployment
└── runtime.txt          # Python version specification
```

## Technology Stack

- **Backend**: Flask, Supabase (PostgreSQL)
- **Frontend**: HTML, CSS (Alo Yoga inspired), JavaScript
- **Authentication**: Flask sessions with password hashing
- **Deployment**: Render.com

## Security Features

- Password hashing using Werkzeug
- Session-based authentication
- Role-based access control (admin vs staff)
- Environment variable configuration
- Input validation and error handling 

## Environment Variables

This application uses the following environment variables. Copy  to  and fill in your actual values:

### Required Environment Variables

- **SUPABASE_URL**: Your Supabase project URL
- **SUPABASE_KEY**: Your Supabase anon key
- **STRIPE_SECRET_KEY**: Your Stripe secret key (starts with sk_test_ or sk_live_)
- **SENDGRID_API_KEY**: Your SendGrid API key (starts with SG.)
- **FROM_EMAIL**: Email address to send emails from
- **AUTH0_DOMAIN**: Your Auth0 domain (e.g., your-domain.auth0.com)
- **AUTH0_CLIENT_ID**: Your Auth0 application client ID
- **AUTH0_CLIENT_SECRET**: Your Auth0 application client secret
- **AUTH0_CALLBACK_URL**: Auth0 callback URL (usually http://localhost:5001/auth0/callback)
- **AUTH0_AUDIENCE**: Auth0 API audience URL

### Optional Environment Variables

- **SECRET_KEY**: Flask secret key (defaults to dev key if not set)
- **PORT**: Port to run the application on (defaults to 5001)

### Setup Instructions

1. Copy the example environment file:
   ```bash
   cp env.example .env
   ```

2. Edit  with your actual API keys and configuration values

3. Install dependencies and run the application:
   ```bash
   source venv/bin/activate
   pip install -r requirements.txt
   python app.py
   ```


## Environment Variables

This application uses the following environment variables. Copy `env.example` to `.env` and fill in your actual values:

### Required Environment Variables

- **SUPABASE_URL**: Your Supabase project URL
- **SUPABASE_KEY**: Your Supabase anon key
- **STRIPE_SECRET_KEY**: Your Stripe secret key (starts with sk_test_ or sk_live_)
- **SENDGRID_API_KEY**: Your SendGrid API key (starts with SG.)
- **FROM_EMAIL**: Email address to send emails from
- **AUTH0_DOMAIN**: Your Auth0 domain (e.g., your-domain.auth0.com)
- **AUTH0_CLIENT_ID**: Your Auth0 application client ID
- **AUTH0_CLIENT_SECRET**: Your Auth0 application client secret
- **AUTH0_CALLBACK_URL**: Auth0 callback URL (usually http://localhost:5001/auth0/callback)
- **AUTH0_AUDIENCE**: Auth0 API audience URL

### Optional Environment Variables

- **SECRET_KEY**: Flask secret key (defaults to dev key if not set)
- **PORT**: Port to run the application on (defaults to 5001)

### Setup Instructions

1. Copy the example environment file:
   ```bash
   cp env.example .env
   ```

2. Edit `.env` with your actual API keys and configuration values

3. Install dependencies and run the application:
   ```bash
   source venv/bin/activate
   pip install -r requirements.txt
   python app.py
   ```
