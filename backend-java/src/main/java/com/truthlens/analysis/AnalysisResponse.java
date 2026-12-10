package com.truthlens.analysis;

import com.truthlens.media.MediaType;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** Public view of an analysis. Never exposes the stored file name or server paths. */
public record AnalysisResponse(
        String requestId,
        UUID analysisId,
        AnalysisStatus status,
        MediaType mediaType,
        String originalFilename,
        long fileSize,
        Instant createdAt,
        Instant expiresAt,
        String inferenceMode,
        String modelVersion,
        String preprocessingVersion,
        Double truthScore,
        Double confidence,
        String predictedClass,
        String riskBand,
        Integer itemsAnalysed,
        Integer itemsTotal,
        Integer itemsScored,
        Double durationSeconds,
        String notice,
        String explanationNotice,
        String errorCode,
        String failureMessage,
        List<Item> items,
        List<ReportInfo> reports) {

    public static final String MOCK_NOTICE = "MOCK RESULT: placeholder values produced to test service "
            + "communication. No trained model was used. This is not a real authenticity assessment.";
    public static final String MODEL_NOTICE = "Automated assessment of detected faces. Scores are indicative, can "
            + "be wrong, and are not forensic or legal proof. Content without a detectable face cannot be scored.";

    public record Item(int sequenceNumber, Double timestampSeconds, Integer pageNumber, Double truthScore,
            double confidence, String predictedClass, String note, Explanation explanation) {}

    /** URLs (relative to the API base) of the stored heat-map images for one analysed face. */
    public record Explanation(String face, String gradcam, String attention) {}

    /** A generated report that can be downloaded or deleted. */
    public record ReportInfo(String format, Instant generatedAt, long sizeBytes, String sha256) {}

    /** Summary view (history list): no per-item details. */
    public static AnalysisResponse from(Analysis a, String requestId) {
        return from(a, requestId, null);
    }

    /** Detail view: includes per-frame / per-page results when available. */
    public static AnalysisResponse from(Analysis a, String requestId, List<AnalysisItem> items) {
        return from(a, requestId, items, List.of(), List.of());
    }

    public static AnalysisResponse from(Analysis a, String requestId, List<AnalysisItem> items,
            List<AnalysisArtifact> artifacts, List<com.truthlens.report.AnalysisReport> reports) {
        String notice = a.getInferenceMode() == null ? null
                : "MOCK".equals(a.getInferenceMode()) ? MOCK_NOTICE : MODEL_NOTICE;
        List<Item> itemDtos = items == null ? null : items.stream()
                .map(i -> new Item(i.getSequenceNumber(), i.getTimestampSeconds(), i.getPageNumber(),
                        i.getTruthScore(), i.getConfidence(), i.getPredictedClass(), i.getNote(),
                        explanationLinks(a.getId(), i.getSequenceNumber(), artifacts)))
                .toList();
        return new AnalysisResponse(requestId, a.getId(), a.getStatus(), a.getMediaType(),
                a.getOriginalFilename(), a.getFileSize(), a.getCreatedAt(), a.getExpiresAt(),
                a.getInferenceMode(), a.getModelVersion(), a.getPreprocessingVersion(), a.getTruthScore(),
                a.getConfidence(), a.getPredictedClass(), a.getRiskBand(), a.getItemsAnalysed(),
                a.getItemsTotal(), a.getItemsScored(), a.getDurationSeconds(), notice, a.getExplanationNotice(), a.getErrorCode(), a.getFailureMessage(), itemDtos,
                reports.stream().map(r -> new ReportInfo(r.getFormat().extension(), r.getGeneratedAt(), r.getSizeBytes(),
                        r.getSha256())).toList());
    }

    private static Explanation explanationLinks(UUID id, int sequence, List<AnalysisArtifact> artifacts) {
        boolean any = artifacts.stream().anyMatch(x -> x.getItemSequence() == sequence);
        if (!any) {
            return null;
        }
        String base = "/api/v1/analyses/" + id + "/items/" + sequence + "/explanations/";
        return new Explanation(base + ArtifactKind.FACE.segment(), base + ArtifactKind.GRADCAM.segment(),
                base + ArtifactKind.ATTENTION.segment());
    }
}
