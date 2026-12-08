"""
Guardrailed insight chat — Section 4 of the algorithmic spec.
Keyword-driven navigation grounded entirely in the patient's own scoring data.
Replies are built from fixed templates (no LLM): every sentence is traceable to the
patient's data, nothing leaves the server, and out-of-scope or crisis messages are
handled by app/services/scope_guard.py before anything else.
"""
from __future__ import annotations
from typing import Optional

# Maps user-facing keyword to the relevant patient-type scores and questionnaire items.
# Safety items are deliberately not described back to the patient here.
KEYWORD_CONFIG = {
    "sleep": {
        "label": "Your Sleep & Eating",
        "domains": [],
        "indicators": ["sleep_hours", "meals_per_day"],
    },
    "mood": {
        "label": "Your Mood",
        "domains": ["depressive"],
        "indicators": ["ref_numb", "ref_not_worthy", "ref_no_excitement", "sentiment"],
    },
    "anxiety": {
        "label": "Your Worries",
        "domains": ["anxious"],
        "indicators": ["ref_thoughts_anxious", "ref_thoughts_scary"],
    },
    "energy": {
        "label": "Your Energy & Motivation",
        "domains": ["depressive"],
        "indicators": ["ref_start_finish", "ref_no_excitement", "ref_cant_change_behaviour"],
    },
    "thoughts": {
        "label": "Your Thoughts & Memories",
        "domains": ["obsessive", "trauma"],
        "indicators": ["ref_thoughts_repetitive", "ref_thoughts_unwanted", "ref_flashbacks"],
    },
    "social": {
        "label": "Your Relationships",
        "domains": ["interpersonal"],
        "indicators": ["ref_loneliness", "ref_no_one_to_rely_on", "ref_disapproval", "ref_harmful_relationships"],
    },
    "overall": {
        "label": "Your Overall Week",
        "domains": ["depressive", "anxious", "obsessive", "trauma", "interpersonal"],
        "indicators": ["sleep_hours", "meals_per_day", "ref_loneliness", "ref_thoughts_anxious", "sentiment"],
    },
}

# Patient-facing (non-clinical) names for each patient type.
DOMAIN_LABELS = {
    "depressive": "mood and motivation",
    "anxious": "worry and anxious thoughts",
    "obsessive": "repetitive or unwanted thoughts",
    "trauma": "upsetting memories",
    "interpersonal": "relationships and connection",
}

# How each questionnaire item reads back to the patient.
ITEM_PHRASES = {
    "ref_thoughts_anxious": "anxious or worried thoughts",
    "ref_thoughts_repetitive": "the same thoughts repeating",
    "ref_thoughts_unwanted": "unwanted thoughts",
    "ref_thoughts_scary": "frightening thoughts",
    "ref_loneliness": "feeling lonely",
    "ref_numb": "feeling numb",
    "ref_no_one_to_rely_on": "feeling there's no one to rely on",
    "ref_not_worthy": "feeling not worthy",
    "ref_disapproval": "feeling others disapprove of you",
    "ref_harmful_relationships": "staying in relationships that feel harmful",
    "ref_cant_change_behaviour": "finding it hard to change a habit",
    "ref_consequences": "your thoughts or actions causing problems",
    "ref_no_excitement": "nothing feeling exciting",
    "ref_start_finish": "trouble starting or finishing things",
    "ref_flashbacks": "flashbacks or upsetting memories",
}

SAFETY_KEYS = ("ref_self_harm", "ref_thoughts_harm_others", "ref_hopelessness")

_REASON_BY_KEY = {"ref_self_harm": "self", "ref_thoughts_harm_others": "others", "ref_hopelessness": "hopeless"}


def safety_note(reasons) -> Optional[str]:
    """Support line naming only what the patient reported ("self", "others", "hopeless")."""
    reasons = set(reasons or [])
    targets = [t for r, t in (("self", "yourself"), ("others", "someone else")) if r in reasons]
    parts = []
    if "hopeless" in reasons:
        parts.append("feeling hopeless")
    if targets:
        parts.append("having thoughts of harming " + " or ".join(targets))
    if not parts:
        return None
    return (f"If you're {' or '.join(parts)}, please reach out to your clinician or a local crisis "
            "line right away — you don't have to handle this alone.")



def _describe_score(score: float, domain: str) -> str:
    label = DOMAIN_LABELS.get(domain, domain)
    # Scores are absolute 0–1; 0.33 ≈ an average answer of "several days".
    if score < 0.15:
        return f"there's no significant concern around {label} right now"
    elif score < 0.33:
        return f"there are some mild signs around {label} worth keeping an eye on"
    elif score < 0.6:
        return f"there's noticeable strain around {label} lately"
    else:
        return f"the main area of strain right now is {label}"


def _describe_indicator(key: str, value) -> Optional[str]:
    if key == "sleep_hours":
        try:
            return f"averaging {float(value):g} hours of sleep per night"
        except (TypeError, ValueError):
            return None
    if key == "meals_per_day":
        try:
            return f"eating about {float(value):g} meals a day"
        except (TypeError, ValueError):
            return None
    if key == "sentiment":
        try:
            s = float(value)
            if s < 0.35:
                return "journal entries with a generally positive tone"
            elif s < 0.6:
                return "journal entries with a mixed emotional tone"
            else:
                return "journal entries with a notably heavy or distressed tone"
        except (TypeError, ValueError):
            return None
    if key in ITEM_PHRASES and value is not None:
        try:
            from app.engine.questionnaire_reference import labels_for
            idx = int(value)
            if 1 <= idx <= 3:
                return f"{ITEM_PHRASES[key]} ({labels_for(key)[idx].lower()})"
        except (TypeError, ValueError):
            return None
    return None


_SUGGESTIONS = {
    "sleep": [
        "Your sleep looks solid — keep the routine you have going.",
        "Try winding down 30 minutes before bed without screens to improve sleep quality.",
        "A consistent sleep and wake time, even on weekends, can significantly improve rest.",
    ],
    "mood": [
        "Your mood appears relatively stable — keep the habits that are working for you.",
        "A 5-minute daily note about one positive moment can help anchor mood over time.",
        "Journaling, even briefly, can help you spot patterns before they deepen.",
    ],
    "anxiety": [
        "Your anxiety levels look manageable — note what's helping you stay calm.",
        "Physical activity, even a 10-minute walk, can reduce anxiety throughout the day.",
        "When tension rises, the 5-4-3-2-1 grounding method (name things you can see, hear, touch) can help.",
    ],
    "energy": [
        "Your energy and focus appear to be in a good place — keep it up.",
        "Staying hydrated and getting natural light during the day supports focus and energy.",
        "Breaking tasks into smaller pieces with short breaks every 45 minutes can help on low-energy days.",
    ],
    "thoughts": [
        "Your thoughts seem fairly settled lately — notice what helps you feel that way.",
        "When a thought keeps looping, writing it down can help you put it aside for a while.",
        "If upsetting memories or thoughts keep coming back, it can really help to talk them through with your clinician.",
    ],
    "social": [
        "Your social engagement looks healthy — keep investing in the relationships that matter.",
        "Even a quick check-in text to a friend can maintain connection when face-to-face feels hard.",
        "Scheduling one social activity this week, however small, can meaningfully boost how connected you feel.",
    ],
    "overall": [
        "Keep checking in regularly — patterns become clearer with more data over time.",
        "Small, consistent habits tend to have more impact than large one-off changes.",
        "When one area feels strained, addressing it early — even with a small step — usually helps the rest.",
    ],
}


def _indicator_concern_score(keyword: str, indicators: dict) -> float:
    """
    Compute a 0-1 concern estimate directly from raw indicator values.
    Used to select the appropriate tip when area scores
    would otherwise understate a genuinely poor pattern.
    """
    kw = keyword if keyword in KEYWORD_CONFIG else "overall"
    config = KEYWORD_CONFIG[kw]
    concerns = []
    for key in config["indicators"]:
        val = indicators.get(key)
        if val is None:
            continue
        try:
            if key == "sleep_hours":
                from app.engine.scoring import normalise_sleep_concern
                concerns.append(normalise_sleep_concern(float(val)))
            elif key == "meals_per_day":
                from app.engine.scoring import normalise_meals_concern
                concerns.append(normalise_meals_concern(float(val)))
            elif key in ITEM_PHRASES:
                concerns.append(max(0.0, min(1.0, int(val) / 3.0)))
        except (TypeError, ValueError):
            pass
    return sum(concerns) / len(concerns) if concerns else 0.0


THERAPIST_LINE = ("This is an area worth talking through with your therapist rather than tackling with "
                  "general tips — they can help you make sense of it.")


def _rule_based_insight(keyword: str, domain_scores: dict, indicators: dict,
                        trend: Optional[str], therapist: bool = False) -> str:
    kw = keyword if keyword in KEYWORD_CONFIG else "overall"
    config = KEYWORD_CONFIG[kw]
    relevant_domains = [d for d in config["domains"] if d in domain_scores]

    indicator_descs = [
        desc for k in config["indicators"]
        if k in indicators and (desc := _describe_indicator(k, indicators[k])) is not None
    ]

    if not relevant_domains and not indicator_descs:
        return (
            f"Complete a daily check-in to start seeing insights about {config['label'].lower()}. "
            "Your data builds up over time and makes these insights more meaningful."
        )

    avg_score = (
        sum(domain_scores[d] for d in relevant_domains) / len(relevant_domains) if relevant_domains else 0.0
    )

    if relevant_domains:
        domain_descs = [_describe_score(domain_scores[d], d) for d in relevant_domains]
        main = "Based on your recent check-ins, " + " and ".join(domain_descs) + "."
    else:
        main = "Here's what your recent check-ins show."

    if indicator_descs:
        main += " Your data shows " + " and ".join(indicator_descs[:2]) + "."

    if trend:
        main += f" Compared to the previous period, things appear to be {trend}."

    # Take the more conservative of the area score and the raw-answer concern.
    indicator_concern = _indicator_concern_score(kw, indicators)
    effective_score = max(avg_score, indicator_concern)

    if therapist:
        return main + " " + THERAPIST_LINE
    suggestions = _SUGGESTIONS.get(kw, _SUGGESTIONS["overall"])
    if effective_score >= 0.55:
        tip = suggestions[2]
    elif effective_score >= 0.35:
        tip = suggestions[1]
    else:
        tip = suggestions[0]

    return main + " " + tip


def _rule_based_vent(free_text: str, domain_scores: dict) -> str:
    if not domain_scores:
        return (
            "Thank you for sharing that. It takes courage to put your feelings into words. "
            "Try to be gentle with yourself — what you're feeling is valid. "
            "If these feelings persist, consider speaking with someone you trust or a mental health professional."
        )
    most_strained = max(domain_scores, key=domain_scores.get)
    context = _describe_score(domain_scores[most_strained], most_strained)
    return (
        f"Thank you for sharing that. Your check-in data reflects that {context}, "
        "and what you've written aligns with that. "
        "It's useful to notice these patterns — awareness is often the first step. "
        "Be gentle with yourself, and consider reaching out to someone you trust if things feel heavy."
    )


def _reasons_from_answers(indicators: dict) -> list:
    out = []
    for k in SAFETY_KEYS:
        try:
            if float(indicators.get(k, 0) or 0) > 0:
                out.append(_REASON_BY_KEY[k])
        except (TypeError, ValueError):
            continue
    return out


def therapist_mode(keyword: Optional[str], areas: Optional[list]) -> Optional[str]:
    """Why this keyword's areas should go to the therapist instead of tips, or None."""
    kw = keyword if keyword in KEYWORD_CONFIG else "overall"
    relevant = set(KEYWORD_CONFIG[kw]["domains"])
    for a in areas or []:
        if a.get("area") in relevant and a.get("guidance") == "therapist":
            return a.get("guidance_reason") or "this area"
    return None


def _data_hint(areas: Optional[list]) -> Optional[str]:
    top = next((a for a in areas or [] if a.get("level") in ("elevated", "high")), None)
    if top is None:
        return None
    return f"your recent check-ins show the most strain around {top['label'].lower()}"


def run_insight_chat(keyword: Optional[str], free_text: Optional[str],
                     domain_scores: dict, indicators: dict, trend: Optional[str],
                     safety_reasons: Optional[list] = None, areas: Optional[list] = None) -> dict:
    """
    safety_reasons: from the patient's unresolved safety flags; falls back to the raw answers.
    areas: per-area explanations (app/services/xai.py), for the therapist-only rule.
    Returns {"response", "ask_therapist", "scope"} — scope is "crisis", an out-of-scope
    topic, or None.
    """
    from app.services import scope_guard

    if free_text:
        scope = scope_guard.check_request(free_text)
        if scope == "crisis":
            return {"response": scope_guard.CRISIS_REPLY, "ask_therapist": True, "scope": "crisis"}
        if scope:
            return {"response": scope_guard.therapist_reply(scope, _data_hint(areas)),
                    "ask_therapist": True, "scope": scope}

    defer = None if free_text else therapist_mode(keyword, areas)
    response = _run_insight_chat(keyword, free_text, domain_scores, indicators, trend, therapist=bool(defer))
    note = safety_note(safety_reasons if safety_reasons is not None else _reasons_from_answers(indicators))
    if note:
        response = response.rstrip() + "\n\n" + note
    return {"response": response, "ask_therapist": bool(defer or note), "scope": None}


def _run_insight_chat(keyword: Optional[str], free_text: Optional[str],
                      domain_scores: dict, indicators: dict, trend: Optional[str],
                      therapist: bool = False) -> str:
    if free_text:
        return _rule_based_vent(free_text, domain_scores)
    return _rule_based_insight(keyword or "overall", domain_scores, indicators, trend, therapist=therapist)
