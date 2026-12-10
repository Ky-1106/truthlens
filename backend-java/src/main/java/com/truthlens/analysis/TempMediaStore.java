package com.truthlens.analysis;

import com.truthlens.config.UploadProperties;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Temporary media storage outside the database. Files get random names (never the client's), so
 * path traversal is impossible, and are deleted on record deletion or expiry.
 */
@Component
public class TempMediaStore {

    private static final Logger log = LoggerFactory.getLogger(TempMediaStore.class);

    private final Path dir;

    public TempMediaStore(UploadProperties props) {
        this.dir = props.resolvedTempDir().toAbsolutePath().normalize();
    }

    /** Saves the stream under a new random name and returns that name. */
    public String save(InputStream in) {
        String name = UUID.randomUUID() + ".bin";
        try {
            Files.createDirectories(dir);
            Files.copy(in, dir.resolve(name), StandardCopyOption.REPLACE_EXISTING);
            return name;
        } catch (IOException e) {
            throw new UncheckedIOException("Could not store upload", e);
        }
    }

    /** Absolute path of a stored file (name validated against traversal). */
    public Path path(String name) {
        return resolve(name);
    }

    public boolean exists(String name) {
        return name != null && Files.exists(resolve(name));
    }

    /** Deletes a stored file; a missing file is not an error. */
    public void delete(String name) {
        if (name == null) {
            return;
        }
        try {
            Files.deleteIfExists(resolve(name));
        } catch (IOException e) {
            log.warn("Could not delete temporary media file ({})", e.getClass().getSimpleName());
        }
    }

    private Path resolve(String name) {
        Path p = dir.resolve(name).normalize();
        if (!p.startsWith(dir)) {
            throw new IllegalArgumentException("Invalid stored file name");
        }
        return p;
    }
}
