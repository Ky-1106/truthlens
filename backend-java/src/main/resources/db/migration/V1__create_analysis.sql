-- Metadata only. Raw media is never stored in the database (PRD section 11).
CREATE TABLE analysis (
    id                    UUID PRIMARY KEY,
    created_at            TIMESTAMPTZ      NOT NULL,
    expires_at            TIMESTAMPTZ      NOT NULL,
    status                VARCHAR(16)      NOT NULL,
    media_type            VARCHAR(16)      NOT NULL,
    original_filename     VARCHAR(120)     NOT NULL,
    file_size             BIGINT           NOT NULL,
    stored_file_name      VARCHAR(64),
    model_version         VARCHAR(64),
    preprocessing_version VARCHAR(64),
    truth_score           DOUBLE PRECISION,
    confidence            DOUBLE PRECISION,
    predicted_class       VARCHAR(24),
    risk_band             VARCHAR(16),
    error_code            VARCHAR(40)
);

CREATE INDEX idx_analysis_created_at ON analysis (created_at DESC);
CREATE INDEX idx_analysis_expires_at ON analysis (expires_at);
