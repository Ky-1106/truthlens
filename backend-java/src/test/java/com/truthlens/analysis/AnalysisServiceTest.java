package com.truthlens.analysis;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.config.UploadProperties;
import com.truthlens.media.UploadValidator;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.invocation.InvocationOnMock;
import org.springframework.mock.web.MockMultipartFile;

class AnalysisServiceTest {

    private static final Instant NOW = Instant.parse("2026-11-14T10:00:00Z");

    @TempDir
    Path tempDir;

    AnalysisRepository repository;
    AnalysisItemRepository itemRepository;
    AnalysisArtifactRepository artifactRepository;
    ArtifactStore artifactStore;
    com.truthlens.report.AnalysisReportRepository reportRepository;
    com.truthlens.report.ReportStore reportStore;
    AnalysisProcessor processor;
    TempMediaStore store;
    AnalysisService service;

    @BeforeEach
    void setUp() {
        build(Runnable::run);
    }

    private void build(Executor executor) {
        UploadProperties props = new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString());
        repository = mock(AnalysisRepository.class);
        itemRepository = mock(AnalysisItemRepository.class);
        artifactRepository = mock(AnalysisArtifactRepository.class);
        artifactStore = new ArtifactStore(props);
        reportRepository = mock(com.truthlens.report.AnalysisReportRepository.class);
        reportStore = new com.truthlens.report.ReportStore(props);
        processor = mock(AnalysisProcessor.class);
        when(repository.save(any(Analysis.class))).thenAnswer((InvocationOnMock i) -> i.getArgument(0));
        store = new TempMediaStore(props);
        service = new AnalysisService(repository, itemRepository, artifactRepository, artifactStore, reportRepository, reportStore, store, new UploadValidator(props), props,
                Clock.fixed(NOW, ZoneOffset.UTC), processor, executor);
    }

    private static MockMultipartFile pngFile() throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(8, 8, BufferedImage.TYPE_INT_RGB), "png", out);
        return new MockMultipartFile("file", "../evil name.png", "image/png", out.toByteArray());
    }

    private long storedFileCount() throws IOException {
        try (var s = Files.list(tempDir)) {
            return s.count();
        }
    }

    @Test
    void createStoresFileQueuesJobAndSubmitsItForProcessing() throws IOException {
        Analysis a = service.create(pngFile(), true);

        assertThat(a.getStatus()).isEqualTo(AnalysisStatus.QUEUED);
        assertThat(a.getOriginalFilename()).isEqualTo("evil name.png");
        assertThat(a.getTruthScore()).isNull(); // service layer never invents a score
        assertThat(a.getCreatedAt()).isEqualTo(NOW);
        assertThat(a.getExpiresAt()).isEqualTo(NOW.plus(Duration.ofHours(24)));
        assertThat(storedFileCount()).isEqualTo(1);
        assertThat(store.exists(a.getStoredFileName())).isTrue();
        verify(processor).process(a.getId());
    }

    @Test
    void fullQueueLeavesJobQueuedForLaterRetryInsteadOfFailingTheUpload() throws IOException {
        build(r -> { throw new RejectedExecutionException("full"); });
        Analysis a = service.create(pngFile(), true);
        assertThat(a.getStatus()).isEqualTo(AnalysisStatus.QUEUED);
        verify(processor, never()).process(any());
    }

    @Test
    void createWithoutConsentIsRejectedAndStoresNothing() throws IOException {
        assertThatThrownBy(() -> service.create(pngFile(), false))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.CONSENT_REQUIRED));
        assertThat(storedFileCount()).isZero();
        verify(processor, never()).process(any());
    }

    @Test
    void invalidFileStoresNothing() {
        MockMultipartFile bad = new MockMultipartFile("file", "a.png", "image/png", "not an image".getBytes());
        assertThatThrownBy(() -> service.create(bad, true)).isInstanceOf(ApiException.class);
        assertThat(tempDir.toFile().list()).isEmpty();
    }

    @Test
    void databaseFailureDoesNotLeaveOrphanedFile() throws IOException {
        when(repository.save(any(Analysis.class))).thenThrow(new IllegalStateException("db down"));
        assertThatThrownBy(() -> service.create(pngFile(), true)).isInstanceOf(IllegalStateException.class);
        assertThat(storedFileCount()).isZero();
    }

    @Test
    void getUnknownIdThrowsNotFound() {
        UUID id = UUID.randomUUID();
        when(repository.findById(id)).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.get(id))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.ANALYSIS_NOT_FOUND));
    }

    @Test
    void deleteRemovesRecordAndStoredFile() throws IOException {
        Analysis a = service.create(pngFile(), true);
        when(repository.findById(a.getId())).thenReturn(Optional.of(a));

        service.delete(a.getId());

        verify(repository).delete(a);
        assertThat(storedFileCount()).isZero();
    }

    @Test
    void deleteAlsoRemovesExplanationImages() throws IOException {
        Analysis a = service.create(pngFile(), true);
        artifactStore.save(a.getId(), new byte[] {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 1});
        when(repository.findById(a.getId())).thenReturn(Optional.of(a));
        assertThat(artifactStore.exists(a.getId())).isTrue();

        service.delete(a.getId());

        assertThat(artifactStore.exists(a.getId())).isFalse();
    }

    @Test
    void purgeExpiredAlsoRemovesExplanationImages() throws IOException {
        Analysis a = service.create(pngFile(), true);
        artifactStore.save(a.getId(), new byte[] {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 1});
        when(repository.findByExpiresAtBefore(NOW)).thenReturn(List.of(a));

        service.purgeExpired();

        assertThat(artifactStore.exists(a.getId())).isFalse();
    }

    @Test
    void unknownExplanationImageIsNotFound() {
        UUID id = UUID.randomUUID();
        when(artifactRepository.findByAnalysisIdAndItemSequenceAndKind(id, 0, ArtifactKind.GRADCAM))
                .thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.explanationImage(id, 0, ArtifactKind.GRADCAM))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.ANALYSIS_NOT_FOUND));
    }

    @Test
    void purgeExpiredRemovesRecordsAndFiles() throws IOException {
        Analysis a = service.create(pngFile(), true);
        when(repository.findByExpiresAtBefore(NOW)).thenReturn(List.of(a));

        assertThat(service.purgeExpired()).isEqualTo(1);

        verify(repository).delete(a);
        assertThat(storedFileCount()).isZero();
    }

    @Test
    void restartFailsInterruptedJobsAndResubmitsQueuedOnes() throws IOException {
        Analysis interrupted = service.create(pngFile(), true);
        Analysis queued = service.create(pngFile(), true);
        org.mockito.Mockito.clearInvocations(processor);
        when(repository.findByStatus(AnalysisStatus.PROCESSING)).thenReturn(List.of(interrupted));
        when(repository.findByStatusAndCreatedAtBefore(any(), any())).thenReturn(List.of(queued));

        service.recoverAfterRestart();

        assertThat(interrupted.getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(interrupted.getStoredFileName()).isNull();
        assertThat(storedFileCount()).isEqualTo(1); // only the queued job's file remains
        verify(processor).process(queued.getId());
        verify(processor, never()).process(interrupted.getId());
    }

    @Test
    void recentClampsLimit() {
        when(repository.findAllByOrderByCreatedAtDesc(any())).thenReturn(List.of());
        service.recent(100_000);
        verify(repository).findAllByOrderByCreatedAtDesc(
                org.springframework.data.domain.PageRequest.of(0, AnalysisService.MAX_HISTORY));
    }

    @Test
    void storeRejectsPathTraversalNames() {
        assertThatThrownBy(() -> store.exists("../../secret")).isInstanceOf(IllegalArgumentException.class);
    }
}
