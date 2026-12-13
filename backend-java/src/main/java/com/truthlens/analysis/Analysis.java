package com.truthlens.analysis;

import com.truthlens.ai.AiInferenceResponse;
import com.truthlens.media.MediaType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** Analysis job metadata (PRD section 11). Raw media lives only in temporary storage. */
@Entity
@Table(name = "analysis")
public class Analysis {

    @Id
    private UUID id;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "expires_at", nullable = false)
    private Instant expiresAt;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false)
    private AnalysisStatus status;

    @Enumerated(EnumType.STRING)
    @Column(name = "media_type", nullable = false)
    private MediaType mediaType;

    @Column(name = "original_filename", nullable = false)
    private String originalFilename;

    @Column(name = "file_size", nullable = false)
    private long fileSize;

    @Column(name = "stored_file_name")
    private String storedFileName;

    @Column(name = "model_version")
    private String modelVersion;

    @Column(name = "preprocessing_version")
    private String preprocessingVersion;

    @Column(name = "truth_score")
    private Double truthScore;

    private Double confidence;

    @Column(name = "predicted_class")
    private String predictedClass;

    @Column(name = "risk_band")
    private String riskBand;

    @Column(name = "error_code")
    private String errorCode;

    /** MOCK (service-communication test values) or MODEL (trained model). Null until analysed. */
    @Column(name = "inference_mode")
    private String inferenceMode;

    @Column(name = "items_analysed")
    private Integer itemsAnalysed;

    @Column(name = "items_total")
    private Integer itemsTotal;

    @Column(name = "items_scored")
    private Integer itemsScored;

    @Column(name = "failure_message")
    private String failureMessage;

    @Column(name = "explanation_notice")
    private String explanationNotice;

    @Column(name = "duration_seconds")
    private Double durationSeconds;

    @Column(name = "paste_status")
    private String pasteStatus;

    @Column(name = "paste_score")
    private Double pasteScore;

    @Column(name = "paste_assessed")
    private Integer pasteAssessed;

    @Column(name = "paste_flagged")
    private Integer pasteFlagged;

    @Column(name = "paste_raised")
    private Boolean pasteRaised;

    @Column(name = "paste_message")
    private String pasteMessage;

    protected Analysis() {}

    public Analysis(UUID id, Instant createdAt, Instant expiresAt, MediaType mediaType,
            String originalFilename, long fileSize, String storedFileName) {
        this.id = id;
        this.createdAt = createdAt;
        this.expiresAt = expiresAt;
        this.status = AnalysisStatus.QUEUED;
        this.mediaType = mediaType;
        this.originalFilename = originalFilename;
        this.fileSize = fileSize;
        this.storedFileName = storedFileName;
    }

    public void complete(AiInferenceResponse r) {
        this.status = AnalysisStatus.COMPLETED;
        this.inferenceMode = r.inferenceMode();
        this.modelVersion = r.modelVersion();
        this.preprocessingVersion = r.preprocessingVersion();
        this.truthScore = r.aggregate().truthScore();
        this.confidence = r.aggregate().confidence();
        this.predictedClass = r.aggregate().predictedClass();
        this.riskBand = r.aggregate().riskBand();
        this.itemsAnalysed = r.coverage() == null ? r.items().size() : r.coverage().analysed();
        this.itemsTotal = r.coverage() == null ? null : r.coverage().total();
        this.itemsScored = r.coverage() == null ? null : r.coverage().scored();
        this.durationSeconds = r.coverage() == null ? null : r.coverage().durationSeconds();
        this.explanationNotice = r.explanationNotice() == null ? null
                : r.explanationNotice().substring(0, Math.min(r.explanationNotice().length(), 800));
        var paste = r.aggregate().paste();
        this.pasteStatus = paste == null ? null : paste.status();
        this.pasteScore = paste == null ? null : paste.score();
        this.pasteAssessed = paste == null ? null : paste.assessedItems();
        this.pasteFlagged = paste == null ? null : paste.flaggedItems();
        this.pasteRaised = paste == null ? null : paste.raisedVerdict();
        this.pasteMessage = paste == null || paste.message() == null ? null
                : paste.message().substring(0, Math.min(paste.message().length(), 400));
        this.errorCode = null;
        this.failureMessage = null;
    }

    public void fail(String code, String message) {
        this.status = AnalysisStatus.FAILED;
        this.errorCode = code;
        this.failureMessage = message == null ? null : message.substring(0, Math.min(message.length(), 300));
    }

    public void clearStoredFile() {
        this.storedFileName = null;
    }

    public UUID getId() { return id; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getExpiresAt() { return expiresAt; }
    public AnalysisStatus getStatus() { return status; }
    public MediaType getMediaType() { return mediaType; }
    public String getOriginalFilename() { return originalFilename; }
    public long getFileSize() { return fileSize; }
    public String getStoredFileName() { return storedFileName; }
    public String getModelVersion() { return modelVersion; }
    public String getPreprocessingVersion() { return preprocessingVersion; }
    public Double getTruthScore() { return truthScore; }
    public Double getConfidence() { return confidence; }
    public String getPredictedClass() { return predictedClass; }
    public String getRiskBand() { return riskBand; }
    public String getErrorCode() { return errorCode; }
    public String getInferenceMode() { return inferenceMode; }
    public Integer getItemsAnalysed() { return itemsAnalysed; }
    public Integer getItemsTotal() { return itemsTotal; }
    public Integer getItemsScored() { return itemsScored; }
    public String getFailureMessage() { return failureMessage; }
    public String getExplanationNotice() { return explanationNotice; }
    public Double getDurationSeconds() { return durationSeconds; }
    public String getPasteStatus() { return pasteStatus; }
    public Double getPasteScore() { return pasteScore; }
    public Integer getPasteAssessed() { return pasteAssessed; }
    public Integer getPasteFlagged() { return pasteFlagged; }
    public Boolean getPasteRaised() { return pasteRaised; }
    public String getPasteMessage() { return pasteMessage; }
}
