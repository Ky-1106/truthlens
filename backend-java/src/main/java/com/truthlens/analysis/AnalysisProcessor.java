package com.truthlens.analysis;

import com.truthlens.ai.AiInferenceClient;
import com.truthlens.ai.AiInferenceResponse;
import com.truthlens.ai.AiServiceException;
import java.util.Base64;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Runs one analysis job: claim, call the AI service, persist the outcome, and always delete the
 * temporary media (PRD retention policy: media is removed once processing ends).
 */
@Component
public class AnalysisProcessor {

    private static final Logger log = LoggerFactory.getLogger(AnalysisProcessor.class);

    private final AnalysisRepository repository;
    private final AnalysisItemRepository itemRepository;
    private final TempMediaStore store;
    private final AiInferenceClient aiClient;
    private final TransactionTemplate tx;
    private final ArtifactStore artifacts;
    private final AnalysisArtifactRepository artifactRepository;

    public AnalysisProcessor(AnalysisRepository repository, AnalysisItemRepository itemRepository,
            TempMediaStore store, AiInferenceClient aiClient, TransactionTemplate tx, ArtifactStore artifacts,
            AnalysisArtifactRepository artifactRepository) {
        this.repository = repository;
        this.itemRepository = itemRepository;
        this.store = store;
        this.aiClient = aiClient;
        this.tx = tx;
        this.artifacts = artifacts;
        this.artifactRepository = artifactRepository;
    }

    public void process(UUID id) {
        if (repository.claim(id) != 1) {
            return; // already claimed, finished, or deleted
        }
        Optional<Analysis> loaded = repository.findById(id);
        if (loaded.isEmpty()) {
            return;
        }
        Analysis job = loaded.get();
        String storedName = job.getStoredFileName();

        try {
            AiInferenceResponse response = aiClient.analyse(store.path(storedName), job.getMediaType(), id.toString());
            finish(id, a -> a.complete(response), response);
            log.info("Analysis {} completed ({} items, mode {})", id, response.items().size(), response.inferenceMode());
        } catch (AiServiceException e) {
            log.warn("Analysis {} failed: {}", id, e.code());
            finish(id, a -> a.fail(e.code(), e.getMessage()), null);
        } catch (RuntimeException e) {
            log.error("Analysis {} failed unexpectedly ({})", id, e.getClass().getName());
            finish(id, a -> a.fail("INTERNAL_ERROR", "Unexpected error while analysing the file."), null);
        } finally {
            store.delete(storedName);
        }
    }

    /** Persists the outcome unless the user deleted the job while it was running. */
    private void finish(UUID id, Consumer<Analysis> outcome, AiInferenceResponse response) {
        tx.executeWithoutResult(status -> {
            Optional<Analysis> current = repository.findById(id);
            if (current.isEmpty()) {
                return; // deleted mid-flight: do not resurrect the record
            }
            Analysis a = current.get();
            outcome.accept(a);
            a.clearStoredFile();
            repository.save(a);
            if (response != null) {
                List<AnalysisItem> items = response.items().stream()
                        .map(i -> new AnalysisItem(id, i.sequenceNumber(), i.timestampSeconds(), i.pageNumber(),
                                i.truthScore(), i.confidence(), i.predictedClass(), i.note(),
                                i.seam() == null ? null : i.seam().assessable(),
                                i.seam() == null ? null : i.seam().flagged(),
                                i.seam() == null ? null : i.seam().score()))
                        .toList();
                itemRepository.saveAll(items);
                storeExplanations(id, response);
            }
        });
    }

    /** Stores heat-map PNGs (validated, random names). A bad image is skipped; it never fails the analysis. */
    private void storeExplanations(UUID id, AiInferenceResponse response) {
        try {
            for (AiInferenceResponse.Item item : response.items()) {
                AiInferenceResponse.Explanation e = item.explanation();
                if (e == null) {
                    continue;
                }
                save(id, item.sequenceNumber(), ArtifactKind.FACE, e.faceImage());
                if (e.gradcam() != null) {
                    save(id, item.sequenceNumber(), ArtifactKind.GRADCAM, e.gradcam());
                }
                if (e.attention() != null) {
                    save(id, item.sequenceNumber(), ArtifactKind.ATTENTION, e.attention());
                }
                if (e.seamImage() != null) {
                    save(id, item.sequenceNumber(), ArtifactKind.SEAM, e.seamImage());
                }
            }
        } catch (RuntimeException ex) {
            log.warn("Could not store explanation images for {} ({})", id, ex.getClass().getSimpleName());
            artifactRepository.deleteAll(artifactRepository.findByAnalysisId(id));
            artifacts.deleteAll(id);
        }
    }

    private void save(UUID id, int sequence, ArtifactKind kind, String base64) {
        String fileName = artifacts.save(id, Base64.getDecoder().decode(base64));
        artifactRepository.save(new AnalysisArtifact(id, sequence, kind, fileName));
    }
}
