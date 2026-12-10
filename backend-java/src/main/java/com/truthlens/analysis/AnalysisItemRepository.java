package com.truthlens.analysis;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AnalysisItemRepository extends JpaRepository<AnalysisItem, UUID> {

    List<AnalysisItem> findByAnalysisIdOrderBySequenceNumber(UUID analysisId);
}
