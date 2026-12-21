-- Sample Email Schedule Configurations
-- Run this AFTER running the main schema file

-- Update the sample schedules with more detailed configurations
UPDATE email_schedules 
SET schedule_config = '{
    "type": "appointment_reminder",
    "days_ahead": 7,
    "trigger_type": "cron",
    "hour": 9,
    "minute": 0,
    "day_of_week": "mon",
    "description": "Every Monday at 9:00 AM",
    "appointment_filters": {
        "status": ["scheduled"],
        "exclude_cancelled": true
    }
}' 
WHERE name = 'Weekly Appointment Reminders';

UPDATE email_schedules 
SET schedule_config = '{
    "type": "appointment_reminder", 
    "days_ahead": 1,
    "trigger_type": "cron",
    "hour": 10,
    "minute": 0,
    "day_of_week": "*",
    "description": "Every day at 10:00 AM",
    "appointment_filters": {
        "status": ["scheduled"],
        "exclude_cancelled": true
    }
}' 
WHERE name = 'Daily Appointment Reminders';

-- Add more sample schedules for different use cases
INSERT INTO email_schedules (
    name, 
    description, 
    email_subject, 
    email_content, 
    schedule_type, 
    schedule_config, 
    created_by
) VALUES 
(
    'Monthly Newsletter',
    'Send monthly newsletter to all active patients',
    'Monthly Newsletter - {month_year}',
    'Dear {patient_name},\n\nWelcome to our monthly newsletter!\n\nThis month we have some exciting updates:\n- New treatment options available\n- Office hours update\n- Patient success stories\n\nThank you for choosing Braces on College for your orthodontic care.\n\nBest regards,\nDr. Smith and the Team',
    'custom',
    '{
        "type": "custom",
        "trigger_type": "cron",
        "hour": 14,
        "minute": 0,
        "day_of_week": "mon",
        "day_of_month": 1,
        "description": "First Monday of every month at 2:00 PM",
        "target_audience": "all_active_patients"
    }',
    'system'
),
(
    'Payment Reminder',
    'Send payment reminders to patients with outstanding balances',
    'Payment Reminder - Account Balance',
    'Dear {patient_name},\n\nThis is a friendly reminder that you have an outstanding balance on your account.\n\nPlease contact our office to discuss payment options or to make a payment.\n\nWe appreciate your prompt attention to this matter.\n\nBest regards,\nBraces on College Billing Department',
    'custom',
    '{
        "type": "custom",
        "trigger_type": "cron",
        "hour": 11,
        "minute": 0,
        "day_of_week": "fri",
        "description": "Every Friday at 11:00 AM",
        "target_audience": "patients_with_outstanding_balance"
    }',
    'system'
),
(
    'Treatment Progress Check',
    'Send check-in emails to patients mid-treatment',
    'Treatment Progress Check-in',
    'Dear {patient_name},\n\nWe hope your orthodontic treatment is going well!\n\nThis is a quick check-in to see how you are doing and if you have any questions or concerns.\n\nPlease don''t hesitate to contact us if you need any assistance.\n\nBest regards,\nBraces on College Team',
    'custom',
    '{
        "type": "custom",
        "trigger_type": "interval",
        "days": 30,
        "description": "Every 30 days",
        "target_audience": "patients_in_active_treatment"
    }',
    'system'
) ON CONFLICT DO NOTHING;

-- Create a view for easier querying of schedule configurations
CREATE OR REPLACE VIEW email_schedule_summary AS
SELECT 
    id,
    name,
    description,
    schedule_type,
    is_active,
    created_at,
    updated_at,
    schedule_config->>'description' as schedule_description,
    schedule_config->>'trigger_type' as trigger_type,
    schedule_config->>'days_ahead' as days_ahead,
    CASE 
        WHEN schedule_config->>'trigger_type' = 'cron' THEN 
            CONCAT('Every ', 
                CASE schedule_config->>'day_of_week'
                    WHEN '*' THEN 'day'
                    WHEN 'mon' THEN 'Monday'
                    WHEN 'tue' THEN 'Tuesday'
                    WHEN 'wed' THEN 'Wednesday'
                    WHEN 'thu' THEN 'Thursday'
                    WHEN 'fri' THEN 'Friday'
                    WHEN 'sat' THEN 'Saturday'
                    WHEN 'sun' THEN 'Sunday'
                    ELSE schedule_config->>'day_of_week'
                END,
                ' at ',
                schedule_config->>'hour',
                ':',
                LPAD(schedule_config->>'minute', 2, '0')
            )
        WHEN schedule_config->>'trigger_type' = 'interval' THEN 
            CONCAT('Every ', schedule_config->>'days', ' days')
        ELSE 'Custom schedule'
    END as human_readable_schedule
FROM email_schedules;

-- Grant access to the view
GRANT SELECT ON email_schedule_summary TO authenticated;
