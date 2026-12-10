package com.truthlens.api.health;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Public health endpoint ({@code GET /api/v1/health}).
 * Reports status only; it never exposes configuration, URLs, or secrets.
 */
@RestController
@RequestMapping("/api/v1")
public class HealthController {

    static final String SERVICE = "truthlens-backend";
    static final String VERSION = "0.1.0";

    private final AiServiceHealthClient aiService;

    public HealthController(AiServiceHealthClient aiService) {
        this.aiService = aiService;
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        AiServiceHealthClient.ComponentStatus ai = aiService.check();

        Map<String, Object> aiBody = new LinkedHashMap<>();
        aiBody.put("status", ai.status());
        aiBody.put("modelLoaded", ai.modelLoaded());

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("requestId", UUID.randomUUID().toString());
        // The backend itself is UP if it can answer; a down AI service is DEGRADED.
        body.put("status", "UP".equals(ai.status()) ? "UP" : "DEGRADED");
        body.put("service", SERVICE);
        body.put("version", VERSION);
        body.put("aiService", aiBody);
        body.put("timestamp", Instant.now().toString());
        return body;
    }
}
