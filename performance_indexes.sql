-- Performance optimization indexes for faster queries
-- Run these in your Supabase SQL editor

-- Indexes for patients table
CREATE INDEX IF NOT EXISTS idx_patients_status ON patients(status);

-- Indexes for appointments table  
CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status);
CREATE INDEX IF NOT EXISTS idx_appointments_date ON appointments(appointment_date);
CREATE INDEX IF NOT EXISTS idx_appointments_date_status ON appointments(appointment_date, status);
CREATE INDEX IF NOT EXISTS idx_appointments_patient_id ON appointments(patient_id);
CREATE INDEX IF NOT EXISTS idx_appointments_user_id ON appointments(user_id);

-- Indexes for treatments table
CREATE INDEX IF NOT EXISTS idx_treatments_patient_id ON treatments(patient_id);
CREATE INDEX IF NOT EXISTS idx_treatments_status ON treatments(status);

-- Indexes for payments table
CREATE INDEX IF NOT EXISTS idx_payments_patient_id ON payments(patient_id);
CREATE INDEX IF NOT EXISTS idx_payments_date ON payments(payment_date);

-- Additional indexes for common query patterns (without WHERE clauses)
CREATE INDEX IF NOT EXISTS idx_appointments_date_status ON appointments(appointment_date, status);
