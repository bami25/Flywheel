"""Flywheel — opportunity feed & experiment log.
Single-page Streamlit demo surface. Read-only against dbt marts; writes
only to experiments and findings.recommendation_status."""
import os
import sys
from datetime import datetime

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from queries import (
    get_connection, get_scan_stats, get_findings, get_experiments,
    approve_experiment, dismiss_finding,
)

BRAND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brand")

with open(os.path.join(BRAND_DIR, "flywheel_lockup.svg")) as _f:
    LOCKUP_SVG = _f.read().replace(
        "<svg ", '<svg style="height:44px; width:auto; display:block;" ', 1
    )

GOLD = "#C9A227"
RISK = "#C25E5E"
SUCCESS = "#4C9A6C"
MUTED = "#8A8F98"
INK_TEXT = "#E8E6E1"

LABEL_MAP = {
    "activation_with_flag": "Activation — invited",
    "activation_without_flag": "Activation — not invited",
    "conversion_rate": "Conversion rate",
    "entering_n": "Entering users",
    "converted_n": "Converted users",
    "mean_utilisation": "Mean utilisation",
    "qualifying_accounts": "Qualifying accounts",
    "churn_with_adopter": "Churn — adopters",
    "churn_without_adopter": "Churn — non-adopters",
    "expansion_with_adopter": "Expansion — adopters",
    "expansion_without_adopter": "Expansion — non-adopters",
}

EXPERIMENT_STATUS_LABEL = {
    "approved": "Experiment approved · in log",
    "running": "Experiment running · in log",
    "completed": "Experiment completed · in log",
}

st.set_page_config(layout="wide", page_title="Flywheel", page_icon=os.path.join(BRAND_DIR, "favicon_32.png"))

st.markdown(
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">',
    unsafe_allow_html=True,
)

st.markdown("""
<style>
html, body, [class*="css"], [class*="st-emotion"],
h1, h2, h3, h4, h5, h6, p, span, div, label, button, li,
div[data-testid="stMarkdownContainer"], div[data-testid="stMarkdownContainer"] * {
    font-family: 'Inter', sans-serif !important;
}
* { font-variant-numeric: tabular-nums; }

#MainMenu, footer, header { visibility: hidden; }
.block-container { padding-top: 2.5rem; }

div[data-testid="stMetricValue"] { font-size: 28px; font-weight: 600; color: #E8E6E1; }
div[data-testid="stMetricLabel"] {
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: #8A8F98;
}

.stButton > button {
    background-color: transparent;
    border: 1px solid #23262D;
    color: #E8E6E1;
    border-radius: 8px;
    transition: border-color 0.15s ease, color 0.15s ease;
}
.stButton > button:hover { border-color: #C9A227; color: #C9A227; }
.stButton > button[kind="primary"] {
    background-color: transparent;
    border: 1px solid #C9A227;
    color: #C9A227;
}
.stButton > button[kind="primary"]:hover { background-color: rgba(201, 162, 39, 0.08); }

.fw-tile-label {
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em;
    color: #8A8F98; margin-bottom: 2px;
}
.fw-tile-value { font-size: 28px; font-weight: 600; line-height: 1.2; }

.fw-caveat-badge {
    display: inline-block; background: rgba(201, 162, 39, 0.15); color: #C9A227;
    font-size: 12px; padding: 4px 10px; border-radius: 6px; margin: 6px 0 2px 0;
}
.fw-rank-badge {
    display: inline-block; font-size: 12px; font-weight: 600;
    padding: 2px 8px; border-radius: 6px; margin-right: 8px; vertical-align: middle;
}
.fw-rank-gold { background: rgba(201,162,39,0.15); color: #C9A227; }
.fw-rank-gray { background: #23262D; color: #8A8F98; }
.fw-type-tag {
    font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em;
    color: #8A8F98; margin-right: 8px; vertical-align: middle;
}
.fw-card-title { font-size: 17px; font-weight: 600; color: #E8E6E1; vertical-align: middle; }
.fw-priority { float: right; font-size: 12px; color: #8A8F98; padding-top: 4px; }
.fw-footer { font-size: 12px; color: #8A8F98; margin-top: 10px; }
.fw-flash { font-size: 12px; color: #8A8F98; margin-top: 8px; }
.fw-score-badge {
    display: inline-block; border: 1px solid #23262D; border-radius: 6px;
    padding: 2px 8px; font-size: 12px; color: #E8E6E1; margin-right: 6px;
}
.fw-status-badge {
    display: inline-block; background: #23262D; color: #8A8F98;
    font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em;
    padding: 3px 8px; border-radius: 6px;
}
.fw-status-gold {
    display: inline-block; background: rgba(201, 162, 39, 0.15); color: #C9A227;
    font-size: 12px; font-weight: 600; letter-spacing: 0.02em;
    padding: 4px 10px; border-radius: 6px;
}
</style>
""", unsafe_allow_html=True)


def format_value(v) -> str:
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        if 0 <= v <= 1:
            return f"{v:.1%}"
        if float(v).is_integer():
            return f"{int(v):,}"
        return f"{v:,.1f}"
    return str(v)


def evidence_tiles(f: dict) -> list[tuple[str, str, str]]:
    tiles = []
    for k, v in f["metric_evidence"].items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        label = LABEL_MAP.get(k, k.replace("_", " ").title())
        if "without" in k:
            color = RISK
        elif "with_" in k:
            color = SUCCESS
        else:
            color = INK_TEXT
        tiles.append((label, format_value(v), color))
    if f["finding_type"] == "funnel_dropoff":
        conv = f["metric_evidence"].get("conversion_rate")
        if conv is not None:
            tiles.insert(0, ("Drop-off", f"{1 - conv:.1%}", RISK))
    elif f["finding_type"] == "activation_gap":
        # two rates alone leave the headline number implicit -- surface the
        # gap and the cohort size explicitly rather than making the reader
        # do the subtraction
        tiles.append(("Gap", f"{f['magnitude'] * 100:.1f}pp", GOLD))
        tiles.append(("Users compared", f"{f['sample_size']:,}", INK_TEXT))
    return tiles


def render_tiles(tiles: list[tuple[str, str, str]]) -> None:
    cols = st.columns(len(tiles))
    for col, (label, value, color) in zip(cols, tiles):
        with col:
            st.markdown(
                f'<div class="fw-tile-label">{label}</div>'
                f'<div class="fw-tile-value" style="color:{color}">{value}</div>',
                unsafe_allow_html=True,
            )


def render_card(i: int, f: dict, con, experiment_status: str | None) -> None:
    finding_id = f["finding_id"]
    with st.container(border=True):
        rank_class = "fw-rank-gold" if i == 1 else "fw-rank-gray"
        st.markdown(
            f'<span class="fw-rank-badge {rank_class}">#{i}</span>'
            f'<span class="fw-type-tag">{f["finding_type"].replace("_", " ")}</span>'
            f'<span class="fw-card-title">{f["title"]}</span>'
            f'<span class="fw-priority">priority {f["priority"]:.3f}</span>',
            unsafe_allow_html=True,
        )

        tiles = evidence_tiles(f)
        if tiles:
            render_tiles(tiles)

        if f["caveats"]:
            for c in f["caveats"]:
                st.markdown(f'<div class="fw-caveat-badge">{c}</div>', unsafe_allow_html=True)

        llm = f["llm_output"]
        with st.expander("Full brief"):
            if llm:
                st.markdown(f"**Diagnosis**  \n{llm['diagnosis']}")
                st.markdown(f"**Recommendation**  \n{llm['recommendation']}")
                brief = llm["experiment_brief"]
                st.markdown(f"**Hypothesis**  \n{brief['hypothesis']}")
                st.markdown(f"**Cohort**  \n{brief['cohort_definition']}")
                st.markdown(f"**Primary metric** {brief['primary_metric']}")
                st.markdown(f"**Guardrail metric** {brief['guardrail_metric']}")
                st.markdown(f"**Channel** {brief['channel']} · **Duration** {brief['duration_weeks']} weeks · **Owner** {brief['owner_role']}")
                scores = llm["scores"]
                st.markdown(
                    f'<span class="fw-score-badge">Impact {scores["impact"]}</span>'
                    f'<span class="fw-score-badge">Confidence {scores["confidence"]}</span>'
                    f'<span class="fw-score-badge">Effort {scores["effort"]}</span>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(f'<span class="fw-footer">No recommendation generated ({f["recommendation_status"]}).</span>', unsafe_allow_html=True)

        with st.expander("Evidence trail"):
            rows = [{"metric": LABEL_MAP.get(k, k.replace("_", " ").title()), "value": format_value(v)}
                    for k, v in f["metric_evidence"].items()]
            st.dataframe(rows, use_container_width=True, hide_index=True)
            st.caption(
                f"source models: {', '.join(f['source_models'])} · "
                f"sample size: {f['sample_size']:,} · "
                f"detected: {f['detected_at']:%d %b %Y %H:%M}"
            )

        st.markdown(
            f'<div class="fw-footer">Evidence: {", ".join(f["source_models"])} · '
            f'scanned {f["detected_at"]:%d %b %H:%M} · n={f["sample_size"]:,}</div>',
            unsafe_allow_html=True,
        )

        flash_key = f"flash_{finding_id}"
        if st.session_state.pop(flash_key, None):
            st.markdown(f'<div class="fw-flash">Logged to experiments · {datetime.now():%H:%M}</div>', unsafe_allow_html=True)

        col1, col2, _ = st.columns([1, 1, 4])
        with col1:
            if experiment_status in EXPERIMENT_STATUS_LABEL:
                # a proposed experiment can still be advanced -- only a real
                # in-flight/closed experiment locks the card.
                st.markdown(
                    f'<span class="fw-status-gold">{EXPERIMENT_STATUS_LABEL[experiment_status]}</span>',
                    unsafe_allow_html=True,
                )
            elif st.button("Approve experiment", key=f"approve_{finding_id}", type="primary"):
                approve_experiment(con, finding_id)
                st.session_state[flash_key] = True
                st.cache_data.clear()
                st.rerun()
        with col2:
            if st.button("Dismiss", key=f"dismiss_{finding_id}"):
                dismiss_finding(con, finding_id)
                st.cache_data.clear()
                st.rerun()


def render_experiment_log(experiments: list[dict]) -> None:
    st.markdown("### Experiment log")
    if not experiments:
        st.markdown('<span class="fw-footer">No experiments yet. Approve an opportunity to begin.</span>', unsafe_allow_html=True)
        return
    for e in experiments:
        with st.container(border=True):
            cols = st.columns([3, 1, 1])
            with cols[0]:
                st.markdown(f'<span class="fw-card-title" style="font-size:14px">{e["title"]}</span>', unsafe_allow_html=True)
            with cols[1]:
                st.markdown(f'<span class="fw-status-badge">{e["status"]}</span>', unsafe_allow_html=True)
            with cols[2]:
                if e["observed_lift"] is not None:
                    st.markdown(f'<span style="color:{SUCCESS}; font-weight:600">+{e["observed_lift"]:.0%}</span>', unsafe_allow_html=True)
            if e["outcome_notes"]:
                with st.expander("Outcome notes"):
                    st.write(e["outcome_notes"])


def main():
    con = get_connection()
    stats = get_scan_stats(con)
    findings = get_findings(con)
    experiments = get_experiments(con)

    header_left, header_right = st.columns([3, 2])
    with header_left:
        st.markdown(f'<div style="margin-bottom:6px">{LOCKUP_SVG}</div>', unsafe_allow_html=True)
        st.markdown('<span style="color:#8A8F98">Growth intelligence · Relay</span>', unsafe_allow_html=True)
    with header_right:
        last_scan = stats["last_scan"]
        last_scan_str = last_scan.strftime("%d %b %Y %H:%M") if last_scan else "n/a"
        st.markdown(
            f'<div style="text-align:right; font-size:12px; color:#8A8F98; line-height:1.6; padding-top:8px">'
            f'Last scan: {last_scan_str}<br>'
            f'Data: local · dbt/flywheel.duckdb · read-only marts</div>',
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:1.5rem'></div>", unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Accounts scanned", f"{stats['accounts']:,}")
    m2.metric("Events analysed", f"{stats['events']:,}")
    m3.metric("Open opportunities", f"{stats['opportunities']:,}")
    m4.metric("Experiments live", f"{stats['experiments_live']:,}")

    st.markdown("<div style='height:2rem'></div>", unsafe_allow_html=True)

    status_by_finding = {e["finding_id"]: e["status"] for e in experiments}

    st.markdown("### Opportunity feed")
    if not findings:
        st.markdown('<span class="fw-footer">No opportunities surfaced yet.</span>', unsafe_allow_html=True)
    for i, f in enumerate(findings, 1):
        render_card(i, f, con, status_by_finding.get(f["finding_id"]))

    st.markdown("<div style='height:2rem'></div>", unsafe_allow_html=True)
    render_experiment_log(experiments)


if __name__ == "__main__":
    main()
