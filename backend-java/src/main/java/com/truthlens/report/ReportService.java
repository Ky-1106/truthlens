package com.truthlens.report;

import com.truthlens.analysis.Analysis;
import com.truthlens.analysis.AnalysisArtifact;
import com.truthlens.analysis.AnalysisService;
import com.truthlens.analysis.AnalysisStatus;
import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import java.io.IOException;
import java.time.Clock;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;

/** Generates, stores, serves and deletes forensic reports (PDF and JSON) for completed analyses. */
@Service
public class ReportService {

    public record ReportFile(AnalysisReport meta, byte[] content) {}

    private final AnalysisService analyses;
    private final ReportDocumentFactory factory;
    private final AnalysisReportRepository repository;
    private final ReportStore store;
    private final Clock clock;

    public ReportService(AnalysisService analyses, ReportDocumentFactory factory, AnalysisReportRepository repository,
            ReportStore store, Clock clock) {
        this.analyses = analyses;
        this.factory = factory;
        this.repository = repository;
        this.store = store;
        this.clock = clock;
    }

    /** Returns the stored report of this format, generating it first when none exists yet. */
    public ReportFile get(UUID analysisId, ReportFormat format) {
        Analysis analysis = analyses.get(analysisId); // ANALYSIS_NOT_FOUND if unknown or deleted
        if (analysis.getStatus() != AnalysisStatus.COMPLETED) {
            throw new ApiException(ErrorCode.REPORT_NOT_AVAILABLE,
                    "A report is only available once the analysis has completed successfully.");
        }
        var existing = repository.findByAnalysisIdAndFormat(analysisId, format);
        if (existing.isPresent()) {
            try {
                return new ReportFile(existing.get(), store.read(analysisId, existing.get().getFileName()));
            } catch (IOException | RuntimeException e) {
                // The file vanished (e.g. manual cleanup): fall through and generate a fresh one.
            }
        }
        return generate(analysis, format);
    }

    public List<AnalysisReport> list(UUID analysisId) {
        return repository.findByAnalysisId(analysisId);
    }

    /** Deletes every stored report of the analysis. */
    public void delete(UUID analysisId) {
        analyses.get(analysisId);
        List<AnalysisReport> reports = repository.findByAnalysisId(analysisId);
        if (reports.isEmpty()) {
            throw new ApiException(ErrorCode.REPORT_NOT_FOUND, "No report has been generated for this analysis.");
        }
        store.deleteAll(analysisId);
        repository.deleteAll(reports);
    }

    /**
     * The JSON report is the stored source of truth: it is created first, and the PDF is rendered from that same document. Both
     * files of one analysis therefore carry the same report id, timestamp and fingerprint.
     */
    private ReportFile generate(Analysis analysis, ReportFormat format) {
        UUID id = analysis.getId();
        List<AnalysisArtifact> artifacts = analyses.artifacts(id);

        ReportDocument doc;
        ReportFile json = readStored(id, ReportFormat.JSON);
        if (json != null) {
            doc = ReportJson.read(json.content());
        } else {
            doc = factory.build(analysis, analyses.items(id), artifacts);
            json = persist(id, ReportFormat.JSON, UUID.fromString(doc.reportId()), ReportJson.write(doc));
        }
        if (format == ReportFormat.JSON) {
            return json;
        }

        Map<String, byte[]> images = new HashMap<>();
        for (AnalysisArtifact a : artifacts) {
            byte[] png = factory.image(id, a);
            if (png != null) {
                images.put(a.getItemSequence() + ":" + a.getKind().name().toLowerCase(), png);
            }
        }
        byte[] pdf = ReportPdf.write(doc, ReportJson.fingerprint(doc), images);
        return persist(id, ReportFormat.PDF, UUID.randomUUID(), pdf);
    }

    private ReportFile readStored(UUID id, ReportFormat format) {
        var existing = repository.findByAnalysisIdAndFormat(id, format);
        if (existing.isEmpty()) {
            return null;
        }
        try {
            return new ReportFile(existing.get(), store.read(id, existing.get().getFileName()));
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }

    private ReportFile persist(UUID id, ReportFormat format, UUID reportId, byte[] bytes) {
        repository.findByAnalysisIdAndFormat(id, format).ifPresent(old -> {
            store.delete(id, old.getFileName());
            repository.delete(old);
            repository.flush();
        });
        String fileName = store.save(id, format, bytes);
        AnalysisReport meta = repository.save(new AnalysisReport(reportId, id, format, clock.instant(), bytes.length,
                ReportDocumentFactory.sha256(bytes), fileName));
        return new ReportFile(meta, bytes);
    }
}
