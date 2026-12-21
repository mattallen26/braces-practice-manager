-- Create assessment table for patient assessments
-- Run this in your Supabase SQL editor

CREATE TABLE IF NOT EXISTS assessment (
    id SERIAL PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    
    -- Assessment fields with dropdown options
    maxilla VARCHAR(10) CHECK (maxilla IN ('ret', 'norm', 'prot')),
    mand VARCHAR(10) CHECK (mand IN ('ret', 'norm', 'prot')),
    profile VARCHAR(10) CHECK (profile IN ('cnvx', 'str', 'cnvc')),
    disharmony VARCHAR(10) CHECK (disharmony IN ('mild', 'mod', 'sev')),
    lfh VARCHAR(10) CHECK (lfh IN ('short', 'mid', 'long')),
    md_plane VARCHAR(10) CHECK (md_plane IN ('low', 'norm', 'steep')),
    frontal VARCHAR(10) CHECK (frontal IN ('sym', 'asym', 'steep')),
    md VARCHAR(10) CHECK (md IN ('right', 'left')),
    
    -- Timestamps
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Create index on patient_id for faster queries
CREATE INDEX IF NOT EXISTS idx_assessment_patient_id ON assessment(patient_id);

-- Enable Row Level Security (RLS)
ALTER TABLE assessment ENABLE ROW LEVEL SECURITY;

-- Create RLS policy to allow authenticated users to access assessments
CREATE POLICY "Allow authenticated users to access assessments" ON assessment
    FOR ALL USING (auth.role() = 'authenticated');

-- Create function to update updated_at timestamp
CREATE OR REPLACE FUNCTION update_assessment_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Create trigger to automatically update updated_at
CREATE TRIGGER assessment_updated_at_trigger
    BEFORE UPDATE ON assessment
    FOR EACH ROW
    EXECUTE FUNCTION update_assessment_updated_at();
