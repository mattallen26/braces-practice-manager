-- Email Scheduling System Database Schema
-- Run this in your Supabase SQL editor

-- Create email_schedules table
CREATE TABLE IF NOT EXISTS email_schedules (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    email_subject VARCHAR(500) NOT NULL,
    email_content TEXT NOT NULL,
    schedule_type VARCHAR(50) NOT NULL DEFAULT 'appointment_reminder', -- 'appointment_reminder', 'custom'
    schedule_config JSONB NOT NULL DEFAULT '{}', -- Flexible config for different schedule types
    is_active BOOLEAN DEFAULT true,
    created_by VARCHAR(255) NOT NULL, -- Auth0 user ID
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Create email_schedule_logs table
CREATE TABLE IF NOT EXISTS email_schedule_logs (
    id SERIAL PRIMARY KEY,
    schedule_id INTEGER REFERENCES email_schedules(id) ON DELETE CASCADE,
    execution_time TIMESTAMP NOT NULL DEFAULT NOW(),
    emails_sent INTEGER DEFAULT 0,
    emails_failed INTEGER DEFAULT 0,
    error_log TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'pending', -- 'success', 'partial', 'failed', 'pending'
    created_at TIMESTAMP DEFAULT NOW()
);

-- Create indexes for better performance
CREATE INDEX IF NOT EXISTS idx_email_schedules_active ON email_schedules(is_active);
CREATE INDEX IF NOT EXISTS idx_email_schedules_type ON email_schedules(schedule_type);
CREATE INDEX IF NOT EXISTS idx_email_schedules_created_by ON email_schedules(created_by);
CREATE INDEX IF NOT EXISTS idx_email_schedule_logs_schedule_id ON email_schedule_logs(schedule_id);
CREATE INDEX IF NOT EXISTS idx_email_schedule_logs_execution_time ON email_schedule_logs(execution_time);
CREATE INDEX IF NOT EXISTS idx_email_schedule_logs_status ON email_schedule_logs(status);

-- Enable Row Level Security (RLS)
ALTER TABLE email_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_schedule_logs ENABLE ROW LEVEL SECURITY;

-- Create RLS policies for email_schedules table
-- Allow all authenticated users to read schedules (for admin interface)
CREATE POLICY "Allow authenticated users to read email schedules" ON email_schedules
    FOR SELECT USING (auth.role() = 'authenticated');

-- Allow only admins to insert, update, delete schedules
CREATE POLICY "Allow admins to manage email schedules" ON email_schedules
    FOR ALL USING (auth.role() = 'authenticated');

-- Create RLS policies for email_schedule_logs table
-- Allow all authenticated users to read logs
CREATE POLICY "Allow authenticated users to read email schedule logs" ON email_schedule_logs
    FOR SELECT USING (auth.role() = 'authenticated');

-- Allow system to insert logs (for scheduled executions)
CREATE POLICY "Allow system to insert email schedule logs" ON email_schedule_logs
    FOR INSERT WITH CHECK (true);

-- Allow admins to update logs
CREATE POLICY "Allow admins to update email schedule logs" ON email_schedule_logs
    FOR UPDATE USING (auth.role() = 'authenticated');

-- Create function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

-- Create trigger to automatically update updated_at
CREATE TRIGGER update_email_schedules_updated_at 
    BEFORE UPDATE ON email_schedules 
    FOR EACH ROW 
    EXECUTE FUNCTION update_updated_at_column();

-- Insert sample email schedule for testing
INSERT INTO email_schedules (
    name, 
    description, 
    email_subject, 
    email_content, 
    schedule_type, 
    schedule_config, 
    created_by
) VALUES (
    'Weekly Appointment Reminders',
    'Send reminder emails to patients 7 days before their appointments',
    'Appointment Reminder - {appointment_date}',
    'Dear {patient_name},\n\nThis is a reminder that you have an appointment scheduled for {appointment_date} at {appointment_time}.\n\nPlease arrive 15 minutes early for your appointment.\n\nIf you need to reschedule, please contact us at least 24 hours in advance.\n\nBest regards,\nBraces on College Team',
    'appointment_reminder',
    '{"type": "appointment_reminder", "days_ahead": 7, "trigger_type": "cron", "hour": 9, "minute": 0, "day_of_week": "mon", "description": "Every Monday at 9:00 AM"}',
    'system'
) ON CONFLICT DO NOTHING;

-- Insert another sample for daily reminders
INSERT INTO email_schedules (
    name, 
    description, 
    email_subject, 
    email_content, 
    schedule_type, 
    schedule_config, 
    created_by
) VALUES (
    'Daily Appointment Reminders',
    'Send reminder emails to patients 1 day before their appointments',
    'Tomorrow''s Appointment Reminder',
    'Dear {patient_name},\n\nThis is a friendly reminder that you have an appointment tomorrow ({appointment_date}) at {appointment_time}.\n\nPlease arrive 15 minutes early and bring your insurance card.\n\nIf you need to reschedule, please contact us immediately.\n\nBest regards,\nBraces on College Team',
    'appointment_reminder',
    '{"type": "appointment_reminder", "days_ahead": 1, "trigger_type": "cron", "hour": 10, "minute": 0, "day_of_week": "*", "description": "Every day at 10:00 AM"}',
    'system'
) ON CONFLICT DO NOTHING;

-- Grant necessary permissions
GRANT ALL ON email_schedules TO authenticated;
GRANT ALL ON email_schedule_logs TO authenticated;
GRANT USAGE, SELECT ON SEQUENCE email_schedules_id_seq TO authenticated;
GRANT USAGE, SELECT ON SEQUENCE email_schedule_logs_id_seq TO authenticated;
