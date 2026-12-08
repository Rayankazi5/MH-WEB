import json
from datetime import date, timedelta
from typing import Optional

from app.engine.profiles import PROFILE_KEYS

# Weekly clinician summary in HPI-style bullets, built from the week's data with fixed
# templates (no LLM): same input always gives the same text, nothing leaves the server,
# and raw journal text is never used — only scores, keyword-cluster frequencies and flags.

_BULLET_LABELS = {
    "depressive": "Depressive", "anxious": "Anxious", "obsessive": "Obsessive",
    "trauma": "Trauma", "interpersonal": "Interpersonal",
}
_LEVELS = [(0.15, "low"), (0.33, "mild"), (0.6, "elevated")]  # else "high"
_THEME_NAMES = {
    "journal_isolation": "isolation", "journal_work_stress": "work stress",
    "journal_sleep_disruption": "sleep disruption", "journal_anxiety": "anxiety",
    "journal_low_mood": "low mood",
}


def _level(score: float) -> str:
    for upper, name in _LEVELS:
        if score < upper:
            return name
    return "high"


def _domain_bullet(domain: str, info: Optional[dict]) -> str:
    label = _BULLET_LABELS[domain]
    if not info or info.get("mean") is None:
        return f"[{label}] Insufficient data this week."
    mean, trend = float(info["mean"]), info.get("trend") or "insufficient data"
    level = _level(mean)
    trend_text = "no prior week to compare" if trend == "insufficient data" else f"trend {trend}"
    text = f"[{label}] Data indicates {level} concern this week (mean {mean:.2f}; {trend_text})."
    if level in ("elevated", "high") or trend == "worsening":
        text += " Clinician attention advised."
    return text


def _behaviour_bullet(ctx: dict) -> str:
    parts = [f"Patient completed {ctx.get('completed', 0)} of {ctx.get('expected', 7)} scored check-ins."]
    if ctx.get("abstained"):
        parts.append(f"Scoring withheld for {ctx['abstained']} sessions due to data quality.")
    themes = sorted(
        ((k, v) for k, v in (ctx.get("journal_themes") or {}).items() if k in _THEME_NAMES and v > 0),
        key=lambda kv: -kv[1],
    )[:3]
    if themes:
        parts.append("Journal themes: " + ", ".join(f"{_THEME_NAMES[k]} ({v:.2f})" for k, v in themes) + ".")
    flags = ctx.get("dissonance_flags") or []
    if flags:
        high = sum(1 for f in flags if f.get("severity") == "high")
        kinds = sorted({str(f.get("flag_type", "")).replace("_", " ") for f in flags})
        parts.append(f"{len(flags)} unresolved flag(s), {high} high severity: {', '.join(kinds)}.")
    else:
        parts.append("No unresolved flags.")
    if ctx.get("avg_rt_ms"):
        parts.append(f"Average response time {ctx['avg_rt_ms']:,} ms.")
    return "[Behaviour] " + " ".join(parts)


def generate_narrative(ctx: dict) -> tuple[list[str], str]:
    """(bullets, audit record). The audit record is the bullets as JSON."""
    scores = ctx.get("domain_scores") or {}
    bullets = [_domain_bullet(d, scores.get(d)) for d in PROFILE_KEYS] + [_behaviour_bullet(ctx)]
    return bullets, json.dumps({"bullets": bullets, "generator": "rule-based"})


def build_narrative_context(db, patient_id, week_start: date) -> Optional[dict]:
    from app.models.session import Session, QuestionnaireResponse
    from app.models.journal import JournalEntry
    from app.models.score import DomainScore
    from app.models.flag import DissonanceFlag

    week_end = week_start + timedelta(days=6)

    sessions = (
        db.query(Session)
        .filter(
            Session.patient_id == patient_id,
            Session.started_at >= week_start,
            Session.started_at <= week_end,
            Session.completed_at.isnot(None),
            Session.deleted_at.is_(None),
        )
        .all()
    )

    if not sessions:
        return None

    session_ids = [s.id for s in sessions]
    completed = sum(1 for s in sessions if not s.abstained)
    abstained = sum(1 for s in sessions if s.abstained)

    scores_rows = (
        db.query(DomainScore)
        .filter(DomainScore.session_id.in_(session_ids), DomainScore.domain.in_(PROFILE_KEYS))
        .all()
    )

    domain_accumulator: dict[str, list[float]] = {}
    for row in scores_rows:
        domain_accumulator.setdefault(row.domain, []).append(row.score)

    from statistics import mean, stdev
    domain_scores = {}
    for domain, vals in domain_accumulator.items():
        prev_week_start = week_start - timedelta(days=7)
        prev_scores = (
            db.query(DomainScore)
            .filter(
                DomainScore.patient_id == patient_id,
                DomainScore.domain == domain,
                DomainScore.computed_at >= prev_week_start,
                DomainScore.computed_at < week_start,
            )
            .all()
        )
        prev_mean = mean(s.score for s in prev_scores) if prev_scores else None
        curr_mean = mean(vals)
        if prev_mean is None:
            trend = "insufficient data"
        elif curr_mean > prev_mean + 0.05:
            trend = "worsening"
        elif curr_mean < prev_mean - 0.05:
            trend = "improving"
        else:
            trend = "stable"
        domain_scores[domain] = {"mean": round(curr_mean, 3), "trend": trend}

    journals = (
        db.query(JournalEntry)
        .filter(JournalEntry.session_id.in_(session_ids))
        .all()
    )
    merged_keywords: dict[str, list[float]] = {}
    rt_values: list[int] = []
    for j in journals:
        if j.keyword_vector:
            for k, v in j.keyword_vector.items():
                merged_keywords.setdefault(k, []).append(v)
    journal_themes = {k: round(mean(v), 3) for k, v in merged_keywords.items()}

    flags = (
        db.query(DissonanceFlag)
        .filter(
            DissonanceFlag.session_id.in_(session_ids),
            DissonanceFlag.resolved.is_(None),
        )
        .all()
    )
    flag_list = [
        {"flag_type": f.flag_type, "self_report_val": f.self_report_val,
         "signal_val": f.signal_val, "severity": f.severity}
        for f in flags
    ]

    responses = (
        db.query(QuestionnaireResponse)
        .filter(QuestionnaireResponse.session_id.in_(session_ids),
                QuestionnaireResponse.response_time_ms.isnot(None))
        .all()
    )
    avg_rt = int(mean(r.response_time_ms for r in responses)) if responses else None

    return {
        "week_start": str(week_start),
        "week_end": str(week_end),
        "completed": completed,
        "expected": 7,
        "abstained": abstained,
        "domain_scores": domain_scores,
        "journal_themes": journal_themes,
        "dissonance_flags": flag_list,
        "avg_rt_ms": avg_rt,
    }
