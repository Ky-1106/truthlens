package com.truthlens.report;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import java.util.UUID;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/analyses/{id}/report")
public class ReportController {

    private final ReportService service;

    public ReportController(ReportService service) {
        this.service = service;
    }

    /** Downloads the report (generated on first request). {@code format} is {@code pdf} (default) or {@code json}. */
    @GetMapping
    public ResponseEntity<byte[]> download(@PathVariable UUID id,
            @RequestParam(name = "format", defaultValue = "pdf") String format) {
        ReportFormat f = ReportFormat.parse(format)
                .orElseThrow(() -> new ApiException(ErrorCode.INVALID_REQUEST, "format must be pdf or json."));
        ReportService.ReportFile file = service.get(id, f);
        String name = "truthlens-report-" + id.toString().substring(0, 8) + "." + f.extension();
        return ResponseEntity.ok()
                .contentType(MediaType.parseMediaType(f.mediaType()))
                .header(HttpHeaders.CONTENT_DISPOSITION, ContentDisposition.attachment().filename(name).build().toString())
                .header("Cache-Control", "no-store")
                .header("X-Content-Type-Options", "nosniff")
                .header("X-Report-Sha256", file.meta().getSha256())
                .body(file.content());
    }

    /** Deletes the stored report files and their metadata. The analysis itself is kept. */
    @DeleteMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void delete(@PathVariable UUID id) {
        service.delete(id);
    }
}
