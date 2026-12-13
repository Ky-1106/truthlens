-- Pasted-face indicator (face/neck seam analysis): file-level result and one score per analysed item.
-- The seam map PNG is stored like the other explanation images (analysis_artifact, kind 'seam'); only numbers and a short message live here.
ALTER TABLE analysis ADD COLUMN paste_status VARCHAR(16);
ALTER TABLE analysis ADD COLUMN paste_score DOUBLE PRECISION;
ALTER TABLE analysis ADD COLUMN paste_assessed INTEGER;
ALTER TABLE analysis ADD COLUMN paste_flagged INTEGER;
ALTER TABLE analysis ADD COLUMN paste_raised BOOLEAN;
ALTER TABLE analysis ADD COLUMN paste_message VARCHAR(400);

ALTER TABLE analysis_item ADD COLUMN paste_assessable BOOLEAN;
ALTER TABLE analysis_item ADD COLUMN paste_flagged BOOLEAN;
ALTER TABLE analysis_item ADD COLUMN paste_score DOUBLE PRECISION;
