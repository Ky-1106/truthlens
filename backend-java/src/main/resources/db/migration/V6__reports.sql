-- Phase 6: forensic reports (PDF / JSON). The files live in temporary storage; this table holds their metadata
-- (PRD section 11: Report). One report per format per analysis; regenerating replaces it. Removed with the analysis.
CREATE TABLE analysis_report (
    id           UUID PRIMARY KEY,
    analysis_id  UUID         NOT NULL REFERENCES analysis (id) ON DELETE CASCADE,
    format       VARCHAR(8)   NOT NULL,
    generated_at TIMESTAMPTZ  NOT NULL,
    size_bytes   BIGINT       NOT NULL,
    sha256       VARCHAR(64)  NOT NULL,
    file_name    VARCHAR(64)  NOT NULL,
    UNIQUE (analysis_id, format)
);
