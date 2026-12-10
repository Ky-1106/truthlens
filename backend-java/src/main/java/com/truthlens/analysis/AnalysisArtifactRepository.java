package com.truthlens.analysis;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AnalysisArtifactRepository extends JpaRepository<AnalysisArtifact, UUID> {

    List<AnalysisArtifact> findByAnalysisId(UUID analysisId);

    Optional<AnalysisArtifact> findByAnalysisIdAndItemSequenceAndKind(UUID analysisId, int itemSequence, ArtifactKind kind);
}
