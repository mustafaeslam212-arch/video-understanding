"""Timeline + content alignment between transcript segments, video visual states and deck slides.

Every link carries a method and a confidence:
  time_overlap        (segment timestamps overlap the visual state)         -> high
  image_match         (keyframe visually matches a deck slide)              -> high/medium
  content_match       (lexical similarity, used when timing is unavailable) -> medium/low
Weak matches are left unmatched - never forced.
"""
from __future__ import annotations
import math, re
from collections import Counter

TOK = re.compile(r"[A-Za-z][A-Za-z\-]{2,}|[؀-ۿ]{3,}|\d+(?:\.\d+)?")
STOP = set("""the and for are with that this from have has was were will can not but you your its our their
into than then them they there these those which what when where who how why also such use used using
been being more most very some any all each other about over under between within without per via one two
وفي على من الى إلى عن ان أن هذا هذه ذلك التي الذي كان يكون كمان يعني بقى بتاع اللي عشان لما ده دي""".split())


def tokens(t: str) -> list[str]:
    return [w.lower() for w in TOK.findall(t or "") if w.lower() not in STOP]


class TfIdf:
    def __init__(self, docs: list[str]):
        self.tf = [Counter(tokens(d)) for d in docs]
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs) + 1
        self.idf = {w: math.log(n / (1 + k)) + 1 for w, k in df.items()}

    def vec(self, text_or_counter):
        c = text_or_counter if isinstance(text_or_counter, Counter) else Counter(tokens(text_or_counter))
        v = {w: f * self.idf.get(w, 1.0) for w, f in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / norm for w, x in v.items()}

    @staticmethod
    def cos(a, b):
        if len(a) > len(b):
            a, b = b, a
        return sum(x * b.get(w, 0) for w, x in a.items())


def conf_from_score(s: float) -> str:
    return "high" if s >= 0.45 else "medium" if s >= 0.25 else "low"


def align_time(segs, states) -> list[dict]:
    links = []
    for s in segs:
        if s["start"] is None:
            continue
        a = s["start"]; b = s["end"] if s["end"] is not None else a + 15
        for st in states:
            ov = min(b, st["end"]) - max(a, st["start"])
            if ov > 0:
                frac = ov / max(1e-6, b - a)
                links.append({"segment": s["id"], "target": st["visual_id"], "state": st["state"],
                              "method": "time_overlap", "overlap": round(frac, 2),
                              "confidence": "high" if frac >= 0.3 else "medium"})
    return links


def match_visuals_to_deck(visual_thumbs: dict, deck_thumbs: dict, distance, vis_text=None, deck_text=None):
    """Keyframe image vs rendered deck slide. Optional OCR text gives a second signal."""
    links = []
    tf = None
    if vis_text and deck_text:
        tf = TfIdf(list(deck_text.values()) + list(vis_text.values()))
    for vid, vt in visual_thumbs.items():
        best = sorted(((distance(vt, dt), n) for n, dt in deck_thumbs.items()))[:2]
        if not best:
            continue
        d, n = best[0]
        margin = (best[1][0] - d) if len(best) > 1 else 1
        txt = None
        if tf and vis_text.get(vid) and deck_text.get(n):
            txt = tf.cos(tf.vec(vis_text[vid]), tf.vec(deck_text[n]))
        if d <= 0.10 and margin > 0.02:
            c = "high"
        elif d <= 0.22 and margin > 0.04:
            c = "medium"
        elif txt is not None and txt >= 0.5:
            c = "medium"
        else:
            continue
        links.append({"visual": vid, "slide": f"D{n}", "method": "image_match", "distance": round(d, 3),
                      "text_similarity": round(txt, 2) if txt is not None else None, "confidence": c})
    return links


def align_content(segs, targets: dict[str, str], min_score: float) -> list[dict]:
    """Untimed alignment: per-segment similarity + a monotonic-preferring Viterbi pass
    (lectures mostly move forward; going back is allowed but penalized)."""
    ids = list(targets.keys())
    if not ids or not segs:
        return []
    tf = TfIdf([targets[i] for i in ids] + [s["text"] for s in segs])
    tv = [tf.vec(targets[i]) for i in ids]
    K = len(ids)
    scores = [[tf.cos(tf.vec(s["text"]), tv[k]) for k in range(K)] for s in segs]
    # Viterbi over states 0..K-1 plus K = "none"
    NONE = K
    def emit(i, k):
        return (scores[i][k] if k < K else min_score * 0.9)
    def trans(p, k):
        if k == NONE or p == NONE:
            return 0.0
        if k == p:
            return 0.06
        if k == p + 1:
            return 0.04
        if k > p:
            return -0.01 * min(5, k - p - 1)
        return -0.08
    prev = [emit(0, k) for k in range(K + 1)]
    back = []
    for i in range(1, len(segs)):
        cur, bp = [], []
        for k in range(K + 1):
            best_p = max(range(K + 1), key=lambda p: prev[p] + trans(p, k))
            cur.append(prev[best_p] + trans(best_p, k) + emit(i, k)); bp.append(best_p)
        back.append(bp); prev = cur
    path = [max(range(K + 1), key=lambda k: prev[k])]
    for bp in reversed(back):
        path.append(bp[path[-1]])
    path.reverse()
    links = []
    for i, k in enumerate(path):
        if k == NONE:
            continue
        sc = scores[i][k]
        if sc < min_score:
            continue           # never force weak matches
        ranked = sorted(scores[i], reverse=True)
        c = conf_from_score(sc)
        if len(ranked) > 1 and ranked[0] - ranked[1] < 0.03 and c == "high":
            c = "medium"
        links.append({"segment": segs[i]["id"], "target": ids[k], "method": "content_match",
                      "score": round(sc, 3), "confidence": c})
    return links
