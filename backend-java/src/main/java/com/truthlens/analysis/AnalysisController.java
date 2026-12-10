package com.truthlens.analysis;

import com.truthlens.api.error.ApiException;
import com.truthlens.api.error.ErrorCode;
import com.truthlens.api.error.RequestIdFilter;
import jakarta.servlet.http.HttpServletRequest;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/v1/analyses")
public class AnalysisController {

    private final AnalysisService service;

    public AnalysisController(AnalysisService service) {
        this.service = service;
    }

    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public AnalysisResponse create(
            @RequestPart("file") MultipartFile file,
            @RequestParam(name = "consent", defaultValue = "false") boolean consent,
            HttpServletRequest request) {
        return AnalysisResponse.from(service.create(file, consent), RequestIdFilter.of(request));
    }

    @GetMapping("/{id}")
    public AnalysisResponse get(@PathVariable UUID id, HttpServletRequest request) {
        Analysis analysis = service.get(id);
        return AnalysisResponse.from(analysis, RequestIdFilter.of(request), service.items(id), service.artifacts(id),
                service.reports(id));
    }

    /** Serves one heat-map image. No-store and nosniff: these are private, short-lived artifacts. */
    @GetMapping(value = "/{id}/items/{sequence}/explanations/{kind}", produces = MediaType.IMAGE_PNG_VALUE)
    public ResponseEntity<byte[]> explanation(@PathVariable UUID id, @PathVariable int sequence,
            @PathVariable String kind) {
        ArtifactKind artifactKind = ArtifactKind.fromSegment(kind)
                .orElseThrow(() -> new ApiException(ErrorCode.ANALYSIS_NOT_FOUND, "No such explanation image."));
        return ResponseEntity.ok()
                .contentType(MediaType.IMAGE_PNG)
                .header("Cache-Control", "no-store")
                .header("X-Content-Type-Options", "nosniff")
                .body(service.explanationImage(id, sequence, artifactKind));
    }

    @GetMapping
    public List<AnalysisResponse> recent(
            @RequestParam(name = "limit", defaultValue = "20") int limit, HttpServletRequest request) {
        String requestId = RequestIdFilter.of(request);
        return service.recent(limit).stream().map(a -> AnalysisResponse.from(a, requestId)).toList();
    }

    @DeleteMapping("/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void delete(@PathVariable UUID id) {
        service.delete(id);
    }
}
