package com.truthlens.analysis;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.truthlens.ai.AiInferenceClient;
import com.truthlens.ai.AiInferenceResponse;
import com.truthlens.ai.AiServiceException;
import com.truthlens.config.UploadProperties;
import com.truthlens.media.MediaType;
import java.io.ByteArrayInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;
import org.springframework.transaction.support.TransactionTemplate;

class AnalysisProcessorTest {

    @TempDir
    Path tempDir;

    AnalysisRepository repository = mock(AnalysisRepository.class);
    AnalysisItemRepository itemRepository = mock(AnalysisItemRepository.class);
    AiInferenceClient client = mock(AiInferenceClient.class);
    AnalysisArtifactRepository artifactRepository = mock(AnalysisArtifactRepository.class);
    ArtifactStore artifactStore;
    TransactionTemplate tx = new TransactionTemplate() {
        @Override
        public <T> T execute(org.springframework.transaction.support.TransactionCallback<T> action) {
            return action.doInTransaction(null);
        }
    };
    TempMediaStore store;
    AnalysisProcessor processor;
    Analysis job;

    @BeforeEach
    void setUp() {
        store = new TempMediaStore(new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString()));
        UploadProperties props = new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString());
        artifactStore = new ArtifactStore(props);
        processor = new AnalysisProcessor(repository, itemRepository, store, client, tx, artifactStore, artifactRepository);
        String stored = store.save(new ByteArrayInputStream(new byte[] {1, 2, 3}));
        job = new Analysis(UUID.randomUUID(), Instant.now(), Instant.now().plusSeconds(3600), MediaType.VIDEO,
                "clip.mp4", 3, stored);
        when(repository.claim(job.getId())).thenReturn(1);
        when(repository.findById(job.getId())).thenReturn(Optional.of(job));
    }

    private static AiInferenceResponse mockResponse() {
        return new AiInferenceResponse("MOCK", "mock-0.1 (NOT A REAL MODEL)", "full-frame-224-imagenet-v0", "VIDEO",
                new AiInferenceResponse.Aggregate(41.5, 0.0, "INCONCLUSIVE", null, "mean", 1),
                List.of(new AiInferenceResponse.Item(0, 0.0, null, 60.0, 0.0, "INCONCLUSIVE", null, null),
                        new AiInferenceResponse.Item(1, 1.5, null, null, 0.0, "INCONCLUSIVE", "No face detected", null)),
                new AiInferenceResponse.Coverage("frames", 2, 30, 1, 12.5, "uniform"), "MOCK RESULT", null, 12);
    }

    private long filesLeft() throws Exception {
        try (var s = Files.list(tempDir)) {
            return s.count();
        }
    }

    @Test
    void successStoresMockResultItemsAndDeletesMedia() throws Exception {
        when(client.analyse(any(), eq(MediaType.VIDEO), any())).thenReturn(mockResponse());

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job.getInferenceMode()).isEqualTo("MOCK"); // mock is recorded, never passed off as a model
        assertThat(job.getTruthScore()).isEqualTo(41.5);
        assertThat(job.getItemsAnalysed()).isEqualTo(2);
        assertThat(job.getItemsTotal()).isEqualTo(30);
        assertThat(job.getItemsScored()).isEqualTo(1);
        assertThat(job.getDurationSeconds()).isEqualTo(12.5);
        assertThat(job.getStoredFileName()).isNull();
        assertThat(filesLeft()).isZero();

        @SuppressWarnings("unchecked")
        ArgumentCaptor<Iterable<AnalysisItem>> items = ArgumentCaptor.forClass(Iterable.class);
        verify(itemRepository).saveAll(items.capture());
        assertThat(items.getValue()).hasSize(2);
    }

    private static final String PNG_B64 = java.util.Base64.getEncoder()
            .encodeToString(new byte[] {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3});

    private AiInferenceResponse withExplanation(String faceB64, String camB64, String attB64) {
        return new AiInferenceResponse("MODEL", "hybrid-test", "face-crop-test", "IMAGE",
                new AiInferenceResponse.Aggregate(20.0, 0.8, "MANIPULATED_LIKE", "HIGH", "mean", 0),
                List.of(new AiInferenceResponse.Item(0, null, null, 20.0, 0.8, "MANIPULATED_LIKE", null,
                        new AiInferenceResponse.Explanation(faceB64, camB64, attB64))),
                new AiInferenceResponse.Coverage("image", 1, 1, 1, null, "single"), "Automated assessment.",
                "Heat maps are model explanations, not proof of manipulation.", 5);
    }

    @Test
    void explanationImagesAreStoredAndReferenced() throws Exception {
        when(client.analyse(any(), any(), any())).thenReturn(withExplanation(PNG_B64, PNG_B64, PNG_B64));

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job.getExplanationNotice()).contains("not proof of manipulation");
        verify(artifactRepository, org.mockito.Mockito.times(3)).save(any(AnalysisArtifact.class));
        assertThat(artifactStore.exists(job.getId())).isTrue();
    }

    @Test
    void pasteFindingSeamImageAndItemScoresAreStored() throws Exception {
        AiInferenceResponse response = new AiInferenceResponse("MODEL", "hybrid-test", "face-crop-test", "IMAGE",
                new AiInferenceResponse.Aggregate(80.0, 0.6, "INCONCLUSIVE", "MEDIUM", "mean", 0,
                        new AiInferenceResponse.Paste("FLAGGED", 0.93, 1, 1, true, "Face and neck do not match")),
                List.of(new AiInferenceResponse.Item(0, null, null, 80.0, 0.6, "REAL_LIKE", null,
                        new AiInferenceResponse.Explanation(PNG_B64, null, null, PNG_B64),
                        new AiInferenceResponse.Seam(true, true, 0.93, null))),
                new AiInferenceResponse.Coverage("image", 1, 1, 1, null, "single"), "Automated assessment.", null, 5);
        when(client.analyse(any(), any(), any())).thenReturn(response);

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job.getPasteStatus()).isEqualTo("FLAGGED");
        assertThat(job.getPasteScore()).isEqualTo(0.93);
        assertThat(job.getPasteRaised()).isTrue();
        assertThat(job.getPasteMessage()).contains("do not match");
        @SuppressWarnings("unchecked")
        ArgumentCaptor<Iterable<AnalysisItem>> items = ArgumentCaptor.forClass(Iterable.class);
        verify(itemRepository).saveAll(items.capture());
        AnalysisItem saved = items.getValue().iterator().next();
        assertThat(saved.getPasteFlagged()).isTrue();
        assertThat(saved.getPasteScore()).isEqualTo(0.93);
        ArgumentCaptor<AnalysisArtifact> artifacts = ArgumentCaptor.forClass(AnalysisArtifact.class);
        verify(artifactRepository, org.mockito.Mockito.times(2)).save(artifacts.capture()); // face + seam, no Grad-CAM/attention
        assertThat(artifacts.getAllValues()).extracting(AnalysisArtifact::getKind)
                .containsExactly(ArtifactKind.FACE, ArtifactKind.SEAM);
    }

    @Test
    void invalidExplanationImageIsSkippedWithoutFailingTheAnalysis() throws Exception {
        String notPng = java.util.Base64.getEncoder().encodeToString("<html>not a png</html>".getBytes());
        when(client.analyse(any(), any(), any())).thenReturn(withExplanation(PNG_B64, notPng, PNG_B64));

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED); // the verdict still stands
        assertThat(artifactStore.exists(job.getId())).isFalse(); // partial artifacts were cleaned up
    }

    @Test
    void aiServiceErrorFailsJobWithItsCodeAndStillDeletesMedia() throws Exception {
        when(client.analyse(any(), any(), any()))
                .thenThrow(new AiServiceException("CORRUPTED_MEDIA", "The video could not be decoded."));

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job.getErrorCode()).isEqualTo("CORRUPTED_MEDIA");
        assertThat(job.getFailureMessage()).isEqualTo("The video could not be decoded.");
        assertThat(job.getTruthScore()).isNull();
        assertThat(filesLeft()).isZero();
        verify(itemRepository, never()).saveAll(any());
    }

    @Test
    void unexpectedErrorFailsJobWithoutLeakingDetails() throws Exception {
        when(client.analyse(any(), any(), any())).thenThrow(new IllegalStateException("C:\\secret\\path"));

        processor.process(job.getId());

        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job.getErrorCode()).isEqualTo("INTERNAL_ERROR");
        assertThat(job.getFailureMessage()).doesNotContain("secret");
        assertThat(filesLeft()).isZero();
    }

    @Test
    void jobAlreadyClaimedElsewhereIsSkipped() {
        when(repository.claim(job.getId())).thenReturn(0);
        processor.process(job.getId());
        verify(client, never()).analyse(any(), any(), any());
    }

    @Test
    void jobDeletedWhileProcessingIsNotResurrected() throws Exception {
        when(client.analyse(any(), any(), any())).thenAnswer(inv -> {
            when(repository.findById(job.getId())).thenReturn(Optional.empty()); // user deleted it mid-flight
            return mockResponse();
        });

        processor.process(job.getId());

        verify(repository, never()).save(any());
        verify(itemRepository, never()).saveAll(any());
        assertThat(filesLeft()).isZero();
    }
}
