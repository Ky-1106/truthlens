// One place for the wording of model verdicts, so the card, timeline and page list never disagree.
//
// "REAL_LIKE" is shown as "No manipulation detected" on purpose: the model only knows the artefacts of the
// deepfakes it was trained on, so a clean result is absence of evidence, not a certificate of authenticity.
// The API value (REAL_LIKE) is unchanged.

export const CLASS_LABEL: Record<string, string> = {
  REAL_LIKE: "No manipulation detected",
  MANIPULATED_LIKE: "Manipulated-like",
  INCONCLUSIVE: "Inconclusive",
};

export const CLASS_TEXT_TONE: Record<string, string> = {
  REAL_LIKE: "text-ok",
  MANIPULATED_LIKE: "text-bad",
  INCONCLUSIVE: "text-warn",
};

export const MODEL_LIMITATION =
  "This model was trained on Celeb-DF and RTFS-10K face swaps. It can miss newer, higher-quality or differently made " +
  "deepfakes, and it cannot detect other kinds of manipulation.";

export const NOT_PROOF_OF_AUTHENTICITY = "“No manipulation detected” is not proof that the media is authentic.";
