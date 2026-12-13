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
            Integer maxRiskSequenceNumber,
            Paste paste) {
        public Aggregate(Double truthScore, double confidence, String predictedClass, String riskBand, String strategy,
                Integer maxRiskSequenceNumber) {
            this(truthScore, confidence, predictedClass, riskBand, strategy, maxRiskSequenceNumber, null);
        }
    }

    /** File-level result of the face/neck seam analysis (indicator of a pasted face). */
    public record Paste(String status, Double score, int assessedItems, int flaggedItems, boolean raisedVerdict,
            String message) {}

    /** Seam analysis of one item. */
    public record Seam(boolean assessable, boolean flagged, Double score, String reason) {}

    public record Item(
            int sequenceNumber,
            Double timestampSeconds,
            Integer pageNumber,
            Double truthScore,
            double confidence,
            String predictedClass,
            String note,
            Explanation explanation,
            Seam seam) {
        public Item(int sequenceNumber, Double timestampSeconds, Integer pageNumber, Double truthScore,
                double confidence, String predictedClass, String note, Explanation explanation) {
            this(sequenceNumber, timestampSeconds, pageNumber, truthScore, confidence, predictedClass, note, explanation, null);
        }
    }

    /**
     * Base64 PNGs for one face: the crop the model saw, a Grad-CAM overlay, an attention-rollout overlay and the face/neck
     * mismatch map. Any of the three overlays can be null.
     */
    public record Explanation(String faceImage, String gradcam, String attention, String seamImage) {
        public Explanation(String faceImage, String gradcam, String attention) {
            this(faceImage, gradcam, attention, null);
        }
    }

    public record Coverage(String unit, int analysed, Integer total, Integer scored, Double durationSeconds,
            String sampling) {}
}
