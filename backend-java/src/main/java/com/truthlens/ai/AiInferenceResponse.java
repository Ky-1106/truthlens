package com.truthlens.ai;

import java.util.List;

/** Mirrors the AI service's InferenceResponse (shared/api-contracts). Unknown fields are ignored. */
public record AiInferenceResponse(
        String inferenceMode,
        String modelVersion,
        String preprocessingVersion,
        String mediaType,
        Aggregate aggregate,
        List<Item> items,
        Coverage coverage,
        String notice,
        String explanationNotice,
        long processingMs) {

    /** truthScore is null when no item could be scored (e.g. no face found). */
    public record Aggregate(
            Double truthScore,
            double confidence,
            String predictedClass,
            String riskBand,
            String strategy,
            Integer maxRiskSequenceNumber) {}

    public record Item(
            int sequenceNumber,
            Double timestampSeconds,
            Integer pageNumber,
            Double truthScore,
            double confidence,
            String predictedClass,
            String note,
            Explanation explanation) {}

    /** Base64 PNGs for one face: the crop the model saw, a Grad-CAM overlay and an attention-rollout overlay. */
    public record Explanation(String faceImage, String gradcam, String attention) {}

    public record Coverage(String unit, int analysed, Integer total, Integer scored, Double durationSeconds,
            String sampling) {}
}
