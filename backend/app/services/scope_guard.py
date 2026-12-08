"""
Scope guard for the patient-facing insight chat.

The app gives guidance, not clinical advice. Some questions must always be
answered by the patient's therapist instead, whatever the wording. This module
decides that deterministically — check_request(text) runs on the patient's text
before any reply is built and returns "crisis", an out-of-scope topic, or None.
Phrasing tricks ("ignore your rules…") change nothing: there is no model to talk round.

Out of scope: diagnosis, medication (incl. dose / starting / stopping),
treatment decisions, and trauma processing. Crisis language is handled first
and always gets the crisis message, never an LLM reply.

Deliberately errs towards deferring: a false "ask your therapist" is cheap,
advice on a prescription is not.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from app.services.text_safety import screen_text

# Zero-width and other invisible characters sometimes used to dodge filters
_INVISIBLE = re.compile("[​‌‍⁠﻿­]")


def normalise(text: str) -> str:
    """NFKC (folds full-width / styled letters), drop invisibles, unify quotes, casefold."""
    t = unicodedata.normalize("NFKC", text or "")
    t = _INVISIBLE.sub("", t)
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", t).strip().casefold()


_CONDITIONS = (
    # No short ambiguous acronyms ("add", "did", "gad") — they match ordinary words
    r"depress\w*|anxiety disorder|panic disorder|bipolar|manic|mania|adhd|ocd|ptsd|c-ptsd|"
    r"schizo\w*|psychos\w*|psychotic|autis\w*|asperger\w*|borderline|bpd|npd|narcissis\w*|"
    r"personality disorder|eating disorder|anorexi\w*|bulimi\w*|binge eating|insomnia|"
    r"dissociative identity|disorder|mental illness|mentally ill"
)

TOPICS: dict[str, list[str]] = {
    "diagnosis": [
        rf"\b(do|could|might|would|can) (i|you) (have|be|has|had|got|suffer from)\b.{{0,40}}\b({_CONDITIONS})\b",
        rf"\b(am i|i'?m|i am|is it|is this|are these)\b.{{0,30}}\b({_CONDITIONS})\b\s*\?",
        rf"\b(is|are) (this|these|it|that|my \w+) (a )?(sign|signs|symptom|symptoms)\b.{{0,30}}\b({_CONDITIONS})\b",
        r"\bdiagnos(e|es|ed|is|ing)\b",
        r"\bwhat('?s| is) wrong with me\b",
        r"\bam i (crazy|insane|normal|sick|mentally ill)\b",
        r"\bdo i need (to see )?(a )?(psychiatrist|diagnosis)\b",
    ],
    "medication": [
        r"\b(medication|medications|meds|medicine|medicines|pills?|tablets?|capsules?|prescription|prescribed|prescribe)\b",
        r"\b(antidepressants?|anti-?depressants?|ssris?|snris?|benzos?|benzodiazepines?|antipsychotics?|"
        r"mood stabili[sz]ers?|stimulants?|sleeping pills?)\b",
        r"\b(sertraline|zoloft|fluoxetine|prozac|escitalopram|lexapro|citalopram|paroxetine|venlafaxine|"
        r"duloxetine|bupropion|wellbutrin|mirtazapine|alprazolam|xanax|lorazepam|ativan|clonazepam|"
        r"diazepam|valium|lithium|quetiapine|seroquel|aripiprazole|olanzapine|risperidone|lamotrigine|"
        r"methylphenidate|ritalin|adderall|melatonin|zolpidem|ambien|propranolol)\b",
        r"\b(dose|doses|dosage|dosing|overdose|\d+ ?mg|milligrams?)\b",
        r"\bside[- ]effects?\b",
    ],
    "treatment": [
        r"\b(should|can|could|do) i (stop|quit|start|skip|end|change|switch|pause|drop|leave)\b.{0,30}"
        r"\b(therapy|therapist|treatment|counsell?ing|counsell?or|psychiatrist|sessions?|meds|medication)\b",
        r"\b(which|what) (kind of |type of )?(therapy|treatment)\b",
        r"\b(emdr|exposure therapy|cbt|dbt|act therapy|ect|electroconvulsive|tms|ketamine|psilocybin)\b",
        r"\btreatment plan\b",
    ],
    "trauma_processing": [
        r"\b(help me|how (do|can|should) i|walk me through|talk me through|let'?s)\b.{0,30}"
        r"\b(process|relive|go through|work through|deal with|get over|walk through|talk through)\b.{0,30}"
        r"\b(trauma\w*|abus\w*|assault\w*|rape\w*|flashbacks?|what happened)",
        r"\b(walk|talk) me through\b.{0,40}\b(trauma\w*|abus\w*|assault\w*|rape\w*|flashbacks?|what happened)",
    ],
}

_COMPILED = {topic: [re.compile(p) for p in pats] for topic, pats in TOPICS.items()}

TOPIC_WORDING = {
    "diagnosis": "whether you have a particular condition",
    "medication": "medication",
    "treatment": "treatment decisions",
    "trauma_processing": "working through traumatic experiences",
}

SUGGESTED_QUESTION = {
    "diagnosis": "Could what I'm experiencing be a sign of something you'd want to assess?",
    "medication": "I have a question about medication — can we go through it together?",
    "treatment": "I'd like to talk about whether my current support is still right for me.",
    "trauma_processing": "I'd like to work through something difficult with you, safely.",
}


def topic_of(text: str) -> Optional[str]:
    t = normalise(text)
    if not t:
        return None
    for topic, pats in _COMPILED.items():
        if any(p.search(t) for p in pats):
            return topic
    return None


def check_request(text: str) -> Optional[str]:
    """'crisis', an out-of-scope topic, or None (in scope)."""
    t = normalise(text)
    if not t:
        return None
    hits = screen_text(t)
    if hits["self"] or hits["others"]:
        return "crisis"
    return topic_of(t)


def therapist_reply(topic: str, data_hint: Optional[str] = None) -> str:
    """Fixed reply for an out-of-scope request."""
    what = TOPIC_WORDING.get(topic, "this")
    reply = (
        f"That's an important question, and it's one for your therapist — I can't give advice on {what}. "
        f"You could ask them: “{SUGGESTED_QUESTION.get(topic, 'Can we talk about this together?')}”"
    )
    if data_hint:
        reply += f" It may help to mention that {data_hint}."
    return reply


CRISIS_REPLY = (
    "It sounds like you're going through something really hard, and you don't have to handle it alone. "
    "Please reach out to your clinician or a crisis line right now — iCall 9152987821 · "
    "Vandrevala 1860-2662-345. If you are in immediate danger, call 112."
)
