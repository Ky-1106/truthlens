package com.truthlens.api.security;

import static org.assertj.core.api.Assertions.assertThat;

import jakarta.servlet.FilterChain;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

class SecurityFiltersTest {

    /** A clock the test can move. */
    static final class TestClock extends Clock {
        final AtomicLong millis = new AtomicLong(1_700_000_000_000L);

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return Instant.ofEpochMilli(millis.get());
        }
    }

    private static MockHttpServletRequest post(String path, String remote) {
        MockHttpServletRequest r = new MockHttpServletRequest("POST", path);
        r.setRequestURI(path);
        r.setRemoteAddr(remote);
        return r;
    }

    private static int send(RateLimitFilter f, MockHttpServletRequest req, MockHttpServletResponse res) throws Exception {
        FilterChain chain = (a, b) -> ((jakarta.servlet.http.HttpServletResponse) b).setStatus(201);
        f.doFilter(req, res, chain);
        return res.getStatus();
    }

    // ---- security headers -------------------------------------------------------------------------------------

    @Test
    void everyResponseGetsTheDefensiveHeaders() throws Exception {
        MockHttpServletResponse res = new MockHttpServletResponse();
        new SecurityHeadersFilter().doFilter(new MockHttpServletRequest("GET", "/api/v1/health"), res, (a, b) -> {});

        assertThat(res.getHeader("X-Content-Type-Options")).isEqualTo("nosniff");
        assertThat(res.getHeader("Cache-Control")).isEqualTo("no-store");
        assertThat(res.getHeader("Content-Security-Policy")).isEqualTo("default-src 'none'; frame-ancestors 'none'");
        assertThat(res.getHeader("Referrer-Policy")).isEqualTo("no-referrer");
        assertThat(res.getHeader("X-Frame-Options")).isEqualTo("DENY");
        assertThat(res.getHeader("Cross-Origin-Resource-Policy")).isNull(); // would break the extension's image loading
    }

    // ---- upload rate limit -------------------------------------------------------------------------------------

    @Test
    void allowsTheConfiguredNumberOfUploadsThenAnswers429WithRetryAfter() throws Exception {
        RateLimitFilter f = new RateLimitFilter(3, new TestClock());
        for (int i = 0; i < 3; i++) {
            assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse())).isEqualTo(201);
        }
        MockHttpServletResponse limited = new MockHttpServletResponse();
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), limited)).isEqualTo(429);
        assertThat(limited.getHeader("Retry-After")).isEqualTo("60");
        assertThat(limited.getContentType()).startsWith("application/json");
        assertThat(limited.getContentAsString()).contains("\"code\":\"RATE_LIMITED\"", "\"requestId\"", "\"timestamp\"")
                .contains("wait 60 seconds");
    }

    @Test
    void theWindowSlidesSoUploadsWorkAgainAfterAMinute() throws Exception {
        TestClock clock = new TestClock();
        RateLimitFilter f = new RateLimitFilter(2, clock);
        send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse());
        clock.millis.addAndGet(20_000);
        send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse());
        MockHttpServletResponse limited = new MockHttpServletResponse();
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), limited)).isEqualTo(429);
        assertThat(limited.getHeader("Retry-After")).isEqualTo("40"); // the oldest hit leaves the window in 40 s

        clock.millis.addAndGet(41_000);
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse())).isEqualTo(201);
    }

    @Test
    void clientsAreLimitedIndependently() throws Exception {
        RateLimitFilter f = new RateLimitFilter(1, new TestClock());
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse())).isEqualTo(201);
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse())).isEqualTo(429);
        assertThat(send(f, post("/api/v1/analyses", "10.0.0.2"), new MockHttpServletResponse())).isEqualTo(201);
    }

    @Test
    void forgedForwardedForHeadersCannotEvadeTheLimit() throws Exception {
        RateLimitFilter f = new RateLimitFilter(1, new TestClock());
        MockHttpServletRequest first = post("/api/v1/analyses", "10.0.0.1");
        first.addHeader("X-Forwarded-For", "1.1.1.1");
        MockHttpServletRequest second = post("/api/v1/analyses", "10.0.0.1");
        second.addHeader("X-Forwarded-For", "2.2.2.2");
        send(f, first, new MockHttpServletResponse());
        assertThat(send(f, second, new MockHttpServletResponse())).isEqualTo(429);
    }

    @Test
    void onlyUploadsAreLimited() throws Exception {
        RateLimitFilter f = new RateLimitFilter(1, new TestClock());
        send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse());
        for (String[] other : new String[][] {{"GET", "/api/v1/analyses"}, {"GET", "/api/v1/health"}, {"DELETE", "/api/v1/analyses/x"},
                {"POST", "/api/v1/analyses/x/report"}}) {
            MockHttpServletRequest r = new MockHttpServletRequest(other[0], other[1]);
            r.setRequestURI(other[1]);
            r.setRemoteAddr("10.0.0.1");
            for (int i = 0; i < 5; i++) {
                assertThat(send(f, r, new MockHttpServletResponse())).isEqualTo(201); // never 429
            }
        }
    }

    @Test
    void aLimitOfZeroDisablesIt() throws Exception {
        RateLimitFilter f = new RateLimitFilter(0, new TestClock());
        for (int i = 0; i < 50; i++) {
            assertThat(send(f, post("/api/v1/analyses", "10.0.0.1"), new MockHttpServletResponse())).isEqualTo(201);
        }
    }
}
