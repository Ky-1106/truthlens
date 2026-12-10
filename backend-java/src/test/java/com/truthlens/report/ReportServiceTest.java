package com.truthlens.report;

import static com.truthlens.report.ReportTestData.NOW;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.truthlens.ai.AiInferenceResponse;
import com.truthlens.analysis.Analysis;
import com.truthlens.analysis.AnalysisArtifact;
import com.truthlens.analysis.AnalysisItem;
import com.truthlens.analysis.AnalysisService;
import com.truthlens.analysis.ArtifactKind;
import com.truthlens.analysis.ArtifactStore;
import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.config.ReportProperties;
import com.truthlens.config.UploadProperties;
import com.truthlens.media.MediaType;
import java.nio.file.Path;
import java.time.Clock;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ReportServiceTest {

    @TempDir
    Path tempDir;

    AnalysisService analyses = mock(AnalysisService.class);
    AnalysisReportRepository repository = mock(AnalysisReportRepository.class);
    ReportStore store;
    ArtifactStore artifactStore;
    ReportService service;
    Analysis analysis;

    @BeforeEach
    void setUp() {
        UploadProperties up = new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString());
        store = new ReportStore(up);
        artifactStore = new ArtifactStore(up);
        Clock clock = Clock.fixed(NOW, ZoneOffset.UTC);
        service = new ReportService(analyses, new ReportDocumentFactory(artifactStore, new ReportProperties("note"), clock),
                repository, store, clock);

        analysis = ReportTestData.videoAnalysis("MANIPULATED_LIKE", "MODEL");
        UUID id = analysis.getId();
        when(analyses.get(id)).thenReturn(analysis);
        when(analyses.items(id)).thenReturn(List.of(new AnalysisItem(id, 0, 0.0, null, 12.0, 0.9, "MANIPULATED_LIKE", null)));
        String face = artifactStore.save(id, ReportTestData.png(0x304050));
        when(analyses.artifacts(id)).thenReturn(List.of(new AnalysisArtifact(id, 0, ArtifactKind.FACE, face)));
        when(repository.findByAnalysisIdAndFormat(any(), any())).thenReturn(Optional.empty());
        when(repository.save(any(AnalysisReport.class))).thenAnswer(i -> i.getArgument(0));
    }

    @Test
    void generatesAndStoresAPdfWithItsHash() {
        ReportService.ReportFile f = service.get(analysis.getId(), ReportFormat.PDF);

        assertThat(new String(f.content(), 0, 5)).isEqualTo("%PDF-");
        assertThat(f.meta().getFormat()).isEqualTo(ReportFormat.PDF);
        assertThat(f.meta().getSizeBytes()).isEqualTo(f.content().length);
        assertThat(f.meta().getSha256()).isEqualTo(ReportDocumentFactory.sha256(f.content()));
        assertThat(f.meta().getGeneratedAt()).isEqualTo(NOW);
        assertThat(store.exists(analysis.getId())).isTrue();
        // the JSON source document is stored first, then the PDF is rendered from it
        verify(repository, times(2)).save(any(AnalysisReport.class));
    }

    /** Makes the mocked repository remember saved reports, like the real one. */
    private void statefulRepository() {
        java.util.Map<ReportFormat, AnalysisReport> saved = new java.util.EnumMap<>(ReportFormat.class);
        when(repository.save(any(AnalysisReport.class))).thenAnswer(i -> {
            AnalysisReport r = i.getArgument(0);
            saved.put(r.getFormat(), r);
            return r;
        });
        when(repository.findByAnalysisIdAndFormat(any(), any())).thenAnswer(i -> Optional.ofNullable(saved.get(i.<ReportFormat>getArgument(1))));
    }

    @Test
    void pdfAndJsonOfOneAnalysisShareTheSameDocumentAndFingerprint() throws Exception {
        statefulRepository();

        ReportService.ReportFile pdf = service.get(analysis.getId(), ReportFormat.PDF); // requested first on purpose
        ReportService.ReportFile json = service.get(analysis.getId(), ReportFormat.JSON);

        String digest = new com.fasterxml.jackson.databind.ObjectMapper().readTree(json.content()).get("integrity").get("digest").asText();
        com.lowagie.text.pdf.PdfReader reader = new com.lowagie.text.pdf.PdfReader(pdf.content());
        StringBuilder text = new StringBuilder();
        for (int p = 1; p <= reader.getNumberOfPages(); p++) {
            text.append(new com.lowagie.text.pdf.parser.PdfTextExtractor(reader).getTextFromPage(p));
        }
        assertThat(text.toString().replaceAll("\\s+", "")).contains(digest); // the PDF prints the JSON's fingerprint
        assertThat(ReportJson.fingerprint(ReportJson.read(json.content()))).isEqualTo(digest); // and the JSON round-trips exactly
    }

    @Test
    void generatesAJsonReportToo() {
        ReportService.ReportFile f = service.get(analysis.getId(), ReportFormat.JSON);
        assertThat(new String(f.content())).contains("\"report\"", "\"integrity\"");
    }

    @Test
    void secondRequestServesTheStoredFileInsteadOfRegenerating() {
        ReportService.ReportFile first = service.get(analysis.getId(), ReportFormat.PDF);
        when(repository.findByAnalysisIdAndFormat(analysis.getId(), ReportFormat.PDF)).thenReturn(Optional.of(first.meta()));

        ReportService.ReportFile second = service.get(analysis.getId(), ReportFormat.PDF);

        assertThat(second.content()).isEqualTo(first.content());
        verify(repository, times(2)).save(any(AnalysisReport.class)); // JSON + PDF from the first call; nothing new saved
    }

    @Test
    void regeneratesWhenTheStoredFileHasDisappeared() {
        ReportService.ReportFile first = service.get(analysis.getId(), ReportFormat.PDF);
        store.deleteAll(analysis.getId());
        when(repository.findByAnalysisIdAndFormat(analysis.getId(), ReportFormat.PDF)).thenReturn(Optional.of(first.meta()));

        ReportService.ReportFile again = service.get(analysis.getId(), ReportFormat.PDF);

        assertThat(again.content()).isNotEmpty();
        assertThat(store.exists(analysis.getId())).isTrue();
    }

    @Test
    void noReportUntilTheAnalysisHasCompleted() {
        Analysis queued = new Analysis(UUID.randomUUID(), NOW, NOW.plusSeconds(3600), MediaType.IMAGE, "a.png", 1, "x");
        when(analyses.get(queued.getId())).thenReturn(queued);
        assertThatThrownBy(() -> service.get(queued.getId(), ReportFormat.PDF))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.REPORT_NOT_AVAILABLE));

        Analysis failed = new Analysis(UUID.randomUUID(), NOW, NOW.plusSeconds(3600), MediaType.IMAGE, "a.png", 1, "x");
        failed.fail("CORRUPTED_MEDIA", "bad");
        when(analyses.get(failed.getId())).thenReturn(failed);
        assertThatThrownBy(() -> service.get(failed.getId(), ReportFormat.JSON))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.REPORT_NOT_AVAILABLE));
        verify(repository, never()).save(any());
    }

    @Test
    void unknownAnalysisStaysNotFound() {
        UUID id = UUID.randomUUID();
        when(analyses.get(id)).thenThrow(new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "none"));
        assertThatThrownBy(() -> service.get(id, ReportFormat.PDF))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.ANALYSIS_NOT_FOUND));
    }

    @Test
    void deleteRemovesFilesAndMetadataButNotTheAnalysis() {
        ReportService.ReportFile pdf = service.get(analysis.getId(), ReportFormat.PDF);
        when(repository.findByAnalysisId(analysis.getId())).thenReturn(List.of(pdf.meta()));

        service.delete(analysis.getId());

        assertThat(store.exists(analysis.getId())).isFalse();
        verify(repository).deleteAll(List.of(pdf.meta()));
        verify(analyses, never()).delete(any());
    }

    @Test
    void deletingWhenNothingWasGeneratedIsNotFound() {
        when(repository.findByAnalysisId(analysis.getId())).thenReturn(List.of());
        assertThatThrownBy(() -> service.delete(analysis.getId()))
                .isInstanceOfSatisfying(ApiException.class, e -> assertThat(e.code()).isEqualTo(ErrorCode.REPORT_NOT_FOUND));
    }

    @Test
    void reportOfAnAnalysisWithoutAnyScoreStillGenerates() {
        Analysis none = ReportTestData.pdfAnalysis();
        when(analyses.get(none.getId())).thenReturn(none);
        when(analyses.items(none.getId())).thenReturn(List.of(new AnalysisItem(none.getId(), 0, null, 1, null, 0.0, "INCONCLUSIVE", "No face detected")));
        when(analyses.artifacts(none.getId())).thenReturn(List.of());

        assertThat(service.get(none.getId(), ReportFormat.PDF).content()).isNotEmpty();
        assertThat(new AiInferenceResponse("MODEL", "m", "p", "PDF", null, null, null, null, null, 0).inferenceMode()).isEqualTo("MODEL");
    }
}
