package com.truthlens.report;

import com.truthlens.analysis.Analysis;
import com.truthlens.analysis.AnalysisArtifact;
import com.truthlens.analysis.AnalysisItem;
import com.truthlens.analysis.ArtifactStore;
import com.truthlens.config.ReportProperties;
import java.io.IOException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Component;

/** Builds the format-independent report content from a COMPLETED analysis. */
@Component
public class ReportDocumentFactory {

    static final String GENERATOR = "TruthLens backend 0.1.0";

    private final ArtifactStore artifactStore;
    private final ReportProperties props;
    private final Clock clock;

    public ReportDocumentFactory(ArtifactStore artifactStore, ReportProperties props, Clock clock) {
        this.artifactStore = artifactStore;
        this.props = props;
        this.clock = clock;
    }

    public ReportDocument build(Analysis a, List<AnalysisItem> items, List<AnalysisArtifact> artifacts) {
        boolean mock = "MOCK".equals(a.getInferenceMode());
        String unit = switch (a.getMediaType()) {
            case VIDEO -> "frames";
            case PDF -> "pages";
            case IMAGE -> "image";
        };

        List<Integer> skipped = skippedPages(a, items);
        List<ReportDocument.ItemInfo> itemInfos = items.stream()
                .sorted(Comparator.comparingInt(AnalysisItem::getSequenceNumber))
                .map(i -> new ReportDocument.ItemInfo(i.getSequenceNumber(), i.getTimestampSeconds(), i.getPageNumber(),
                        i.getTruthScore(), i.getConfidence(), ReportText.assessment(i.getPredictedClass()),
                        i.getPredictedClass(), i.getNote(),
                        artifacts.stream().anyMatch(x -> x.getItemSequence() == i.getSequenceNumber())))
                .toList();

        return new ReportDocument(
                UUID.randomUUID().toString(),
                ReportDocument.SCHEMA_VERSION,
                clock.instant(),
                GENERATOR,
                mock ? ReportText.MOCK_NOTICE + " " + ReportText.NOTICE : ReportText.NOTICE,
                new ReportDocument.FileInfo(a.getOriginalFilename(), a.getMediaType().name(), a.getFileSize()),
                new ReportDocument.AnalysisInfo(a.getId().toString(), a.getStatus().name(), a.getCreatedAt(), a.getExpiresAt()),
                new ReportDocument.ModelInfo(a.getInferenceMode(), a.getModelVersion(), a.getPreprocessingVersion(),
                        ReportText.AGGREGATION),
                new ReportDocument.ResultInfo(ReportText.assessment(a.getPredictedClass()), a.getPredictedClass(),
                        a.getTruthScore(), a.getConfidence(), a.getRiskBand(), ReportText.SCORE_MEANING,
                        "REAL_LIKE".equals(a.getPredictedClass()) ? ReportText.CLEAN_RESULT_CAVEAT : null),
                new ReportDocument.CoverageInfo(unit, a.getItemsAnalysed(), a.getItemsTotal(), a.getItemsScored(),
                        a.getDurationSeconds(), skipped),
                itemInfos,
                evidence(a.getId(), artifacts),
                ReportText.LIMITATIONS,
                props.performanceNote(),
                a.getPasteStatus() == null ? null
                        : new ReportDocument.PasteInfo(a.getPasteStatus(), a.getPasteScore(), a.getPasteAssessed(),
                                a.getPasteFlagged(), Boolean.TRUE.equals(a.getPasteRaised()), a.getPasteMessage()));
    }

    /** Pages of a PDF that were not analysed (derived from the analysed page numbers and the page total). */
    private static List<Integer> skippedPages(Analysis a, List<AnalysisItem> items) {
        if (a.getMediaType() != com.truthlens.media.MediaType.PDF || a.getItemsTotal() == null) {
            return List.of();
        }
        List<Integer> analysed = items.stream().map(AnalysisItem::getPageNumber).filter(p -> p != null).toList();
        return java.util.stream.IntStream.rangeClosed(1, a.getItemsTotal()).boxed()
                .filter(p -> !analysed.contains(p)).toList();
    }

    private List<ReportDocument.EvidenceInfo> evidence(UUID analysisId, List<AnalysisArtifact> artifacts) {
        return artifacts.stream()
                .sorted(Comparator.comparingInt(AnalysisArtifact::getItemSequence)
                        .thenComparing(x -> x.getKind().ordinal()))
                .map(x -> {
                    byte[] png = image(analysisId, x);
                    return new ReportDocument.EvidenceInfo(x.getItemSequence(), x.getKind().name().toLowerCase(),
                            ReportText.method(x.getKind().name().toLowerCase()), png == null ? null : sha256(png),
                            png == null ? 0 : png.length);
                })
                .toList();
    }

    /** The stored PNG for an artifact, or null if it has already been removed. */
    byte[] image(UUID analysisId, AnalysisArtifact artifact) {
        try {
            return artifactStore.read(analysisId, artifact.getFileName());
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    static String sha256(byte[] data) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is not available", e);
        }
    }
}
