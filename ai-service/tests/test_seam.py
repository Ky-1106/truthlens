"""Face/neck seam analysis (synthetic pixels only; the fitted model's accuracy is measured by training/paste_eval.py)."""
import numpy as np
from PIL import Image

from app.forensics import paste, seam
from app.media.faces import FaceBox
from app.schemas import PasteFinding

BOX = FaceBox(120, 60, 160, 160, 1.0)


def picture(neck_rgb=(205, 150, 125), face_rgb=(205, 150, 125)) -> Image.Image:
    img = np.full((420, 400, 3), (40, 60, 90), np.uint8)  # dark blue background
    img[60:220, 120:280] = face_rgb  # face
    img[215:330, 140:260] = neck_rgb  # neck
    rng = np.random.default_rng(1)
    return Image.fromarray(np.clip(img + rng.normal(0, 2, img.shape), 0, 255).astype(np.uint8))


def test_matching_skin_has_small_colour_difference_and_a_mismatch_has_a_large_one():
    same, _, _ = seam.extract(np.asarray(picture()), BOX)
    diff, _, _ = seam.extract(np.asarray(picture(neck_rgb=(215, 120, 120))), BOX)
    assert same["chroma_diff"] < 3 and diff["chroma_diff"] > 10


def test_neck_outside_the_picture_is_not_assessable():
    res = seam.analyse_seam(Image.new("RGB", (400, 260), (205, 150, 125)), BOX)
    assert not res.assessable and "outside" in res.reason


def test_covered_neck_is_not_assessable():
    res = seam.analyse_seam(picture(neck_rgb=(30, 40, 160)), BOX)  # blue collar
    assert not res.assessable and res.score is None


def test_mismatch_map_is_bounded_and_hot_on_the_neck():
    res = seam.analyse_seam(picture(neck_rgb=(215, 120, 120)), BOX, with_map=True)
    assert res.assessable and res.heat.shape == (224, 224) and 0 <= res.heat.min() and res.heat.max() <= 1
    left, top, side = res.crop_box
    neck_row = int((270 - top) * 224 / side)
    assert res.heat[neck_row - 10:neck_row + 10].max() > 0.5
    assert res.heat[:int((90 - top) * 224 / side)].max() < 0.2  # nothing above the face


def test_no_model_means_no_score_and_no_flag():
    res = seam.analyse_seam(picture(), BOX, with_map=False, model={})
    assert res.assessable and res.flagged is False


def _res(flagged: bool, assessable: bool = True):
    return seam.SeamResult(assessable=assessable, flagged=flagged, score=0.9 if flagged else 0.1, reason=None if assessable else "the neck is covered")


def test_single_item_needs_one_flag_and_video_needs_agreement():
    assert paste.summarise([_res(True)]).status == "FLAGGED"
    assert paste.summarise([_res(True), _res(False), _res(False), _res(False)]).status == "NOT_FLAGGED"
    assert paste.summarise([_res(True), _res(True), _res(False), _res(False)]).status == "FLAGGED"


def test_not_assessable_is_reported_with_the_reason():
    f = paste.summarise([_res(False, assessable=False), None])
    assert f.status == "NOT_ASSESSABLE" and "covered" in f.message


def test_strong_finding_makes_the_verdict_manipulated_like():
    strong = [seam.SeamResult(assessable=True, flagged=True, strong=True, score=0.99)]
    finding = paste.summarise(strong)
    assert finding.strong and "very likely" in finding.message
    assert paste.raise_verdict("REAL_LIKE", "LOW", finding) == ("MANIPULATED_LIKE", "HIGH", True)
    assert paste.raise_verdict("MANIPULATED_LIKE", "HIGH", finding) == ("MANIPULATED_LIKE", "HIGH", False)
    weak = paste.summarise([seam.SeamResult(assessable=True, flagged=True, strong=False, score=0.5)])
    assert not weak.strong and paste.raise_verdict("REAL_LIKE", "LOW", weak)[0] == "INCONCLUSIVE"


def test_flagged_paste_never_leaves_real_like():
    flagged = PasteFinding(status="FLAGGED", message="x")
    assert paste.raise_verdict("REAL_LIKE", "LOW", flagged) == ("INCONCLUSIVE", "MEDIUM", True)
    assert paste.raise_verdict("INCONCLUSIVE", "MEDIUM", flagged) == ("MANIPULATED_LIKE", "HIGH", True)
    assert paste.raise_verdict("MANIPULATED_LIKE", "HIGH", flagged) == ("MANIPULATED_LIKE", "HIGH", False)
    clear = PasteFinding(status="NOT_FLAGGED", message="x")
    assert paste.raise_verdict("REAL_LIKE", "LOW", clear) == ("REAL_LIKE", "LOW", False)
