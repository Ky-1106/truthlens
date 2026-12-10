from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("torch")

from app.models.calibration import (Calibration, choose_thresholds, expected_calibration_error,  # noqa: E402
                                    fit_calibration, fit_temperature, sigmoid)


def overconfident_data(n=4000, seed=0):
    """Labels drawn from a model that is right ~80% of the time, but whose logits are 4x too large."""
    rng = np.random.default_rng(seed)
    labels = rng.integers(0, 2, n)
    true_logit = np.where(labels == 1, 1.4, -1.4) + rng.normal(0, 1.2, n)
    return true_logit * 4.0, labels


def test_temperature_scaling_reduces_calibration_error():
    logits, labels = overconfident_data()
    t = fit_temperature(logits, labels)
    assert t > 1.5  # the model was overconfident, so T must cool it down
    before = expected_calibration_error(sigmoid(logits), labels)
    after = expected_calibration_error(sigmoid(logits / t), labels)
    assert after < before / 2


def test_already_calibrated_logits_give_temperature_near_one():
    rng = np.random.default_rng(1)
    logits = rng.normal(0, 2, 20000)
    labels = (rng.random(20000) < sigmoid(logits)).astype(int)
    assert fit_temperature(logits, labels) == pytest.approx(1.0, abs=0.15)


def test_thresholds_leave_an_inconclusive_band():
    logits, labels = overconfident_data()
    probs = sigmoid(logits / fit_temperature(logits, labels))
    low, high = choose_thresholds(probs, labels)
    assert 0.0 <= low < high <= 1.0


def test_fit_calibration_and_decisions(tmp_path):
    logits, labels = overconfident_data()
    cal = fit_calibration(logits, labels)
    assert cal.ece_after < cal.ece_before
    assert cal.val_samples == len(labels)
    assert cal.classify(0.999) == "MANIPULATED_LIKE" and cal.risk_band(0.999) == "HIGH"
    assert cal.classify(0.001) == "REAL_LIKE" and cal.risk_band(0.001) == "LOW"
    mid = (cal.t_low + cal.t_high) / 2
    assert cal.classify(mid) == "INCONCLUSIVE" and cal.risk_band(mid) == "MEDIUM"

    path = tmp_path / "calibration.json"
    cal.save(path)
    assert Calibration.load(path) == cal


def test_single_class_validation_set_is_rejected():
    with pytest.raises(ValueError):
        fit_calibration(np.array([0.1, 0.2, 0.3]), np.array([1, 1, 1]))


def test_probability_applies_temperature():
    cal = Calibration(temperature=2.0, t_low=0.3, t_high=0.7, ece_before=0.1, ece_after=0.05, val_samples=10)
    assert cal.probability(2.0) == pytest.approx(float(sigmoid(np.array(1.0))))
