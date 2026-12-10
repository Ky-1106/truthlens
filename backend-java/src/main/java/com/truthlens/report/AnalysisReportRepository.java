package com.truthlens.report;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface AnalysisReportRepository extends JpaRepository<AnalysisReport, UUID> {

    List<AnalysisReport> findByAnalysisId(UUID analysisId);

    Optional<AnalysisReport> findByAnalysisIdAndFormat(UUID analysisId, ReportFormat format);
}
