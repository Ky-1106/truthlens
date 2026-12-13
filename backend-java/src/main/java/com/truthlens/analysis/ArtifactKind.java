package com.truthlens.analysis;

import java.util.Locale;
import java.util.Optional;

/** Kinds of explanation images, with the URL segment that selects each one. */
public enum ArtifactKind {
    FACE("face"),
    GRADCAM("gradcam"),
    ATTENTION("attention"),
    SEAM("seam");

    private final String segment;

    ArtifactKind(String segment) {
        this.segment = segment;
    }

    public String segment() {
        return segment;
    }

    public static Optional<ArtifactKind> fromSegment(String s) {
        String v = s == null ? "" : s.toLowerCase(Locale.ROOT);
        for (ArtifactKind k : values()) {
            if (k.segment.equals(v)) {
                return Optional.of(k);
            }
        }
        return Optional.empty();
    }
}
