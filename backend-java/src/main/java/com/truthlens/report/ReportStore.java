package com.truthlens.report;

import com.truthlens.config.UploadProperties;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.UUID;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Temporary storage for generated reports, one folder per analysis, random file names, removed with the analysis. */
@Component
public class ReportStore {

    private static final Logger log = LoggerFactory.getLogger(ReportStore.class);
    static final int MAX_BYTES = 25 * 1024 * 1024;

    private final Path root;

    public ReportStore(UploadProperties props) {
        this.root = props.resolvedTempDir().toAbsolutePath().normalize().resolve("reports");
    }

    public String save(UUID analysisId, ReportFormat format, byte[] content) {
        if (content == null || content.length == 0 || content.length > MAX_BYTES) {
            throw new IllegalArgumentException("Invalid report size");
        }
        String name = UUID.randomUUID() + "." + format.extension();
        try {
            Path dir = dir(analysisId);
            Files.createDirectories(dir);
            Files.write(dir.resolve(name), content);
            return name;
        } catch (IOException e) {
            throw new UncheckedIOException("Could not store report", e);
        }
    }

    public byte[] read(UUID analysisId, String fileName) throws IOException {
        Path p = dir(analysisId).resolve(fileName).normalize();
        if (!p.startsWith(dir(analysisId))) {
            throw new IllegalArgumentException("Invalid report name");
        }
        return Files.readAllBytes(p);
    }

    public void delete(UUID analysisId, String fileName) {
        try {
            Path p = dir(analysisId).resolve(fileName).normalize();
            if (p.startsWith(dir(analysisId))) {
                Files.deleteIfExists(p);
            }
        } catch (IOException e) {
            log.warn("Could not delete a report file ({})", e.getClass().getSimpleName());
        }
    }

    public void deleteAll(UUID analysisId) {
        Path dir = dir(analysisId);
        if (!Files.isDirectory(dir)) {
            return;
        }
        try (Stream<Path> walk = Files.walk(dir)) {
            walk.sorted(Comparator.reverseOrder()).forEach(p -> {
                try {
                    Files.deleteIfExists(p);
                } catch (IOException e) {
                    log.warn("Could not delete a report file ({})", e.getClass().getSimpleName());
                }
            });
        } catch (IOException e) {
            log.warn("Could not clean the report folder ({})", e.getClass().getSimpleName());
        }
    }

    public boolean exists(UUID analysisId) {
        return Files.isDirectory(dir(analysisId));
    }

    private Path dir(UUID analysisId) {
        return root.resolve(analysisId.toString());
    }
}
