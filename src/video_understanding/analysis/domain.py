"""Cheap lexical domain hint. Claude makes the final call; this only seeds the guess."""
from __future__ import annotations
import re
from collections import Counter

LEX = {
    "medical": "patient clinical diagnosis treatment muscle nerve joint syndrome therapy rehabilitation pain "
               "anatomy physiology pathology fracture ligament tendon disease symptoms exercise physiotherapy "
               "pregnancy pelvic spine cardiac blood bone tissue mobility gait reflex مريض علاج عضلة عصب مفصل",
    "programming": "function variable class method code python javascript api array loop return compile debug "
                   "object string integer import module library framework git database query server runtime",
    "engineering": "load stress strain force voltage current circuit beam torque design system component "
                   "efficiency pressure thermal material fluid equation power signal mechanical electrical",
    "mathematics": "theorem proof equation integral derivative matrix vector function limit set probability "
                   "lemma polynomial graph variable solve",
    "business": "market revenue cost profit customer strategy finance investment sales management price "
                "accounting budget growth brand stakeholder",
    "language": "grammar vocabulary verb noun sentence pronunciation tense article plural adjective "
                "der die das conjugation",
}


def detect_domain(text: str) -> dict:
    words = Counter(re.findall(r"[A-Za-z؀-ۿ]{3,}", (text or "").lower()))
    scores = {}
    for dom, lex in LEX.items():
        scores[dom] = sum(words[w] for w in lex.split())
    total = sum(scores.values()) or 1
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    best, s = ranked[0]
    share = s / total
    return {"guess": best if s >= 5 and share >= 0.35 else "general",
            "scores": dict(ranked), "confidence": "medium" if share >= 0.5 and s >= 15 else "low",
            "note": "lexical hint only - confirm by reading the material"}
