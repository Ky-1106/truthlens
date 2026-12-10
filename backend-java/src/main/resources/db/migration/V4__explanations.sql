-- Phase 4: heat-map images (Grad-CAM, attention rollout) for the most suspicious analysed faces.
-- The PNG files live in temporary storage (random names), NOT in the database; this table only references them
-- and is removed with the analysis (ON DELETE CASCADE) while the files are deleted by the application.
ALTER TABLE analysis ADD COLUMN explanation_notice VARCHAR(800);

CREATE TABLE analysis_artifact (
    id            UUID PRIMARY KEY,
    analysis_id   UUID        NOT NULL REFERENCES analysis (id) ON DELETE CASCADE,
    item_sequence INTEGER     NOT NULL,
    kind          VARCHAR(16) NOT NULL,
    file_name     VARCHAR(64) NOT NULL,
    UNIQUE (analysis_id, item_sequence, kind)
);
