package com.truthlens.analysis;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.util.UUID;

/** Result for one analysed frame or page (PRD section 11: FrameOrPageResult). */
@Entity
@Table(name = "analysis_item")
public class AnalysisItem {

    @Id
    private UUID id;

    @Column(name = "analysis_id", nullable = false)
    private UUID analysisId;

    @Column(name = "sequence_number", nullable = false)
    private int sequenceNumber;

    @Column(name = "timestamp_seconds")
    private Double timestampSeconds;

    @Column(name = "page_number")
    private Integer pageNumber;

    /** Null when the item could not be scored (e.g. no face detected). */
    @Column(name = "truth_score")
    private Double truthScore;

    @Column(nullable = false)
    private double confidence;

    @Column(name = "predicted_class", nullable = false)
    private String predictedClass;

    @Column(name = "note")
    private String note;

    @Column(name = "paste_assessable")
    private Boolean pasteAssessable;

    @Column(name = "paste_flagged")
    private Boolean pasteFlagged;

    @Column(name = "paste_score")
    private Double pasteScore;

    protected AnalysisItem() {}

    public AnalysisItem(UUID analysisId, int sequenceNumber, Double timestampSeconds, Integer pageNumber,
            Double truthScore, double confidence, String predictedClass, String note) {
        this(analysisId, sequenceNumber, timestampSeconds, pageNumber, truthScore, confidence, predictedClass, note,
                null, null, null);
    }

    public AnalysisItem(UUID analysisId, int sequenceNumber, Double timestampSeconds, Integer pageNumber,
            Double truthScore, double confidence, String predictedClass, String note, Boolean pasteAssessable,
            Boolean pasteFlagged, Double pasteScore) {
        this.pasteAssessable = pasteAssessable;
        this.pasteFlagged = pasteFlagged;
        this.pasteScore = pasteScore;
        this.id = UUID.randomUUID();
        this.analysisId = analysisId;
        this.sequenceNumber = sequenceNumber;
        this.timestampSeconds = timestampSeconds;
        this.pageNumber = pageNumber;
        this.truthScore = truthScore;
        this.confidence = confidence;
        this.predictedClass = predictedClass;
        this.note = note == null ? null : note.substring(0, Math.min(note.length(), 200));
    }

    public UUID getAnalysisId() { return analysisId; }
    public int getSequenceNumber() { return sequenceNumber; }
    public Double getTimestampSeconds() { return timestampSeconds; }
    public Integer getPageNumber() { return pageNumber; }
    public Double getTruthScore() { return truthScore; }
    public double getConfidence() { return confidence; }
    public String getPredictedClass() { return predictedClass; }
    public String getNote() { return note; }
    public Boolean getPasteAssessable() { return pasteAssessable; }
    public Boolean getPasteFlagged() { return pasteFlagged; }
    public Double getPasteScore() { return pasteScore; }
}
