package com.truthlens.config;

import java.time.Duration;
import java.util.concurrent.ThreadPoolExecutor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.web.client.RestClient;

@Configuration
public class AiServiceClientConfig {

    /** Short timeouts: health probes must fail fast. */
    @Bean
    RestClient aiServiceRestClient(AiServiceProperties props) {
        return build(props, props.readTimeout());
    }

    /** Long read timeout: inference on video/PDF can take a while. */
    @Bean
    RestClient aiInferenceRestClient(AiServiceProperties props) {
        return build(props, props.inferenceTimeout());
    }

    private static RestClient build(AiServiceProperties props, Duration readTimeout) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout((int) props.connectTimeout().toMillis());
        factory.setReadTimeout((int) readTimeout.toMillis());
        return RestClient.builder().baseUrl(props.baseUrl()).requestFactory(factory).build();
    }

    /** Bounded concurrency: at most two analyses in flight, the rest wait in a finite queue. */
    @Bean(name = "analysisExecutor")
    ThreadPoolTaskExecutor analysisExecutor() {
        ThreadPoolTaskExecutor ex = new ThreadPoolTaskExecutor();
        ex.setCorePoolSize(2);
        ex.setMaxPoolSize(2);
        ex.setQueueCapacity(100);
        ex.setThreadNamePrefix("analysis-");
        ex.setRejectedExecutionHandler(new ThreadPoolExecutor.AbortPolicy());
        ex.setWaitForTasksToCompleteOnShutdown(true);
        ex.setAwaitTerminationSeconds(10);
        return ex;
    }
}
