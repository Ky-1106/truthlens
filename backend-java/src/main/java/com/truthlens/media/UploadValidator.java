package com.truthlens.media;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.config.UploadProperties;
import java.io.IOException;
import java.io.InputStream;
import java.util.Iterator;
import java.util.Locale;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.stream.ImageInputStream;
import org.springframework.stereotype.Component;
import org.springframework.web.multipart.MultipartFile;

/**
 * Validates an upload from its actual content (PRD FR-04, section 13): signature, extension and
 * declared type agreement, size per media type, and image dimensions read from the header only.
 * Full decodeability and video/PDF limits (duration, pages) are enforced by the AI service.
 */
@Component
public class UploadValidator {

    private static final int HEADER_BYTES = 16;
    private static final int MAX_FILENAME_LENGTH = 100;

    private final UploadProperties props;

    public UploadValidator(UploadProperties props) {
        this.props = props;
    }

    public ValidatedUpload validate(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new ApiException(ErrorCode.EMPTY_FILE, "The uploaded file is empty.");
        }

        MediaFormat format = detectFormat(file);

        String filename = sanitizeFilename(file.getOriginalFilename());
        String ext = extensionOf(filename);
        if (!format.acceptsExtension(ext)) {
            throw new ApiException(ErrorCode.UNSUPPORTED_MEDIA_TYPE,
                    "The file extension does not match its content. Rename the file or choose a supported "
                            + "format: " + String.join(", ", MediaFormat.supportedExtensions()) + ".");
        }

        String declared = file.getContentType();
        if (declared != null && !declared.isBlank() && !"application/octet-stream".equalsIgnoreCase(declared)
                && !baseMime(declared).equals(format.mime())) {
            throw new ApiException(ErrorCode.UNSUPPORTED_MEDIA_TYPE,
                    "The declared file type does not match the file content.");
        }

        long limit = switch (format.type()) {
            case IMAGE -> props.maxImageBytes();
            case VIDEO -> props.maxVideoBytes();
            case PDF -> props.maxPdfBytes();
        };
        if (file.getSize() > limit) {
            throw new ApiException(ErrorCode.FILE_TOO_LARGE,
                    "The file is too large. The limit for " + format.type().name().toLowerCase(Locale.ROOT)
                            + " files is " + (limit / (1024 * 1024)) + " MB.");
        }

        if (format == MediaFormat.JPEG || format == MediaFormat.PNG) {
            checkImageDimensions(file);
        }
        return new ValidatedUpload(format, filename, file.getSize());
    }

    private MediaFormat detectFormat(MultipartFile file) {
        byte[] header = new byte[HEADER_BYTES];
        int read;
        try (InputStream in = file.getInputStream()) {
            read = in.readNBytes(header, 0, HEADER_BYTES);
        } catch (IOException e) {
            throw new ApiException(ErrorCode.CORRUPTED_MEDIA, "The file could not be read.");
        }
        MediaFormat format = MediaFormat.sniff(header, read);
        if (format == null) {
            throw new ApiException(ErrorCode.UNSUPPORTED_MEDIA_TYPE,
                    "Unsupported file. TruthLens analyses JPEG, PNG and WEBP images, MP4 and WEBM videos, and PDFs.");
        }
        return format;
    }

    /** Reads width/height from the header without decoding pixels (decompression-bomb guard). */
    private void checkImageDimensions(MultipartFile file) {
        try (InputStream in = file.getInputStream(); ImageInputStream iis = ImageIO.createImageInputStream(in)) {
            Iterator<ImageReader> readers = ImageIO.getImageReaders(iis);
            if (!readers.hasNext()) {
                throw new ApiException(ErrorCode.CORRUPTED_MEDIA, "The image could not be decoded.");
            }
            ImageReader reader = readers.next();
            try {
                reader.setInput(iis);
                long pixels = (long) reader.getWidth(0) * reader.getHeight(0);
                if (pixels > props.maxImagePixels()) {
                    throw new ApiException(ErrorCode.LIMIT_EXCEEDED,
                            "The image resolution is too high. The limit is "
                                    + (props.maxImagePixels() / 1_000_000) + " megapixels.");
                }
            } finally {
                reader.dispose();
            }
        } catch (IOException | RuntimeException e) {
            if (e instanceof ApiException api) {
                throw api;
            }
            throw new ApiException(ErrorCode.CORRUPTED_MEDIA, "The image is corrupted or cannot be decoded.");
        }
    }

    /** Keeps only the last path segment and safe characters; never trusts client-supplied names. */
    public static String sanitizeFilename(String raw) {
        String name = raw == null ? "" : raw;
        int slash = Math.max(name.lastIndexOf('/'), name.lastIndexOf('\\'));
        name = name.substring(slash + 1);
        name = name.replaceAll("[^A-Za-z0-9._ -]", "_").replaceAll("\\.{2,}", ".").trim();
        name = name.replaceAll("^\\.+", "");
        if (name.length() > MAX_FILENAME_LENGTH) {
            int dot = name.lastIndexOf('.');
            String ext = dot >= 0 && name.length() - dot <= 8 ? name.substring(dot) : "";
            name = name.substring(0, MAX_FILENAME_LENGTH - ext.length()) + ext;
        }
        return name.isBlank() ? "media" : name;
    }

    private static String extensionOf(String filename) {
        int dot = filename.lastIndexOf('.');
        return dot < 0 ? "" : filename.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    private static String baseMime(String contentType) {
        int semi = contentType.indexOf(';');
        return (semi < 0 ? contentType : contentType.substring(0, semi)).trim().toLowerCase(Locale.ROOT);
    }
}
