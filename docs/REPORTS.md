# Forensic reports (Phase 6)

A completed analysis can be exported as a **PDF** (for reading and printing) and a **JSON** file (for machines). Both are rendered from one stored
document, so they carry the same report id, timestamp and fingerprint.

## API
| Request | Result |
|---|---|
| `GET /api/v1/analyses/{id}/report?format=pdf` (default) or `format=json` | The file as an attachment (`Content-Disposition`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Report-Sha256` = SHA-256 of the file). Generated on the first request, then served from storage. |
| `DELETE /api/v1/analyses/{id}/report` | 204. Deletes the stored report files and metadata; the analysis is kept. 404 `REPORT_NOT_FOUND` if none exists. |
| `GET /api/v1/analyses/{id}` | Lists existing reports under `reports` (format, generatedAt, sizeBytes, sha256). |

Errors: `REPORT_NOT_AVAILABLE` (409, analysis not completed or failed), `ANALYSIS_NOT_FOUND` (404), `INVALID_REQUEST` (400, unknown format).

## Contents
File name, type and size; analysis id, submission time and deletion deadline; **model version, preprocessing version, inference mode** and how scores are
aggregated; the result (assessment, AI authenticity score, confidence, risk band) with the exact meaning of the score; **coverage** (frames or pages
analysed of the total, how many had a usable face, pages not analysed); per-frame or per-page results; **visual evidence** (face crop, Grad-CAM and attention
rollout for the most suspicious faces, each labelled with the method); **limitations**; the **measured performance note** (configured in
`truthlens.report.performance-note`, keep it in step with docs/EVALUATION.md whenever the model changes); and an integrity section.

Honesty rules enforced by tests: the disclaimer "not forensic or legal proof" is on every report; a clean result is worded "No manipulation detected" with the line that
it is not proof of authenticity (never "Real-like"); MOCK results carry a MOCK banner; files without a scorable face say "no score, not the same as authentic".

## Integrity (tamper evidence)
The JSON file is `{"report": {...}, "integrity": {"algorithm": "SHA-256", "digest": "..."}}`. `digest` = SHA-256 of the UTF-8 bytes of the **compact** JSON of
the `report` object (no whitespace, fields in file order). Verify independently of TruthLens:

```bash
python scripts/verify_report.py truthlens-report-xxxxxxxx.json
```

It prints MATCH or MISMATCH (exit code 0 / 1). Verified: an untouched report matches; changing one value (a score) in a copy gives MISMATCH.
The PDF prints the same fingerprint (visible on page 1 and in the integrity section). **What it proves:** the report content was not changed after it was generated.
**What it does not prove:** who created the analysed file, that the analysis was run by an untouched TruthLens, or that the model's verdict is right. The fingerprint is not
a digital signature: anyone could regenerate a different report with a valid fingerprint of their own content.

## Privacy and retention
Reports are stored in temporary storage (`<temp>/truthlens-uploads/reports/<analysisId>/`, random file names, never in the database; only metadata is). They are
deleted with the analysis (user deletion or the 24 h expiry) or on request. The PDF embeds the heat-map images and therefore faces from the analysed media: treat downloaded
reports as sensitive. The JSON export contains only hashes of the images, not the images.

## Limits
PDF text uses the standard Helvetica font (Latin-1 characters). A file name with other scripts may display with replacement characters in the PDF (the JSON keeps it exactly).
Reports are English only. Heat maps exist only for up to 3 faces per analysis, and only while the analysis' images still exist when the report is first generated.
