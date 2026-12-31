"""Self-contained dark-mode HTML Run Report dashboard (`report.html`).

Zero JS frameworks, zero external CDNs, and strict `html.escape` on all dynamic text
so LLM-generated prompts or feedback can never inject scripts.
"""

from __future__ import annotations

import html
from pathlib import Path

from wierate.models import RunReport


def _badge(label: str, kind: str) -> str:
    colors = {
        "pass": ("#064E3B", "#34D399"),
        "review": ("#7F1D1D", "#F87171"),
        "warn": ("#78350F", "#FBBF24"),
        "neutral": ("#1E293B", "#CBD5E1"),
    }
    bg, fg = colors.get(kind, colors["neutral"])
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 10px;'
        f'border-radius:999px;font-size:12px;font-weight:600;">{html.escape(label)}</span>'
    )


def build_report_html(report: RunReport) -> str:
    """Render a `RunReport` into a standalone HTML review dashboard."""
    status_kind = (
        "pass"
        if report.status == "completed"
        else "warn"
        if report.status == "partial"
        else "review"
    )
    artifact_items = "\n".join(
        f"<li><strong>{html.escape(k)}</strong>: <code>{html.escape(Path(v).name)}</code></li>"
        for k, v in report.artifacts.items()
    )
    warning_items = (
        "\n".join(f"<li>{html.escape(w)}</li>" for w in report.warnings) or "<li>None</li>"
    )

    shot_cards: list[str] = []
    for ex in report.executions:
        shot = ex.shot
        pill = _badge(
            "REVIEW" if ex.flagged_for_review else "PASS",
            "review" if ex.flagged_for_review else "pass",
        )
        rows: list[str] = []
        for att in ex.attempts:
            is_selected = att.attempt == ex.selected_attempt
            sel_tag = " (selected)" if is_selected else ""
            att_pill = _badge(
                "PASS" if att.critic.passed else "FAIL", "pass" if att.critic.passed else "review"
            )
            rows.append(
                f"<tr>"
                f"<td>#{att.attempt}{sel_tag}</td>"
                f"<td>{att_pill}</td>"
                f"<td>{att.critic.overall_score:.3f}</td>"
                f"<td>${att.asset.cost_usd + att.critic_cost_usd:.4f}</td>"
                f"<td>{att.latency_ms:.1f} ms</td>"
                f"<td>{html.escape(att.critic.feedback)}</td>"
                f"</tr>"
            )
        review_html = (
            f'<p style="color:#FCA5A5;margin:8px 0 0;">{html.escape(ex.review_note)}</p>'
            if ex.review_note
            else ""
        )
        shot_cards.append(
            f"""
            <section class="card">
              <div class="card-head">
                <h3>{html.escape(shot.shot_id)} &mdash; {html.escape(shot.title)}</h3>
                <div>{pill} <span class="muted">{shot.duration_seconds:.2f}s</span></div>
              </div>
              <p class="prompt">{html.escape(shot.visual_prompt)}</p>
              {review_html}
              <table>
                <thead>
                  <tr>
                    <th>Attempt</th><th>QC</th><th>Score</th><th>Cost</th>
                    <th>Latency</th><th>Critic Feedback</th>
                  </tr>
                </thead>
                <tbody>{"".join(rows)}</tbody>
              </table>
            </section>
            """
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Wierate Run Report &mdash; {html.escape(report.project_name)}</title>
  <style>
    :root {{ color-scheme: dark; }}
    body {{
      margin: 0; padding: 32px; background: #0B1120; color: #E2E8F0;
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
      line-height: 1.5;
    }}
    main {{ max-width: 1080px; margin: 0 auto; }}
    header {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; }}
    h1 {{ margin: 0; font-size: 28px; }}
    h2 {{ font-size: 16px; color: #94A3B8; text-transform: uppercase; letter-spacing: .06em; }}
    h3 {{ margin: 0; font-size: 18px; }}
    .grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 12px; margin: 20px 0 28px;
    }}
    .stat, .card {{
      background: #111827; border: 1px solid #1E293B; border-radius: 12px; padding: 16px;
    }}
    .stat .label {{ color: #94A3B8; font-size: 12px; }}
    .stat .val {{ font-size: 22px; font-weight: 700; margin-top: 4px; color: #22D3EE; }}
    .card {{ margin-bottom: 16px; }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; }}
    .muted {{ color: #94A3B8; font-size: 13px; margin-left: 8px; }}
    .prompt {{ color: #CBD5E1; font-size: 14px; margin: 10px 0 12px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{
      text-align: left; padding: 8px 10px; border-top: 1px solid #1E293B; vertical-align: top;
    }}
    th {{ color: #94A3B8; font-weight: 600; }}
    code {{ background: #1E293B; padding: 2px 6px; border-radius: 6px; color: #67E8F9; }}
    ul {{ margin: 8px 0 0; padding-left: 20px; }}
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Wierate Run Report</h1>
        <p class="muted" style="margin:4px 0 0;">{html.escape(report.project_name)} &middot;
          director={html.escape(report.director_provider)} &middot;
          clip={html.escape(report.clip_provider)} &middot;
          critic={html.escape(report.critic_provider)}
        </p>
      </div>
      {_badge(report.status.upper(), status_kind)}
    </header>

    <section class="grid">
      <div class="stat">
        <div class="label">Shots Passed</div>
        <div class="val">{report.passed_shots}/{report.total_shots}</div>
      </div>
      <div class="stat">
        <div class="label">Total Attempts</div>
        <div class="val">{report.total_attempts}</div>
      </div>
      <div class="stat">
        <div class="label">Duration</div>
        <div class="val">{report.duration_seconds:.1f}s</div>
      </div>
      <div class="stat">
        <div class="label">Total Cost</div>
        <div class="val">${report.total_cost_usd:.4f}</div>
      </div>
      <div class="stat">
        <div class="label">Elapsed</div>
        <div class="val">{report.elapsed_ms:.0f} ms</div>
      </div>
    </section>

    <h2>Shots &amp; Critic Audit</h2>
    {"".join(shot_cards)}

    <section class="grid" style="grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));">
      <div class="card">
        <h3>Artifacts</h3>
        <ul>{artifact_items}</ul>
      </div>
      <div class="card">
        <h3>Warnings</h3>
        <ul>{warning_items}</ul>
      </div>
    </section>
  </main>
</body>
</html>
"""


def write_report_html(report: RunReport, output_path: Path) -> Path:
    """Write a standalone dark-mode HTML review dashboard (`report.html`)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_report_html(report), encoding="utf-8")
    return output_path
