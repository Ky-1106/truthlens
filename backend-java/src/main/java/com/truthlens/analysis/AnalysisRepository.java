package com.truthlens.analysis;

import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.transaction.annotation.Transactional;

public interface AnalysisRepository extends JpaRepository<Analysis, UUID> {

    List<Analysis> findAllByOrderByCreatedAtDesc(Pageable pageable);

    List<Analysis> findByExpiresAtBefore(Instant cutoff);

    List<Analysis> findByStatus(AnalysisStatus status);

    List<Analysis> findByStatusAndCreatedAtBefore(AnalysisStatus status, Instant cutoff);

    /** Atomically moves QUEUED -> PROCESSING; returns 1 only for the caller that won the claim. */
    @Transactional
    @Modifying(clearAutomatically = true)
    @Query("update Analysis a set a.status = com.truthlens.analysis.AnalysisStatus.PROCESSING "
            + "where a.id = :id and a.status = com.truthlens.analysis.AnalysisStatus.QUEUED")
    int claim(UUID id);
}
