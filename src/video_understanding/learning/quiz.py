"""Self-contained offline HTML quiz (no server, no external requests)."""
from __future__ import annotations
import html, json
from ..output.refs import RefIndex

TEMPLATE = r"""<!DOCTYPE html>
<html lang="__LANG__" dir="__DIR__"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__ — Quiz</title>
<style>
:root{--ink:#1d2b2a;--mut:#5f6f6d;--acc:#0e6e6a;--acc2:#b7791f;--ok:#1f8a4c;--bad:#c0392b;--bg:#f6f8f7;--card:#fff;--line:#dfe6e4}
*{box-sizing:border-box}body{margin:0;font-family:"IBM Plex Sans Arabic","Noto Sans Arabic","Segoe UI",Tahoma,system-ui,sans-serif;background:var(--bg);color:var(--ink);line-height:1.6}
header{background:var(--acc);color:#fff;padding:14px 20px;display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between}
header h1{font-size:18px;margin:0}.pill{background:rgba(255,255,255,.15);padding:4px 10px;border-radius:99px;font-size:13px}
main{max-width:860px;margin:18px auto;padding:0 14px}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;align-items:center}
select,button{font:inherit;border:1px solid var(--line);background:#fff;border-radius:8px;padding:6px 12px;cursor:pointer}
button.primary{background:var(--acc);color:#fff;border-color:var(--acc)}button:disabled{opacity:.45;cursor:default}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;box-shadow:0 2px 6px rgba(0,0,0,.04)}
.meta{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}.tag{font-size:12px;padding:2px 8px;border-radius:6px;background:#e3f2f0;color:var(--acc)}
.tag.hard{background:#fdecea;color:var(--bad)}.tag.medium{background:#fff4e0;color:var(--acc2)}
.stem{font-size:17px;font-weight:600;margin:6px 0 14px;white-space:pre-wrap}
.opt{display:block;width:100%;text-align:start;margin:7px 0;padding:10px 14px;border-radius:10px;border:1.5px solid var(--line);background:#fff}
.opt:hover{border-color:var(--acc)}.opt.sel{border-color:var(--acc);background:#eef7f6}
.opt.right{border-color:var(--ok);background:#e9f7ef}.opt.wrong{border-color:var(--bad);background:#fdecea}
textarea{width:100%;min-height:90px;font:inherit;border:1px solid var(--line);border-radius:10px;padding:10px}
.fb{margin-top:14px;padding:12px 14px;border-radius:10px;background:#f3f6f5;border-inline-start:4px solid var(--acc)}
.fb .src{color:var(--mut);font-size:13px;margin-top:6px}.fb ul{margin:6px 0;padding-inline-start:20px}
.nav{display:flex;justify-content:space-between;margin-top:14px;gap:8px}
.dots{display:flex;flex-wrap:wrap;gap:4px;margin:12px 0}.dot{width:26px;height:26px;border-radius:6px;border:1px solid var(--line);background:#fff;font-size:11px;padding:0}
.dot.cur{outline:2px solid var(--acc)}.dot.ok{background:#c9ecd7}.dot.no{background:#f6c9c4}.dot.ans{background:#e3f2f0}
.result{text-align:center}.big{font-size:44px;font-weight:700;color:var(--acc)}
[dir=auto]{unicode-bidi:plaintext}
</style></head><body>
<header><h1 dir="auto">__TITLE__</h1><div><span class="pill" id="prog"></span> <span class="pill" id="score"></span></div></header>
<main>
<div class="bar">
 <label>Mode <select id="mode"><option value="practice">Practice (instant feedback)</option><option value="exam">Exam (feedback at end)</option></select></label>
 <select id="ftype"><option value="">All types</option></select>
 <select id="fdiff"><option value="">All levels</option><option>easy</option><option>medium</option><option>hard</option></select>
 <button id="shuffle">Shuffle</button><button id="restart">Restart</button>
</div>
<div class="dots" id="dots"></div>
<div id="view"></div>
</main>
<script>
const ALL = __DATA__;
const L = "ABCDEFG";
let Q = [], i = 0, ans = {}, revealed = {}, finished = false, reviewWrong = false;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const auto = ["mcq","tf"];
function build(){
  const t = $("#ftype").value, d = $("#fdiff").value;
  Q = ALL.filter(q => (!t || q.type === t) && (!d || q.difficulty === d));
  i = 0; ans = {}; revealed = {}; finished = false; reviewWrong = false; render();
}
function correct(q){ return auto.includes(q.type) ? ans[q.id] === q.answer : null; }
function render(){
  const exam = $("#mode").value === "exam";
  const done = Q.filter(q => auto.includes(q.type) && ans[q.id] !== undefined && (revealed[q.id] || finished));
  const ok = done.filter(q => correct(q)).length;
  $("#prog").textContent = Q.length ? `${i+1} / ${Q.length}` : "0";
  $("#score").textContent = `Score ${ok}/${done.length}`;
  $("#dots").innerHTML = Q.map((q,k) => {
    let c = "dot" + (k===i ? " cur":"");
    if (ans[q.id] !== undefined) c += (revealed[q.id]||finished) && auto.includes(q.type) ? (correct(q)?" ok":" no") : " ans";
    return `<button class="${c}" onclick="go(${k})">${k+1}</button>`; }).join("");
  if (!Q.length){ $("#view").innerHTML = `<div class="card">No questions match the filter.</div>`; return; }
  if (finished && i === -1){ return result(); }
  const q = Q[i], show = revealed[q.id] || finished;
  let h = `<div class="card"><div class="meta"><span class="tag">${esc(q.type.toUpperCase())}</span><span class="tag ${q.difficulty}">${q.difficulty}</span>${q.section?`<span class="tag">§ ${esc(q.section)}</span>`:""}</div>
  <div class="stem" dir="auto">${esc(q.stem)}</div>`;
  const opts = q.type === "tf" ? ["True","False"] : q.options;
  if (opts && opts.length){
    opts.forEach((o,k) => {
      const key = q.type === "tf" ? o : L[k];
      let c = "opt"; if (ans[q.id] === key) c += " sel";
      if (show && auto.includes(q.type)){ if (key === q.answer) c += " right"; else if (ans[q.id] === key) c += " wrong"; }
      h += `<button class="${c}" dir="auto" onclick="pick('${key}')" ${show?"disabled":""}>${q.type==="tf"?"":`<b>${key}.</b> `}${esc(o)}</button>`;
    });
  } else {
    h += `<textarea dir="auto" placeholder="Write your answer, then reveal the model answer" oninput="ans['${q.id}']=this.value">${esc(ans[q.id]||"")}</textarea>`;
    if (!show) h += `<button onclick="reveal()">Show model answer</button>`;
  }
  if (show){
    h += `<div class="fb" dir="auto"><b>${auto.includes(q.type)?(correct(q)?"✔ Correct":"✘ Answer: "+esc(q.answer)):"Model answer:"}</b>
      ${auto.includes(q.type)?"":`<div>${esc(q.answer)}</div>`}<div>${esc(q.explanation)}</div>`;
    const dk = Object.keys(q.distractors||{});
    if (dk.length) h += `<ul>${dk.map(k=>`<li><b>${esc(k)}:</b> ${esc(q.distractors[k])}</li>`).join("")}</ul>`;
    h += `<div class="src">Source: ${esc(q.source)}</div></div>`;
  }
  h += `<div class="nav"><button onclick="step(-1)" ${i===0?"disabled":""}>‹ Prev</button>`;
  h += exam && !finished ? `<button class="primary" onclick="finish()">Finish exam</button>` : (finished?`<button onclick="i=-1;render()">Results</button>`:"");
  h += `<button class="primary" onclick="step(1)">${i===Q.length-1?"Done":"Next ›"}</button></div></div>`;
  $("#view").innerHTML = h;
}
function result(){
  const auto_q = Q.filter(q => auto.includes(q.type)), ok = auto_q.filter(q => correct(q)).length;
  const wrong = auto_q.filter(q => !correct(q));
  const pct = auto_q.length ? Math.round(100*ok/auto_q.length) : 0;
  $("#view").innerHTML = `<div class="card result"><div class="big">${pct}%</div><p>${ok} / ${auto_q.length} auto-graded questions correct.
   ${Q.length-auto_q.length ? `${Q.length-auto_q.length} open questions: compare with the model answers.`:""}</p>
   ${wrong.length?`<button class="primary" onclick="onlyWrong()">Review ${wrong.length} incorrect</button>`:""} <button onclick="build()">Retake</button></div>`;
}
function pick(k){ const q = Q[i]; if (revealed[q.id]||finished) return; ans[q.id] = k; if ($("#mode").value === "practice") revealed[q.id] = true; render(); }
function reveal(){ revealed[Q[i].id] = true; render(); }
function step(d){ const n = i + d; if (n >= Q.length){ if ($("#mode").value==="exam" && !finished) return finish(); finished = true; i = -1; return render(); } if (n >= 0){ i = n; render(); } }
function go(k){ i = k; render(); }
function finish(){ finished = true; i = -1; render(); }
function onlyWrong(){ const w = Q.filter(q => auto.includes(q.type) && !correct(q)); Q = w; i = 0; render(); }
$("#shuffle").onclick = () => { for (let k = Q.length-1; k > 0; k--){ const j = Math.floor(Math.random()*(k+1)); [Q[k],Q[j]]=[Q[j],Q[k]]; } i = 0; render(); };
$("#restart").onclick = build; $("#mode").onchange = build; $("#ftype").onchange = build; $("#fdiff").onchange = build;
[...new Set(ALL.map(q=>q.type))].forEach(t => $("#ftype").insertAdjacentHTML("beforeend", `<option value="${t}">${t}</option>`));
build();
</script></body></html>"""


def build_quiz(proj, out_path) -> str | None:
    qb = proj.read_json("analysis", "questions.json")
    if not qb:
        return None
    ri = RefIndex(proj)
    lec = proj.read_json("analysis", "lecture.json") or {}
    data = [{**q, "source": ri.labels(q["refs"])} for q in qb["questions"]]
    lang = lec.get("language", "en")
    page = (TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__TITLE__", html.escape(lec.get("title") or proj.meta("title") or "Lecture quiz"))
            .replace("__LANG__", lang).replace("__DIR__", "rtl" if lang.startswith("ar") else "ltr"))
    out_path.write_text(page, encoding="utf-8")
    return str(out_path)
