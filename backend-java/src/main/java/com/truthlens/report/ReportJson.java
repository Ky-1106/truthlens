package com.truthlens.report;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.MapperFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.fasterxml.jackson.databind.json.JsonMapper;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * JSON export with a tamper-evident fingerprint.
 *
 * <p>{@code integrity.digest} is the SHA-256 (hex) of the UTF-8 bytes of the COMPACT serialisation of the {@code report}
 * object (no whitespace, fields in the order of {@link ReportDocument}). A reader can verify it by parsing the file, removing
 * {@code integrity}, re-serialising {@code report} compactly in the same field order, and hashing it. See docs/REPORTS.md and
 * scripts/verify_report.py.
 */
public final class ReportJson {

    public record Integrity(String algorithm, String digest, String covers) {}

    private static final ObjectMapper MAPPER = JsonMapper.builder()
            .addModule(new JavaTimeModule())
            .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS)
            .disable(MapperFeature.SORT_PROPERTIES_ALPHABETICALLY)
            .build();

    private ReportJson() {}

    /** Hex SHA-256 over the compact JSON of the document. */
    public static String fingerprint(ReportDocument doc) {
        try {
            return ReportDocumentFactory.sha256(MAPPER.writeValueAsBytes(doc));
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("Could not serialise the report", e);
        }
    }

    /** Parses a stored JSON report back into its document (the fingerprint of the result equals the stored digest). */
    public static ReportDocument read(byte[] json) {
        try {
            return MAPPER.treeToValue(MAPPER.readTree(json).get("report"), ReportDocument.class);
        } catch (java.io.IOException e) {
            throw new IllegalStateException("Stored report could not be read", e);
        }
    }

    /** The downloadable JSON file: {@code {"report": {...}, "integrity": {...}}}, pretty-printed. */
    public static byte[] write(ReportDocument doc) {
        Map<String, Object> file = new LinkedHashMap<>();
        file.put("report", doc);
        file.put("integrity", new Integrity("SHA-256", fingerprint(doc),
                "compact JSON serialisation of the 'report' object, UTF-8, fields in the order shown"));
        try {
            return MAPPER.writerWithDefaultPrettyPrinter().writeValueAsString(file).getBytes(StandardCharsets.UTF_8);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("Could not serialise the report", e);
        }
    }
}
