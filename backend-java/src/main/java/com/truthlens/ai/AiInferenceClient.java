package com.truthlens.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.truthlens.config.AiServiceProperties;
import com.truthlens.media.MediaType;
import java.net.SocketTimeoutException;
import java.nio.file.Path;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

/** Calls the Python AI service ({@code POST /internal/v1/inference}). Java never runs inference itself. */
@Component
public class AiInferenceClient {

    private static final Logger log = LoggerFactory.getLogger(AiInferenceClient.class);

    /** Codes the AI service may report that are safe to show to the user as-is. */
    private static final Set<String> PASS_THROUGH = Set.of(
            "UNSUPPORTED_MEDIA_TYPE", "FILE_TOO_LARGE", "CORRUPTED_MEDIA", "LIMIT_EXCEEDED",
            "ANALYSIS_TIMEOUT", "MODEL_NOT_AVAILABLE");

    private final RestClient client;
    private final AiServiceProperties props;
    private final ObjectMapper mapper;

    public AiInferenceClient(@Qualifier("aiInferenceRestClient") RestClient client, AiServiceProperties props,
            ObjectMapper mapper) {
        this.client = client;
        this.props = props;
        this.mapper = mapper;
    }

    public AiInferenceResponse analyse(Path file, MediaType mediaType, String requestId) {
        MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
        body.add("file", new FileSystemResource(file));
        body.add("mediaType", mediaType.name());

        try {
            AiInferenceResponse response = client.post()
                    .uri("/internal/v1/inference")
                    .headers(h -> {
                        if (!props.internalToken().isBlank()) {
                            h.set("X-Internal-Token", props.internalToken());
                        }
                        h.set("X-Request-Id", requestId);
                    })
                    .body(body)
                    .retrieve()
                    .onStatus(HttpStatusCode::isError, (req, res) -> {
                        throw toException(res.getStatusCode().value(), res.getBody().readAllBytes());
                    })
                    .body(AiInferenceResponse.class);
            if (response == null || response.aggregate() == null || response.items() == null
                    || response.items().isEmpty() || response.inferenceMode() == null) {
                throw new AiServiceException("AI_SERVICE_UNAVAILABLE", "The AI service returned an invalid response.");
            }
            return response;
        } catch (ResourceAccessException e) {
            if (e.getCause() instanceof SocketTimeoutException) {
                throw new AiServiceException("ANALYSIS_TIMEOUT", "The analysis took too long and was stopped.");
            }
            log.warn("AI service unreachable ({})", e.getCause() == null ? "unknown" : e.getCause().getClass().getSimpleName());
            throw new AiServiceException("AI_SERVICE_UNAVAILABLE", "The AI service is not reachable right now.");
        }
    }

    private AiServiceException toException(int status, byte[] bodyBytes) {
        String code = "AI_SERVICE_UNAVAILABLE";
        String message = "The AI service could not process this file.";
        try {
            JsonNode node = mapper.readTree(bodyBytes);
            String reported = node.path("code").asText("");
            if (PASS_THROUGH.contains(reported)) {
                code = reported;
                message = node.path("message").asText(message);
            } else {
                // Includes UNAUTHORIZED / INTERNAL_ERROR: log it, but don't leak details to the user.
                log.error("AI service error status={} code={}", status, reported);
            }
        } catch (Exception ignored) {
            log.error("AI service returned a non-JSON error status={}", status);
        }
        return new AiServiceException(code, message);
    }
}
