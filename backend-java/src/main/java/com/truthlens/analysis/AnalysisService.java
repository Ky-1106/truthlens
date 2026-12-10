package com.truthlens.analysis;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.config.UploadProperties;
import com.truthlens.media.UploadValidator;
import com.truthlens.report.AnalysisReport;
import com.truthlens.report.AnalysisReportRepository;
import com.truthlens.report.ReportStore;
import com.truthlens.media.ValidatedUpload;
import java.io.IOException;
import java.io.InputStream;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

/** Analysis job lifecycle: validate, store, queue, hand to the processor, expire and delete. */
@Service
public class AnalysisService {

    private static final Logger log = LoggerFactory.getLogger(AnalysisService.class);
    static final int MAX_HISTORY = 100;
    private static final Duration STALE_QUEUED_AFTER = Duration.ofSeconds(30);

    private final AnalysisRepository repository;
    private final AnalysisItemRepository itemRepository;
    private final AnalysisArtifactRepository artifactRepository;
    private final ArtifactStore artifactStore;
    private final AnalysisReportRepository reportRepository;
    private final ReportStore reportStore;
    private final TempMediaStore store;
    private final UploadValidator validator;
    private final UploadProperties props;
    private final Clock clock;
    private final AnalysisProcessor processor;
    private final Executor executor;

    public AnalysisService(AnalysisRepository repository, AnalysisItemRepository itemRepository,
            AnalysisArtifactRepository artifactRepository, ArtifactStore artifactStore,
            AnalysisReportRepository reportRepository, ReportStore reportStore, TempMediaStore store, UploadValidator validator, UploadProperties props, Clock clock,
            AnalysisProcessor processor, @Qualifier("analysisExecutor") Executor executor) {
        this.repository = repository;
        this.itemRepository = itemRepository;
        this.artifactRepository = artifactRepository;
        this.artifactStore = artifactStore;
        this.reportRepository = reportRepository;
        this.reportStore = reportStore;
        this.store = store;
        this.validator = validator;
        this.props = props;
        this.clock = clock;
        this.processor = processor;
        this.executor = executor;
    }

    public Analysis create(MultipartFile file, boolean consent) {
        if (!consent) {
            throw new ApiException(ErrorCode.CONSENT_REQUIRED,
                    "Please confirm that you agree to submit this media for analysis.");
        }
        ValidatedUpload upload = validator.validate(file);

        String storedName;
        try (InputStream in = file.getInputStream()) {
            storedName = store.save(in);
        } catch (IOException e) {
            throw new ApiException(ErrorCode.CORRUPTED_MEDIA, "The file could not be read.");
        }

        Instant now = clock.instant();
        Analysis analysis = new Analysis(UUID.randomUUID(), now,
                now.plus(Duration.ofHours(props.retentionHours())),
                upload.mediaType(), upload.sanitizedFilename(), upload.size(), storedName);
        Analysis saved;
        try {
            saved = repository.save(analysis);
        } catch (RuntimeException e) {
            store.delete(storedName); // never leave an orphaned file behind
            throw e;
        }
        submit(saved.getId());
        return saved;
    }

    public Analysis get(UUID id) {
        return repository.findById(id).orElseThrow(() -> notFound());
    }

    public List<AnalysisItem> items(UUID id) {
        return itemRepository.findByAnalysisIdOrderBySequenceNumber(id);
    }

    public List<AnalysisReport> reports(UUID id) {
        return reportRepository.findByAnalysisId(id);
    }

    public List<AnalysisArtifact> artifacts(UUID id) {
        return artifactRepository.findByAnalysisId(id);
    }

    /** Resolves one stored explanation image, or throws ANALYSIS_NOT_FOUND. */
    public byte[] explanationImage(UUID id, int sequence, ArtifactKind kind) {
        AnalysisArtifact artifact = artifactRepository.findByAnalysisIdAndItemSequenceAndKind(id, sequence, kind)
                .orElseThrow(() -> new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "No such explanation image."));
        try {
            return artifactStore.read(id, artifact.getFileName());
        } catch (IOException | RuntimeException e) {
            throw new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "No such explanation image.");
        }
    }

    public List<Analysis> recent(int limit) {
        int size = Math.max(1, Math.min(limit, MAX_HISTORY));
        return repository.findAllByOrderByCreatedAtDesc(PageRequest.of(0, size));
    }

    public void delete(UUID id) {
        Analysis analysis = get(id);
        store.delete(analysis.getStoredFileName());
        artifactStore.deleteAll(id);
        reportStore.deleteAll(id);
        repository.delete(analysis); // analysis_item and artifact rows are removed by ON DELETE CASCADE
    }

    /** Removes records and temporary media that passed their retention window. */
    @Scheduled(fixedDelayString = "PT15M", initialDelayString = "PT1M")
    public int purgeExpired() {
        List<Analysis> expired = repository.findByExpiresAtBefore(clock.instant());
        for (Analysis a : expired) {
            store.delete(a.getStoredFileName());
            artifactStore.deleteAll(a.getId());
            reportStore.deleteAll(a.getId());
            repository.delete(a);
        }
        if (!expired.isEmpty()) {
            log.info("Purged {} expired analyses", expired.size());
        }
        return expired.size();
    }

    /** After a restart: jobs that were mid-flight cannot be resumed; queued ones are re-submitted. */
    @EventListener(ApplicationReadyEvent.class)
    public void recoverAfterRestart() {
        for (Analysis a : repository.findByStatus(AnalysisStatus.PROCESSING)) {
            a.fail("INTERNAL_ERROR", "Processing was interrupted by a server restart. Please submit the file again.");
            store.delete(a.getStoredFileName());
            a.clearStoredFile();
            repository.save(a);
        }
        resubmitStaleQueued();
    }

    /** Safety net for jobs that could not be queued (executor full) or were queued before a restart. */
    @Scheduled(fixedDelayString = "PT1M", initialDelayString = "PT1M")
    public void resubmitStaleQueued() {
        Instant cutoff = clock.instant().minus(STALE_QUEUED_AFTER);
        for (Analysis a : repository.findByStatusAndCreatedAtBefore(AnalysisStatus.QUEUED, cutoff)) {
            submit(a.getId());
        }
    }

    private void submit(UUID id) {
        try {
            executor.execute(() -> processor.process(id));
        } catch (RejectedExecutionException e) {
            log.warn("Analysis queue is full; job {} stays QUEUED and will be retried", id);
        }
    }

    private static ApiException notFound() {
        return new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "No analysis was found with that id.");
    }
}
