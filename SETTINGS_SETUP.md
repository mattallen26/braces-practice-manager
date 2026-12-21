# Settings Feature Setup Instructions

## Overview
A new admin-only settings page has been added to the application. This allows admin users to:
- Configure the application name displayed in the navigation bar
- Configure which appointment durations are available when scheduling appointments

## Database Setup

### 1. Create the Settings Table in Supabase

Go to your Supabase project's SQL Editor and run the SQL from `supabase_settings_table.sql`:

```sql
-- Settings table for application configuration
CREATE TABLE IF NOT EXISTS settings (
    id SERIAL PRIMARY KEY,
    setting_key VARCHAR(100) UNIQUE NOT NULL,
    setting_value TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Insert default settings
INSERT INTO settings (setting_key, setting_value, description) VALUES
('app_name', 'Braces on College', 'Application name displayed in navigation'),
('appointment_length_30', 'enabled', '30-minute appointment duration'),
('appointment_length_45', 'enabled', '45-minute appointment duration'),
('appointment_length_60', 'enabled', '60-minute appointment duration'),
('appointment_length_90', 'enabled', '90-minute appointment duration')
ON CONFLICT (setting_key) DO NOTHING;

-- Create updated_at trigger
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_settings_updated_at BEFORE UPDATE ON settings
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
```

### 2. Access the Settings Page

**Important:** Only users with the `admin` role in Auth0 can access the settings page.

1. Make sure your Auth0 user has the `Admin` role assigned
2. Log in to the application
3. Navigate to the Settings page (visible in the sidebar for admin users only)

### 3. Configure Settings

#### Application Name
1. On the Settings page, you'll see an "Application Name" field
2. Enter your desired application name (e.g., "Westwater Orthodontics")
3. Click "Save Name"
4. The page will reload and the new name will appear in the navigation bar

#### Appointment Length Options
1. On the Settings page, you'll see checkboxes for different appointment durations
2. Check/uncheck the durations you want to make available (30, 45, 60, 90 minutes)
3. Changes are saved automatically when you toggle a checkbox
4. These options will immediately be available in appointment creation and editing forms

## Features Added

### New Files Created:
- `supabase_settings_table.sql` - SQL script to create settings table
- `templates/settings.html` - Admin settings page template
- `SETTINGS_SETUP.md` - This setup guide

### Modified Files:
- `app.py` - Added settings routes, API endpoints, and helper functions
- `templates/base.html` - Updated to use dynamic app name and show settings link for admins
- `templates/appointment_form.html` - Updated to use dynamic appointment lengths
- `templates/appointment_edit.html` - Updated to use dynamic appointment lengths

### New Routes:
- `GET /settings` - Admin-only settings page
- `GET /api/settings/<setting_key>` - Get individual setting
- `PUT /api/settings/<setting_key>` - Update individual setting (admin only)
- `GET /api/settings` - Get all settings

### New Helper Functions:
- `get_app_name()` - Gets application name from settings
- `get_available_appointment_lengths()` - Gets list of enabled appointment durations
- Both functions are available in all templates via context processor

## Database Structure

The `settings` table has the following structure:

| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| setting_key | VARCHAR(100) | Unique identifier for the setting |
| setting_value | TEXT | The setting value |
| description | TEXT | Description of what the setting does |
| created_at | TIMESTAMP | When the setting was created |
| updated_at | TIMESTAMP | When the setting was last updated |

## How It Works

### Application Name
- The `get_app_name()` function retrieves the app name from the settings table
- This is injected into all templates via the `inject_app_name()` context processor
- The navigation bar and page titles automatically use this dynamic name

### Appointment Lengths
- The `get_available_appointment_lengths()` function queries the settings table for enabled appointment durations
- This list is injected into all templates via the context processor
- Appointment forms loop through this list to generate duration options
- Only enabled durations appear in the appointment creation and editing forms

## Security

- Only admin users (with `role='admin'` in Auth0) can access the settings page
- Only admin users can update settings via the API
- All users can read settings (used for displaying app name and appointment lengths)
- The `@admin_required` decorator enforces admin-only access

## Future Enhancements

Additional settings can be easily added by:
1. Inserting a new row in the `settings` table with the new `setting_key`
2. Adding UI controls in `templates/settings.html`
3. Using the existing API endpoints to read/update the setting
4. Adding helper functions if needed and making them available via context processor
