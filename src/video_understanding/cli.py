"""vu - command line for the video-understanding skill (called by Claude, not by hand).

  vu.py init <inputs...> [--output DIR] [--name N] [--mode quick|deep|academic|custom]
                         [--domain auto|medical|programming|engineering|academic|...] [--language en|ar|...]
  vu.py run <project> [--until STAGE] [--force STAGE,...]
  vu.py status <project> [--json]
  vu.py context <project> <chunk_id>       # prior-chunk summaries + chunk text path (batching aid)
  vu.py validate <project>
  vu.py build <project> [--formats pdf,md,quiz,json] [--sections cover,toc,...] [--name NAME]
  vu.py quality <project>
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

from .storage.db import Project
from .adapters.inputs import expand_inputs, is_url
from .pipeline import Pipeline, ai_tasks, ORDER
from .config.settings import load_config


def slugify(s):
    s = re.sub(r"[^\w؀-ۿ-]+", "_", s).strip("_")
    return s[:60] or "lecture"


def cmd_init(a):
    items = expand_inputs(a.inputs)
    if not items:
        sys.exit("No usable inputs found.")
    name = a.name or (slugify(Path(items[0][0]).stem) if not is_url(items[0][0]) else slugify(items[0][0].split("=")[-1].split("/")[-1]))
    root = Path(a.output).expanduser().resolve() / name if a.output else Path.cwd() / "video-understanding" / name
    settings = {"mode": a.mode, "domain": a.domain, "language": a.language, "name": name}
    if (root / "project.db").exists():
        p = Project(root)
        for k, v in settings.items():
            if v is not None and k != "name":
                p.set_meta(k, v)
        print(f"[vu] existing project reused: {root}")
    else:
        p = Project.create(root, settings)
        print(f"[vu] project created: {root}")
    known = {i["path"] for i in p.inputs()}
    for path, kind, role in items:
        if path not in known:
            p.add_input(path, kind, role)
            print(f"[vu]   + {kind:10s} {role:11s} {path}")
    kinds = {k for _, k, _ in items}
    if not ({"transcript"} & kinds) and ({"video", "audio"} & kinds):
        print("[vu] NOTE: no transcript supplied. Options: (a) add a NotebookLM/Gemini transcript file, "
              "(b) URL subtitles if available, (c) optional local transcription (asks before downloading models).")
    print(json.dumps({"project": str(root)}))


def cmd_run(a):
    p = Project(a.project)
    res = Pipeline(p, set(filter(None, (a.force or "").split(",")))).run(a.until)
    print(json.dumps(res))


def cmd_status(a):
    p = Project(a.project)
    st = {s["name"]: s for s in p.stages()}
    out = {"project": str(p.root), "meta": p.all_meta(),
           "inputs": [{k: i[k] for k in ("path", "kind", "role")} for i in p.inputs()],
           "stages": {n: (st[n]["status"] + (f" - {st[n]['note'][:160]}" if st[n]["note"] else "")) if n in st else "pending/skipped" for n in ORDER},
           "ai_tasks": ai_tasks(p), "outputs": sorted(x.name for x in p.path("outputs").iterdir()) if p.path("outputs").exists() else []}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1)); return
    print(f"Project: {out['project']}")
    print("Meta:", {k: v for k, v in out["meta"].items() if k in ("mode", "domain", "language", "title", "domain_hint", "ocr_status")})
    for n, s in out["stages"].items():
        print(f"  {n:11s} {s}")
    print(f"AI tasks remaining ({len(out['ai_tasks'])}):")
    for t in out["ai_tasks"][:40]:
        print("  -", json.dumps(t, ensure_ascii=False)[:300])
    if out["outputs"]:
        print("Outputs:", ", ".join(out["outputs"]))


def cmd_context(a):
    p = Project(a.project)
    chunks = p.read_json("chunks", "chunks.json") or []
    ids = [c["id"] for c in chunks]
    if a.chunk not in ids:
        sys.exit(f"unknown chunk {a.chunk}; have {ids}")
    prev = []
    for c in chunks[: ids.index(a.chunk)]:
        d = p.read_json("analysis", "chunks", f"{c['id']}.json")
        if d:
            prev.append({"chunk": c["id"], "summary": d["summary"], "topics": [t["title"] for t in d["topics"]],
                         "terms": [t["term"] for t in d.get("terms", [])]})
    c = chunks[ids.index(a.chunk)]
    print(json.dumps({"chunk": c, "read": str(p.path("chunks", f"{a.chunk}.md")), "previous": prev,
                      "domain": p.meta("domain"), "domain_hint": p.meta("domain_hint"),
                      "language": p.meta("language"), "write": str(p.path("analysis", "chunks", f"{a.chunk}.json"))},
                     ensure_ascii=False, indent=1))


def cmd_validate(a):
    from .analysis.validate import validate_project
    rep = validate_project(Project(a.project))
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    sys.exit(0 if rep["valid"] else 1)


def cmd_quality(a):
    from .output.quality import write_report
    rep = write_report(Project(a.project))
    print(rep["summary"])
    for k, v in rep["metrics"].items():
        print(f"  {k}: {v}")


def cmd_build(a):
    from .learning.exports import export_all
    from .learning.quiz import build_quiz
    from .output.quality import write_report
    from .output.pdf import build_pdf, ALL_SECTIONS
    p = Project(a.project)
    fm = set((a.formats or "pdf,md,quiz,json").split(","))
    res = {}
    write_report(p)
    if fm & {"md", "json", "csv"}:
        res["exports"] = export_all(p)
    if "quiz" in fm:
        res["quiz"] = build_quiz(p, p.path("outputs", "quiz.html"))
    if "pdf" in fm or "html" in fm:
        secs = a.sections.split(",") if a.sections else None
        bad = [s for s in (secs or []) if s not in ALL_SECTIONS]
        if bad:
            sys.exit(f"unknown sections {bad}; valid: {ALL_SECTIONS}")
        try:
            res["pdf"] = build_pdf(p, load_config()["tools"], secs, a.name or "learning_package")
        except Exception as e:
            res["pdf"] = {"error": str(e)}
    p.set_meta("last_build", res)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="vu")
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("init"); x.add_argument("inputs", nargs="+"); x.add_argument("--output"); x.add_argument("--name")
    x.add_argument("--mode", default="academic", choices=["quick", "deep", "academic", "custom"])
    x.add_argument("--domain", default="auto"); x.add_argument("--language", default=None); x.set_defaults(f=cmd_init)
    x = sp.add_parser("run"); x.add_argument("project"); x.add_argument("--until", choices=ORDER); x.add_argument("--force"); x.set_defaults(f=cmd_run)
    x = sp.add_parser("status"); x.add_argument("project"); x.add_argument("--json", action="store_true"); x.set_defaults(f=cmd_status)
    x = sp.add_parser("context"); x.add_argument("project"); x.add_argument("chunk"); x.set_defaults(f=cmd_context)
    x = sp.add_parser("validate"); x.add_argument("project"); x.set_defaults(f=cmd_validate)
    x = sp.add_parser("quality"); x.add_argument("project"); x.set_defaults(f=cmd_quality)
    x = sp.add_parser("build"); x.add_argument("project"); x.add_argument("--formats"); x.add_argument("--sections"); x.add_argument("--name"); x.set_defaults(f=cmd_build)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
