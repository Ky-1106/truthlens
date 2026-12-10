package com.truthlens.ai;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.header;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withStatus;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.truthlens.config.AiServiceProperties;
import com.truthlens.media.MediaType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

class AiInferenceClientTest {

    private static final String OK_BODY = """
            {"inferenceMode":"MOCK","modelVersion":"mock-0.1","preprocessingVersion":"p","mediaType":"IMAGE",
             "aggregate":{"truthScore":50.0,"confidence":0.0,"predictedClass":"INCONCLUSIVE","riskBand":null,
                          "strategy":"mean","maxRiskSequenceNumber":0},
             "items":[{"sequenceNumber":0,"timestampSeconds":null,"pageNumber":null,"truthScore":50.0,
                       "confidence":0.0,"predictedClass":"INCONCLUSIVE"}],
             "coverage":{"unit":"image","analysed":1,"total":1,"sampling":"single image"},
             "notice":"MOCK RESULT","explanationNotice":"Heat maps are model explanations.","processingMs":5,"someFutureField":1}""";

    @TempDir
    Path tempDir;

    MockRestServiceServer server;
    AiInferenceClient client;
    Path file;

    private void init(String token) throws Exception {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://ai.test");
        server = MockRestServiceServer.bindTo(builder).build();
        AiServiceProperties props = new AiServiceProperties("http://ai.test", Duration.ofSeconds(1),
                Duration.ofSeconds(1), token, Duration.ofSeconds(5));
        client = new AiInferenceClient(builder.build(), props, new ObjectMapper());
        file = tempDir.resolve("media.bin");
        Files.write(file, new byte[] {1, 2, 3});
    }

    @BeforeEach
    void setUp() throws Exception {
        init("");
    }

    @Test
    void parsesSuccessfulResponseAndIgnoresUnknownFields() {
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andExpect(method(HttpMethod.POST))
                .andRespond(withSuccess(OK_BODY, org.springframework.http.MediaType.APPLICATION_JSON));

        AiInferenceResponse r = client.analyse(file, MediaType.IMAGE, "req-1");

        assertThat(r.inferenceMode()).isEqualTo("MOCK");
        assertThat(r.items()).hasSize(1);
        assertThat(r.coverage().analysed()).isEqualTo(1);
        server.verify();
    }

    @Test
    void parsesExplanationImagesAndNotice() {
        String body = """
                {"inferenceMode":"MODEL","modelVersion":"hybrid-test","preprocessingVersion":"face-crop-test","mediaType":"IMAGE",
                 "aggregate":{"truthScore":20.0,"confidence":0.8,"predictedClass":"MANIPULATED_LIKE","riskBand":"HIGH",
                              "strategy":"mean","maxRiskSequenceNumber":0},
                 "items":[{"sequenceNumber":0,"truthScore":20.0,"confidence":0.8,"predictedClass":"MANIPULATED_LIKE",
                           "explanation":{"faceImage":"AAA","gradcam":"BBB","attention":"CCC"}}],
                 "coverage":{"unit":"image","analysed":1,"total":1,"scored":1,"sampling":"single image"},
                 "notice":"Automated assessment.","explanationNotice":"Heat maps are model explanations.","processingMs":5}""";
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andRespond(withSuccess(body, org.springframework.http.MediaType.APPLICATION_JSON));

        AiInferenceResponse r = client.analyse(file, MediaType.IMAGE, "req-2");

        assertThat(r.explanationNotice()).contains("explanations");
        assertThat(r.items().get(0).explanation()).isNotNull();
        assertThat(r.items().get(0).explanation().gradcam()).isEqualTo("BBB");
        assertThat(r.items().get(0).explanation().faceImage()).isEqualTo("AAA");
    }

    @Test
    void sendsInternalTokenAndRequestIdWhenConfigured() throws Exception {
        init("s3cret");
        server.expect(header("X-Internal-Token", "s3cret"))
                .andExpect(header("X-Request-Id", "req-9"))
                .andRespond(withSuccess(OK_BODY, org.springframework.http.MediaType.APPLICATION_JSON));
        client.analyse(file, MediaType.IMAGE, "req-9");
        server.verify();
    }

    @Test
    void passesThroughSafeErrorCodesAndMessages() {
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andRespond(withStatus(HttpStatus.UNPROCESSABLE_ENTITY)
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"CORRUPTED_MEDIA\",\"message\":\"The video could not be decoded.\"}"));

        assertThatThrownBy(() -> client.analyse(file, MediaType.VIDEO, "r"))
                .isInstanceOfSatisfying(AiServiceException.class, e -> {
                    assertThat(e.code()).isEqualTo("CORRUPTED_MEDIA");
                    assertThat(e.getMessage()).isEqualTo("The video could not be decoded.");
                });
    }

    @Test
    void hidesInternalErrorDetailsFromUsers() {
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andRespond(withStatus(HttpStatus.UNAUTHORIZED)
                        .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                        .body("{\"code\":\"UNAUTHORIZED\",\"message\":\"Missing or invalid internal service token.\"}"));

        assertThatThrownBy(() -> client.analyse(file, MediaType.IMAGE, "r"))
                .isInstanceOfSatisfying(AiServiceException.class, e -> {
                    assertThat(e.code()).isEqualTo("AI_SERVICE_UNAVAILABLE");
                    assertThat(e.getMessage()).doesNotContain("token");
                });
    }

    @Test
    void nonJsonErrorBecomesServiceUnavailable() {
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andRespond(withStatus(HttpStatus.BAD_GATEWAY).body("<html>bad gateway</html>"));
        assertThatThrownBy(() -> client.analyse(file, MediaType.IMAGE, "r"))
                .isInstanceOfSatisfying(AiServiceException.class,
                        e -> assertThat(e.code()).isEqualTo("AI_SERVICE_UNAVAILABLE"));
    }

    @Test
    void emptyResultIsRejectedAsInvalid() {
        server.expect(requestTo("http://ai.test/internal/v1/inference"))
                .andRespond(withSuccess("{\"inferenceMode\":\"MOCK\"}", org.springframework.http.MediaType.APPLICATION_JSON));
        assertThatThrownBy(() -> client.analyse(file, MediaType.IMAGE, "r"))
                .isInstanceOf(AiServiceException.class);
    }
}
