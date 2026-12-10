package com.truthlens.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * Text printed in every report about how well the deployed model has been measured. Keep it in step with
 * docs/EVALUATION.md whenever the model changes; it is deliberately configuration, not code.
 */
@ConfigurationProperties(prefix = "truthlens.report")
public record ReportProperties(
        @DefaultValue("No performance note is configured for this deployment. Treat the result as unvalidated.")
        String performanceNote) {}
