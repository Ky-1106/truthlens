package com.truthlens.report;

import java.util.List;

/** Wording used in reports. Mirrors the extension's wording (extension/src/services/labels.ts). */
final class ReportText {

    private ReportText() {}

    static final String NOTICE = "This report documents an automated, model-based assessment. It is indicative, can be wrong, and is "
            + "not forensic or legal proof. It does not verify who created a file, where it came from, or whether it has been altered "
            + "by means the model was not trained to detect.";

    static final String MOCK_NOTICE = "MOCK RESULT: the values in this report are placeholders produced to test the software. "
            + "No trained model was used and nothing here is an authenticity assessment.";

    static final String SCORE_MEANING = "The AI authenticity score is 100 x (1 - p), where p is the model's calibrated probability that "
            + "the face is manipulated. It is not a verified probability that the media is genuine. Confidence is the calibrated "
            + "certainty of the model's own output and is a separate number.";

    static final String CLEAN_RESULT_CAVEAT = "\"No manipulation detected\" means only that the model found none of the artefacts it was "
            + "trained on. It is not proof that the media is authentic.";

    static final String AGGREGATION = "Mean of the calibrated manipulation probability across the frames or pages that contained a "
            + "usable face (score = 100 x (1 - mean p)); the lowest-scoring item is marked as the most suspicious.";

    static final List<String> LIMITATIONS = List.of(
            "The model was trained on Celeb-DF v2 and RTFS-10K face swaps. It can miss newer, higher-quality or differently made deepfakes, "
                    + "and it cannot detect other kinds of manipulation (for example edited backgrounds, splices or audio changes).",
            "Only frames or pages that contain a detectable face are scored. Everything else is reported as not scored, which is not "
                    + "the same as authentic.",
            "Videos are sampled at evenly spaced frames and PDFs at evenly spaced pages; unsampled content was not examined.",
            "Heat maps are model explanations, not proof of manipulation. Grad-CAM (EfficientNet-B0 branch) highlights regions that "
                    + "raised the manipulated-like score. Attention rollout (ViT-B/16 branch) shows where the transformer looked, which "
                    + "does not necessarily mean those regions drove the verdict. The two methods differ and may disagree.",
            "The pasted-face check looks for signs that a face was pasted onto another head: a skin colour, texture and edge comparison "
                    + "of face and neck, and a detector trained on synthetic pastes. It can miss pastes unlike those it was built on, can flag "
                    + "real photos (for example with makeup, harsh light or a tan line), and its seam map shows where a seam is suspected, "
                    + "not proof of a paste.",
            "PDF analysis examines rendered page images only; embedded signatures, metadata and document provenance are not verified.",
            "This report does not establish chain of custody, authorship or the origin of the file.");

    static String assessment(String predictedClass) {
        if (predictedClass == null) {
            return "Not assessed";
        }
        return switch (predictedClass) {
            case "REAL_LIKE" -> "No manipulation detected";
            case "MANIPULATED_LIKE" -> "Manipulated-like";
            case "INCONCLUSIVE" -> "Inconclusive";
            default -> predictedClass;
        };
    }

    static String method(String kind) {
        return switch (kind) {
            case "face" -> "Face crop analysed by the model (no overlay)";
            case "gradcam" -> "Grad-CAM, EfficientNet-B0 (local features): warmer colours raised the manipulated-like score";
            case "attention" -> "Attention rollout, ViT-B/16 (global features): warmer colours show where the transformer looked";
            case "seam" -> "Neck/jaw seam map: warmer colours mark the suspected seam of a pasted face at the jawline, chin and neck (an indicator, not proof)";
            default -> kind;
        };
    }
}
