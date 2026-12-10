package com.truthlens.report;

import java.util.Locale;
import java.util.Optional;

public enum ReportFormat {
    JSON("json", "application/json"),
    PDF("pdf", "application/pdf");

    private final String extension;
    private final String mediaType;

    ReportFormat(String extension, String mediaType) {
        this.extension = extension;
        this.mediaType = mediaType;
    }

    public String extension() {
        return extension;
    }

    public String mediaType() {
        return mediaType;
    }

    public static Optional<ReportFormat> parse(String s) {
        String v = s == null ? "" : s.toLowerCase(Locale.ROOT);
        for (ReportFormat f : values()) {
            if (f.extension.equals(v)) {
                return Optional.of(f);
            }
        }
        return Optional.empty();
    }
}
