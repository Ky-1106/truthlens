package com.truthlens.media;

/** Result of upload validation: trusted facts derived from the file content. */
public record ValidatedUpload(MediaFormat format, String sanitizedFilename, long size) {

    public MediaType mediaType() {
        return format.type();
    }
}
