"""
Mental-health risk classifier, run on this server (no third-party API).

Model:  SajjadIslam/multiMentalRoBERTA-6-class (Apache-2.0, RoBERTa-large)
Labels: anxiety, depression, ptsd, suicide, stress, none
Paper:  "multiMentalRoBERTa: A Fine-tuned Multiclass Classifier for Mental
        Health Disorder" (IEEE BigData 2025) — https://arxiv.org/abs/2511.04698

Patient text is classified in memory and never leaves this machine; only the
six probabilities are kept (merged into the journal's keyword_vector with an
"mh_" prefix). The model's "suicide" label is reported as "suicidal", the key
the safety rule in app/engine/dissonance.py checks.

This is a community research model, not clinically validated for this
application. Its scores are a soft, informational signal only: shown to
clinicians, and used to raise a safety flag when "suicidal" is high-confidence.
They are intentionally NOT wired into the questionnaire-based weights in
app/engine/weights.json — recalibrating those is a clinical decision.

Supply chain: the weights are pinned to one reviewed commit and loaded from
safetensors only (no pickle), so an upstream change can't alter behaviour.

Loading takes ~5–15 s and ~1.5–2 GB of RAM, so the model is loaded lazily on
first use and kept in memory. Call this only from the background scoring job,
never from a patient-facing request (see its call sites in app/engine/scoring.py).
Set MH_CLASSIFIER=off to disable it; scoring degrades gracefully without it.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from app.config import get_settings

log = logging.getLogger(__name__)

MODEL_ID = "SajjadIslam/multiMentalRoBERTA-6-class"
MODEL_REVISION = "4745b881ed94890c601cab135cb82451303a37f7"  # pinned commit
MAX_TOKENS = 512  # RoBERTa's limit; longer text is truncated
RETRY_AFTER_SECONDS = 600  # after a failed load (e.g. offline), try again later

SUICIDAL_RISK_THRESHOLD = 0.5

# Model label → key used in the rest of the app
_LABEL_MAP = {"suicide": "suicidal"}

_lock = threading.Lock()
_model = None  # (tokenizer, model) once loaded
_failed_at: Optional[float] = None


def _load():
    global _model, _failed_at
    if _model is not None:
        return _model
    if _failed_at is not None and time.monotonic() - _failed_at < RETRY_AFTER_SECONDS:
        return None
    with _lock:
        if _model is None:
            try:
                from transformers import AutoModelForSequenceClassification, AutoTokenizer

                tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION)
                model = AutoModelForSequenceClassification.from_pretrained(
                    MODEL_ID, revision=MODEL_REVISION, use_safetensors=True
                )
                model.eval()
                _model, _failed_at = (tokenizer, model), None
            except Exception:  # missing packages, no network on first download, bad cache…
                log.exception("Mental-health classifier could not be loaded; continuing without it")
                _failed_at = time.monotonic()
    return _model


def to_scores(id2label: dict, probs: list[float]) -> dict[str, float]:
    """Model output → {app label: probability}."""
    out = {}
    for i, p in enumerate(probs):
        label = str(id2label[i]).lower()
        out[_LABEL_MAP.get(label, label)] = round(float(p), 4)
    return out


def classify_mental_health_risk(text: str) -> Optional[dict[str, float]]:
    """
    {label: probability} for all six classes, or None when the classifier is
    off, the text is empty, or the model isn't available. Never raises —
    callers treat this as a best-effort signal.
    """
    if get_settings().mh_classifier.lower() != "local" or not text or not text.strip():
        return None
    loaded = _load()
    if loaded is None:
        return None
    tokenizer, model = loaded
    try:
        import torch

        with torch.inference_mode():
            enc = tokenizer(text, truncation=True, max_length=MAX_TOKENS, return_tensors="pt")
            probs = model(**enc).logits.softmax(dim=-1)[0].tolist()
        return to_scores(model.config.id2label, probs)
    except Exception:
        log.exception("Mental-health classifier failed on one input")
        return None
