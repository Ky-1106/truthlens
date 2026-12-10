package com.truthlens.config;

import java.nio.file.Path;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/** Upload limits and storage settings ({@code truthlens.upload.*}). Final values frozen per PRD section 21. */
@ConfigurationProperties(prefix = "truthlens.upload")
public record UploadProperties(
        @DefaultValue("20") long maxImageMb,
        @DefaultValue("100") long maxVideoMb,
        @DefaultValue("50") long maxPdfMb,
        @DefaultValue("50000000") long maxImagePixels,
        @DefaultValue("24") long retentionHours,
        @DefaultValue("") String tempDir) {

    private static final long MB = 1024L * 1024L;

    public long maxImageBytes() {
        return maxImageMb * MB;
    }

    public long maxVideoBytes() {
        return maxVideoMb * MB;
    }

    public long maxPdfBytes() {
        return maxPdfMb * MB;
    }

    public Path resolvedTempDir() {
        if (tempDir == null || tempDir.isBlank()) {
            return Path.of(System.getProperty("java.io.tmpdir"), "truthlens-uploads");
        }
        return Path.of(tempDir);
    }
}
