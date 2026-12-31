"""Full-viewport dark studio QC workbench (`report.html`).

A self-contained, zero-CDN, zero-JS 3-pane production review console inspired by
modern post-production and developer tools: pure black canvas, crisp white hierarchy,
inline SVG brand mark, visual multi-track timeline, 2-column shot inspection grid,
and right-hand SVG telemetry rail. All dynamic text is strictly `html.escape`-d.
"""

from __future__ import annotations

import html
from pathlib import Path

from wierate.models import BrandBible, RunReport

_LOGO_SVG = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<rect x="2" y="2" width="20" height="20" rx="3" stroke="#FFFFFF" stroke-width="2"/>'
    '<path d="M6 7L9.5 17L12 10.5L14.5 17L18 7" stroke="#FFFFFF" '
    'stroke-width="2" stroke-linecap="square" stroke-linejoin="miter"/>'
    "</svg>"
)


def _status_badge(label: str, kind: str) -> str:
    palette = {
        "pass": ("#10B981", "#ECFDF5", "#022C22"),
        "review": ("#EF4444", "#FEF2F2", "#450A0A"),
        "warn": ("#F59E0B", "#FFFBEB", "#451A03"),
        "neutral": ("#A1A1AA", "#FAFAFA", "#18181B"),
    }
    dot, fg, bg = palette.get(kind, palette["neutral"])
    return (
        f'<span class="badge" style="background:{bg};color:{fg};border-color:{dot};">'
        f'<span class="dot" style="background:{dot};"></span>{html.escape(label)}</span>'
    )


def _format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _donut_svg(pass_rate: int, has_failures: bool) -> str:
    radius = 44
    circumference = 2 * 3.14159265 * radius
    dash = (pass_rate / 100.0) * circumference
    stroke = "#10B981" if not has_failures and pass_rate == 100 else "#F59E0B"
    if pass_rate == 0:
        stroke = "#EF4444"
    return (
        '<svg class="donut" viewBox="0 0 112 112" aria-label="Pass rate">'
        '<circle cx="56" cy="56" r="44" fill="none" stroke="#1F1F23" stroke-width="8"/>'
        f'<circle cx="56" cy="56" r="44" fill="none" stroke="{stroke}" stroke-width="8" '
        f'stroke-dasharray="{dash:.2f} {circumference:.2f}" '
        'transform="rotate(-90 56 56)" stroke-linecap="butt"/>'
        f'<text x="56" y="53" text-anchor="middle" fill="#FFFFFF" '
        f'font-family="ui-monospace,monospace" font-size="24" font-weight="700">{pass_rate}%</text>'
        '<text x="56" y="70" text-anchor="middle" fill="#71717A" '
        'font-family="ui-monospace,monospace" font-size="9" letter-spacing="1.4">QC PASS</text>'
        "</svg>"
    )


def _score_bar(label: str, value: float) -> str:
    pct = max(0, min(100, round(value * 100)))
    color = "#FFFFFF" if value >= 0.75 else "#EF4444"
    return (
        '<div class="sbar">'
        '<div class="sbar-top">'
        f'<span class="micro">{html.escape(label)}</span>'
        f'<span class="mono">{value:.2f}</span></div>'
        f'<div class="sbar-track"><div class="sbar-fill" '
        f'style="width:{pct}%;background:{color};"></div></div>'
        "</div>"
    )


def _artifact_icon(key: str) -> str:
    icons = {
        "fcpxml": "▣",
        "markers_edl": "⚑",
        "otio": "◈",
        "captions_srt": "▤",
        "preview_mp4": "▶",
        "storyboard": "◫",
        "trace": "≡",
        "report": "{}",
        "report_html": "◰",
    }
    return icons.get(key, "·")


def build_report_html(
    report: RunReport,
    *,
    brand_bible: BrandBible | None = None,
) -> str:
    """Render a `RunReport` into a full-viewport 3-pane studio QC workbench."""
    status_kind = (
        "pass"
        if report.status == "completed"
        else "warn"
        if report.status == "partial"
        else "review"
    )
    pass_rate = round((report.passed_shots / report.total_shots) * 100) if report.total_shots else 0
    total_dur = max(0.001, report.duration_seconds)
    max_latency = max(
        (sum(a.latency_ms for a in ex.attempts) for ex in report.executions),
        default=1.0,
    )
    max_latency = max(max_latency, 0.1)

    primary_swatch = brand_bible.primary_color if brand_bible else "#0F172A"
    accent_swatch = brand_bible.accent_color if brand_bible else "#FFFFFF"
    brand_style_text = (
        brand_bible.visual_style if brand_bible else "High-contrast dark product cinematography"
    )
    brand_tone_text = brand_bible.tone if brand_bible else "Developer-native"

    # Left-rail shot queue & deliverables
    queue_items: list[str] = []
    # Multi-track timeline segments
    v1_segs: list[str] = []
    qc_segs: list[str] = []
    a1_segs: list[str] = []
    ruler_ticks: list[str] = []
    # Center 2-column shot cards
    shot_cards: list[str] = []
    # Right-rail telemetry bars
    score_chart_rows: list[str] = []
    latency_chart_rows: list[str] = []

    cursor = 0.0
    for ex in report.executions:
        shot = ex.shot
        sel = ex.selected
        width_pct = (shot.duration_seconds / total_dur) * 100.0
        t_start = _format_mmss(cursor)
        t_end = _format_mmss(cursor + shot.duration_seconds)
        dot_color = "#EF4444" if ex.flagged_for_review else "#10B981"
        retried = len(ex.attempts) > 1
        qc_symbol = (
            "▲ REVIEW" if ex.flagged_for_review else ("↻ RETRY PASS" if retried else "✓ PASS")
        )
        qc_bg = "#2A0A0A" if ex.flagged_for_review else ("#1C1606" if retried else "#041E16")
        qc_fg = "#FCA5A5" if ex.flagged_for_review else ("#FCD34D" if retried else "#6EE7B7")

        # Left queue
        queue_items.append(
            f'<a class="q-item" href="#{html.escape(shot.shot_id)}">'
            f'<span class="dot" style="background:{dot_color};"></span>'
            f'<span class="q-main">'
            f'<span class="q-title">{html.escape(shot.title)}</span>'
            f'<span class="q-sub mono">{html.escape(shot.shot_id)} &middot; '
            f"{html.escape(shot.shot_size or 'MS')} &middot; {shot.duration_seconds:.1f}s</span>"
            f"</span>"
            f'<span class="q-score mono">{sel.critic.overall_score:.2f}</span>'
            f"</a>"
        )

        # Ruler & Tracks
        ruler_ticks.append(
            f'<div class="tick mono" style="width:{width_pct:.3f}%;"><span>{t_start}</span></div>'
        )
        v1_segs.append(
            f'<a class="tk-clip" href="#{html.escape(shot.shot_id)}" '
            f'style="width:{width_pct:.3f}%;">'
            f'<span class="tk-id mono">{html.escape(shot.shot_id)} '
            f"[{html.escape(shot.shot_size or 'MS')}]</span>"
            f'<span class="tk-name">{html.escape(shot.title)}</span>'
            f"</a>"
        )
        qc_segs.append(
            f'<div class="tk-qc mono" style="width:{width_pct:.3f}%;'
            f'background:{qc_bg};color:{qc_fg};border-left-color:{dot_color};">'
            f"{qc_symbol}</div>"
        )
        audio_label = html.escape((shot.audio_cue or shot.narration or "Silent")[:28])
        a1_segs.append(
            f'<div class="tk-aud mono" style="width:{width_pct:.3f}%;">♪ {audio_label}</div>'
        )

        # Right telemetry bars
        score_pct = max(0, min(100, round(sel.critic.overall_score * 100)))
        score_chart_rows.append(
            f'<div class="chart-row">'
            f'<span class="chart-lbl mono">{html.escape(shot.shot_id)}</span>'
            f'<div class="chart-track">'
            f'<div class="chart-fill" style="width:{score_pct}%;background:{dot_color};"></div>'
            f"</div>"
            f'<span class="chart-val mono">{sel.critic.overall_score:.2f}</span>'
            f"</div>"
        )
        shot_ms = sum(a.latency_ms for a in ex.attempts)
        lat_pct = max(4, min(100, round((shot_ms / max_latency) * 100)))
        latency_chart_rows.append(
            f'<div class="chart-row">'
            f'<span class="chart-lbl mono">{html.escape(shot.shot_id)}</span>'
            f'<div class="chart-track">'
            f'<div class="chart-fill" style="width:{lat_pct}%;background:#FFFFFF;"></div>'
            f"</div>"
            f'<span class="chart-val mono">{shot_ms:.0f}ms</span>'
            f"</div>"
        )

        # Card visual viewfinder preview (pure CSS + BrandBible colors — zero external assets!)
        safe_primary = html.escape(primary_swatch)
        safe_accent = html.escape(accent_swatch)
        shot_size_esc = html.escape(shot.shot_size or "MS")
        preview_box = (
            f'<div class="frame-box" style="background:'
            f"radial-gradient(circle at 82% 24%, {safe_accent}33 0%, transparent 52%), "
            f'linear-gradient(135deg, {safe_primary} 0%, #050506 100%);">'
            '<span class="vf vf-tl"></span><span class="vf vf-tr"></span>'
            '<span class="vf vf-bl"></span><span class="vf vf-br"></span>'
            f'<div class="frame-top mono">'
            f'<span class="frame-pill">{shot_size_esc}</span>'
            f"<span>{html.escape(shot.transition_in.upper())}</span>"
            f"</div>"
            f'<div class="frame-center">'
            f'<div class="frame-title">{html.escape(shot.title)}</div>'
            f'<div class="frame-cam mono">{html.escape(shot.camera_direction)}</div>'
            f"</div>"
            f'<div class="frame-bot mono">'
            f"<span>{t_start} &rarr; {t_end}</span>"
            f"<span>{shot.duration_seconds:.1f}s &middot; "
            f"{html.escape(shot.visual_anchor_ref or 'SEED')}</span>"
            f"</div>"
            "</div>"
        )

        # Collapsible take ledger
        attempt_rows: list[str] = []
        for att in ex.attempts:
            is_sel = att.attempt == ex.selected_attempt
            sel_tag = "● SELECTED" if is_sel else "○ SKIPPED"
            att_color = "#10B981" if att.critic.passed else "#EF4444"
            att_lbl = "PASS" if att.critic.passed else "FAIL"
            attempt_rows.append(
                f"<tr>"
                f'<td class="mono">#{att.attempt}</td>'
                f'<td class="mono" style="color:{att_color};">{att_lbl}</td>'
                f'<td class="mono">{att.critic.overall_score:.3f}</td>'
                f'<td class="mono">${att.asset.cost_usd + att.critic_cost_usd:.4f}</td>'
                f'<td class="mono">{att.latency_ms:.0f}ms</td>'
                f'<td class="micro">{sel_tag}</td>'
                f"<td>{html.escape(att.critic.feedback)}</td>"
                f"</tr>"
            )

        escalation = (
            f'<div class="escalation">'
            f'<span class="micro" style="color:#EF4444;">▲ HUMAN REVIEW</span>'
            f" {html.escape(ex.review_note)}</div>"
            if ex.review_note
            else ""
        )

        shot_badge_label = "REVIEW" if ex.flagged_for_review else "APPROVED"
        shot_badge_kind = "review" if ex.flagged_for_review else "pass"
        lighting_txt = html.escape(shot.lighting_mood or "Default studio")
        pacing_txt = html.escape(shot.pacing_note or "Standard cut")
        shot_cards.append(
            f'<article class="card" id="{html.escape(shot.shot_id)}">'
            f'<div class="card-head">'
            f'<div class="card-head-left">'
            f'<span class="id-chip mono">{html.escape(shot.shot_id)}</span>'
            f"<h3>{html.escape(shot.title)}</h3>"
            f"</div>"
            f'<div class="card-head-right">'
            f'<span class="mono muted" style="font-size:11px;">{len(ex.attempts)} take(s)</span>'
            f"{_status_badge(shot_badge_label, shot_badge_kind)}"
            f"</div>"
            f"</div>"
            f"{preview_box}"
            f'<div class="card-meta">'
            f'<div><span class="micro">LIGHTING</span>'
            f'<div class="meta-val">{lighting_txt}</div></div>'
            f'<div><span class="micro">PACING</span>'
            f'<div class="meta-val">{pacing_txt}</div></div>'
            f"</div>"
            f'<div class="score-strip">'
            f"{_score_bar('MATCH', sel.critic.match)}"
            f"{_score_bar('VISUAL', sel.critic.visual_quality)}"
            f"{_score_bar('CONTINUITY', sel.critic.continuity)}"
            f"</div>"
            f'<p class="prompt-line">{html.escape(sel.asset.prompt_used)}</p>'
            f"{escalation}"
            f"<details {'open' if retried or ex.flagged_for_review else ''}>"
            f'<summary class="mono">AUDIT LOG &middot; {len(ex.attempts)} ATTEMPT(S)</summary>'
            f'<div class="tbl-wrap"><table>'
            f"<thead><tr><th>#</th><th>GATE</th><th>SCORE</th><th>COST</th>"
            f"<th>TIME</th><th>STATE</th><th>NOTES</th></tr></thead>"
            f"<tbody>{''.join(attempt_rows)}</tbody></table></div>"
            f"</details>"
            f"</article>"
        )
        cursor += shot.duration_seconds

    artifact_links = "\n".join(
        f'<a class="dl-item" href="{html.escape(Path(v).name)}">'
        f'<span class="dl-ico mono">{_artifact_icon(k)}</span>'
        f'<span class="dl-name mono">{html.escape(Path(v).name)}</span>'
        f'<span class="dl-arr">↗</span>'
        f"</a>"
        for k, v in report.artifacts.items()
    )
    advisories_html = (
        "\n".join(
            f'<div class="adv-item"><span>▲</span> {html.escape(w)}</div>' for w in report.warnings
        )
        or '<div class="adv-ok mono">✓ All checks clean &middot; Zero budget escalations.</div>'
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>WIERATE STUDIO &mdash; {html.escape(report.project_name)}</title>
  <style>
    :root {{ color-scheme: dark; }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; height: 100%; width: 100%;
      background: #000000; color: #F4F4F5;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      -webkit-font-smoothing: antialiased;
    }}
    .mono {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-variant-numeric: tabular-nums;
    }}
    .micro {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 10px; letter-spacing: 0.12em; text-transform: uppercase; color: #A1A1AA;
    }}
    .muted {{ color: #A1A1AA; }}
    .dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; flex-shrink: 0; }}
    .badge {{
      display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px;
      border: 1px solid; border-radius: 2px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 10px; font-weight: 700; letter-spacing: 0.09em; white-space: nowrap;
    }}

    /* Full-Viewport App Shell */
    .shell {{
      display: grid;
      grid-template-rows: 52px minmax(0, 1fr);
      height: 100vh;
      width: 100vw;
      overflow: hidden;
    }}
    .topbar {{
      display: flex; justify-content: space-between; align-items: center;
      padding: 0 20px; background: #050506; border-bottom: 1px solid #232327;
    }}
    .tb-left, .tb-right {{ display: flex; align-items: center; gap: 14px; }}
    .brand {{ display: inline-flex; align-items: center; gap: 9px; text-decoration: none; }}
    .wordmark {{
      font-size: 13px; font-weight: 800; letter-spacing: 0.2em; color: #FFFFFF;
    }}
    .sep {{ color: #3F3F46; }}
    .crumb {{ font-size: 12px; color: #A1A1AA; }}
    .crumb strong {{ color: #FFFFFF; font-weight: 600; }}
    .ver-pill {{
      border: 1px solid #27272A; padding: 2px 8px; border-radius: 2px;
      font-size: 10px; color: #D4D4D8;
    }}

    /* 3-Pane Body */
    .workspace {{
      display: grid;
      grid-template-columns: 256px minmax(0, 1fr) 316px;
      min-height: 0;
      width: 100%;
    }}
    @media (max-width: 1180px) {{
      .workspace {{ grid-template-columns: 230px minmax(0, 1fr); }}
      .rail-right {{ display: none; }}
    }}
    @media (max-width: 780px) {{
      .shell {{ height: auto; overflow: auto; }}
      .workspace {{ grid-template-columns: 1fr; }}
      .rail-left {{ border-right: 0; border-bottom: 1px solid #232327; }}
    }}

    .rail-left, .rail-right {{
      background: #070709; overflow-y: auto; display: flex; flex-direction: column;
    }}
    .rail-left {{ border-right: 1px solid #232327; }}
    .rail-right {{ border-left: 1px solid #232327; }}
    .rail-sec {{ padding: 16px 18px; border-bottom: 1px solid #1C1C20; }}
    .rail-sec h4 {{
      margin: 0 0 12px; font-size: 10px; font-weight: 700;
      letter-spacing: 0.14em; text-transform: uppercase; color: #71717A;
    }}

    /* Brand Swatches */
    .swatches {{ display: flex; gap: 8px; margin-bottom: 10px; }}
    .swatch {{
      flex: 1; height: 28px; border: 1px solid #3F3F46; border-radius: 2px;
      display: flex; align-items: flex-end; padding: 3px 6px;
      font-size: 9px; font-family: ui-monospace, monospace; color: #FFFFFF;
      text-shadow: 0 1px 2px #000000;
    }}
    .brand-note {{ font-size: 12px; color: #D4D4D8; line-height: 1.4; margin: 0; }}

    /* Shot Queue */
    .q-item {{
      display: flex; align-items: center; gap: 10px; padding: 9px 10px;
      margin: 0 -10px; border-radius: 2px; text-decoration: none; color: inherit;
    }}
    .q-item:hover {{ background: #141418; }}
    .q-main {{ display: flex; flex-direction: column; min-width: 0; flex: 1; }}
    .q-title {{
      font-size: 13px; font-weight: 600; color: #F4F4F5;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .q-sub {{ font-size: 10px; color: #71717A; }}
    .q-score {{ font-size: 12px; color: #FFFFFF; font-weight: 600; }}

    /* Deliverables */
    .dl-item {{
      display: flex; align-items: center; gap: 9px; padding: 7px 10px; margin: 0 -10px;
      text-decoration: none; color: #E4E4E7; border-radius: 2px; font-size: 12px;
    }}
    .dl-item:hover {{ background: #141418; color: #FFFFFF; }}
    .dl-ico {{ width: 18px; text-align: center; color: #A1A1AA; }}
    .dl-name {{ flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .dl-arr {{ color: #71717A; font-size: 11px; }}

    .org-foot {{
      margin-top: auto; padding: 14px 18px; font-size: 10px; color: #52525B;
      border-top: 1px solid #1C1C20; line-height: 1.5;
    }}

    /* Main Center Canvas */
    .canvas {{ overflow-y: auto; padding: 20px 24px 48px; background: #000000; }}
    .canvas-head {{
      display: flex; justify-content: space-between; align-items: flex-end;
      gap: 16px; margin-bottom: 16px; flex-wrap: wrap;
    }}
    .canvas-head h1 {{
      margin: 4px 0 0; font-size: 26px; font-weight: 700;
      letter-spacing: -0.025em; color: #FFFFFF;
    }}
    .prov-line {{ display: flex; gap: 16px; font-size: 11px; color: #A1A1AA; flex-wrap: wrap; }}
    .prov-line strong {{ color: #FFFFFF; }}

    /* Multi-track Timeline Board */
    .tl-board {{
      border: 1px solid #232327; background: #070709; border-radius: 3px;
      margin-bottom: 22px; overflow: hidden;
    }}
    .tl-row {{
      display: grid; grid-template-columns: 78px minmax(0, 1fr); border-top: 1px solid #18181B;
    }}
    .tl-row:first-child {{ border-top: 0; }}
    .tl-lbl {{
      padding: 8px 10px; font-size: 9px; letter-spacing: 0.12em; color: #71717A;
      background: #0B0B0E; border-right: 1px solid #1C1C20;
      display: flex; align-items: center;
    }}
    .tl-lane {{ display: flex; min-width: 0; }}
    .tick {{
      padding: 5px 8px; font-size: 10px; color: #71717A;
      border-right: 1px solid #18181B; background: #050506;
    }}
    .tk-clip {{
      padding: 10px 10px; background: #101014; border-right: 1px solid #000000;
      text-decoration: none; color: inherit; display: flex; flex-direction: column;
      gap: 2px; min-width: 0; border-top: 2px solid #FFFFFF;
    }}
    .tk-clip:hover {{ background: #18181E; }}
    .tk-id {{ font-size: 9px; color: #A1A1AA; }}
    .tk-name {{
      font-size: 12px; font-weight: 600; color: #FFFFFF;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .tk-qc {{
      padding: 6px 10px; font-size: 10px; font-weight: 700;
      border-left: 3px solid; border-right: 1px solid #000000;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .tk-aud {{
      padding: 6px 10px; font-size: 10px; color: #A1A1AA; background: #0A0A0D;
      border-right: 1px solid #000000; white-space: nowrap; overflow: hidden;
      text-overflow: ellipsis;
    }}

    /* 2-Column Responsive Production Card Grid */
    .shot-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
      gap: 16px;
    }}
    @media (max-width: 520px) {{ .shot-grid {{ grid-template-columns: 1fr; }} }}

    .card {{
      background: #09090B; border: 1px solid #232327; border-radius: 3px;
      display: flex; flex-direction: column; overflow: hidden;
    }}
    .card-head {{
      display: flex; justify-content: space-between; align-items: center; gap: 10px;
      padding: 12px 14px; background: #0D0D10; border-bottom: 1px solid #1C1C20;
    }}
    .card-head-left, .card-head-right {{
      display: flex; align-items: center; gap: 9px; min-width: 0;
    }}
    .id-chip {{
      background: #FFFFFF; color: #000000; font-size: 10px; font-weight: 800;
      padding: 2px 6px; border-radius: 2px; flex-shrink: 0;
    }}
    .card h3 {{
      margin: 0; font-size: 14px; font-weight: 600; color: #FFFFFF;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}

    /* Viewfinder Shot Preview Frame */
    .frame-box {{
      position: relative; aspect-ratio: 16 / 7.5; padding: 12px 14px;
      display: flex; flex-direction: column; justify-content: space-between;
      border-bottom: 1px solid #1C1C20; overflow: hidden;
    }}
    .vf {{
      position: absolute; width: 10px; height: 10px; border-color: rgba(255,255,255,0.45);
      border-style: solid; pointer-events: none;
    }}
    .vf-tl {{ top: 8px; left: 8px; border-width: 1px 0 0 1px; }}
    .vf-tr {{ top: 8px; right: 8px; border-width: 1px 1px 0 0; }}
    .vf-bl {{ bottom: 8px; left: 8px; border-width: 0 0 1px 1px; }}
    .vf-br {{ bottom: 8px; right: 8px; border-width: 0 1px 1px 0; }}
    .frame-top, .frame-bot {{
      display: flex; justify-content: space-between; font-size: 10px; color: #D4D4D8;
      position: relative; z-index: 1;
    }}
    .frame-pill {{
      background: rgba(0,0,0,0.65); border: 1px solid rgba(255,255,255,0.28);
      color: #FFFFFF; padding: 1px 6px; font-weight: 700;
    }}
    .frame-center {{ position: relative; z-index: 1; padding: 4px 6px; }}
    .frame-title {{
      font-size: 20px; font-weight: 700; color: #FFFFFF; letter-spacing: -0.02em;
      text-shadow: 0 2px 12px rgba(0,0,0,0.8);
    }}
    .frame-cam {{ font-size: 11px; color: #E4E4E7; margin-top: 2px; }}

    .card-meta {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 12px;
      padding: 12px 14px; border-bottom: 1px solid #1C1C20; background: #050507;
    }}
    .meta-val {{ font-size: 12px; color: #E4E4E7; margin-top: 3px; line-height: 1.35; }}

    .score-strip {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px;
      padding: 11px 14px; border-bottom: 1px solid #1C1C20;
    }}
    .sbar-top {{ display: flex; justify-content: space-between; font-size: 11px; }}
    .sbar-top .mono {{ color: #FFFFFF; font-weight: 600; }}
    .sbar-track {{ height: 3px; background: #27272A; margin-top: 5px; }}
    .sbar-fill {{ height: 100%; }}

    .prompt-line {{
      margin: 0; padding: 12px 14px; font-size: 12.5px; color: #D4D4D8; line-height: 1.5;
    }}
    .escalation {{
      margin: 0 14px 12px; padding: 9px 11px; font-size: 12px; color: #FECACA;
      background: #1A0808; border-left: 2px solid #EF4444;
    }}

    details {{ border-top: 1px solid #1C1C20; background: #050507; margin-top: auto; }}
    summary {{
      padding: 9px 14px; font-size: 10px; letter-spacing: 0.1em; color: #A1A1AA;
      cursor: pointer; user-select: none;
    }}
    summary:hover {{ color: #FFFFFF; }}
    .tbl-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 11.5px; }}
    th, td {{
      text-align: left; padding: 7px 10px; border-top: 1px solid #1C1C20; vertical-align: top;
    }}
    th {{
      font-family: ui-monospace, monospace; font-size: 9px;
      letter-spacing: 0.08em; color: #71717A;
    }}
    td {{ color: #E4E4E7; }}

    /* Right Telemetry Rail */
    .donut-wrap {{ display: flex; justify-content: center; padding: 6px 0 4px; }}
    .donut {{ width: 124px; height: 124px; }}
    .kpi-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1px; background: #1C1C20; }}
    .kpi-box {{ background: #070709; padding: 12px 14px; }}
    .kpi-num {{ font-size: 20px; font-weight: 700; color: #FFFFFF; margin-top: 3px; }}

    .chart-row {{
      display: grid; grid-template-columns: 52px minmax(0, 1fr) 48px;
      align-items: center; gap: 8px; margin-bottom: 9px;
    }}
    .chart-row:last-child {{ margin-bottom: 0; }}
    .chart-lbl {{ font-size: 10px; color: #A1A1AA; }}
    .chart-track {{ height: 6px; background: #18181B; }}
    .chart-fill {{ height: 100%; }}
    .chart-val {{ font-size: 10px; color: #FFFFFF; text-align: right; }}

    .adv-item {{ font-size: 12px; color: #FDE68A; padding: 5px 0; }}
    .adv-ok {{ font-size: 11px; color: #6EE7B7; }}
    .sec-note {{
      font-size: 10px; color: #71717A; line-height: 1.5; margin-top: auto;
      padding: 14px 18px; border-top: 1px solid #1C1C20;
    }}
  </style>
</head>
<body>
  <div class="shell">
    <header class="topbar">
      <div class="tb-left">
        <a class="brand" href="#">
          {_LOGO_SVG}
          <span class="wordmark">WIERATE</span>
        </a>
        <span class="sep">/</span>
        <span class="crumb mono">
          STUDIO QC &nbsp;/&nbsp; <strong>{html.escape(report.project_name)}</strong>
        </span>
      </div>
      <div class="tb-right">
        <span class="ver-pill mono">v0.5.0</span>
        {_status_badge(report.status.upper(), status_kind)}
      </div>
    </header>

    <div class="workspace">
      <!-- LEFT SIDEBAR -->
      <aside class="rail-left">
        <div class="rail-sec">
          <h4>Brand Identity</h4>
          <div class="swatches">
            <div class="swatch" style="background:{html.escape(primary_swatch)};">
              {html.escape(primary_swatch)}
            </div>
            <div
              class="swatch"
              style="background:{html.escape(accent_swatch)};color:#000000;text-shadow:none;"
            >
              {html.escape(accent_swatch)}
            </div>
          </div>
          <p class="brand-note">{html.escape(brand_style_text)}</p>
          <div class="micro" style="margin-top:8px;">TONE: {html.escape(brand_tone_text)}</div>
        </div>

        <div class="rail-sec">
          <h4>Shot Queue ({report.total_shots})</h4>
          {"".join(queue_items)}
        </div>

        <div class="rail-sec">
          <h4>Deliverables</h4>
          {artifact_links}
        </div>

        <div class="org-foot mono">
          WIERATE SYSTEMS &middot; OPEN SOURCE (MIT)<br/>
          QUALITY-GATED AI VIDEO DIRECTOR
        </div>
      </aside>

      <!-- MAIN CENTER WORKBENCH -->
      <main class="canvas">
        <div class="canvas-head">
          <div>
            <div class="micro">PRODUCTION SEQUENCE &amp; SHOT AUDIT</div>
            <h1>{html.escape(report.project_name)}</h1>
          </div>
          <div class="prov-line mono">
            <span>DIRECTOR <strong>{html.escape(report.director_provider)}</strong></span>
            <span>CLIP <strong>{html.escape(report.clip_provider)}</strong></span>
            <span>CRITIC <strong>{html.escape(report.critic_provider)}</strong></span>
          </div>
        </div>

        <section class="tl-board" aria-label="Multi-track timeline overview">
          <div class="tl-row">
            <div class="tl-lbl mono">TIMECODE</div>
            <div class="tl-lane">{"".join(ruler_ticks)}</div>
          </div>
          <div class="tl-row">
            <div class="tl-lbl mono">V1 VIDEO</div>
            <div class="tl-lane">{"".join(v1_segs)}</div>
          </div>
          <div class="tl-row">
            <div class="tl-lbl mono">QC GATE</div>
            <div class="tl-lane">{"".join(qc_segs)}</div>
          </div>
          <div class="tl-row">
            <div class="tl-lbl mono">A1 AUDIO</div>
            <div class="tl-lane">{"".join(a1_segs)}</div>
          </div>
        </section>

        <section class="shot-grid">
          {"".join(shot_cards)}
        </section>
      </main>

      <!-- RIGHT TELEMETRY RAIL -->
      <aside class="rail-right">
        <div class="rail-sec">
          <h4>Quality Gate Summary</h4>
          <div class="donut-wrap">{_donut_svg(pass_rate, report.flagged_shots > 0)}</div>
        </div>

        <div class="kpi-grid">
          <div class="kpi-box">
            <div class="micro">VERIFIED</div>
            <div class="kpi-num mono">{report.passed_shots}/{report.total_shots}</div>
          </div>
          <div class="kpi-box">
            <div class="micro">TAKES</div>
            <div class="kpi-num mono">{report.total_attempts}</div>
          </div>
          <div class="kpi-box">
            <div class="micro">RUNTIME</div>
            <div class="kpi-num mono">{report.duration_seconds:.1f}s</div>
          </div>
          <div class="kpi-box">
            <div class="micro">COST</div>
            <div class="kpi-num mono">${report.total_cost_usd:.4f}</div>
          </div>
          <div class="kpi-box">
            <div class="micro">WALL TIME</div>
            <div class="kpi-num mono">{report.elapsed_ms:.0f}ms</div>
          </div>
          <div class="kpi-box">
            <div class="micro">FLAGGED</div>
            <div
              class="kpi-num mono"
              style="color:{"#EF4444" if report.flagged_shots else "#FFFFFF"};"
            >{report.flagged_shots}</div>
          </div>
        </div>

        <div class="rail-sec">
          <h4>Shot QC Scores</h4>
          {"".join(score_chart_rows)}
        </div>

        <div class="rail-sec">
          <h4>Shot Compute Latency</h4>
          {"".join(latency_chart_rows)}
        </div>

        <div class="rail-sec">
          <h4>System Advisories</h4>
          {advisories_html}
        </div>

        <div class="sec-note mono">
          SELF-CONTAINED OFFLINE REPORT<br/>
          ZERO EXTERNAL CDNS &middot; HTML-ESCAPED<br/>
          IMPORT FCPXML + MARKERS.EDL IN RESOLVE FREE
        </div>
      </aside>
    </div>
  </div>
</body>
</html>
"""


def write_report_html(
    report: RunReport,
    output_path: Path,
    *,
    brand_bible: BrandBible | None = None,
) -> Path:
    """Write a full-viewport 3-pane executive QC workbench (`report.html`)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        build_report_html(report, brand_bible=brand_bible),
        encoding="utf-8",
    )
    return output_path
