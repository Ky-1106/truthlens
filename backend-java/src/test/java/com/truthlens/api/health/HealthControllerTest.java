package com.truthlens.api.health;

import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(HealthController.class)
class HealthControllerTest {

    @Autowired
    MockMvc mvc;

    @MockBean
    AiServiceHealthClient aiService;

    @Test
    void reportsUpWhenAiServiceIsUp() throws Exception {
        when(aiService.check()).thenReturn(new AiServiceHealthClient.ComponentStatus("UP", false));

        mvc.perform(get("/api/v1/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"))
                .andExpect(jsonPath("$.service").value("truthlens-backend"))
                .andExpect(jsonPath("$.aiService.status").value("UP"))
                .andExpect(jsonPath("$.aiService.modelLoaded").value(false))
                .andExpect(jsonPath("$.requestId").isNotEmpty());
    }

    @Test
    void reportsDegradedWhenAiServiceIsDown() throws Exception {
        when(aiService.check()).thenReturn(new AiServiceHealthClient.ComponentStatus("DOWN", false));

        mvc.perform(get("/api/v1/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("DEGRADED"))
                .andExpect(jsonPath("$.aiService.status").value("DOWN"));
    }

    @Test
    void doesNotExposeConfigurationOrSecrets() throws Exception {
        when(aiService.check()).thenReturn(new AiServiceHealthClient.ComponentStatus("UP", false));

        mvc.perform(get("/api/v1/health"))
                .andExpect(jsonPath("$.aiService.baseUrl").doesNotExist())
                .andExpect(jsonPath("$.datasource").doesNotExist());
    }
}
