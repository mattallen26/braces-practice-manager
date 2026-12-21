-- Email Schedule Management Functions
-- Run this AFTER running the schema and samples files

-- Function to get appointments for email scheduling
CREATE OR REPLACE FUNCTION get_appointments_for_email_schedule(
    schedule_config JSONB
)
RETURNS TABLE (
    appointment_id INTEGER,
    patient_id INTEGER,
    patient_name TEXT,
    patient_email TEXT,
    appointment_date DATE,
    appointment_time TIME,
    appointment_status TEXT
) AS $$
DECLARE
    days_ahead INTEGER;
    target_date DATE;
BEGIN
    -- Extract days_ahead from schedule config
    days_ahead := COALESCE((schedule_config->>'days_ahead')::INTEGER, 7);
    
    -- Calculate target date
    target_date := CURRENT_DATE + INTERVAL '1 day' * days_ahead;
    
    -- Return appointments for the target date
    RETURN QUERY
    SELECT 
        a.id as appointment_id,
        a.patient_id,
        CONCAT(p.first_name, ' ', p.last_name) as patient_name,
        p.email as patient_email,
        a.appointment_date::DATE as appointment_date,
        a.appointment_time::TIME as appointment_time,
        a.status as appointment_status
    FROM appointments a
    JOIN patients p ON a.patient_id = p.id
    WHERE a.appointment_date::DATE = target_date
        AND a.status = 'scheduled'
        AND p.email IS NOT NULL
        AND p.email != ''
        AND p.status = 'active';
END;
$$ LANGUAGE plpgsql;

-- Function to log email schedule execution
CREATE OR REPLACE FUNCTION log_email_schedule_execution(
    p_schedule_id INTEGER,
    p_emails_sent INTEGER DEFAULT 0,
    p_emails_failed INTEGER DEFAULT 0,
    p_error_log TEXT DEFAULT NULL
)
RETURNS INTEGER AS $$
DECLARE
    log_id INTEGER;
    execution_status VARCHAR(50);
BEGIN
    -- Determine status based on results
    IF p_emails_failed = 0 THEN
        execution_status := 'success';
    ELSIF p_emails_sent > 0 THEN
        execution_status := 'partial';
    ELSE
        execution_status := 'failed';
    END IF;
    
    -- Insert log entry
    INSERT INTO email_schedule_logs (
        schedule_id,
        execution_time,
        emails_sent,
        emails_failed,
        error_log,
        status
    ) VALUES (
        p_schedule_id,
        NOW(),
        p_emails_sent,
        p_emails_failed,
        p_error_log,
        execution_status
    ) RETURNING id INTO log_id;
    
    RETURN log_id;
END;
$$ LANGUAGE plpgsql;

-- Function to get active email schedules
CREATE OR REPLACE FUNCTION get_active_email_schedules()
RETURNS TABLE (
    id INTEGER,
    name VARCHAR(255),
    description TEXT,
    email_subject VARCHAR(500),
    email_content TEXT,
    schedule_type VARCHAR(50),
    schedule_config JSONB,
    created_by VARCHAR(255),
    created_at TIMESTAMP,
    updated_at TIMESTAMP
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        es.id,
        es.name,
        es.description,
        es.email_subject,
        es.email_content,
        es.schedule_type,
        es.schedule_config,
        es.created_by,
        es.created_at,
        es.updated_at
    FROM email_schedules es
    WHERE es.is_active = true
    ORDER BY es.created_at DESC;
END;
$$ LANGUAGE plpgsql;

-- Function to get email schedule statistics
CREATE OR REPLACE FUNCTION get_email_schedule_stats(p_schedule_id INTEGER)
RETURNS TABLE (
    total_executions INTEGER,
    successful_executions INTEGER,
    failed_executions INTEGER,
    total_emails_sent INTEGER,
    total_emails_failed INTEGER,
    last_execution TIMESTAMP,
    success_rate NUMERIC
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        COUNT(*)::INTEGER as total_executions,
        COUNT(CASE WHEN status = 'success' THEN 1 END)::INTEGER as successful_executions,
        COUNT(CASE WHEN status = 'failed' THEN 1 END)::INTEGER as failed_executions,
        COALESCE(SUM(emails_sent), 0)::INTEGER as total_emails_sent,
        COALESCE(SUM(emails_failed), 0)::INTEGER as total_emails_failed,
        MAX(execution_time) as last_execution,
        CASE 
            WHEN COUNT(*) > 0 THEN 
                ROUND((COUNT(CASE WHEN status = 'success' THEN 1 END)::NUMERIC / COUNT(*)::NUMERIC) * 100, 2)
            ELSE 0
        END as success_rate
    FROM email_schedule_logs
    WHERE schedule_id = p_schedule_id;
END;
$$ LANGUAGE plpgsql;

-- Function to validate email schedule configuration
CREATE OR REPLACE FUNCTION validate_email_schedule_config(p_config JSONB)
RETURNS BOOLEAN AS $$
DECLARE
    trigger_type TEXT;
    has_required_fields BOOLEAN := false;
BEGIN
    -- Check if config has required fields
    IF p_config IS NULL THEN
        RETURN false;
    END IF;
    
    -- Extract trigger type
    trigger_type := p_config->>'trigger_type';
    
    -- Validate based on trigger type
    IF trigger_type = 'cron' THEN
        -- For cron triggers, check for hour and minute
        has_required_fields := (
            p_config ? 'hour' AND 
            p_config ? 'minute' AND
            (p_config->>'hour')::INTEGER BETWEEN 0 AND 23 AND
            (p_config->>'minute')::INTEGER BETWEEN 0 AND 59
        );
    ELSIF trigger_type = 'interval' THEN
        -- For interval triggers, check for days, hours, or minutes
        has_required_fields := (
            (p_config ? 'days' AND (p_config->>'days')::INTEGER > 0) OR
            (p_config ? 'hours' AND (p_config->>'hours')::INTEGER > 0) OR
            (p_config ? 'minutes' AND (p_config->>'minutes')::INTEGER > 0)
        );
    ELSE
        -- Unknown trigger type
        has_required_fields := false;
    END IF;
    
    RETURN has_required_fields;
END;
$$ LANGUAGE plpgsql;

-- Grant execute permissions on functions
GRANT EXECUTE ON FUNCTION get_appointments_for_email_schedule(JSONB) TO authenticated;
GRANT EXECUTE ON FUNCTION log_email_schedule_execution(INTEGER, INTEGER, INTEGER, TEXT) TO authenticated;
GRANT EXECUTE ON FUNCTION get_active_email_schedules() TO authenticated;
GRANT EXECUTE ON FUNCTION get_email_schedule_stats(INTEGER) TO authenticated;
GRANT EXECUTE ON FUNCTION validate_email_schedule_config(JSONB) TO authenticated;
