-- Phase 3: a real model can only score items that contain a usable face. Items without one are stored
-- as INCONCLUSIVE with a note and no score, and the job records how many items were actually scored.
ALTER TABLE analysis ADD COLUMN items_scored INTEGER;

ALTER TABLE analysis_item ALTER COLUMN truth_score DROP NOT NULL;
ALTER TABLE analysis_item ADD COLUMN note VARCHAR(200);
