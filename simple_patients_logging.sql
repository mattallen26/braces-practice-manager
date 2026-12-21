-- Simple Patients Logging Table
-- Run this in your Supabase SQL editor

-- Create patients_log table to track all changes
CREATE TABLE IF NOT EXISTS patients_log (
    id SERIAL PRIMARY KEY,
    patient_id INTEGER NOT NULL,
    action VARCHAR(20) NOT NULL, -- 'INSERT', 'UPDATE', 'DELETE'
    changed_by VARCHAR(255), -- Auth0 user ID
    changed_at TIMESTAMP DEFAULT NOW(),
    
    -- Store the old and new values as JSONB for flexibility
    old_values JSONB,
    new_values JSONB,
    
    -- Track specific field changes
    changed_fields TEXT[] -- Array of field names that changed
);

-- Function to log patient changes
CREATE OR REPLACE FUNCTION log_patient_changes()
RETURNS TRIGGER AS $$
DECLARE
    old_data JSONB;
    new_data JSONB;
    changed_fields TEXT[] := '{}';
    field_name TEXT;
BEGIN
    -- Convert OLD and NEW records to JSONB
    IF TG_OP = 'DELETE' THEN
        old_data = to_jsonb(OLD);
        new_data = NULL;
    ELSIF TG_OP = 'INSERT' THEN
        old_data = NULL;
        new_data = to_jsonb(NEW);
    ELSIF TG_OP = 'UPDATE' THEN
        old_data = to_jsonb(OLD);
        new_data = to_jsonb(NEW);
        
        -- Find changed fields
        FOR field_name IN SELECT jsonb_object_keys(new_data) LOOP
            IF old_data->field_name IS DISTINCT FROM new_data->field_name THEN
                changed_fields := array_append(changed_fields, field_name);
            END IF;
        END LOOP;
    END IF;
    
    -- Insert log record
    INSERT INTO patients_log (
        patient_id,
        action,
        changed_by,
        old_values,
        new_values,
        changed_fields
    ) VALUES (
        COALESCE(NEW.id, OLD.id),
        TG_OP,
        COALESCE(auth.jwt() ->> 'sub', 'unknown'), -- Get Auth0 user ID from JWT
        old_data,
        new_data,
        changed_fields
    );
    
    -- Return appropriate record
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    ELSE
        RETURN NEW;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- Create trigger for patients table
DROP TRIGGER IF EXISTS patients_log_trigger ON patients;

CREATE TRIGGER patients_log_trigger
    AFTER INSERT OR UPDATE OR DELETE ON patients
    FOR EACH ROW
    EXECUTE FUNCTION log_patient_changes();
