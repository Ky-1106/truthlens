# Pasted-face detection with a neck/jaw heat map: status and plan (2026-12-12)

Request from the project guide: if a person's face is pasted directly onto another person's head, the system should detect the paste, highlight
the neck (and jaw seam) in the heat map and give an appropriate result.

> **Status: implemented 2026-12-12, see docs/PASTED_FACE.md.**

## Is it already implemented? No (checked 2026-12-12)

| Check | Finding |
|---|---|
| Face crop (`ai-service/app/media/faces.py`) | The model only sees the detected face box x 1.3, resized to 224x224. Little of the neck is inside the crop. |
| What the model learned | Face-swap artefacts of Celeb-DF and RTFS-10K. No training data of pasted faces, no concept of "face and neck do not match". |
| Heat maps | Grad-CAM (EfficientNet) and attention rollout (ViT) explain the classifier's decision. Neither is aware of pastes or of the neck. |
| Wording | The report and extension already say the tool "cannot detect other kinds of manipulation (for example ... splices)". |
| Experiment | 3 crude pastes (face of person A cut out and pasted on person B, feathered edge, no colour matching), run through the live app: verdicts REAL-like (score 99.9), MANIPULATED-like (29.3), INCONCLUSIVE (69.0). Grad-CAM lit up the neck/jaw in two of three, but not reliably (the first highlighted the forehead). |

Conclusion: the result is inconsistent and the neck highlight is incidental. A dedicated feature is needed.

## Plan

Target: crude and moderately blended cut-and-paste of a face onto another head/neck. High-quality AI swaps rarely leave a neck seam and are
already handled (as well as it can be) by the existing model.

1. **Pasted-face test set and baseline (0.5 day).** Script that pastes the face of one held-out real person onto another person's head with
   three difficulty levels (hard edge, feathered, colour-matched/Poisson blend), plus real controls (different lighting, makeup, collars, hats).
   Measure the current system: detection rate and "neck share" = fraction of heat-map energy in the neck/jaw band.
2. **Head-and-neck view (0.5 day).** A second, taller crop that includes the chin and neck; regions derived from the face box: face ellipse,
   jaw ring, neck patch. No downloads needed (landmarks via MediaPipe are an optional upgrade, needs your approval to install).
3. **Seam analysis (1 day).** Training-free measurements between face and neck: skin-colour (Lab) difference, sharpness and noise-level ratio,
   edge strength along the jawline. Output: a "mismatch map" whose hot spots land on the neck/jaw where the mismatch is, and a Paste score
   (small logistic regression fitted on synthetic pastes vs real, validated on different people).
4. **Integration (1 day).** AI service (new fields: paste score, mismatch map), Java backend (DTO, database migration, report section),
   extension (new image "Neck/jaw mismatch map", result line "Possible pasted face: face and neck do not match"), updated limitation text, tests.
5. **Evaluation and write-up (0.5 day).** Detection and false-alarm rates on the test set, neck-share of the map, results in docs/EVALUATION.md.
   Only measured numbers are reported.

Estimate: about 3.5 working days. Stretch after the deadline: train the network on a wider crop with an auxiliary seam-mask head (about 3 hours
of GPU, but the self-blended-images run showed that synthetic fakes can raise false alarms on real videos).

## Limits to state honestly

* The neck must be visible; high collars, scarves, tight crops and profile views cannot be judged.
* Same skin tone, same lighting and good blending can hide a paste; real photos with makeup or harsh lighting can look like a paste.
* Results apply to our test set, not to every pasted image.
