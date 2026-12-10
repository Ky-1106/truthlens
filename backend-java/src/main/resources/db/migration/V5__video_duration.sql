-- Phase 5: video length, so the timeline can draw frame positions on a time axis.
ALTER TABLE analysis ADD COLUMN duration_seconds DOUBLE PRECISION;
