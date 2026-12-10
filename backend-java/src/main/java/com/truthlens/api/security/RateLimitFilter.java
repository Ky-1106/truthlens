package com.truthlens.api.security;

import com.truthlens.api.error.ErrorCode;
import com.truthlens.api.error.RequestIdFilter;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.format.DateTimeFormatter;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Sliding-window limit on {@code POST /api/v1/analyses} per client address, so one client cannot flood the (GPU-bound) analysis
 * queue or the disk. Only the direct peer address is used: X-Forwarded-For is never trusted, because a client could forge it.
 * Everything else (status polling, history, reports) is not limited.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class RateLimitFilter extends OncePerRequestFilter {

    private static final Duration WINDOW = Duration.ofMinutes(1);

    private final int limit;
    private final Clock clock;
    private final Map<String, Deque<Long>> hits = new ConcurrentHashMap<>();

    @Autowired
    public RateLimitFilter(@Value("${truthlens.limits.uploads-per-minute:30}") int uploadsPerMinute) {
        this(uploadsPerMinute, Clock.systemUTC());
    }

    RateLimitFilter(int uploadsPerMinute, Clock clock) {
        this.limit = uploadsPerMinute;
        this.clock = clock;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return limit <= 0 || !"POST".equals(request.getMethod()) || !"/api/v1/analyses".equals(request.getRequestURI());
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        long now = clock.millis();
        long retryAfterSeconds = tryAcquire(request.getRemoteAddr(), now);
        if (retryAfterSeconds > 0) {
            response.setStatus(ErrorCode.RATE_LIMITED.status().value());
            response.setHeader("Retry-After", String.valueOf(retryAfterSeconds));
            response.setContentType("application/json");
            response.setCharacterEncoding(StandardCharsets.UTF_8.name());
            response.getWriter().write("{\"requestId\":\"" + RequestIdFilter.of(request) + "\",\"code\":\"RATE_LIMITED\","
                    + "\"message\":\"Too many uploads in a short time. Please wait " + retryAfterSeconds + " seconds and try again.\","
                    + "\"timestamp\":\"" + DateTimeFormatter.ISO_INSTANT.format(Instant.ofEpochMilli(now)) + "\"}");
            return;
        }
        chain.doFilter(request, response);
    }

    /** Returns 0 when the request may proceed, otherwise the number of seconds until the oldest hit leaves the window. */
    private long tryAcquire(String client, long now) {
        Deque<Long> window = hits.computeIfAbsent(client == null ? "unknown" : client, k -> new ArrayDeque<>());
        synchronized (window) {
            long cutoff = now - WINDOW.toMillis();
            while (!window.isEmpty() && window.peekFirst() <= cutoff) {
                window.pollFirst();
            }
            if (window.size() >= limit) {
                return Math.max(1, (window.peekFirst() + WINDOW.toMillis() - now + 999) / 1000);
            }
            window.addLast(now);
            return 0;
        }
    }
}
