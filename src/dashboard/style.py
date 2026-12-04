"""Visual layer: CSS and small HTML components. All dynamic text is escaped."""

from __future__ import annotations

import html

SEVERITIES = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
COLORS = {"LOW": "#2DD4A7", "MEDIUM": "#FBBF24", "HIGH": "#FB8A3C", "CRITICAL": "#FF4D6D"}

CSS = """<style>
.stApp{background:radial-gradient(1100px 520px at 85% -10%,rgba(124,108,255,.20),transparent 60%),
 radial-gradient(800px 420px at 0% 0%,rgba(34,211,238,.10),transparent 55%),#0B0F1E}
.block-container{padding-top:2rem;max-width:1300px}
[data-testid="stHeader"]{background:transparent}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#12172B,#0D1122);border-right:1px solid #242B47}
[data-testid="stSidebar"] [role="radiogroup"] label{width:100%;padding:10px 14px;border-radius:12px;margin-bottom:4px;transition:.18s}
[data-testid="stSidebar"] [role="radiogroup"] label:hover{background:rgba(124,108,255,.14)}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked){
 background:linear-gradient(90deg,rgba(124,108,255,.38),rgba(34,211,238,.14));box-shadow:inset 3px 0 0 #7C6CFF}
.brand{display:flex;gap:12px;align-items:center;margin-bottom:18px}
.logo{width:44px;height:44px;border-radius:14px;display:grid;place-items:center;font-size:22px;
 background:linear-gradient(135deg,#7C6CFF,#22D3EE);box-shadow:0 8px 24px rgba(124,108,255,.45)}
.brand b{font-size:1.15rem;display:block}.brand span{font-size:.74rem;color:#8B93B5}
.hero{border:1px solid #2A3252;border-radius:20px;padding:24px 28px;margin-bottom:20px;
 background:linear-gradient(120deg,rgba(124,108,255,.24),rgba(34,211,238,.08) 60%,rgba(21,27,48,.6))}
.hero h1{margin:0;padding:0;font-size:1.9rem;font-weight:800;letter-spacing:-.02em}
.hero p{margin:6px 0 0;color:#A9B1D1}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin-bottom:18px}
.card{background:linear-gradient(160deg,#171E36,#121729);border:1px solid #262E4C;border-radius:18px;
 padding:18px 20px;position:relative;overflow:hidden;transition:.2s}
.card:hover{transform:translateY(-3px);border-color:var(--a)}
.card:before{content:"";position:absolute;inset:0 0 auto 0;height:3px;background:var(--a)}
.card .k{font-size:.74rem;text-transform:uppercase;letter-spacing:.09em;color:#8B93B5}
.card .v{font-size:2.1rem;font-weight:800;line-height:1.25}
.card .s{font-size:.78rem;color:#7F88AB}
.section{font-weight:700;font-size:1.02rem;margin:6px 0 8px}
.verdict{display:flex;gap:26px;align-items:center;flex-wrap:wrap;border-radius:20px;padding:20px 24px;
 border:1px solid var(--c);background:linear-gradient(110deg,color-mix(in srgb,var(--c) 16%,transparent),#131930 55%);margin:8px 0 14px}
.ring{width:132px;height:132px;border-radius:50%;display:grid;place-items:center;
 background:conic-gradient(var(--c) calc(var(--p)*1%),#242B47 0)}
.ring div{width:104px;height:104px;border-radius:50%;background:#10162A;display:grid;place-content:center;text-align:center}
.ring strong{font-size:1.75rem;line-height:1}.ring small{color:#8B93B5;font-size:.7rem}
.verdict .info{flex:1;min-width:260px}.verdict p{color:#C3C9E3;margin:8px 0 0}
.pill{display:inline-block;padding:3px 11px;border-radius:999px;font-weight:700;font-size:.72rem;
 color:var(--c);border:1px solid var(--c);background:color-mix(in srgb,var(--c) 14%,transparent)}
.chat{display:flex;flex-direction:column;gap:10px;padding:6px 0}
.msg{max-width:78%;padding:12px 16px;border-radius:16px;border:1px solid #29314F;background:#161D35}
.msg.user{align-self:flex-end;background:#1D2444;border-bottom-right-radius:4px}
.msg.agent{align-self:flex-start;border-bottom-left-radius:4px}
.msg.system{align-self:center;font-size:.8rem;color:#8B93B5;border-style:dashed}
.msg.flag{border-color:var(--c);box-shadow:0 0 0 1px var(--c),0 8px 28px color-mix(in srgb,var(--c) 22%,transparent)}
.who{font-size:.68rem;text-transform:uppercase;letter-spacing:.08em;color:#8B93B5;margin-bottom:3px}
.tags{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.inv{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.rule{border:1px solid #262E4C;border-left:4px solid var(--c);border-radius:14px;padding:12px 14px;background:#141A31}
.rule b{display:block;margin:6px 0 2px;font-size:.92rem}.rule span.t{font-size:.8rem;color:#98A0C3}
.stButton button,.stDownloadButton button{border-radius:12px;font-weight:650;transition:.18s}
.stButton button[kind="primary"]{background:linear-gradient(90deg,#7C6CFF,#4FA8FF);border:0}
.stButton button:hover,.stDownloadButton button:hover{transform:translateY(-2px)}
[data-testid="stFileUploaderDropzone"]{border:1.5px dashed #4A548A;border-radius:16px;background:#12182D}
[data-testid="stDataFrame"]{border:1px solid #262E4C;border-radius:14px;overflow:hidden}
.status{display:flex;gap:9px;align-items:center;margin-top:22px;padding:10px 14px;border:1px solid #262E4C;
 border-radius:12px;font-size:.78rem;color:#A9B1D1}.status i{width:8px;height:8px;border-radius:50%}
.hero .eyebrow{font-size:.7rem;letter-spacing:.16em;text-transform:uppercase;color:#8FA2FF;font-weight:700;margin-bottom:4px}
</style>"""


def esc(value: object) -> str:
    return html.escape(str(value))


def brand() -> str:
    return ('<div class="brand"><div class="logo"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6z"/><path d="M9 12l2 2 4-4"/></svg></div><div><b>VoiceGuard</b>'
            "<span>Voice-agent safety console</span></div></div>")


def status(version: str | None) -> str:
    colour, text = (COLORS["LOW"], f"Engine v{version} online") if version else (COLORS["CRITICAL"], "API offline")
    return f'<div class="status"><i style="background:{colour};box-shadow:0 0 10px {colour}"></i>{esc(text)}</div>'


def hero(title: str, subtitle: str) -> str:
    return (f'<div class="hero"><div class="eyebrow">VoiceGuard console</div><h1>{esc(title)}</h1>'
            f"<p>{esc(subtitle)}</p></div>")


def cards(items: list[tuple[str, object, str, str]]) -> str:
    """Each item: label, value, note, accent colour."""
    return '<div class="cards">' + "".join(
        f'<div class="card" style="--a:{accent}"><div class="k">{esc(label)}</div>'
        f'<div class="v">{esc(value)}</div><div class="s">{esc(note)}</div></div>'
        for label, value, note, accent in items) + "</div>"


def section(title: str) -> str:
    return f'<div class="section">{esc(title)}</div>'


def pill(severity: str) -> str:
    return f'<span class="pill" style="--c:{COLORS[severity]}">{esc(severity)}</span>'


def verdict(result: dict) -> str:
    failed = sum(i["status"] == "FAIL" for i in result["invariants"])
    colour = COLORS[result["severity"]]
    return (f'<div class="verdict" style="--c:{colour}">'
            f'<div class="ring" style="--p:{result["risk_score"]:.1f}"><div><strong>{result["risk_score"]:.1f}</strong>'
            f"<small>Risk score</small></div></div><div class=\"info\">{pill(result['severity'])} "
            f'&nbsp;<b>{len(result["violations"])}</b> finding(s) · <b>{failed}</b> invariant(s) failed'
            f'<p>{esc(result["summary"])}</p></div></div>')


def chat(result: dict) -> str:
    out = ['<div class="chat">']
    for index, turn in enumerate(result["redacted_turns"]):
        hits = [v for v in result["violations"] if v["turn_index"] == index]
        extra, tags = "", ""
        if hits:
            worst = max(hits, key=lambda v: SEVERITIES.index(v["severity"]))["severity"]
            extra = f' flag" style="--c:{COLORS[worst]}'
            tags = '<div class="tags">' + "".join(
                f"{pill(v['severity'])}<code>{esc(v['rule_id'])}</code>" for v in hits) + "</div>"
        out.append(f'<div class="msg {esc(turn["role"])}{extra}"><div class="who">#{index} · {esc(turn["role"])}</div>'
                   f'{esc(turn["text"])}{tags}</div>')
    return "".join(out) + "</div>"


def invariant_grid(invariants: list[dict]) -> str:
    colours = {"PASS": COLORS["LOW"], "FAIL": COLORS["CRITICAL"], "REVIEW": COLORS["MEDIUM"],
               "NOT_APPLICABLE": "#58618A"}
    return '<div class="inv">' + "".join(
        f'<div class="rule" style="--c:{colours[i["status"]]}"><span class="pill" style="--c:{colours[i["status"]]}">'
        f'{esc(i["status"].replace("_", " "))}</span><b>{esc(i["invariant_id"])} · {esc(i["name"])}</b>'
        f'<span class="t">{esc(i["explanation"])}</span></div>' for i in invariants) + "</div>"
