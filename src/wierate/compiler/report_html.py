"""Multi-page Wierate studio report generator (`report*.html`).

Visual identity: crisp light-grey canvas (#F4F4F5), pure white surfaces (#FFFFFF),
jet-black typography & masthead accents (#09090B), subtle neutral hairlines (#E4E4E7),
and sparing signature yellow (#FACC15 / #EAB308).

Splits output across 4 spacious, clean, cross-linked static HTML pages (zero CDNs,
zero JS frameworks, works offline over `file://`, strict `html.escape` XSS safety):
  - `report.html`              Overview & executive summary
  - `report_shots.html`        Shot-by-shot visual direction gallery
  - `report_audit.html`        QC audit ledger, retries & advisories
  - `report_deliverables.html` Exports, Resolve guide & brand identity
"""

from __future__ import annotations

import html
from pathlib import Path

from wierate.models import BrandBible, RunReport

_LOGO_SVG = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<rect x="1.5" y="1.5" width="21" height="21" rx="3" fill="#09090B"/>'
    '<path d="M5.5 7.5L9 16.5L12 10L15 16.5L18.5 7.5" stroke="#FFFFFF" '
    'stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"/>'
    '<rect x="18" y="16" width="3" height="3" fill="#FACC15"/>'
    "</svg>"
)

_CSS = """
:root {
  --bg: #F4F4F5;
  --surface: #FFFFFF;
  --ink: #09090B;
  --ink-2: #27272A;
  --muted: #71717A;
  --line: #E4E4E7;
  --line-strong: #D4D4D8;
  --yellow: #FACC15;
  --yellow-ink: #09090B;
  --pass: #111827;
  --fail: #B91C1C;
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0; width: 100%; min-height: 100%;
  background: var(--bg); color: var(--ink);
  font-family: "Segoe UI Variable Text", "Inter", "SF Pro Text", "Segoe UI", system-ui, sans-serif;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
  line-height: 1.55;
}
h1, h2, h3, .brand-name, .kpi-val, .frame-title {
  font-family: "Segoe UI Variable Display", "Inter", "SF Pro Display", system-ui, sans-serif;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.eyebrow {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase;
  color: var(--muted);
}

/* Shell: calm full-width sidebar + spacious main canvas */
.shell {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  min-height: 100vh;
  width: 100%;
}
@media (max-width: 860px) {
  .shell { grid-template-columns: 1fr; }
  .sidebar { border-right: 0; border-bottom: 1px solid var(--line); }
}

.sidebar {
  background: var(--surface);
  border-right: 1px solid var(--line);
  padding: 28px 20px;
  display: flex;
  flex-direction: column;
  gap: 28px;
}
.brand {
  display: flex; align-items: center; gap: 10px;
  text-decoration: none; color: var(--ink);
}
.brand-name {
  font-size: 14px; font-weight: 800; letter-spacing: 0.18em;
}
.brand-sub {
  font-size: 10px; color: var(--muted); letter-spacing: 0.08em; margin-top: 2px;
}
.nav { display: flex; flex-direction: column; gap: 4px; }
.nav a {
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 12px; border-radius: 4px; text-decoration: none;
  font-size: 13.5px; font-weight: 500; color: var(--ink-2);
  border-left: 3px solid transparent;
  transition: background 0.12s ease;
}
.nav a:hover { background: var(--bg); color: var(--ink); }
.nav a.active {
  background: var(--bg); color: var(--ink); font-weight: 700;
  border-left-color: var(--yellow);
}
.nav-idx { font-size: 10px; color: var(--muted); }
.side-meta {
  margin-top: auto; padding-top: 20px; border-top: 1px solid var(--line);
  font-size: 11px; color: var(--muted); line-height: 1.6;
}
.side-meta strong { color: var(--ink); }

.main {
  padding: 40px 48px 72px;
  width: 100%;
  min-width: 0;
}
@media (max-width: 860px) { .main { padding: 28px 20px 48px; } }

/* Page Header */
.page-head {
  display: flex; justify-content: space-between; align-items: flex-end;
  gap: 24px; padding-bottom: 24px; border-bottom: 1px solid var(--line-strong);
  margin-bottom: 36px; flex-wrap: wrap;
}
.page-head h1 {
  margin: 8px 0 0; font-size: 36px; font-weight: 700;
  letter-spacing: -0.03em; line-height: 1.1; color: var(--ink);
}
.page-desc { margin: 8px 0 0; font-size: 14px; color: var(--muted); }

/* Status Stamp */
.stamp {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 6px 14px; border-radius: 3px;
  font-family: ui-monospace, monospace; font-size: 11px;
  font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase;
  border: 1px solid var(--ink); background: var(--surface); color: var(--ink);
}
.stamp.solid { background: var(--ink); color: #FFFFFF; }
.stamp.warn { border-color: var(--ink); background: var(--yellow); color: var(--yellow-ink); }
.stamp.fail { border-color: var(--fail); background: #FEF2F2; color: var(--fail); }
.dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }

/* Spacious Surface Cards */
.surface {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 28px 32px;
  margin-bottom: 24px;
  box-shadow: 0 1px 2px rgba(9, 9, 11, 0.04);
}
.surface-title {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 20px; padding-bottom: 12px; border-bottom: 1px solid var(--line);
}
.surface-title h2 {
  margin: 0; font-size: 13px; font-weight: 700;
  letter-spacing: 0.1em; text-transform: uppercase; color: var(--ink);
}

/* KPI Grid */
.kpi-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 16px; margin-bottom: 24px;
}
.kpi {
  background: var(--surface); border: 1px solid var(--line);
  border-radius: 8px; padding: 22px 24px;
  box-shadow: 0 1px 2px rgba(9, 9, 11, 0.04);
}
.kpi-val {
  margin-top: 8px; font-size: 32px; font-weight: 700;
  letter-spacing: -0.025em; color: var(--ink);
}
.kpi-sub { margin-top: 4px; font-size: 12px; color: var(--muted); }
.kpi.accent { border-top: 3px solid var(--yellow); }

/* Proportional Timeline Strip */
.timeline {
  display: flex; gap: 6px; width: 100%; overflow-x: auto;
}
.tl-seg {
  flex: 1 0 130px; display: flex; flex-direction: column; gap: 6px;
  padding: 18px 18px; background: var(--bg);
  border: 1px solid var(--line); border-top: 3px solid var(--ink);
  border-radius: 4px; text-decoration: none; color: inherit;
}
.tl-seg:hover { background: var(--surface); border-color: var(--ink); }
.tl-seg.retried { border-top-color: var(--yellow); }
.tl-seg.flagged { border-top-color: var(--fail); }
.tl-top { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); }
.tl-name { font-size: 15px; font-weight: 600; color: var(--ink); }
.tl-tc { font-size: 11px; color: var(--muted); }

/* Quick Navigation Tiles on Overview */
.link-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px;
}
.nav-tile {
  display: flex; flex-direction: column; gap: 8px; padding: 24px;
  background: var(--surface); border: 1px solid var(--line); border-radius: 6px;
  text-decoration: none; color: inherit;
}
.nav-tile:hover { border-color: var(--ink); }
.nav-tile h3 { margin: 0; font-size: 17px; font-weight: 600; color: var(--ink); }
.nav-tile p { margin: 0; font-size: 13px; color: var(--muted); }
.nav-tile-foot {
  margin-top: 8px; font-size: 12px; font-weight: 600; color: var(--ink);
}

/* Spacious Shot Gallery (Page 2) */
.shot-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(430px, 1fr)); gap: 24px;
}
@media (max-width: 540px) { .shot-grid { grid-template-columns: 1fr; } }
.shot-card {
  background: var(--surface); border: 1px solid var(--line);
  border-radius: 8px; overflow: hidden; display: flex; flex-direction: column;
  box-shadow: 0 1px 3px rgba(9, 9, 11, 0.05);
}
.shot-frame {
  padding: 16px 18px; color: #FFFFFF;
  display: flex; flex-direction: column; justify-content: space-between;
  aspect-ratio: 16 / 8.2; position: relative; overflow: hidden;
  border-bottom: 1px solid var(--line);
}
.vf {
  position: absolute; width: 12px; height: 12px;
  border-color: rgba(255, 255, 255, 0.45); border-style: solid; pointer-events: none;
}
.vf-tl { top: 10px; left: 10px; border-width: 1.5px 0 0 1.5px; }
.vf-tr { top: 10px; right: 10px; border-width: 1.5px 1.5px 0 0; }
.vf-bl { bottom: 10px; left: 10px; border-width: 0 0 1.5px 1.5px; }
.vf-br { bottom: 10px; right: 10px; border-width: 0 1.5px 1.5px 0; }
.shot-frame-bar, .shot-frame-bot {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 10.5px; color: #E4E4E7; position: relative; z-index: 1;
}
.shot-tag {
  background: var(--yellow); color: var(--ink); font-weight: 800;
  padding: 2px 7px; border-radius: 3px; font-size: 10px; letter-spacing: 0.06em;
}
.shot-size-pill {
  background: rgba(9, 9, 11, 0.65); border: 1px solid rgba(255, 255, 255, 0.28);
  padding: 2px 7px; border-radius: 3px; font-size: 10px; color: #FFFFFF; font-weight: 600;
}
.shot-frame-mid { position: relative; z-index: 1; padding: 6px 4px; }
.frame-title {
  margin: 0; font-size: 23px; font-weight: 700; letter-spacing: -0.025em;
  color: #FFFFFF; text-shadow: 0 2px 14px rgba(0, 0, 0, 0.65);
}
.shot-cam { font-size: 11.5px; color: #E4E4E7; margin-top: 3px; }
/* Overview visual score chart */
.ov-chart { display: flex; flex-direction: column; gap: 12px; }
.ov-row {
  display: grid; grid-template-columns: 160px minmax(0, 1fr) 56px;
  align-items: center; gap: 14px; font-size: 13px;
}
@media (max-width: 540px) { .ov-row { grid-template-columns: 96px minmax(0, 1fr) 48px; } }
.ov-track { height: 10px; background: var(--bg); border-radius: 3px; overflow: hidden; }
.ov-fill { height: 100%; background: var(--ink); border-radius: 3px; }
.ov-fill.retried { background: var(--yellow); }
.ov-fill.flagged { background: var(--fail); }
.shot-body { padding: 24px; display: flex; flex-direction: column; gap: 18px; }
.spec-grid {
  display: grid; grid-template-columns: 1fr 1fr; gap: 14px 20px;
  padding-bottom: 16px; border-bottom: 1px solid var(--line);
}
.spec-val { font-size: 13px; color: var(--ink); margin-top: 3px; font-weight: 500; }
.prompt-box { font-size: 13.5px; color: var(--ink-2); line-height: 1.6; margin: 0; }
.score-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.sbar-top { display: flex; justify-content: space-between; font-size: 11px; color: var(--ink); }
.sbar-track { height: 5px; background: var(--bg); margin-top: 6px; border-radius: 2px; }
.sbar-fill { height: 100%; background: var(--ink); border-radius: 2px; }
.sbar-fill.low { background: var(--fail); }

/* Clean Data Tables (Page 3 & 4) */
.tbl-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
th, td {
  text-align: left; padding: 14px 16px;
  border-bottom: 1px solid var(--line); vertical-align: top;
}
th {
  font-family: ui-monospace, monospace; font-size: 10px;
  letter-spacing: 0.1em; text-transform: uppercase; color: var(--muted);
  background: var(--bg);
}
tr:last-child td { border-bottom: 0; }
.pill {
  display: inline-block; padding: 2px 9px; border-radius: 3px;
  font-family: ui-monospace, monospace; font-size: 10px; font-weight: 700;
}
.pill-pass { background: var(--ink); color: #FFFFFF; }
.pill-fail { background: #FEF2F2; color: var(--fail); border: 1px solid #FECACA; }
.pill-sel { background: var(--yellow); color: var(--ink); }
.pill-skip { background: var(--bg); color: var(--muted); }

/* Deliverables & Brand Swatches */
.file-link {
  color: var(--ink); font-weight: 600; text-decoration: none;
  border-bottom: 1px solid var(--line-strong);
}
.file-link:hover { border-bottom-color: var(--ink); }
.swatch-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px;
}
.swatch-card { border: 1px solid var(--line); border-radius: 5px; overflow: hidden; }
.swatch-color { height: 64px; }
.swatch-info { padding: 10px 12px; font-size: 12px; background: var(--surface); }
.steps { margin: 0; padding-left: 20px; color: var(--ink-2); font-size: 14px; }
.steps li { margin-bottom: 8px; }
.adv-item {
  padding: 12px 16px; border-left: 3px solid var(--yellow);
  background: var(--bg); margin-bottom: 10px; font-size: 13.5px;
}
.adv-ok { font-size: 13.5px; color: var(--ink-2); }
.doc-foot {
  margin-top: 40px; padding-top: 18px; border-top: 1px solid var(--line);
  display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px;
  font-size: 11px; color: var(--muted);
}
"""


def _format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _status_stamp(report: RunReport) -> str:
    if report.status == "completed":
        return '<span class="stamp solid">COMPLETED</span>'
    if report.status == "partial":
        return '<span class="stamp warn">PARTIAL &middot; REVIEW</span>'
    return '<span class="stamp fail">BUDGET HALTED</span>'


def _score_bar(label: str, value: float) -> str:
    pct = max(0, min(100, round(value * 100)))
    cls = "sbar-fill" if value >= 0.75 else "sbar-fill low"
    return (
        '<div class="sbar">'
        f'<div class="sbar-top"><span class="eyebrow">{html.escape(label)}</span>'
        f'<span class="mono">{value:.2f}</span></div>'
        f'<div class="sbar-track"><div class="{cls}" style="width:{pct}%;"></div></div>'
        "</div>"
    )


def _page_shell(
    report: RunReport,
    *,
    active: str,
    title: str,
    eyebrow: str,
    description: str,
    body_html: str,
    names: dict[str, str],
) -> str:
    nav_items = [
        ("overview", "01", "Overview", names["overview"]),
        ("shots", "02", "Shots & Direction", names["shots"]),
        ("audit", "03", "QC Audit & Logs", names["audit"]),
        ("deliverables", "04", "Deliverables & Brand", names["deliverables"]),
    ]
    nav_html = "".join(
        f'<a href="{html.escape(href)}" class="{"active" if key == active else ""}">'
        f'<span>{html.escape(label)}</span><span class="nav-idx mono">{idx}</span></a>'
        for key, idx, label, href in nav_items
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>WIERATE &mdash; {html.escape(title)} &middot; {html.escape(report.project_name)}</title>
  <style>{_CSS}</style>
</head>
<body>
  <div class="shell">
    <aside class="sidebar">
      <a class="brand" href="{html.escape(names["overview"])}">
        {_LOGO_SVG}
        <div>
          <div class="brand-name">WIERATE</div>
          <div class="brand-sub mono">QC REPORT &middot; v0.5.0</div>
        </div>
      </a>
      <nav class="nav" aria-label="Report pages">{nav_html}</nav>
      <div class="side-meta mono">
        <div><strong>{html.escape(report.project_name)}</strong></div>
        <div>DIR: {html.escape(report.director_provider)}</div>
        <div>CLIP: {html.escape(report.clip_provider)}</div>
        <div>CRITIC: {html.escape(report.critic_provider)}</div>
        <div style="margin-top:10px;">Wierate Systems &middot; MIT</div>
      </div>
    </aside>
    <main class="main">
      <header class="page-head">
        <div>
          <div class="eyebrow">{html.escape(eyebrow)}</div>
          <h1>{html.escape(title)}</h1>
          <p class="page-desc">{html.escape(description)}</p>
        </div>
        {_status_stamp(report)}
      </header>
      {body_html}
      <footer class="doc-foot mono">
        <span>WIERATE &mdash; QUALITY-GATED AI VIDEO DIRECTOR</span>
        <span>OFFLINE STATIC REPORT &middot; HTML-ESCAPED &middot; ZERO EXTERNAL CDNS</span>
      </footer>
    </main>
  </div>
</body>
</html>
"""


def _render_overview(report: RunReport, names: dict[str, str]) -> str:
    pass_rate = round((report.passed_shots / report.total_shots) * 100) if report.total_shots else 0
    total_dur = max(0.001, report.duration_seconds)
    segs: list[str] = []
    ov_rows: list[str] = []
    cursor = 0.0
    for ex in report.executions:
        width_grow = max(1.0, (ex.shot.duration_seconds / total_dur) * 10.0)
        retried = len(ex.attempts) > 1
        cls = (
            "tl-seg flagged"
            if ex.flagged_for_review
            else ("tl-seg retried" if retried else "tl-seg")
        )
        fill_cls = (
            "ov-fill flagged"
            if ex.flagged_for_review
            else ("ov-fill retried" if retried else "ov-fill")
        )
        sym = "REVIEW" if ex.flagged_for_review else ("RETRIED" if retried else "PASS")
        score = ex.selected.critic.overall_score
        pct = max(2, min(100, round(score * 100)))
        segs.append(
            f'<a class="{cls}" href="{html.escape(names["shots"])}#{html.escape(ex.shot.shot_id)}" '
            f'style="flex-grow:{width_grow:.2f};">'
            f'<span class="tl-top mono"><span>{html.escape(ex.shot.shot_id)}</span>'
            f"<span>{sym}</span></span>"
            f'<span class="tl-name">{html.escape(ex.shot.title)}</span>'
            f'<span class="tl-tc mono">{_format_mmss(cursor)} &rarr; '
            f"{_format_mmss(cursor + ex.shot.duration_seconds)}</span>"
            f"</a>"
        )
        ov_rows.append(
            f'<div class="ov-row">'
            f'<span><strong class="mono">{html.escape(ex.shot.shot_id)}</strong> '
            f"{html.escape(ex.shot.title)}</span>"
            f'<div class="ov-track"><div class="{fill_cls}" style="width:{pct}%;"></div></div>'
            f'<span class="mono" style="text-align:right;font-weight:600;">{score:.2f}</span>'
            f"</div>"
        )
        cursor += ex.shot.duration_seconds

    body = f"""
    <section class="kpi-grid">
      <div class="kpi accent">
        <div class="eyebrow">Pass Rate</div>
        <div class="kpi-val mono">{pass_rate}%</div>
        <div class="kpi-sub">{report.passed_shots} of {report.total_shots} shots approved</div>
      </div>
      <div class="kpi">
        <div class="eyebrow">Total Takes</div>
        <div class="kpi-val mono">{report.total_attempts}</div>
        <div class="kpi-sub">Including automated retries</div>
      </div>
      <div class="kpi">
        <div class="eyebrow">Runtime</div>
        <div class="kpi-val mono">{report.duration_seconds:.1f}s</div>
        <div class="kpi-sub">Target timeline length</div>
      </div>
      <div class="kpi">
        <div class="eyebrow">Compute Cost</div>
        <div class="kpi-val mono">${report.total_cost_usd:.4f}</div>
        <div class="kpi-sub">Director + clip + critic</div>
      </div>
      <div class="kpi">
        <div class="eyebrow">Wall Time</div>
        <div class="kpi-val mono">{report.elapsed_ms:.0f}ms</div>
        <div class="kpi-sub">End-to-end build time</div>
      </div>
    </section>

    <section class="surface">
      <div class="surface-title">
        <h2>Sequence Overview</h2>
        <span class="eyebrow">00:00 &rarr; {_format_mmss(report.duration_seconds)}</span>
      </div>
      <div class="timeline">{"".join(segs)}</div>
    </section>

    <section class="surface">
      <div class="surface-title">
        <h2>Shot Quality Scores</h2>
        <span class="eyebrow">
          FIRST PASS &middot; RETRIED &middot; FLAGGED
        </span>
      </div>
      <div class="ov-chart">{"".join(ov_rows)}</div>
    </section>

    <section class="link-grid">
      <a class="nav-tile" href="{html.escape(names["shots"])}">
        <span class="eyebrow">PAGE 02</span>
        <h3>Shots &amp; Direction</h3>
        <p>Inspect framing, lighting, camera moves, prompts, and visual QC scores.</p>
        <span class="nav-tile-foot mono">Open gallery &rarr;</span>
      </a>
      <a class="nav-tile" href="{html.escape(names["audit"])}">
        <span class="eyebrow">PAGE 03</span>
        <h3>QC Audit &amp; Logs</h3>
        <p>Full attempt-by-attempt history, critic feedback, latencies, and advisories.</p>
        <span class="nav-tile-foot mono">Open audit ledger &rarr;</span>
      </a>
      <a class="nav-tile" href="{html.escape(names["deliverables"])}">
        <span class="eyebrow">PAGE 04</span>
        <h3>Deliverables &amp; Brand</h3>
        <p>Download FCPXML, EDL markers, SRT captions, and DaVinci Resolve guide.</p>
        <span class="nav-tile-foot mono">Open exports &rarr;</span>
      </a>
    </section>
    """
    return _page_shell(
        report,
        active="overview",
        title=report.project_name,
        eyebrow="01 / Executive Summary",
        description="Quality status, timeline sequence, and navigation across all run pages.",
        body_html=body,
        names=names,
    )


def _render_shots(
    report: RunReport,
    names: dict[str, str],
    brand_bible: BrandBible | None = None,
) -> str:
    primary_hex = html.escape(brand_bible.primary_color if brand_bible else "#0F172A")
    accent_hex = html.escape(brand_bible.accent_color if brand_bible else "#FACC15")
    cards: list[str] = []
    cursor = 0.0
    for ex in report.executions:
        shot = ex.shot
        sel = ex.selected
        t_start = _format_mmss(cursor)
        t_end = _format_mmss(cursor + shot.duration_seconds)
        cursor += shot.duration_seconds
        state_pill = (
            '<span class="pill pill-fail">REVIEW</span>'
            if ex.flagged_for_review
            else '<span class="pill pill-pass">APPROVED</span>'
        )
        cards.append(
            f'<article class="shot-card" id="{html.escape(shot.shot_id)}">'
            f'<div class="shot-frame" style="background:'
            f"radial-gradient(circle at 84% 22%, {accent_hex}48 0%, transparent 55%), "
            f'linear-gradient(135deg, {primary_hex} 0%, #09090B 100%);">'
            '<span class="vf vf-tl"></span><span class="vf vf-tr"></span>'
            '<span class="vf vf-bl"></span><span class="vf vf-br"></span>'
            f'<div class="shot-frame-bar mono">'
            f'<span class="shot-tag">{html.escape(shot.shot_id)}</span>'
            f'<span class="shot-size-pill">{html.escape(shot.shot_size or "MS")} '
            f"&middot; {html.escape(shot.transition_in.upper())}</span>"
            f"</div>"
            f'<div class="shot-frame-mid">'
            f'<h3 class="frame-title">{html.escape(shot.title)}</h3>'
            f'<div class="shot-cam mono">{html.escape(shot.camera_direction)}</div>'
            f"</div>"
            f'<div class="shot-frame-bot mono">'
            f"<span>{t_start} &rarr; {t_end} ({shot.duration_seconds:.1f}s)</span>"
            f"<span>{html.escape(shot.visual_anchor_ref or 'SEED')}</span>"
            f"</div>"
            f"</div>"
            f'<div class="shot-body">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'<span class="eyebrow">{len(ex.attempts)} TAKE(S) EXECUTED</span>'
            f"{state_pill}</div>"
            f'<div class="spec-grid">'
            f'<div><div class="eyebrow">Lighting</div>'
            f'<div class="spec-val">{html.escape(shot.lighting_mood or "Standard")}</div></div>'
            f'<div><div class="eyebrow">Pacing</div>'
            f'<div class="spec-val">{html.escape(shot.pacing_note or "Standard cut")}</div></div>'
            f'<div><div class="eyebrow">Anchor Ref</div>'
            f'<div class="spec-val mono">{html.escape(shot.visual_anchor_ref or "seed")}</div>'
            f"</div>"
            f'<div><div class="eyebrow">Takes Run</div>'
            f'<div class="spec-val mono">{len(ex.attempts)} take(s)</div></div>'
            f"</div>"
            f'<p class="prompt-box">{html.escape(sel.asset.prompt_used)}</p>'
            f'<div class="score-grid">'
            f"{_score_bar('Match', sel.critic.match)}"
            f"{_score_bar('Visual', sel.critic.visual_quality)}"
            f"{_score_bar('Continuity', sel.critic.continuity)}"
            f"</div>"
            f"</div>"
            f"</article>"
        )
    body = f'<section class="shot-grid">{"".join(cards)}</section>'
    return _page_shell(
        report,
        active="shots",
        title="Shots & Direction",
        eyebrow="02 / Visual Storyboard",
        description="Cinematography specs, direction prompts, and critic scores per shot.",
        body_html=body,
        names=names,
    )


def _render_audit(report: RunReport, names: dict[str, str]) -> str:
    rows: list[str] = []
    for ex in report.executions:
        for att in ex.attempts:
            is_sel = att.attempt == ex.selected_attempt
            gate_pill = (
                '<span class="pill pill-pass">PASS</span>'
                if att.critic.passed
                else '<span class="pill pill-fail">FAIL</span>'
            )
            disp_pill = (
                '<span class="pill pill-sel">SELECTED</span>'
                if is_sel
                else '<span class="pill pill-skip">DISCARDED</span>'
            )
            rows.append(
                "<tr>"
                f'<td class="mono"><strong>{html.escape(ex.shot.shot_id)}</strong></td>'
                f'<td class="mono">#{att.attempt}</td>'
                f"<td>{gate_pill}</td>"
                f'<td class="mono">{att.critic.overall_score:.3f}</td>'
                f'<td class="mono">${att.asset.cost_usd + att.critic_cost_usd:.4f}</td>'
                f'<td class="mono">{att.latency_ms:.1f} ms</td>'
                f"<td>{disp_pill}</td>"
                f"<td>{html.escape(att.critic.feedback)}</td>"
                "</tr>"
            )
    advisories = (
        "".join(f'<div class="adv-item">{html.escape(w)}</div>' for w in report.warnings)
        or '<div class="adv-ok">No runtime warnings or budget escalations recorded.</div>'
    )
    body = f"""
    <section class="surface">
      <div class="surface-title">
        <h2>Attempt-by-Attempt Audit Ledger</h2>
        <span class="eyebrow">{report.total_attempts} TOTAL TAKE(S)</span>
      </div>
      <div class="tbl-wrap">
        <table>
          <thead>
            <tr>
              <th>Shot</th><th>Take</th><th>Gate</th><th>Score</th>
              <th>Cost</th><th>Latency</th><th>Disposition</th><th>Critic Feedback</th>
            </tr>
          </thead>
          <tbody>{"".join(rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="surface">
      <div class="surface-title">
        <h2>Runtime Advisories</h2>
        <span class="eyebrow">{len(report.warnings)} ITEM(S)</span>
      </div>
      {advisories}
    </section>
    """
    return _page_shell(
        report,
        active="audit",
        title="QC Audit & Logs",
        eyebrow="03 / Engineering Ledger",
        description="Complete retry trail, per-take scoring, compute cost, and runtime warnings.",
        body_html=body,
        names=names,
    )


def _render_deliverables(
    report: RunReport,
    names: dict[str, str],
    brand_bible: BrandBible | None,
) -> str:
    descriptions = {
        "storyboard": "Typed continuity shot list JSON",
        "fcpxml": "DaVinci Resolve Free timeline blueprint",
        "otio": "OpenTimelineIO (Timeline.1) studio sidecar",
        "markers_edl": "Resolve ruler markers (Edit Index -> Markers)",
        "captions_srt": "Timed SubRip subtitles for Resolve / social",
        "preview_mp4": "Rough-cut H.264 MP4 preview",
        "trace": "Append-only timestamped JSONL audit log",
        "report": "Machine-readable run summary JSON",
        "report_html": "This multi-page report entry point",
    }
    artifact_rows = "".join(
        "<tr>"
        f'<td class="mono">{html.escape(k.upper())}</td>'
        f'<td><a class="file-link mono" href="{html.escape(Path(v).name)}">'
        f"{html.escape(Path(v).name)}</a></td>"
        f'<td style="color:#52525B;">{html.escape(descriptions.get(k, "Pipeline artifact"))}</td>'
        "</tr>"
        for k, v in report.artifacts.items()
    )
    brand_section = ""
    if brand_bible is not None:
        swatches = [
            ("Primary Color", brand_bible.primary_color),
            ("Accent Color", brand_bible.accent_color),
        ]
        swatch_html = "".join(
            f'<div class="swatch-card">'
            f'<div class="swatch-color" style="background:{html.escape(code)};'
            f'border-bottom:1px solid #E4E4E7;"></div>'
            f'<div class="swatch-info"><strong>{html.escape(label)}</strong>'
            f'<div class="mono" style="color:#71717A;">{html.escape(code)}</div></div>'
            f"</div>"
            for label, code in swatches
        )
        brand_section = f"""
    <section class="surface">
      <div class="surface-title">
        <h2>Project Brand Direction</h2>
        <span class="eyebrow">{html.escape(report.project_name)}</span>
      </div>
      <div class="swatch-grid">{swatch_html}</div>
      <p style="margin:20px 0 0;font-size:13.5px;color:#27272A;">
        <strong>Visual Style:</strong> {html.escape(brand_bible.visual_style)}<br/>
        <strong>Tone:</strong> {html.escape(brand_bible.tone)}<br/>
        <strong>Audio Direction:</strong> {html.escape(brand_bible.audio_direction)}
      </p>
    </section>
    """
    body = f"""
    <section class="surface">
      <div class="surface-title">
        <h2>Generated Deliverables</h2>
        <span class="eyebrow">{len(report.artifacts)} ARTIFACT(S)</span>
      </div>
      <div class="tbl-wrap">
        <table>
          <thead><tr><th>Type</th><th>File</th><th>Purpose</th></tr></thead>
          <tbody>{artifact_rows}</tbody>
        </table>
      </div>
    </section>

    <section class="surface">
      <div class="surface-title">
        <h2>Open in DaVinci Resolve Free</h2>
        <span class="eyebrow">NO STUDIO LICENSE REQUIRED</span>
      </div>
      <ol class="steps">
        <li>Open <strong>DaVinci Resolve Free</strong> and create or open a project.</li>
        <li>Choose <strong>File &rarr; Import &rarr; Timeline...</strong> and select
            <code class="mono">timeline.fcpxml</code>.</li>
        <li>Right-click the imported timeline in the Media Pool &rarr;
            <strong>Timelines &rarr; Import &rarr; Timeline Markers from EDL...</strong>
            and pick <code class="mono">markers.edl</code>.</li>
        <li>Optionally drag <code class="mono">captions.srt</code> onto the timeline for
            timed subtitles.</li>
      </ol>
    </section>
    {brand_section}
    """
    return _page_shell(
        report,
        active="deliverables",
        title="Deliverables & Brand",
        eyebrow="04 / Exports & Identity",
        description="Output artifact index, Resolve Free import instructions, and color tokens.",
        body_html=body,
        names=names,
    )


def build_report_pages(
    report: RunReport,
    *,
    brand_bible: BrandBible | None = None,
    base_name: str = "report",
) -> dict[str, str]:
    """Generate all 4 cross-linked HTML pages keyed by filename."""
    names = {
        "overview": f"{base_name}.html",
        "shots": f"{base_name}_shots.html",
        "audit": f"{base_name}_audit.html",
        "deliverables": f"{base_name}_deliverables.html",
    }
    return {
        names["overview"]: _render_overview(report, names),
        names["shots"]: _render_shots(report, names, brand_bible),
        names["audit"]: _render_audit(report, names),
        names["deliverables"]: _render_deliverables(report, names, brand_bible),
    }


def build_report_html(
    report: RunReport,
    *,
    brand_bible: BrandBible | None = None,
) -> str:
    """Return the main overview page HTML (`report.html`)."""
    return build_report_pages(report, brand_bible=brand_bible)["report.html"]


def write_report_html(
    report: RunReport,
    output_path: Path,
    *,
    brand_bible: BrandBible | None = None,
) -> Path:
    """Write all 4 linked report pages alongside `output_path` and return overview path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pages = build_report_pages(report, brand_bible=brand_bible, base_name=output_path.stem)
    for filename, content in pages.items():
        (output_path.parent / filename).write_text(content, encoding="utf-8")
    return output_path
