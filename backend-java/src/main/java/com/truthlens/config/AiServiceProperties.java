package com.truthlens.config;

import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * Connection settings for the private Python AI service ({@code truthlens.ai-service.*}).
 * {@code internalToken} is a shared secret sent as {@code X-Internal-Token}; it comes from the environment.
 */
@ConfigurationProperties(prefix = "truthlens.ai-service")
public record AiServiceProperties(
        String baseUrl,
        Duration connectTimeout,
        Duration readTimeout,
        @DefaultValue("") String internalToken,
        Duration inferenceTimeout) {

    public AiServiceProperties {
        if (baseUrl == null || baseUrl.isBlank()) {
            throw new IllegalArgumentException("truthlens.ai-service.base-url must be configured");
        }
        connectTimeout = connectTimeout == null ? Duration.ofSeconds(2) : connectTimeout;
        readTimeout = readTimeout == null ? Duration.ofSeconds(3) : readTimeout;
        // Longer than the AI service's own request timeout (120 s) so Python reports timeouts itself.
        inferenceTimeout = inferenceTimeout == null ? Duration.ofSeconds(150) : inferenceTimeout;
    }
}
