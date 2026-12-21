-- Add additional assessment fields to existing assessment table
-- Run this in your Supabase SQL editor

-- Add new columns to the assessment table
ALTER TABLE assessment 
ADD COLUMN IF NOT EXISTS max_op VARCHAR(255),
ADD COLUMN IF NOT EXISTS laterl_rt VARCHAR(255),
ADD COLUMN IF NOT EXISTS laterl_lt VARCHAR(255),
ADD COLUMN IF NOT EXISTS tmj_right VARCHAR(10) CHECK (tmj_right IN ('click', 'early', 'late', 'recip', 'crep')),
ADD COLUMN IF NOT EXISTS tmj_left VARCHAR(10) CHECK (tmj_left IN ('click', 'early', 'late', 'recip', 'crep')),
ADD COLUMN IF NOT EXISTS palpation_pain VARCHAR(10) CHECK (palpation_pain IN ('yes', 'no')),
ADD COLUMN IF NOT EXISTS cr_co_shift_amount VARCHAR(255),
ADD COLUMN IF NOT EXISTS cr_co_shift_direction VARCHAR(10) CHECK (cr_co_shift_direction IN ('left', 'right', 'straight')),
ADD COLUMN IF NOT EXISTS interferences_cr VARCHAR(255),
ADD COLUMN IF NOT EXISTS interferences_bal_l VARCHAR(255),
ADD COLUMN IF NOT EXISTS interferences_bal_r VARCHAR(255),
ADD COLUMN IF NOT EXISTS pain VARCHAR(15) CHECK (pain IN ('join', 'diffuse', 'headache', 'acute', 'chronic')),
ADD COLUMN IF NOT EXISTS clenching VARCHAR(10) CHECK (clenching IN ('yes', 'no')),
ADD COLUMN IF NOT EXISTS brux VARCHAR(10) CHECK (brux IN ('yes', 'no')),
ADD COLUMN IF NOT EXISTS teeth_worn VARCHAR(255);
