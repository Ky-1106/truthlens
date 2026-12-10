package com.truthlens.api.health;

import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/** Probes the Python AI service. Never throws: an unreachable service is reported as DOWN. */
@Component
public class AiServiceHealthClient {

    private static final Logger log = LoggerFactory.getLogger(AiServiceHealthClient.class);

    private final RestClient client;

    public AiServiceHealthClient(@Qualifier("aiServiceRestClient") RestClient aiServiceRestClient) {
        this.client = aiServiceRestClient;
    }

    public ComponentStatus check() {
        try {
            Map<String, Object> body = client.get()
                    .uri("/health")
                    .retrieve()
                    .body(new ParameterizedTypeReference<>() {});
            boolean up = body != null && "UP".equals(body.get("status"));
            boolean modelLoaded = body != null && Boolean.TRUE.equals(body.get("modelLoaded"));
            return new ComponentStatus(up ? "UP" : "DOWN", modelLoaded);
        } catch (Exception e) {
            log.warn("AI service health probe failed: {}", e.getClass().getSimpleName());
            return new ComponentStatus("DOWN", false);
        }
    }

    public record ComponentStatus(String status, boolean modelLoaded) {}
}
