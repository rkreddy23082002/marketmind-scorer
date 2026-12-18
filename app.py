# Verdikt — signal, located.  (formerly MarketMind Opportunity Scorer)
#
# Method: Gemini reads the signal and scores three factors, each with a written reason.
# The final 1–10 score is calculated in code from those factors, so the number always
# answers to the reasoning. Every score is drawn as a star in the Stellar Verdict identity.
import hashlib
import html
import json
import random
import re
from pathlib import Path

import requests
import streamlit as st

# ---------------------------------------------------------------- brand tokens
SPACE, RAISED, LINE = "#06070D", "#0D0F1C", "#20243A"
STARLIGHT, DIM = "#FFFFFF", "#9EA5BE"
SIGNAL, EMBER, NEBULA = "#8FD6FF", "#FF5A1F", "#C9A6FF"

# ---------------------------------------------------------------- method
WEIGHTS = {"market": 0.40, "timing": 0.35, "defensibility": 0.25}
PURSUE, WATCH = 8.0, 4.0

st.set_page_config(page_title="Verdikt — signal, located.", page_icon="mark.svg", layout="centered")

st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&family=Newsreader:ital,opsz,wght@0,6..72,500;0,6..72,600;1,6..72,400&display=swap');
html, body, .stMarkdown, p, label, input, textarea, button {{ font-family: 'IBM Plex Sans', sans-serif; }}
h1, h2, h3, .vk-serif {{ font-family: 'Newsreader', Georgia, serif !important; font-weight: 600 !important; color: {STARLIGHT} !important; }}
.stApp {{ background: {SPACE}; }}
.block-container {{ padding-top: 2.2rem; }}
.vk-head {{ display:flex; align-items:center; gap:14px; }}
.vk-head .name {{ font-family:'Newsreader',Georgia,serif; font-size:36px; font-weight:600; color:{STARLIGHT}; }}
.vk-tag {{ color:{SIGNAL}; font-size:15px; margin: 2px 0 6px 2px; }}
.vk-intro {{ color:{DIM}; font-size:15.5px; margin-bottom: 8px; }}
.vk-card {{ background:{RAISED}; border:1px solid {LINE}; border-radius:4px; padding:22px 24px; margin:14px 0; }}
.vk-score {{ font-family:'IBM Plex Mono',monospace; font-size:54px; line-height:1; }}
.vk-band {{ font-family:'IBM Plex Mono',monospace; font-size:14px; margin-top:6px; }}
.vk-label {{ font-weight:600; font-size:19px; color:{STARLIGHT}; }}
.vk-cat {{ color:{DIM}; font-size:13.5px; margin-bottom:10px; }}
.vk-dim {{ color:{DIM}; font-size:14.5px; }}
.vk-factor {{ display:grid; grid-template-columns:120px 1fr 32px; gap:12px; align-items:center; padding:10px 0; border-top:1px solid {LINE}; }}
.vk-bar {{ height:6px; background:{LINE}; border-radius:3px; overflow:hidden; }}
.vk-bar i {{ display:block; height:100%; background:{SIGNAL}; }}
.vk-mono {{ font-family:'IBM Plex Mono',monospace; font-size:14px; color:{SIGNAL}; }}
.vk-why {{ grid-column:1 / -1; font-size:13.5px; color:{DIM}; margin-top:-4px; }}
.stButton > button {{ border-radius:4px; font-weight:600; }}
.stButton > button[kind="primary"] {{ background:{SIGNAL}; color:{SPACE}; border:none; }}
.vk-foot {{ color:{DIM}; font-size:13px; margin-top:28px; }}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------- header
mark = Path(__file__).with_name("mark.svg").read_text()
st.markdown(
    f'<div class="vk-head">{mark.replace("<svg ", "<svg width=42 height=42 ", 1)}<span class="name">Verdikt</span></div>'
    f'<div class="vk-tag">signal, located.</div>'
    f'<div class="vk-intro">Paste in a market signal: a funding announcement, a headline, a trend you noticed. '
    f'Verdikt scores it from 1 to 10 and shows the reasoning behind the number.</div>',
    unsafe_allow_html=True)

# ---------------------------------------------------------------- API key
# On Streamlit Community Cloud, set this in Settings -> Secrets as:
# GEMINI_API_KEY = "your-key-here"   (optional: GEMINI_MODEL = "model-name")
api_key = st.secrets.get("GEMINI_API_KEY", None)
MODEL = st.secrets.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
if not api_key:
    st.warning("No Gemini API key configured. The app owner needs to add GEMINI_API_KEY in Streamlit's Secrets settings for scoring to work.")

if "sky" not in st.session_state:
    st.session_state.sky = []

SAMPLES = {
    "Funding round": ("Dental-clinic AI bookkeeping startup", "Fintech, Healthcare, SaaS",
                      "Seed round of $4M for an AI bookkeeping tool built only for dental clinics; 300 clinics on the waitlist."),
    "Launch": ("Note-taking app", "Productivity, Consumer apps",
               "Popular note-taking app adds an AI summary button for all users."),
    "Trend": ("Heat-pump installers, New England", "Climate, Home services",
              "Search interest in heat-pump installers in New England up 60% year over year after new state rebates."),
}


def load_sample(name):
    c, i, h = SAMPLES[name]
    st.session_state.company, st.session_state.industry, st.session_state.headline = c, i, h


# ---------------------------------------------------------------- scoring
def build_prompt(company, industry, headline):
    return f"""You are Verdikt, a market-signal analyst for early-stage founders.
Decide whether this signal is worth pursuing for a founder right now.

Company/Topic: {company}
Industry: {industry}
Signal: {headline}

Work in this order:
1. read: who this affects and what actually changed, in one sentence.
2. Score three factors from 1 to 10, each with a one-sentence reason:
   market (how large and underserved the opportunity is),
   timing (how strong the reason to act now is),
   defensibility (how hard it would be for copycats to take the opening).
3. reason: one or two plain sentences telling the founder what this means for them. No hedging words.
4. confidence: "high", "medium" or "low", based on how much the signal itself tells you.
5. would_change: one sentence naming the single fact that would change this verdict.

Use the full 1-10 range. A feature launch in a crowded category is a 2 or 3, not a 6.
Respond ONLY as JSON with exactly these keys:
{{"read": "...", "market": {{"score": 0, "reason": "..."}}, "timing": {{"score": 0, "reason": "..."}},
"defensibility": {{"score": 0, "reason": "..."}}, "reason": "...", "confidence": "...", "would_change": "..."}}"""


def clamp(n):
    try:
        return max(1, min(10, int(round(float(n)))))
    except (TypeError, ValueError):
        return None


def score_opportunity(company, industry, headline, key):
    """Calls Gemini and returns (verdict_dict, error_message)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={key}"
    body = {
        "contents": [{"parts": [{"text": build_prompt(company, industry, headline)}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    try:
        resp = requests.post(url, json=body, timeout=30)
    except requests.exceptions.Timeout:
        return None, "The AI took too long to respond. Please try again in a moment."
    except requests.exceptions.ConnectionError:
        return None, "Couldn't reach the AI service. Check your internet connection and try again."

    if resp.status_code == 429:
        return None, "We've hit the AI service's rate limit for the moment. Please wait a minute and try again."
    if resp.status_code == 404:
        return None, "The AI model being used is no longer available. Please let the tool owner know."
    if resp.status_code != 200:
        return None, f"The AI service returned an unexpected error (code {resp.status_code}). Please try again."

    try:
        raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(re.sub(r"```json\n?|\n?```", "", raw).strip())
        v = {"read": parsed.get("read", ""), "reason": parsed.get("reason", ""),
             "confidence": str(parsed.get("confidence", "medium")).lower(),
             "would_change": parsed.get("would_change", "")}
        for k in WEIGHTS:
            f = parsed.get(k) or {}
            s = clamp(f.get("score"))
            if s is None:
                raise ValueError(f"missing {k}")
            v[k] = {"score": s, "reason": f.get("reason", "")}
        if not v["reason"]:
            raise ValueError("missing reason")
        # The model reasons; the math rules.
        v["score"] = round(sum(v[k]["score"] * w for k, w in WEIGHTS.items()), 1)
        return v, None
    except (KeyError, IndexError, json.JSONDecodeError, ValueError, AttributeError, TypeError):
        return None, "The AI's response couldn't be understood. This sometimes happens. Please try again."


def band(score):
    if score >= PURSUE:
        return "Pursue", SIGNAL
    if score >= WATCH:
        return "Watch", SIGNAL
    return "Noise", NEBULA


def is_verdict(v, items):
    top = max(i["score"] for i in items)
    return v["score"] == top and top >= PURSUE


# ---------------------------------------------------------------- display
def verdict_card(v, verdict=False):
    name, color = band(v["score"])
    if verdict:
        name, color = "Verdict: pursue", EMBER
    e = html.escape
    factors = "".join(
        f'<div class="vk-factor"><span>{k.capitalize()}</span><div class="vk-bar"><i style="width:{v[k]["score"] * 10}%"></i></div>'
        f'<span class="vk-mono">{v[k]["score"]}</span><div class="vk-why">{e(v[k]["reason"])}</div></div>' for k in WEIGHTS)
    src = v.get("source", "").strip()
    src_html = f'<p style="margin-top:12px"><a href="{e(src)}" target="_blank" rel="noopener">View source</a></p>' if src.startswith("http") else ""
    st.markdown(f"""
<div class="vk-card">
  <div style="display:flex;gap:26px;align-items:flex-start;flex-wrap:wrap">
    <div><div class="vk-score" style="color:{color}">{v['score']}</div><div class="vk-band" style="color:{color}">{name}</div></div>
    <div style="flex:1;min-width:230px">
      <div class="vk-label">{e(v['company'])}</div>
      <div class="vk-cat">{e(v['industry'])}</div>
      <div style="font-size:16px;margin-bottom:8px">{e(v['reason'])}</div>
      <div class="vk-dim">Confidence: {e(v['confidence'])}. What would change this: {e(v['would_change'])}</div>
    </div>
  </div>
  <div style="margin-top:16px">{factors}</div>
  {src_html}
</div>""", unsafe_allow_html=True)


def sky_svg(items, H=340):
    W, pad = 760, 44
    top = max(v["score"] for v in items)
    n, stars, bright = len(items), [], []
    for i, v in enumerate(items):
        x = pad + (W - 2 * pad) * ((i + 0.5) / n) + ((int(hashlib.md5(v["company"].encode()).hexdigest()[:4], 16) % 40) - 20)
        y = H - pad - (H - 2 * pad) * ((v["score"] - 1) / 9)
        verdict = v["score"] == top and top >= PURSUE
        color = EMBER if verdict else band(v["score"])[1]
        r = 3 + v["score"] * 1.2
        if v["score"] >= PURSUE:
            bright.append((x, y, verdict))
        halo = (f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r + 9:.0f}" fill="none" '
                f'stroke="{EMBER}" stroke-opacity="0.5"/>') if verdict else ""
        stars.append(
            f'<g><title>{v["score"]}: {html.escape(v["company"])}</title>{halo}'
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="{color}"/>'
            f'<text x="{x + r + 7:.0f}" y="{y + 4:.0f}" fill="{DIM}" '
            f'font-family="IBM Plex Mono, monospace" font-size="13">{v["score"]}</text></g>')
    bright.sort(key=lambda p: (p[2], p[0]))
    line = ""
    if len(bright) >= 2:
        pts = " ".join(f"{x:.0f},{y:.0f}" for x, y, _ in bright)
        line = f'<polyline points="{pts}" fill="none" stroke="{SIGNAL}" stroke-width="1.6" stroke-opacity="0.85"/>'
    rnd = random.Random(7)
    dust = "".join(f'<circle cx="{rnd.uniform(0, W):.0f}" cy="{rnd.uniform(0, H):.0f}" r="{rnd.choice([0.6, 0.8, 1.1])}" '
                   f'fill="#fff" fill-opacity="{rnd.choice([0.25, 0.4, 0.6])}"/>' for _ in range(80))
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" style="display:block;background:{SPACE};border:1px solid {LINE};border-radius:4px">'
            f'{dust}{line}{"".join(stars)}'
            f'<text x="{pad}" y="{H - 14}" fill="{DIM}" font-family="IBM Plex Sans, sans-serif" font-size="12">'
            f'Higher is brighter. Scores of 8+ join the constellation; only the single strongest turns ember.</text></svg>')


# ---------------------------------------------------------------- page
tab_score, tab_method = st.tabs(["Score a signal", "How it scores"])

with tab_score:
    st.markdown('<h3 class="vk-serif">Describe the signal</h3>', unsafe_allow_html=True)
    cols = st.columns(3)
    for c, name in zip(cols, SAMPLES):
        c.button(f"Try a {name.lower()}", on_click=load_sample, args=(name,), use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        company_or_topic = st.text_input("Company or Topic", key="company", placeholder="e.g. Xona Space Systems",
                                         help="Who or what this signal is about. This becomes the headline of your verdict.")
    with col2:
        industry_category = st.text_input("Industry / Category", key="industry", placeholder="e.g. Space, Startups, GPS",
                                          help="A few keywords describing the sector. Helps the AI judge market context.")
    metric_or_headline = st.text_area("Headline or Signal Description", key="headline", height=100,
                                      placeholder="e.g. Xona's commercial GPS alternative is about to go live",
                                      help="The news, announcement or signal you want scored. More detail gives the AI more to reason about.")
    source_url = st.text_input("Source URL (optional)", placeholder="https://...",
                               help="Link back to where you found this signal, if you have one.")

    submitted = st.button("Score this signal", type="primary", use_container_width=True)

    if submitted:
        missing = [n for n, val in [("Company or Topic", company_or_topic), ("Industry / Category", industry_category),
                                    ("Headline or Signal Description", metric_or_headline)] if not val.strip()]
        if missing:
            st.error(f"Please fill in the following before scoring: **{', '.join(missing)}**. "
                     "All three fields help the AI understand the signal.")
        elif not api_key:
            st.error("This tool isn't fully set up yet: no AI key is configured. Please contact the tool owner.")
        else:
            with st.spinner("Reading the signal and writing the reasoning…"):
                v, error = score_opportunity(company_or_topic, industry_category, metric_or_headline, api_key)
            if error:
                st.error(error)
            else:
                v.update(company=company_or_topic.strip(), industry=industry_category.strip(),
                         headline=metric_or_headline.strip(), source=source_url)
                st.session_state.sky.append(v)

    sky = st.session_state.sky
    if sky:
        latest = sky[-1]
        verdict_card(latest, verdict=len(sky) > 1 and is_verdict(latest, sky))
        st.markdown('<h3 class="vk-serif">Your sky this session</h3>', unsafe_allow_html=True)
        st.markdown(sky_svg(sky), unsafe_allow_html=True)
        if len(sky) > 1:
            st.markdown('<div class="vk-dim" style="margin-top:10px">Score a few signals and compare them here. '
                        'The ember star is the one worth your next week.</div>', unsafe_allow_html=True)
            with st.expander("All verdicts this session"):
                for v in sorted(sky, key=lambda s: s["score"], reverse=True):
                    verdict_card(v, verdict=is_verdict(v, sky))
        if st.button("Clear the sky"):
            st.session_state.sky = []
            st.rerun()

with tab_method:
    st.markdown(f"""
<h3 class="vk-serif">The model reasons. The math rules.</h3>
<div class="vk-card">
<p><b>1. Read.</b> Gemini first states who the signal affects and what actually changed, before any number exists.</p>
<p><b>2. Reason.</b> It scores three factors from 1 to 10, each with a one-sentence reason:
<span class="vk-mono">market</span> (size and how underserved), <span class="vk-mono">timing</span> (why now) and
<span class="vk-mono">defensibility</span> (how hard to copy). The response must come back as structured JSON.</p>
<p><b>3. Rule.</b> The final score is calculated in code, not guessed by the model:
<span class="vk-mono">0.40 × market + 0.35 × timing + 0.25 × defensibility</span>.
The same factors always give the same score, and every number traces back to a written reason.</p>
<p><b>4. Draw.</b> Each score becomes a star. Below 4 is faint nebula violet (noise), 4 to 7.9 is signal blue (watch),
and 8 and up joins the constellation (pursue). Only the single strongest signal turns ember.</p>
<p class="vk-dim">Guardrails: temperature 0.2 for consistent scoring, all inputs validated in plain English,
and a "what would change this verdict" line so the founder can push back.</p>
</div>""", unsafe_allow_html=True)

st.markdown('<div class="vk-foot">Built with Streamlit and Google Gemini. Verdikt, signal, located.</div>', unsafe_allow_html=True)
