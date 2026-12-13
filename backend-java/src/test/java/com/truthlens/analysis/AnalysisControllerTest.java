package com.truthlens.analysis;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.media.MediaType;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(AnalysisController.class)
class AnalysisControllerTest {

    @Autowired
    MockMvc mvc;

    @MockBean
    AnalysisService service;

    private static Analysis sample() {
        return new Analysis(UUID.fromString("11111111-1111-1111-1111-111111111111"),
                Instant.parse("2026-11-14T10:00:00Z"), Instant.parse("2026-11-15T10:00:00Z"),
                MediaType.IMAGE, "photo.png", 1234, "secret-stored-name.bin");
    }

    private static MockMultipartFile file() {
        return new MockMultipartFile("file", "photo.png", "image/png", new byte[] {1, 2, 3});
    }

    @Test
    void createReturns201WithQueuedJobAndNoInternalFields() throws Exception {
        when(service.create(any(), anyBoolean())).thenReturn(sample());

        mvc.perform(multipart("/api/v1/analyses").file(file()).param("consent", "true"))
                .andExpect(status().isCreated())
                .andExpect(header().exists("X-Request-Id"))
                .andExpect(jsonPath("$.status").value("QUEUED"))
                .andExpect(jsonPath("$.analysisId").value("11111111-1111-1111-1111-111111111111"))
                .andExpect(jsonPath("$.mediaType").value("IMAGE"))
                .andExpect(jsonPath("$.truthScore").isEmpty())
                .andExpect(jsonPath("$.storedFileName").doesNotExist());
        verify(service).create(any(), org.mockito.ArgumentMatchers.eq(true));
    }

    @Test
    void missingConsentIsReportedWithStructuredError() throws Exception {
        when(service.create(any(), anyBoolean()))
                .thenThrow(new ApiException(ErrorCode.CONSENT_REQUIRED, "Please confirm"));

        mvc.perform(multipart("/api/v1/analyses").file(file()))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("CONSENT_REQUIRED"))
                .andExpect(jsonPath("$.requestId").isNotEmpty())
                .andExpect(jsonPath("$.timestamp").isNotEmpty());
    }

    @Test
    void unsupportedMediaMapsTo415() throws Exception {
        when(service.create(any(), anyBoolean()))
                .thenThrow(new ApiException(ErrorCode.UNSUPPORTED_MEDIA_TYPE, "Unsupported"));
        mvc.perform(multipart("/api/v1/analyses").file(file()).param("consent", "true"))
                .andExpect(status().isUnsupportedMediaType())
                .andExpect(jsonPath("$.code").value("UNSUPPORTED_MEDIA_TYPE"));
    }

    @Test
    void missingFilePartIsInvalidRequest() throws Exception {
        mvc.perform(multipart("/api/v1/analyses").param("consent", "true"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
    }

    @Test
    void getReturnsJob() throws Exception {
        when(service.get(UUID.fromString("11111111-1111-1111-1111-111111111111"))).thenReturn(sample());
        mvc.perform(get("/api/v1/analyses/11111111-1111-1111-1111-111111111111"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.originalFilename").value("photo.png"));
    }

    @Test
    void getUnknownIs404WithCode() throws Exception {
        when(service.get(any())).thenThrow(new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "none"));
        mvc.perform(get("/api/v1/analyses/22222222-2222-2222-2222-222222222222"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("ANALYSIS_NOT_FOUND"));
    }

    @Test
    void malformedIdIsInvalidRequest() throws Exception {
        mvc.perform(get("/api/v1/analyses/not-a-uuid"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("INVALID_REQUEST"));
    }

    @Test
    void historyListsNewestFirstAsReturnedByService() throws Exception {
        when(service.recent(20)).thenReturn(List.of(sample()));
        mvc.perform(get("/api/v1/analyses"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].originalFilename").value("photo.png"));
    }

    @Test
    void servesAnExplanationImageAsPngWithNoStoreAndNoSniff() throws Exception {
        byte[] png = {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 9};
        UUID id = UUID.fromString("11111111-1111-1111-1111-111111111111");
        when(service.explanationImage(id, 3, ArtifactKind.GRADCAM)).thenReturn(png);

        mvc.perform(get("/api/v1/analyses/" + id + "/items/3/explanations/gradcam"))
                .andExpect(status().isOk())
                .andExpect(header().string("Content-Type", "image/png"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.content().bytes(png));
    }

    @Test
    void unknownExplanationKindIs404WithoutTouchingTheService() throws Exception {
        mvc.perform(get("/api/v1/analyses/11111111-1111-1111-1111-111111111111/items/0/explanations/../../etc"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("NOT_FOUND")); // unknown URL: a client error, never a 500
        mvc.perform(get("/api/v1/analyses/11111111-1111-1111-1111-111111111111/items/0/explanations/secret"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("ANALYSIS_NOT_FOUND"));
    }

    @Test
    void missingExplanationImageIs404() throws Exception {
        when(service.explanationImage(any(), org.mockito.ArgumentMatchers.anyInt(), any()))
                .thenThrow(new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "none"));
        mvc.perform(get("/api/v1/analyses/22222222-2222-2222-2222-222222222222/items/0/explanations/face"))
                .andExpect(status().isNotFound());
    }

    @Test
    void detailLinksPointToTheImageEndpoint() throws Exception {
        UUID id = UUID.fromString("11111111-1111-1111-1111-111111111111");
        AnalysisItem item = new AnalysisItem(id, 0, null, null, 20.0, 0.8, "MANIPULATED_LIKE", null);
        when(service.get(id)).thenReturn(sample());
        when(service.items(id)).thenReturn(List.of(item));
        when(service.artifacts(id)).thenReturn(List.of(new AnalysisArtifact(id, 0, ArtifactKind.FACE, "a.png"),
                new AnalysisArtifact(id, 0, ArtifactKind.GRADCAM, "b.png"), new AnalysisArtifact(id, 0, ArtifactKind.ATTENTION, "c.png")));

        mvc.perform(get("/api/v1/analyses/" + id))
                .andExpect(jsonPath("$.items[0].explanation.face")
                        .value("/api/v1/analyses/" + id + "/items/0/explanations/face"))
                .andExpect(jsonPath("$.items[0].explanation.gradcam").value("/api/v1/analyses/" + id + "/items/0/explanations/gradcam"))
                .andExpect(jsonPath("$.items[0].explanation.seam").doesNotExist()); // no mismatch map was stored for this item
    }

    @Test
    void seamMapLinkAndPasteFindingAreReturned() throws Exception {
        UUID id = UUID.fromString("11111111-1111-1111-1111-111111111111");
        AnalysisItem item = new AnalysisItem(id, 0, null, null, 80.0, 0.6, "REAL_LIKE", null, true, true, 0.93);
        when(service.get(id)).thenReturn(sample());
        when(service.items(id)).thenReturn(List.of(item));
        when(service.artifacts(id)).thenReturn(List.of(new AnalysisArtifact(id, 0, ArtifactKind.FACE, "a.png"),
                new AnalysisArtifact(id, 0, ArtifactKind.SEAM, "d.png")));

        mvc.perform(get("/api/v1/analyses/" + id))
                .andExpect(jsonPath("$.items[0].explanation.seam").value("/api/v1/analyses/" + id + "/items/0/explanations/seam"))
                .andExpect(jsonPath("$.items[0].explanation.gradcam").doesNotExist())
                .andExpect(jsonPath("$.items[0].seam.flagged").value(true))
                .andExpect(jsonPath("$.items[0].seam.score").value(0.93));
    }

    @Test
    void deleteReturns204AndUnknownReturns404() throws Exception {
        mvc.perform(delete("/api/v1/analyses/11111111-1111-1111-1111-111111111111"))
                .andExpect(status().isNoContent());
        doThrow(new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "none")).when(service).delete(any());
        mvc.perform(delete("/api/v1/analyses/22222222-2222-2222-2222-222222222222"))
                .andExpect(status().isNotFound());
    }
}
