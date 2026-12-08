"""Local mental-health classifier: label mapping and graceful degradation (no model download)."""
from app.services import mental_health_classifier as mhc
from app.engine.dissonance import detect_dissonance

ID2LABEL = {0: "anxiety", 1: "depression", 2: "ptsd", 3: "suicide", 4: "stress", 5: "none"}


def test_suicide_label_is_reported_as_suicidal():
    scores = mhc.to_scores(ID2LABEL, [0.05, 0.1, 0.0, 0.8, 0.05, 0.0])
    assert scores["suicidal"] == 0.8 and "suicide" not in scores
    assert set(scores) == {"anxiety", "depression", "ptsd", "suicidal", "stress", "none"}


def test_mapped_score_raises_the_safety_flag():
    scores = mhc.to_scores(ID2LABEL, [0, 0, 0, 0.9, 0, 0.1])
    flags = detect_dissonance({f"mh_{k}": v for k, v in scores.items()})
    assert any(f["flag_type"] == "ml_suicidal_risk_signal" for f in flags)


def test_off_or_empty_returns_none(monkeypatch):
    monkeypatch.setattr(mhc, "_load", lambda: (_ for _ in ()).throw(AssertionError("must not load")))
    assert mhc.classify_mental_health_risk("   ") is None
    monkeypatch.setattr(mhc, "get_settings", lambda: type("S", (), {"mh_classifier": "off"})())
    assert mhc.classify_mental_health_risk("some text") is None


def test_unavailable_model_returns_none(monkeypatch):
    monkeypatch.setattr(mhc, "_load", lambda: None)
    assert mhc.classify_mental_health_risk("some text") is None
