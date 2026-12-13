package com.truthlens.report;

import java.time.Instant;
import java.util.List;

/**
 * The content of a forensic report, independent of the output format. Serialised as the {@code report} object of the JSON
 * export; the PDF renders the same data. Field order is part of the format (the fingerprint is computed over the
 * compact serialisation, see {@code docs/REPORTS.md}).
 */
public record ReportDocument(
        String reportId,
        String schemaVersion,
        Instant generatedAt,
        String generator,
        String notice,
        FileInfo file,
        AnalysisInfo analysis,
        ModelInfo model,
        ResultInfo result,
        CoverageInfo coverage,
        List<ItemInfo> items,
        List<EvidenceInfo> evidence,
        List<String> limitations,
        String modelPerformanceNote,
        PasteInfo paste) {

    public static final String SCHEMA_VERSION = "1.0";

    public ReportDocument(String reportId, String schemaVersion, Instant generatedAt, String generator, String notice,
            FileInfo file, AnalysisInfo analysis, ModelInfo model, ResultInfo result, CoverageInfo coverage,
            List<ItemInfo> items, List<EvidenceInfo> evidence, List<String> limitations, String modelPerformanceNote) {
        this(reportId, schemaVersion, generatedAt, generator, notice, file, analysis, model, result, coverage, items,
                evidence, limitations, modelPerformanceNote, null);
    }

    /** Pasted-face indicator (face/neck seam analysis); null for reports made before this check existed. */
    public record PasteInfo(String status, Double score, Integer assessedItems, Integer flaggedItems, boolean raisedVerdict,
            String message) {}

    public record FileInfo(String name, String mediaType, long sizeBytes) {}

    public record AnalysisInfo(String analysisId, String status, Instant submittedAt, Instant retentionExpiresAt) {}

    public record ModelInfo(String inferenceMode, String modelVersion, String preprocessingVersion,
            String aggregationStrategy) {}

    /** {@code assessment} is the user-facing wording; {@code predictedClass} is the API value. */
    public record ResultInfo(String assessment, String predictedClass, Double truthScore, Double confidence,
            String riskBand, String scoreMeaning, String caveat) {}

    public record CoverageInfo(String unit, Integer analysed, Integer total, Integer scored, Double durationSeconds,
            List<Integer> pagesNotAnalysed) {}

    public record ItemInfo(int sequenceNumber, Double timestampSeconds, Integer pageNumber, Double truthScore,
            double confidence, String assessment, String predictedClass, String note, boolean hasHeatMaps) {}

    /** Reference to a heat-map image shown in the PDF. The image bytes are not part of the JSON export. */
    public record EvidenceInfo(int itemSequenceNumber, String kind, String method, String sha256, long sizeBytes) {}
}
