package com.truthlens.media;

import java.util.List;
import java.util.Set;

/** Supported concrete formats, identified by file signature (never by name or client MIME). */
public enum MediaFormat {
    JPEG(MediaType.IMAGE, "image/jpeg", Set.of("jpg", "jpeg")),
    PNG(MediaType.IMAGE, "image/png", Set.of("png")),
    WEBP(MediaType.IMAGE, "image/webp", Set.of("webp")),
    MP4(MediaType.VIDEO, "video/mp4", Set.of("mp4")),
    WEBM(MediaType.VIDEO, "video/webm", Set.of("webm")),
    PDF(MediaType.PDF, "application/pdf", Set.of("pdf"));

    private final MediaType type;
    private final String mime;
    private final Set<String> extensions;

    MediaFormat(MediaType type, String mime, Set<String> extensions) {
        this.type = type;
        this.mime = mime;
        this.extensions = extensions;
    }

    public MediaType type() {
        return type;
    }

    public String mime() {
        return mime;
    }

    public boolean acceptsExtension(String ext) {
        return extensions.contains(ext);
    }

    /** Identifies a format from the first bytes of a file, or returns null when unsupported. */
    public static MediaFormat sniff(byte[] h, int len) {
        if (len >= 3 && u(h[0]) == 0xFF && u(h[1]) == 0xD8 && u(h[2]) == 0xFF) {
            return JPEG;
        }
        if (len >= 8 && startsWith(h, 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)) {
            return PNG;
        }
        if (len >= 12 && ascii(h, 0, "RIFF") && ascii(h, 8, "WEBP")) {
            return WEBP;
        }
        if (len >= 12 && ascii(h, 4, "ftyp")) {
            return MP4;
        }
        if (len >= 4 && startsWith(h, 0x1A, 0x45, 0xDF, 0xA3)) {
            return WEBM;
        }
        if (len >= 5 && ascii(h, 0, "%PDF-")) {
            return PDF;
        }
        return null;
    }

    public static List<String> supportedExtensions() {
        return List.of("jpg", "jpeg", "png", "webp", "mp4", "webm", "pdf");
    }

    private static int u(byte b) {
        return b & 0xFF;
    }

    private static boolean startsWith(byte[] h, int... expected) {
        for (int i = 0; i < expected.length; i++) {
            if (u(h[i]) != expected[i]) {
                return false;
            }
        }
        return true;
    }

    private static boolean ascii(byte[] h, int offset, String s) {
        for (int i = 0; i < s.length(); i++) {
            if (h[offset + i] != (byte) s.charAt(i)) {
                return false;
            }
        }
        return true;
    }
}
