package com.truthlens.analysis;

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

/**
 * Temporary storage for explanation images, one folder per analysis. Only real PNG data is accepted, names
 * are random (never client-controlled), and the folder is removed with the analysis (PRD retention policy).
 */
@Component
public class ArtifactStore {

    private static final Logger log = LoggerFactory.getLogger(ArtifactStore.class);
    static final int MAX_BYTES = 2 * 1024 * 1024;
    private static final byte[] PNG_SIGNATURE = {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};

    private final Path root;

    public ArtifactStore(UploadProperties props) {
        this.root = props.resolvedTempDir().toAbsolutePath().normalize().resolve("artifacts");
    }

    /** Validates and stores a PNG; returns its random file name. */
    public String save(UUID analysisId, byte[] png) {
        if (png == null || png.length < PNG_SIGNATURE.length || png.length > MAX_BYTES || !isPng(png)) {
            throw new IllegalArgumentException("Not a valid PNG artifact");
        }
        String name = UUID.randomUUID() + ".png";
        try {
            Path dir = dir(analysisId);
            Files.createDirectories(dir);
            Files.write(dir.resolve(name), png);
            return name;
        } catch (IOException e) {
            throw new UncheckedIOException("Could not store artifact", e);
        }
    }

    public byte[] read(UUID analysisId, String fileName) throws IOException {
        return Files.readAllBytes(file(analysisId, fileName));
    }

    /** Removes every artifact of an analysis; a missing folder is not an error. */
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
                    log.warn("Could not delete an artifact file ({})", e.getClass().getSimpleName());
                }
            });
        } catch (IOException e) {
            log.warn("Could not clean the artifact folder ({})", e.getClass().getSimpleName());
        }
    }

    public boolean exists(UUID analysisId) {
        return Files.isDirectory(dir(analysisId));
    }

    private Path dir(UUID analysisId) {
        return root.resolve(analysisId.toString());
    }

    private Path file(UUID analysisId, String fileName) {
        Path p = dir(analysisId).resolve(fileName).normalize();
        if (!p.startsWith(dir(analysisId))) {
            throw new IllegalArgumentException("Invalid artifact name");
        }
        return p;
    }

    private static boolean isPng(byte[] b) {
        for (int i = 0; i < PNG_SIGNATURE.length; i++) {
            if (b[i] != PNG_SIGNATURE[i]) {
                return false;
            }
        }
        return true;
    }
}
