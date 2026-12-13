package com.truthlens.report;

import static com.truthlens.report.ReportTestData.NOW;
import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.lowagie.text.pdf.PdfReader;
import com.lowagie.text.pdf.parser.PdfTextExtractor;
import com.truthlens.analysis.Analysis;
import com.truthlens.analysis.AnalysisArtifact;
import com.truthlens.analysis.AnalysisItem;
import com.truthlens.analysis.ArtifactKind;
import com.truthlens.analysis.ArtifactStore;
import com.truthlens.config.ReportProperties;
import com.truthlens.config.UploadProperties;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Clock;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/** What actually ends up inside the generated files. */
class ReportOutputTest {

    @TempDir
    Path tempDir;

    ArtifactStore artifactStore;
    ReportDocumentFactory factory;

    @BeforeEach
    void setUp() {
        UploadProperties up = new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString());
        artifactStore = new ArtifactStore(up);
        factory = new ReportDocumentFactory(artifactStore, new ReportProperties("PERFORMANCE-NOTE-TEXT for the deployed model."),
                Clock.fixed(NOW, ZoneOffset.UTC));
    }

    private static List<AnalysisItem> items(Analysis a) {
        return List.of(new AnalysisItem(a.getId(), 0, 0.0, null, 90.0, 0.9, "REAL_LIKE", null),
                new AnalysisItem(a.getId(), 1, 5.2, null, 12.0, 0.88, "MANIPULATED_LIKE", null),
                new AnalysisItem(a.getId(), 2, 10.4, null, null, 0.0, "INCONCLUSIVE", "No face detected"));
    }

    private List<AnalysisArtifact> storeEvidence(Analysis a, int sequence) {
        List<AnalysisArtifact> list = new ArrayList<>();
        int shade = 0x203040;
        for (ArtifactKind k : ArtifactKind.values()) {
            String name = artifactStore.save(a.getId(), ReportTestData.png(shade += 0x101010));
            list.add(new AnalysisArtifact(a.getId(), sequence, k, name));
        }
        return list;
    }

    private static String pdfText(byte[] pdf) throws IOException {
        PdfReader reader = new PdfReader(pdf);
        PdfTextExtractor ex = new PdfTextExtractor(reader);
        StringBuilder sb = new StringBuilder();
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            sb.append(ex.getTextFromPage(p)).append('\n');
        }
        return sb.toString().replaceAll("\\s+", " ");
    }

    private byte[] pdf(Analysis a, List<AnalysisItem> items, List<AnalysisArtifact> artifacts) {
        ReportDocument doc = factory.build(a, items, artifacts);
        Map<String, byte[]> images = new HashMap<>();
        for (AnalysisArtifact x : artifacts) {
            images.put(x.getItemSequence() + ":" + x.getKind().name().toLowerCase(), factory.image(a.getId(), x));
        }
        return ReportPdf.write(doc, ReportJson.fingerprint(doc), images);
    }

    // ---- PDF ---------------------------------------------------------------------------------------------------

    @Test
    void pdfIsAValidDocumentWithEvidencePage() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        byte[] bytes = pdf(a, items(a), storeEvidence(a, 1));

        assertThat(new String(bytes, 0, 5, StandardCharsets.ISO_8859_1)).isEqualTo("%PDF-");
        PdfReader reader = new PdfReader(bytes);
        assertThat(reader.getNumberOfPages()).isGreaterThanOrEqualTo(2); // summary + evidence page
    }

    @Test
    void pdfStatesTheResultTheDisclaimerAndTheKnownLimitations() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        String text = pdfText(pdf(a, items(a), storeEvidence(a, 1)));

        assertThat(text).contains("Forensic analysis report", "Manipulated-like", "12 / 100", "interview clip.mp4");
        assertThat(text).contains("hybrid-effb0-vitb16-test1234", "face-crop-haar-m1.3-224-imagenet-v1");
        assertThat(text).contains("not forensic or legal proof");
        assertThat(text).contains("trained on Celeb-DF v2 and RTFS-10K face swaps");
        assertThat(text).contains("PERFORMANCE-NOTE-TEXT for the deployed model.");
        assertThat(text).contains("3 of 300 frames sampled at even intervals over 10.4 s, 2 with a usable face");
        assertThat(text).contains("Visual evidence", "Grad-CAM, EfficientNet-B0", "Attention rollout, ViT-B/16");
        assertThat(text).contains("No face detected");
        assertThat(text).doesNotContain("MOCK RESULT");
        assertThat(text).doesNotContain("not proof that the media is authentic"); // only shown for clean results
    }

    @Test
    void limitationsHeadingIsNeverLeftAloneAtTheBottomOfAPage() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        PdfReader reader = new PdfReader(pdf(a, items(a), storeEvidence(a, 1)));
        PdfTextExtractor ex = new PdfTextExtractor(reader);
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            String page = ex.getTextFromPage(p).replaceAll("\\s+", " ");
            if (page.contains("Limitations")) {
                assertThat(page).contains("trained on Celeb-DF v2 and RTFS-10K face swaps"); // heading and text on the same page
            }
        }
    }

    @Test
    void cleanResultIsNeverCalledRealLikeOrProofOfAuthenticity() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("REAL_LIKE", "MODEL");
        String text = pdfText(pdf(a, items(a), List.of()));

        assertThat(text).contains("No manipulation detected");
        assertThat(text).doesNotContain("Real-like");
        assertThat(text).contains("not proof that the media is authentic");
    }

    @Test
    void mockResultsCarryAnUnmistakableBanner() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("INCONCLUSIVE", "MOCK");
        String text = pdfText(pdf(a, items(a), List.of()));
        assertThat(text).contains("MOCK RESULT", "No trained model was used");
    }

    @Test
    void unscorablePdfReportsSkippedPagesAndNoScore() throws Exception {
        Analysis a = ReportTestData.pdfAnalysis();
        List<AnalysisItem> pages = List.of(new AnalysisItem(a.getId(), 0, null, 1, null, 0.0, "INCONCLUSIVE", "No face detected"),
                new AnalysisItem(a.getId(), 1, null, 3, null, 0.0, "INCONCLUSIVE", "No face detected"));
        String text = pdfText(pdf(a, pages, List.of()));

        assertThat(text).contains("No face could be scored in this file", "not the same as authentic");
        assertThat(text).contains("2 of 5 pages rendered and analysed, 0 with a usable face; not analysed: [2, 4, 5]");
        assertThat(text).contains("Page-level results");
        assertThat(text).doesNotContain("/ 100");
    }

    @Test
    void missingEvidenceImagesDoNotBreakTheReport() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        List<AnalysisArtifact> artifacts = storeEvidence(a, 1);
        artifactStore.deleteAll(a.getId()); // images expired before the report was generated
        String text = pdfText(pdf(a, items(a), artifacts));
        assertThat(text).contains("image no longer available");
    }

    // ---- JSON --------------------------------------------------------------------------------------------------

    @Test
    void jsonContainsAllRequiredSections() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        JsonNode root = new ObjectMapper().readTree(ReportJson.write(factory.build(a, items(a), storeEvidence(a, 1))));
        JsonNode r = root.get("report");

        assertThat(r.get("file").get("name").asText()).isEqualTo("interview clip.mp4");
        assertThat(r.get("file").get("sizeBytes").asLong()).isEqualTo(4_194_304);
        assertThat(r.get("analysis").get("submittedAt").asText()).isNotBlank();
        assertThat(r.get("generatedAt").asText()).isEqualTo("2026-11-16T12:00:00Z");
        assertThat(r.get("model").get("modelVersion").asText()).isEqualTo("hybrid-effb0-vitb16-test1234");
        assertThat(r.get("model").get("preprocessingVersion").asText()).startsWith("face-crop-haar");
        assertThat(r.get("result").get("assessment").asText()).isEqualTo("Manipulated-like");
        assertThat(r.get("result").get("truthScore").asDouble()).isEqualTo(12.0);
        assertThat(r.get("coverage").get("analysed").asInt()).isEqualTo(3);
        assertThat(r.get("items")).hasSize(3);
        assertThat(r.get("evidence")).hasSize(com.truthlens.analysis.ArtifactKind.values().length); // one entry per image kind
        assertThat(r.get("evidence").get(0).get("sha256").asText()).hasSize(64);
        assertThat(r.get("limitations").size()).isGreaterThanOrEqualTo(5);
        assertThat(r.get("notice").asText()).contains("not forensic or legal proof");
        assertThat(r.get("modelPerformanceNote").asText()).isEqualTo("PERFORMANCE-NOTE-TEXT for the deployed model.");
        assertThat(root.get("integrity").get("algorithm").asText()).isEqualTo("SHA-256");
    }

    @Test
    void jsonDoesNotEmbedImagesOrServerPaths() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        String json = new String(ReportJson.write(factory.build(a, items(a), storeEvidence(a, 1))), StandardCharsets.UTF_8);
        assertThat(json).doesNotContain("iVBOR"); // base64 PNG signature
        assertThat(json).doesNotContain(tempDir.toString()).doesNotContain("stored.bin").doesNotContain(".png");
    }

    @Test
    void fingerprintVerifiesAndDetectsTampering() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        byte[] file = ReportJson.write(factory.build(a, items(a), storeEvidence(a, 1)));

        ObjectMapper mapper = new ObjectMapper();
        ObjectNode root = (ObjectNode) mapper.readTree(file);
        String claimed = root.get("integrity").get("digest").asText();

        // Independent verification: compact re-serialisation of 'report' in the same field order.
        String compact = mapper.writeValueAsString(root.get("report"));
        assertThat(ReportDocumentFactory.sha256(compact.getBytes(StandardCharsets.UTF_8))).isEqualTo(claimed);

        ((ObjectNode) root.get("report").get("result")).put("truthScore", 99.0); // someone edits the score
        String tampered = mapper.writeValueAsString(root.get("report"));
        assertThat(ReportDocumentFactory.sha256(tampered.getBytes(StandardCharsets.UTF_8))).isNotEqualTo(claimed);
    }

    @Test
    void pdfPrintsTheSameFingerprintAsTheJsonOfTheSameDocument() throws Exception {
        Analysis a = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        ReportDocument doc = factory.build(a, items(a), List.of());
        String fp = ReportJson.fingerprint(doc);
        String text = pdfText(ReportPdf.write(doc, fp, Map.of()));
        assertThat(text.replace(" ", "")).contains(fp);
        assertThat(new String(ReportJson.write(doc), StandardCharsets.UTF_8)).contains(fp);
    }
}
