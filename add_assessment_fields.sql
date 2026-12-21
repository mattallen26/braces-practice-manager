-- Add new assessment fields to existing assessment table
-- Run this in your Supabase SQL editor

-- Add new columns to the assessment table
ALTER TABLE assessment 
ADD COLUMN IF NOT EXISTS lips VARCHAR(10) CHECK (lips IN ('norm', 'apart')),
ADD COLUMN IF NOT EXISTS mx VARCHAR(10) CHECK (mx IN ('short', 'norm', 'flat')),
ADD COLUMN IF NOT EXISTS md_soft_tissue VARCHAR(10) CHECK (md_soft_tissue IN ('evert', 'norm', 'trapped')),
ADD COLUMN IF NOT EXISTS nla VARCHAR(10) CHECK (nla IN ('acute', 'norm', 'obtuse')),
ADD COLUMN IF NOT EXISTS smile VARCHAR(10) CHECK (smile IN ('norm', 'gummy')),
ADD COLUMN IF NOT EXISTS nose VARCHAR(10) CHECK (nose IN ('small', 'norm', 'large')),
ADD COLUMN IF NOT EXISTS chin VARCHAR(10) CHECK (chin IN ('small', 'norm', 'large')),
ADD COLUMN IF NOT EXISTS bitmax_appearance VARCHAR(10) CHECK (bitmax_appearance IN ('yes', 'no')),
ADD COLUMN IF NOT EXISTS mouth_breather VARCHAR(10) CHECK (mouth_breather IN ('yes', 'no'));
