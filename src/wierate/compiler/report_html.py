"""High-contrast monochrome executive QC report dashboard (`report.html`).

Designed as an editorial broadcast/engineering QC sheet: pure black canvas,
pure white typography, hairline structural rules, tabular numerals, minimal
geometric status indicators, zero external CDNs/JS, and strict `html.escape`.
"""

from __future__ import annotations

import html
from pathlib import Path

from wierate.models import RunReport


def _status_stamp(label: str, kind: str) -> str:
    colors = {
        "pass": ("#10B981", "#ECFDF5", "#022C22"),
        "review": ("#EF4444", "#FEF2F2", "#450A0A"),
        "warn": ("#F59E0B", "#FFFBEB", "#451A03"),
        "neutral": ("#D4D4D8", "#FAFAFA", "#18181B"),
    }
    dot, fg, bg = colors.get(kind, colors["neutral"])
    return (
        f'<span class="stamp" style="background:{bg};color:{fg};'
        f'border-color:{dot};">'
        f'<span class="dot" style="background:{dot};"></span>'
        f"{html.escape(label)}</span>"
    )


def _score_bar(label: str, value: float) -> str:
    pct = max(0, min(100, round(value * 100)))
    bar_color = "#FFFFFF" if value >= 0.75 else "#EF4444"
    return (
        f'<div class="metric">'
        f'<div class="metric-row">'
        f'<span class="micro">{html.escape(label)}</span>'
        f'<span class="mono">{value:.2f}</span>'
        f"</div>"
        f'<div class="track"><div class="fill" '
        f'style="width:{pct}%;background:{bar_color};"></div></div>'
        f"</div>"
    )


def _format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def build_report_html(report: RunReport) -> str:
    """Render a `RunReport` into a high-contrast executive HTML QC sheet."""
    status_kind = (
        "pass"
        if report.status == "completed"
        else "warn"
        if report.status == "partial"
        else "review"
    )
    pass_rate = round((report.passed_shots / report.total_shots) * 100) if report.total_shots else 0

    # Proportional storyboard timeline ribbon
    total_dur = max(0.001, report.duration_seconds)
    timeline_segments: list[str] = []
    cursor = 0.0
    for ex in report.executions:
        width_pct = (ex.shot.duration_seconds / total_dur) * 100.0
        seg_color = "#EF4444" if ex.flagged_for_review else "#10B981"
        retried = len(ex.attempts) > 1
        marker = "▲" if ex.flagged_for_review else ("↻" if retried else "✓")
        timeline_segments.append(
            f'<a class="tl-seg" href="#{html.escape(ex.shot.shot_id)}" '
            f'style="width:{width_pct:.3f}%;border-top-color:{seg_color};">'
            f'<span class="tl-top">'
            f'<span class="mono">{html.escape(ex.shot.shot_id)}</span>'
            f'<span style="color:{seg_color};">{marker}</span>'
            f"</span>"
            f'<span class="tl-title">{html.escape(ex.shot.title)}</span>'
            f'<span class="tl-tc mono">{_format_mmss(cursor)} &ndash; '
            f"{_format_mmss(cursor + ex.shot.duration_seconds)}</span>"
            f"</a>"
        )
        cursor += ex.shot.duration_seconds

    # Shot-by-shot audit sections
    shot_blocks: list[str] = []
    t_cursor = 0.0
    for ex in report.executions:
        shot = ex.shot
        sel = ex.selected
        kind = "review" if ex.flagged_for_review else "pass"
        label = "NEEDS REVIEW" if ex.flagged_for_review else "APPROVED"
        t_start = _format_mmss(t_cursor)
        t_end = _format_mmss(t_cursor + shot.duration_seconds)
        t_cursor += shot.duration_seconds

        spec_items = [
            ("SHOT", shot.shot_size or "—"),
            ("CAMERA", shot.camera_direction or "—"),
            ("LIGHTING", shot.lighting_mood or "—"),
            ("TRANSITION", shot.transition_in or "cut"),
            ("ANCHOR REF", shot.visual_anchor_ref or "—"),
        ]
        spec_html = "".join(
            f'<div class="spec-cell">'
            f'<div class="micro">{html.escape(k)}</div>'
            f'<div class="spec-val">{html.escape(v)}</div>'
            f"</div>"
            for k, v in spec_items
        )

        attempt_rows: list[str] = []
        for att in ex.attempts:
            is_sel = att.attempt == ex.selected_attempt
            sel_mark = "● SELECTED" if is_sel else "○ DISCARDED"
            att_status = "PASS" if att.critic.passed else "FAIL"
            att_color = "#10B981" if att.critic.passed else "#EF4444"
            attempt_rows.append(
                f"<tr>"
                f'<td class="mono">#{att.attempt}</td>'
                f'<td class="mono" style="color:{att_color};">{att_status}</td>'
                f'<td class="mono">{att.critic.overall_score:.3f}</td>'
                f'<td class="mono">${att.asset.cost_usd + att.critic_cost_usd:.4f}</td>'
                f'<td class="mono">{att.latency_ms:.0f} ms</td>'
                f'<td class="micro">{sel_mark}</td>'
                f"<td>{html.escape(att.critic.feedback)}</td>"
                f"</tr>"
            )

        review_callout = (
            f'<div class="callout">'
            f'<span class="micro" style="color:#EF4444;">▲ ESCALATION NOTE</span>'
            f"<p>{html.escape(ex.review_note)}</p>"
            f"</div>"
            if ex.review_note
            else ""
        )
        pacing_html = (
            f'<div class="pacing"><span class="micro">PACING</span> '
            f"{html.escape(shot.pacing_note)}</div>"
            if shot.pacing_note
            else ""
        )

        shot_blocks.append(
            f"""
            <article class="shot" id="{html.escape(shot.shot_id)}">
              <div class="shot-head">
                <div class="shot-title-group">
                  <span class="shot-id mono">{html.escape(shot.shot_id)}</span>
                  <h3>{html.escape(shot.title)}</h3>
                  <span class="tc mono">{t_start} &rarr; {t_end}</span>
                </div>
                <div class="shot-actions">
                  <span class="mono muted">{len(ex.attempts)} take(s)</span>
                  {_status_stamp(label, kind)}
                </div>
              </div>

              <div class="spec-grid">{spec_html}</div>

              <div class="shot-body">
                <div class="prompt-col">
                  <div class="micro">VISUAL DIRECTION PROMPT</div>
                  <p class="prompt-text">{html.escape(sel.asset.prompt_used)}</p>
                  {pacing_html}
                  {review_callout}
                </div>
                <div class="score-col">
                  {_score_bar("MATCH", sel.critic.match)}
                  {_score_bar("VISUAL", sel.critic.visual_quality)}
                  {_score_bar("CONTINUITY", sel.critic.continuity)}
                </div>
              </div>

              <details {"open" if len(ex.attempts) > 1 or ex.flagged_for_review else ""}>
                <summary class="mono">AUDIT LOG &mdash; {len(ex.attempts)} ATTEMPT(S)</summary>
                <div class="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>TAKE</th><th>GATE</th><th>SCORE</th><th>COST</th>
                        <th>TIME</th><th>DISPOSITION</th><th>CRITIC NOTES</th>
                      </tr>
                    </thead>
                    <tbody>{"".join(attempt_rows)}</tbody>
                  </table>
                </div>
              </details>
            </article>
            """
        )

    artifact_rows = "\n".join(
        f"<tr>"
        f'<td class="mono muted">{html.escape(k.upper())}</td>'
        f'<td><a class="file-link mono" href="{html.escape(Path(v).name)}">'
        f"{html.escape(Path(v).name)} ↗</a></td>"
        f"</tr>"
        for k, v in report.artifacts.items()
    )
    warning_rows = (
        "\n".join(
            f'<div class="warn-line"><span style="color:#F59E0B;">▲</span> {html.escape(w)}</div>'
            for w in report.warnings
        )
        or '<div class="muted mono">✓ No runtime warnings or budget escalations.</div>'
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>WIERATE QC &mdash; {html.escape(report.project_name)}</title>
  <style>
    :root {{ color-scheme: dark; }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: #000000;
      color: #F4F4F5;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      -webkit-font-smoothing: antialiased;
      line-height: 1.5;
    }}
    .mono {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-variant-numeric: tabular-nums;
    }}
    .micro {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: #A1A1AA;
    }}
    .muted {{ color: #A1A1AA; }}
    .page {{ max-width: 1180px; margin: 0 auto; padding: 48px 32px 64px; }}

    /* Masthead */
    .topbar {{
      display: flex; justify-content: space-between; align-items: center;
      padding-bottom: 20px; border-bottom: 1px solid #27272A;
    }}
    .wordmark {{
      font-size: 13px; font-weight: 700; letter-spacing: 0.22em; color: #FFFFFF;
    }}
    .doc-ref {{ font-size: 12px; color: #A1A1AA; margin-left: 12px; }}
    .hero {{
      display: flex; justify-content: space-between; align-items: flex-end;
      gap: 24px; padding: 36px 0 28px; border-bottom: 1px solid #27272A;
      flex-wrap: wrap;
    }}
    h1 {{
      margin: 8px 0 0; font-size: 40px; line-height: 1.08;
      font-weight: 700; letter-spacing: -0.03em; color: #FFFFFF;
    }}
    .meta-line {{
      display: flex; flex-wrap: wrap; gap: 20px; margin-top: 14px;
      font-size: 12px; color: #D4D4D8;
    }}
    .stamp {{
      display: inline-flex; align-items: center; gap: 8px;
      padding: 5px 12px; border: 1px solid; border-radius: 3px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px; font-weight: 700; letter-spacing: 0.1em;
      white-space: nowrap;
    }}
    .dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}

    /* KPI Strip */
    .kpi-strip {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      border-bottom: 1px solid #27272A;
    }}
    .kpi {{
      padding: 24px 20px; border-right: 1px solid #1C1C1E;
    }}
    .kpi:first-child {{ padding-left: 0; }}
    .kpi:last-child {{ border-right: 0; }}
    .kpi-val {{
      margin-top: 6px; font-size: 30px; font-weight: 600;
      letter-spacing: -0.02em; color: #FFFFFF;
    }}

    /* Timeline Ribbon */
    .section-head {{
      display: flex; justify-content: space-between; align-items: baseline;
      margin: 44px 0 14px; padding-bottom: 10px; border-bottom: 1px solid #27272A;
    }}
    .section-head h2 {{
      margin: 0; font-size: 12px; font-weight: 700;
      letter-spacing: 0.14em; text-transform: uppercase; color: #FFFFFF;
    }}
    .timeline {{
      display: flex; gap: 2px; background: #18181B; border: 1px solid #27272A;
      border-radius: 3px; overflow: hidden;
    }}
    .tl-seg {{
      display: flex; flex-direction: column; gap: 4px; padding: 14px 14px;
      background: #0A0A0A; border-top: 3px solid #FFFFFF; text-decoration: none;
      color: inherit; min-width: 110px; transition: background 0.12s ease;
    }}
    .tl-seg:hover {{ background: #141416; }}
    .tl-top {{ display: flex; justify-content: space-between; font-size: 11px; color: #A1A1AA; }}
    .tl-title {{ font-size: 14px; font-weight: 600; color: #FFFFFF; }}
    .tl-tc {{ font-size: 11px; color: #71717A; margin-top: 2px; }}

    /* Shot Cards */
    .shot {{
      background: #09090B; border: 1px solid #27272A; border-radius: 3px;
      margin-bottom: 18px; overflow: hidden;
    }}
    .shot-head {{
      display: flex; justify-content: space-between; align-items: center;
      gap: 16px; padding: 16px 22px; background: #0E0E11;
      border-bottom: 1px solid #27272A; flex-wrap: wrap;
    }}
    .shot-title-group {{ display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }}
    .shot-id {{
      font-size: 12px; color: #000000; background: #FFFFFF;
      padding: 2px 7px; border-radius: 2px; font-weight: 700;
    }}
    .shot h3 {{ margin: 0; font-size: 18px; font-weight: 600; color: #FFFFFF; }}
    .tc {{ font-size: 12px; color: #A1A1AA; }}
    .shot-actions {{ display: flex; align-items: center; gap: 12px; }}

    .spec-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      border-bottom: 1px solid #1F1F23; background: #050506;
    }}
    .spec-cell {{ padding: 12px 22px; border-right: 1px solid #18181B; }}
    .spec-cell:last-child {{ border-right: 0; }}
    .spec-val {{ margin-top: 4px; font-size: 13px; color: #E4E4E7; }}

    .shot-body {{
      display: grid; grid-template-columns: 1.65fr 1fr; gap: 28px; padding: 22px;
    }}
    @media (max-width: 780px) {{ .shot-body {{ grid-template-columns: 1fr; }} }}
    .prompt-text {{ margin: 8px 0 0; font-size: 15px; color: #F4F4F5; line-height: 1.6; }}
    .pacing {{ margin-top: 12px; font-size: 13px; color: #D4D4D8; }}
    .callout {{
      margin-top: 14px; padding: 12px 14px;
      border-left: 2px solid #EF4444; background: #140707;
    }}
    .callout p {{ margin: 4px 0 0; font-size: 13px; color: #FECACA; }}

    .score-col {{ display: flex; flex-direction: column; justify-content: center; gap: 14px; }}
    .metric-row {{ display: flex; justify-content: space-between; font-size: 12px; }}
    .metric-row .mono {{ color: #FFFFFF; font-weight: 600; }}
    .track {{ height: 4px; background: #27272A; margin-top: 6px; }}
    .fill {{ height: 100%; }}

    details {{ border-top: 1px solid #1F1F23; background: #050506; }}
    summary {{
      padding: 12px 22px; font-size: 11px; letter-spacing: 0.1em;
      color: #A1A1AA; cursor: pointer; user-select: none;
    }}
    summary:hover {{ color: #FFFFFF; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{
      text-align: left; padding: 10px 16px; border-top: 1px solid #1F1F23; vertical-align: top;
    }}
    th {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 10px; letter-spacing: 0.1em; color: #71717A; font-weight: 600;
    }}
    td {{ color: #E4E4E7; }}

    /* Footer Panels */
    .footer-grid {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 18px;
    }}
    @media (max-width: 780px) {{ .footer-grid {{ grid-template-columns: 1fr; }} }}
    .panel {{
      background: #09090B; border: 1px solid #27272A; border-radius: 3px; padding: 20px 22px;
    }}
    .panel h4 {{
      margin: 0 0 12px; font-size: 11px; letter-spacing: 0.12em;
      text-transform: uppercase; color: #FFFFFF;
    }}
    .file-link {{ color: #FFFFFF; text-decoration: none; border-bottom: 1px solid #3F3F46; }}
    .file-link:hover {{ border-bottom-color: #FFFFFF; }}
    .warn-line {{ font-size: 13px; color: #FDE68A; padding: 6px 0; }}
    .signoff {{
      display: flex; justify-content: space-between; margin-top: 40px; padding-top: 16px;
      border-top: 1px solid #27272A; font-size: 11px; color: #71717A;
    }}
  </style>
</head>
<body>
  <div class="page">
    <div class="topbar">
      <div>
        <span class="wordmark">WIERATE</span>
        <span class="doc-ref mono">/ PRODUCTION QC SHEET</span>
      </div>
      <div class="mono muted" style="font-size:11px;">PIPELINE v0.5.0</div>
    </div>

    <header class="hero">
      <div>
        <div class="micro">AUTOMATED VIDEO QUALITY AUDIT</div>
        <h1>{html.escape(report.project_name)}</h1>
        <div class="meta-line mono">
          <span>DIRECTOR: <strong>{html.escape(report.director_provider)}</strong></span>
          <span>CLIP: <strong>{html.escape(report.clip_provider)}</strong></span>
          <span>CRITIC: <strong>{html.escape(report.critic_provider)}</strong></span>
        </div>
      </div>
      {_status_stamp(report.status.upper(), status_kind)}
    </header>

    <section class="kpi-strip">
      <div class="kpi">
        <div class="micro">PASS RATE</div>
        <div class="kpi-val mono">{pass_rate}%</div>
      </div>
      <div class="kpi">
        <div class="micro">SHOTS VERIFIED</div>
        <div class="kpi-val mono">{report.passed_shots}/{report.total_shots}</div>
      </div>
      <div class="kpi">
        <div class="micro">TOTAL TAKES</div>
        <div class="kpi-val mono">{report.total_attempts}</div>
      </div>
      <div class="kpi">
        <div class="micro">RUNTIME</div>
        <div class="kpi-val mono">{report.duration_seconds:.1f}s</div>
      </div>
      <div class="kpi">
        <div class="micro">COMPUTE COST</div>
        <div class="kpi-val mono">${report.total_cost_usd:.4f}</div>
      </div>
      <div class="kpi">
        <div class="micro">WALL TIME</div>
        <div class="kpi-val mono">{report.elapsed_ms:.0f}ms</div>
      </div>
    </section>

    <div class="section-head">
      <h2>01 &mdash; Timeline Sequence</h2>
      <span class="mono muted" style="font-size:11px;">
        00:00 &rarr; {_format_mmss(report.duration_seconds)} &middot; CLICK SHOT TO INSPECT
      </span>
    </div>
    <div class="timeline">{"".join(timeline_segments)}</div>

    <div class="section-head">
      <h2>02 &mdash; Shot-by-Shot Production Audit</h2>
      <span class="mono muted" style="font-size:11px;">
        {report.flagged_shots} FLAGGED &middot; {report.passed_shots} APPROVED
      </span>
    </div>
    {"".join(shot_blocks)}

    <div class="section-head">
      <h2>03 &mdash; Deliverables &amp; Advisories</h2>
      <span class="mono muted" style="font-size:11px;">LOCAL ARTIFACT INDEX</span>
    </div>
    <div class="footer-grid">
      <div class="panel">
        <h4>Output Deliverables</h4>
        <table><tbody>{artifact_rows}</tbody></table>
      </div>
      <div class="panel">
        <h4>Runtime Advisories</h4>
        {warning_rows}
      </div>
    </div>

    <footer class="signoff mono">
      <span>WIERATE QUALITY-GATED AI VIDEO DIRECTOR</span>
      <span>SELF-CONTAINED &middot; ZERO EXTERNAL ASSETS &middot; HTML-ESCAPED</span>
    </footer>
  </div>
</body>
</html>
"""


def write_report_html(report: RunReport, output_path: Path) -> Path:
    """Write a standalone monochrome executive HTML QC sheet (`report.html`)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_report_html(report), encoding="utf-8")
    return output_path
