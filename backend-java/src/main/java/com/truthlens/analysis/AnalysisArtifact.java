package com.truthlens.analysis;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.util.UUID;

/** Reference to one stored explanation image (the file itself is in temporary storage). */
@Entity
@Table(name = "analysis_artifact")
public class AnalysisArtifact {

    @Id
    private UUID id;

    @Column(name = "analysis_id", nullable = false)
    private UUID analysisId;

    @Column(name = "item_sequence", nullable = false)
    private int itemSequence;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false)
    private ArtifactKind kind;

    @Column(name = "file_name", nullable = false)
    private String fileName;

    protected AnalysisArtifact() {}

    public AnalysisArtifact(UUID analysisId, int itemSequence, ArtifactKind kind, String fileName) {
        this.id = UUID.randomUUID();
        this.analysisId = analysisId;
        this.itemSequence = itemSequence;
        this.kind = kind;
        this.fileName = fileName;
    }

    public UUID getAnalysisId() { return analysisId; }
    public int getItemSequence() { return itemSequence; }
    public ArtifactKind getKind() { return kind; }
    public String getFileName() { return fileName; }
}
