package com.truthlens.media;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.config.UploadProperties;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockMultipartFile;

class UploadValidatorTest {

    private final UploadProperties props = new UploadProperties(1, 2, 1, 10_000, 24, "");
    private final UploadValidator validator = new UploadValidator(props);

    private static byte[] png(int w, int h) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB), "png", out);
        return out.toByteArray();
    }

    private static byte[] jpeg(int w, int h) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB), "jpg", out);
        return out.toByteArray();
    }

    private static byte[] ascii(String s) {
        return s.getBytes(StandardCharsets.ISO_8859_1);
    }

    private static byte[] padded(byte[] head) {
        return Arrays.copyOf(head, 64);
    }

    private static ApiException failure(MockMultipartFile f, UploadValidator v) {
        return (ApiException) catchThrowable(() -> v.validate(f));
    }

    private static Throwable catchThrowable(Runnable r) {
        try {
            r.run();
            return null;
        } catch (Throwable t) {
            return t;
        }
    }

    @Test
    void acceptsPngJpegWebpMp4WebmPdf() throws IOException {
        assertThat(validator.validate(new MockMultipartFile("file", "a.png", "image/png", png(8, 8))).format())
                .isEqualTo(MediaFormat.PNG);
        assertThat(validator.validate(new MockMultipartFile("file", "a.jpg", "image/jpeg", jpeg(8, 8))).format())
                .isEqualTo(MediaFormat.JPEG);
        byte[] webp = padded(ascii("RIFF\0\0\0\0WEBP"));
        assertThat(validator.validate(new MockMultipartFile("file", "a.webp", "image/webp", webp)).format())
                .isEqualTo(MediaFormat.WEBP);
        byte[] mp4 = padded(new byte[] {0, 0, 0, 0x18, 'f', 't', 'y', 'p', 'i', 's', 'o', 'm'});
        assertThat(validator.validate(new MockMultipartFile("file", "a.mp4", "video/mp4", mp4)).mediaType())
                .isEqualTo(MediaType.VIDEO);
        byte[] webm = padded(new byte[] {0x1A, 0x45, (byte) 0xDF, (byte) 0xA3});
        assertThat(validator.validate(new MockMultipartFile("file", "a.webm", "video/webm", webm)).format())
                .isEqualTo(MediaFormat.WEBM);
        byte[] pdf = padded(ascii("%PDF-1.7"));
        assertThat(validator.validate(new MockMultipartFile("file", "a.pdf", "application/pdf", pdf)).mediaType())
                .isEqualTo(MediaType.PDF);
    }

    @Test
    void rejectsEmptyFile() {
        ApiException e = failure(new MockMultipartFile("file", "a.png", "image/png", new byte[0]), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.EMPTY_FILE);
    }

    @Test
    void rejectsExecutableRenamedToImage() {
        byte[] exe = padded(ascii("MZ\u0090\0\u0003"));
        ApiException e = failure(new MockMultipartFile("file", "photo.png", "image/png", exe), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.UNSUPPORTED_MEDIA_TYPE);
    }

    @Test
    void rejectsGifBecauseItIsOutOfScope() {
        byte[] gif = padded(ascii("GIF89a"));
        ApiException e = failure(new MockMultipartFile("file", "a.gif", "image/gif", gif), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.UNSUPPORTED_MEDIA_TYPE);
    }

    @Test
    void rejectsExtensionThatDisagreesWithContent() throws IOException {
        ApiException e = failure(new MockMultipartFile("file", "a.pdf", "image/png", png(8, 8)), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.UNSUPPORTED_MEDIA_TYPE);
    }

    @Test
    void rejectsDeclaredMimeThatDisagreesWithContent() throws IOException {
        ApiException e = failure(new MockMultipartFile("file", "a.png", "application/pdf", png(8, 8)), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.UNSUPPORTED_MEDIA_TYPE);
    }

    @Test
    void allowsGenericOctetStreamDeclaredType() throws IOException {
        assertThat(validator.validate(
                new MockMultipartFile("file", "a.png", "application/octet-stream", png(8, 8))).format())
                .isEqualTo(MediaFormat.PNG);
    }

    @Test
    void enforcesPerTypeSizeLimit() {
        byte[] big = new byte[1024 * 1024 + 1]; // image limit is 1 MB in this test config
        System.arraycopy(padded(ascii("%PDF-1.7")), 0, big, 0, 8);
        ApiException e = failure(new MockMultipartFile("file", "a.pdf", "application/pdf", big), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.FILE_TOO_LARGE);
    }

    @Test
    void rejectsImageAbovePixelLimitWithoutDecodingIt() throws IOException {
        ApiException e = failure(new MockMultipartFile("file", "a.png", "image/png", png(200, 200)), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.LIMIT_EXCEEDED); // 40k px > 10k px limit
    }

    @Test
    void rejectsTruncatedPngAsCorrupted() {
        byte[] truncated = new byte[] {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 0, 0};
        ApiException e = failure(new MockMultipartFile("file", "a.png", "image/png", truncated), validator);
        assertThat(e.code()).isEqualTo(ErrorCode.CORRUPTED_MEDIA);
    }

    @Test
    void sanitizesFilenames() {
        assertThat(UploadValidator.sanitizeFilename("../../etc/passwd")).isEqualTo("passwd");
        assertThat(UploadValidator.sanitizeFilename("C:\\Users\\x\\evil<script>.png")).isEqualTo("evil_script_.png");
        assertThat(UploadValidator.sanitizeFilename("..hidden.png")).isEqualTo("hidden.png");
        assertThat(UploadValidator.sanitizeFilename(null)).isEqualTo("media");
        assertThat(UploadValidator.sanitizeFilename("a".repeat(300) + ".png")).hasSize(100).endsWith(".png");
    }

    @Test
    void validatorThrowsOnlyApiExceptions() {
        assertThatThrownBy(() -> validator.validate(null)).isInstanceOf(ApiException.class);
    }
}
