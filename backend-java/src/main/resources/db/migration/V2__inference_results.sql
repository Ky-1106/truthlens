-- Phase 2: results from the AI service. inference_mode records whether values are MOCK
-- (service-communication test) or MODEL (trained model), so a mock value is never mistaken for a real one.
ALTER TABLE analysis
    ADD COLUMN inference_mode  VARCHAR(8),
    ADD COLUMN items_analysed  INTEGER,
    ADD COLUMN items_total     INTEGER,
    ADD COLUMN failure_message VARCHAR(300);

-- Per-frame / per-page results (PRD section 11: FrameOrPageResult).
CREATE TABLE analysis_item (
    id                UUID PRIMARY KEY,
    analysis_id       UUID             NOT NULL REFERENCES analysis (id) ON DELETE CASCADE,
    sequence_number   INTEGER          NOT NULL,
    timestamp_seconds DOUBLE PRECISION,
    page_number       INTEGER,
    truth_score       DOUBLE PRECISION NOT NULL,
    confidence        DOUBLE PRECISION NOT NULL,
    predicted_class   VARCHAR(24)      NOT NULL
);

CREATE INDEX idx_analysis_item_analysis ON analysis_item (analysis_id, sequence_number);
