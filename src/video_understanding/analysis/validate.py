"""Validate Claude-written analysis files: schema (Pydantic) + every ref must exist.

This is the anti-fabrication gate: refs are the only way timestamps/slide numbers reach the
outputs, so a ref that does not exist in the processed data is reported as an error.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from pydantic import ValidationError
from .schemas import FILES, ChunkAnalysis, VisualNote

REF_RE = re.compile(r"^(S\d{4})(?:-(S\d{4}))?$|^D\d+$|^V\d{3}$|^C\d{2}$|^ext:\d+$")


def known_ids(proj) -> dict:
    segs = proj.read_json("transcript", "segments.json", default=[]) or []
    deck = proj.read_json("deck", "deck.json", default={"slides": []}) or {"slides": []}
    vis = proj.read_json("frames", "visuals.json", default={"visuals": []}) or {"visuals": []}
    chunks = proj.read_json("chunks", "chunks.json", default=[]) or []
    return {"S": {s["id"] for s in segs}, "D": {f"D{s['n']}" for s in deck["slides"]},
            "V": {v["id"] for v in vis["visuals"]}, "C": {c["id"] for c in chunks}}


def iter_refs(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("refs", "based_on", "visuals", "visuals_discussed") and isinstance(v, list):
                for i, r in enumerate(v):
                    yield f"{path}.{k}[{i}]", r
            else:
                yield from iter_refs(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_refs(v, f"{path}[{i}]")


def check_ref(r: str, ids: dict, n_ext: int) -> str | None:
    if not isinstance(r, str) or not REF_RE.match(r):
        return f"malformed ref {r!r} (use S0012, S0012-S0015, D4, V007, C02, ext:1)"
    if r.startswith("ext:"):
        return None if 1 <= int(r[4:]) <= n_ext else f"{r} has no entry in lecture.external_sources"
    if r.startswith("S"):
        for part in r.split("-"):
            if part not in ids["S"]:
                return f"segment {part} does not exist"
        return None
    if r[0] in "DVC" and r not in ids[r[0]]:
        return f"{r} does not exist"
    return None


def validate_project(proj) -> dict:
    ids = known_ids(proj)
    adir = proj.path("analysis")
    report = {"files": {}, "errors": 0, "warnings": 0}
    lecture = None
    n_ext = 0
    lp = adir / "lecture.json"
    if lp.exists():
        try:
            n_ext = len(json.loads(lp.read_text()).get("external_sources", []))
        except Exception:
            pass
    targets = [(f, FILES[f]) for f in FILES] + [(f"chunks/{p.name}", ChunkAnalysis) for p in sorted((adir / "chunks").glob("C*.json"))]
    for rel, model in targets:
        p = adir / rel
        if not p.exists():
            report["files"][rel] = {"status": "missing"}
            continue
        entry = {"status": "ok", "errors": []}
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            obj = model.model_validate(data)
            if rel == "lecture.json":
                lecture = obj
            for where, r in iter_refs(data):
                err = check_ref(r, ids, n_ext)
                if err:
                    entry["errors"].append(f"{where}: {err}")
            if rel.startswith("chunks/") and data.get("chunk_id") not in ids["C"]:
                entry["errors"].append(f"chunk_id {data.get('chunk_id')} is not a known chunk")
        except json.JSONDecodeError as e:
            entry["errors"].append(f"invalid JSON: {e}")
        except ValidationError as e:
            entry["errors"].extend(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:25])
        if entry["errors"]:
            entry["status"] = "invalid"
            report["errors"] += len(entry["errors"])
        report["files"][rel] = entry
    vp = adir / "visuals.json"
    if vp.exists():
        entry = {"status": "ok", "errors": []}
        try:
            notes = [VisualNote.model_validate(v) for v in json.loads(vp.read_text())]
            for n in notes:
                if n.id not in ids["V"] and n.id not in ids["D"]:
                    entry["errors"].append(f"visual note for unknown id {n.id}")
        except (ValidationError, json.JSONDecodeError, TypeError) as e:
            entry["errors"].append(str(e)[:500])
        if entry["errors"]:
            entry["status"] = "invalid"; report["errors"] += len(entry["errors"])
        report["files"]["visuals.json"] = entry
    else:
        report["files"]["visuals.json"] = {"status": "missing"}
    report["valid"] = report["errors"] == 0
    return report
