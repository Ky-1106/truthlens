package com.truthlens.report;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** Metadata of a generated report file (the file itself is in temporary storage). */
@Entity
@Table(name = "analysis_report")
public class AnalysisReport {

    @Id
    private UUID id;

    @Column(name = "analysis_id", nullable = false)
    private UUID analysisId;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false)
    private ReportFormat format;

    @Column(name = "generated_at", nullable = false)
    private Instant generatedAt;

    @Column(name = "size_bytes", nullable = false)
    private long sizeBytes;

    @Column(nullable = false)
    private String sha256;

    @Column(name = "file_name", nullable = false)
    private String fileName;

    protected AnalysisReport() {}

    public AnalysisReport(UUID id, UUID analysisId, ReportFormat format, Instant generatedAt, long sizeBytes,
            String sha256, String fileName) {
        this.id = id;
        this.analysisId = analysisId;
        this.format = format;
        this.generatedAt = generatedAt;
        this.sizeBytes = sizeBytes;
        this.sha256 = sha256;
        this.fileName = fileName;
    }

    public UUID getId() { return id; }
    public UUID getAnalysisId() { return analysisId; }
    public ReportFormat getFormat() { return format; }
    public Instant getGeneratedAt() { return generatedAt; }
    public long getSizeBytes() { return sizeBytes; }
    public String getSha256() { return sha256; }
    public String getFileName() { return fileName; }
}
