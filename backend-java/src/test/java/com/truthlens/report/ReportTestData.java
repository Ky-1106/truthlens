package com.truthlens.report;

import com.truthlens.ai.AiInferenceResponse;
import com.truthlens.analysis.Analysis;
import com.truthlens.media.MediaType;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import javax.imageio.ImageIO;

/** Shared fixtures for the report tests. */
final class ReportTestData {

    static final Instant NOW = Instant.parse("2026-11-16T12:00:00Z");

    private ReportTestData() {}

    static byte[] png(int rgb) {
        BufferedImage img = new BufferedImage(40, 40, BufferedImage.TYPE_INT_RGB);
        for (int x = 0; x < 40; x++) {
            for (int y = 0; y < 40; y++) {
                img.setRGB(x, y, rgb + x * 3 + y);
            }
        }
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            ImageIO.write(img, "png", out);
            return out.toByteArray();
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }

    /** A completed VIDEO analysis with a MODEL result (class given), 3 analysed frames, one without a face. */
    static Analysis videoAnalysis(String predictedClass, String inferenceMode) {
        Analysis a = new Analysis(UUID.randomUUID(), NOW.minusSeconds(60), NOW.plusSeconds(86_400), MediaType.VIDEO,
                "interview clip.mp4", 4_194_304, "stored.bin");
        a.complete(new AiInferenceResponse(inferenceMode, "hybrid-effb0-vitb16-test1234", "face-crop-haar-m1.3-224-imagenet-v1",
                "VIDEO",
                new AiInferenceResponse.Aggregate("MANIPULATED_LIKE".equals(predictedClass) ? 12.0 : 86.0, 0.86, predictedClass,
                        "MANIPULATED_LIKE".equals(predictedClass) ? "HIGH" : "LOW", "mean", 1),
                List.of(new AiInferenceResponse.Item(0, 0.0, null, 90.0, 0.9, "REAL_LIKE", null, null),
                        new AiInferenceResponse.Item(1, 5.2, null, 12.0, 0.88, "MANIPULATED_LIKE", null, null),
                        new AiInferenceResponse.Item(2, 10.4, null, null, 0.0, "INCONCLUSIVE", "No face detected", null)),
                new AiInferenceResponse.Coverage("frames", 3, 300, 2, 10.4, "uniform"),
                "n", "Heat maps are model explanations.", 5));
        return a;
    }

    static Analysis pdfAnalysis() {
        Analysis a = new Analysis(UUID.randomUUID(), NOW.minusSeconds(60), NOW.plusSeconds(86_400), MediaType.PDF,
                "contract.pdf", 100_000, "stored.bin");
        a.complete(new AiInferenceResponse("MODEL", "hybrid-effb0-vitb16-test1234", "face-crop-haar-m1.3-224-imagenet-v1", "PDF",
                new AiInferenceResponse.Aggregate(null, 0.0, "INCONCLUSIVE", null, "mean", null),
                List.of(new AiInferenceResponse.Item(0, null, 1, null, 0.0, "INCONCLUSIVE", "No face detected", null),
                        new AiInferenceResponse.Item(1, null, 3, null, 0.0, "INCONCLUSIVE", "No face detected", null)),
                new AiInferenceResponse.Coverage("pages", 2, 5, 0, null, "even"), "n", null, 5));
        return a;
    }
}
