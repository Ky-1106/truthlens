package com.truthlens.report;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(ReportController.class)
class ReportControllerTest {

    private static final UUID ID = UUID.fromString("11111111-2222-3333-4444-555555555555");

    @Autowired
    MockMvc mvc;

    @MockBean
    ReportService service;

    private static ReportService.ReportFile file(ReportFormat f, byte[] content) {
        return new ReportService.ReportFile(new AnalysisReport(UUID.randomUUID(), ID, f, Instant.now(), content.length, "abc123", "x"), content);
    }

    @Test
    void pdfIsTheDefaultAndIsServedAsAnAttachment() throws Exception {
        byte[] pdf = "%PDF-1.7 test".getBytes();
        when(service.get(ID, ReportFormat.PDF)).thenReturn(file(ReportFormat.PDF, pdf));

        mvc.perform(get("/api/v1/analyses/" + ID + "/report"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Type", "application/pdf"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"truthlens-report-11111111.pdf\""))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("X-Report-Sha256", "abc123"))
                .andExpect(content().bytes(pdf));
    }

    @Test
    void jsonFormatIsSupported() throws Exception {
        when(service.get(ID, ReportFormat.JSON)).thenReturn(file(ReportFormat.JSON, "{\"report\":{}}".getBytes()));
        mvc.perform(get("/api/v1/analyses/" + ID + "/report").param("format", "json"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Type", "application/json"))
                .andExpect(header().string("Content-Disposition", "attachment; filename=\"truthlens-report-11111111.json\""));
    }

    @Test
    void unknownFormatIsRejectedBeforeAnythingIsGenerated() throws Exception {
        mvc.perform(get("/api/v1/analyses/" + ID + "/report").param("format", "docx"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
        org.mockito.Mockito.verifyNoInteractions(service);
    }

    @Test
    void reportBeforeCompletionIsAConflict() throws Exception {
        when(service.get(any(), any())).thenThrow(new ApiException(ErrorCode.REPORT_NOT_AVAILABLE, "not yet"));
        mvc.perform(get("/api/v1/analyses/" + ID + "/report"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("REPORT_NOT_AVAILABLE"));
    }

    @Test
    void unknownAnalysisIs404() throws Exception {
        when(service.get(any(), any())).thenThrow(new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "none"));
        mvc.perform(get("/api/v1/analyses/" + ID + "/report")).andExpect(status().isNotFound());
    }

    @Test
    void deleteReturns204AndMissingReportIs404() throws Exception {
        mvc.perform(delete("/api/v1/analyses/" + ID + "/report")).andExpect(status().isNoContent());
        verify(service).delete(eq(ID));

        doThrow(new ApiException(ErrorCode.REPORT_NOT_FOUND, "none")).when(service).delete(any());
        mvc.perform(delete("/api/v1/analyses/" + ID + "/report"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("REPORT_NOT_FOUND"));
    }

    @Test
    void malformedIdIsAClientError() throws Exception {
        mvc.perform(get("/api/v1/analyses/not-a-uuid/report")).andExpect(status().isBadRequest());
    }
}
