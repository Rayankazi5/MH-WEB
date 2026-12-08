"""
Patient-facing explanation of each area (patient type) score.

Each area score is a weighted mean of the answered items:

    s = Σ wᵢ·xᵢ / Σ wᵢ            (xᵢ ∈ [0, 1], 0 = "Never")

so it splits exactly into per-item contributions  cᵢ = wᵢ·xᵢ / Σ wᵢ  with
Σ cᵢ = s. For a linear model these are the exact Shapley (SHAP) values
relative to an all-"Never" baseline — no sampling or approximation.

Rules for what the patient sees:
  * safety items (self-harm, harming others, hopelessness) are never named
    back; their share is shown only as "other answers", so totals still add up
  * every area carries a guidance mode: "self_help" (general wellbeing tips
    are fine) or "therapist" (no tips — talk it through with the therapist)
"""
from __future__ import annotations

import math
from typing import Optional

from app.engine.profiles import ELEVATED_THRESHOLD, PROFILE_KEYS
from app.engine.questionnaire_reference import SAFETY_KEYS, labels_for

AREA_LABELS = {
    "depressive": "Mood & motivation",
    "anxious": "Worry",
    "obsessive": "Repetitive thoughts",
    "trauma": "Upsetting memories",
    "interpersonal": "Relationships",
}

ITEM_LABELS = {
    "ref_thoughts_anxious": "Anxious or worried thoughts",
    "ref_thoughts_repetitive": "The same thoughts repeating",
    "ref_thoughts_unwanted": "Unwanted thoughts",
    "ref_thoughts_scary": "Frightening thoughts",
    "ref_loneliness": "Feeling lonely",
    "ref_numb": "Feeling numb",
    "ref_no_one_to_rely_on": "No one to rely on",
    "ref_not_worthy": "Feeling not worthy",
    "ref_disapproval": "Feeling others disapprove",
    "ref_harmful_relationships": "Relationships that feel harmful",
    "ref_cant_change_behaviour": "Hard to change a habit",
    "ref_consequences": "Thoughts or actions causing problems",
    "ref_no_excitement": "Nothing feels exciting",
    "ref_start_finish": "Trouble starting or finishing things",
    "ref_flashbacks": "Flashbacks or upsetting memories",
    "sleep_hours": "Sleep",
    "meals_per_day": "Meals",
    "sentiment": "Tone of your journal",
    "journal_isolation": "Journal mentions of feeling alone",
    "journal_anxiety": "Journal mentions of worry",
    "journal_work_stress": "Journal mentions of stress",
    "journal_low_mood": "Journal mentions of low mood",
    "journal_sleep_disruption": "Journal mentions of poor sleep",
}

LEVELS = [(0.15, "low"), (ELEVATED_THRESHOLD, "mild"), (0.6, "elevated")]  # else "high"
HIGH_LEVEL = 0.6

# Areas where general self-help tips are not appropriate once elevated
THERAPIST_AREAS_WHEN_ELEVATED = {"trauma": "upsetting memories are best worked through with your therapist"}
# Single answers that move an area to therapist-only, whatever its score
THERAPIST_ITEMS = {"ref_harmful_relationships": "relationships that feel harmful are best talked through with your therapist"}


def _finite01(v) -> Optional[float]:
    """Indicators are always numbers; anything else (text, bool, NaN…) is corrupt and skipped."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return max(0.0, min(1.0, float(v)))


def level_of(score: float) -> str:
    for upper, name in LEVELS:
        if score < upper:
            return name
    return "high"


def _answer_text(key: str, raw) -> Optional[str]:
    """The patient's own answer, as they saw it."""
    if raw is None:
        return None
    try:
        if key == "sleep_hours":
            return f"{float(raw):g} h a night"
        if key == "meals_per_day":
            return f"{float(raw):g} a day"
        if key.startswith("ref_"):
            i = int(raw)
            labels = labels_for(key)
            return labels[i] if 0 <= i < len(labels) else None
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def explain_area(area: str, indicators: dict, weights: dict, raw_answers: dict) -> Optional[dict]:
    """Exact contribution breakdown for one area, or None if nothing was answered for it."""
    w = {k: float(v) for k, v in (weights.get(area) or {}).items()
         if _finite01(indicators.get(k)) is not None and isinstance(v, (int, float)) and v > 0}
    total_w = sum(w.values())
    if total_w <= 0:
        return None

    contribs = {k: wt * _finite01(indicators[k]) / total_w for k, wt in w.items()}
    score = sum(contribs.values())

    drivers, helping = [], []
    other = 0.0
    for k, c in sorted(contribs.items(), key=lambda kv: (-kv[1], kv[0])):
        if k in SAFETY_KEYS:
            other += c  # never named back to the patient
            continue
        if c > 1e-12:
            drivers.append({"item": k, "label": ITEM_LABELS.get(k, k), "answer": _answer_text(k, raw_answers.get(k)),
                            "points": round(c * 100, 1)})
        elif k.startswith("ref_"):
            helping.append(ITEM_LABELS.get(k, k))

    guidance, reason = "self_help", None
    if score >= HIGH_LEVEL:
        guidance, reason = "therapist", "this area is showing a lot of strain"
    elif area in THERAPIST_AREAS_WHEN_ELEVATED and score >= ELEVATED_THRESHOLD:
        guidance, reason = "therapist", THERAPIST_AREAS_WHEN_ELEVATED[area]
    else:
        for item, why in THERAPIST_ITEMS.items():
            if item in w and (_finite01(indicators.get(item)) or 0) > 0:
                guidance, reason = "therapist", why
                break

    not_measured = sorted(k for k in (weights.get(area) or {}) if k not in w)
    return {
        "area": area,
        "label": AREA_LABELS.get(area, area),
        "score": round(score * 100),
        "level": level_of(score),
        "drivers": drivers,
        "other_points": round(other * 100, 1),
        "helping": helping,
        "not_measured": len(not_measured),
        "guidance": guidance,
        "guidance_reason": reason,
        "_exact": score,  # unrounded, for tests and the insight chat; stripped from the API
    }


def explain(indicators: dict, weights: dict, raw_answers: dict, at_risk: bool = False) -> list[dict]:
    """All areas, highest first. An unresolved safety flag puts every area on therapist guidance."""
    out = []
    for area in PROFILE_KEYS:
        e = explain_area(area, indicators, weights, raw_answers)
        if e is None:
            continue
        if at_risk:
            e["guidance"], e["guidance_reason"] = "therapist", "please talk with your clinician before anything else"
        out.append(e)
    return sorted(out, key=lambda e: (-e["_exact"], PROFILE_KEYS.index(e["area"])))


def public(areas: list[dict]) -> list[dict]:
    return [{k: v for k, v in a.items() if not k.startswith("_")} for a in areas]


def latest_explanation(db, patient_id) -> dict:
    """Explanation of the patient's most recent completed, scored check-in."""
    from app.engine.profiles import latest_checkin, safety_reasons
    from app.engine.scoring import extract_indicators, load_weights
    from app.models.journal import JournalEntry
    from app.models.session import QuestionnaireResponse, Session as CheckInSession

    session = (
        db.query(CheckInSession)
        .filter(CheckInSession.patient_id == patient_id, CheckInSession.completed_at.isnot(None),
                CheckInSession.abstained.is_(False), CheckInSession.deleted_at.is_(None))
        .order_by(CheckInSession.completed_at.desc())
        .first()
    )
    latest_any = latest_checkin(db, patient_id)
    at_risk = bool(latest_any is not None and safety_reasons(db, latest_any))
    if session is None:
        return {"session_date": None, "confidence": None, "at_risk": at_risk, "areas": []}

    responses = db.query(QuestionnaireResponse).filter(QuestionnaireResponse.session_id == session.id).all()
    journal = db.query(JournalEntry).filter(JournalEntry.session_id == session.id).first()
    indicators = extract_indicators(responses, journal)
    raw = {r.question_key: r.raw_value for r in responses if r.question_type != "text"}
    areas = explain(indicators, load_weights(), raw, at_risk=at_risk)
    conf = None if session.uncertainty_val is None else round(max(0.0, 1.0 - session.uncertainty_val) * 100)
    return {
        "session_date": session.completed_at.isoformat(),
        "confidence": conf,
        "at_risk": at_risk,
        "areas": public(areas),
        "_areas": areas,
    }
