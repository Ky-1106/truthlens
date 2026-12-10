# API contracts

Source of truth for request/response shapes shared by the extension, Java backend and Python AI service.

| File | Status |
|---|---|
| `health.example.json` | Phase 0 (implemented) |
| `error-codes.json` | Phase 0 draft, frozen in Phase 1 |
| `analysis.*.json` | Phase 1/2 — written *before* the endpoints (PRD §19) |

Inference responses will carry an explicit `inferenceMode` field: `MOCK` (Phase 2 only, surfaced in the UI) or `MODEL` (trained model). A `MOCK` result must never be rendered as a real detection.
