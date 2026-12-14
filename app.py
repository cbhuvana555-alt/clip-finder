import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import streamlit as st

from caption_styles import STYLES, write_vtt
from youtube_clips import (download_clip, find_clips, get_transcript, get_video_id,
                           listen_clip, mmss, preview_frame, render_clip)

SETTINGS = "settings.json"   # remembers favourite caption style, zoom, caption size and position
ACCENT = "#3D5AFE"


@st.cache_resource
def workers():
    """Shared helpers that do slow work (listening, cutting) in the background, several at once."""
    return ThreadPoolExecutor(max_workers=4)


def make_one(raw, job, style, number, zoom, size, position):
    """Wait for this clip's captions (usually already done in the background), then render it."""
    try:
        lines = job.result()
    except Exception:
        lines = listen_clip(raw, number)   # the background try failed: listen again now
    return render_clip(raw, lines, style, number, zoom, size, position)


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(**changes):
    settings = load_settings()
    settings.update(changes)
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(settings, f)


def style_sample(style):
    """Small dark box showing how a caption style looks."""
    s = STYLES[style]
    text = "CHOOSE YOUR CAPTION STYLE" if s["upper"] else "Choose your caption style"
    if s["mode"] == "karaoke":
        words = text.split()
        text = " ".join(f"<span style='color:#ffeb00'>{w}</span>" if n < 2 else w
                        for n, w in enumerate(words))
    elif s["mode"] == "pop":
        text = "LAGTA"
    st.markdown(
        f"<div class='sample'><span style='{s['preview']}'>{text}</span></div>"
        f"<div class='muted small'>{s['about']}</div>",
        unsafe_allow_html=True,
    )


def section(title, sub=""):
    st.markdown(f"<div class='section-title'>{title}</div>"
                + (f"<div class='muted'>{sub}</div>" if sub else ""), unsafe_allow_html=True)


st.set_page_config(page_title="Clip Finder", page_icon="✂️", layout="wide")

# ---------- Look and feel ----------
st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, .stApp, .stApp *:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {{
    font-family: 'Inter', sans-serif !important; }}
.stApp {{ background: #fff; color: #111; }}
header[data-testid="stHeader"], footer, .stDeployButton, [data-testid="stToolbar"], [data-testid="InputInstructions"], [data-testid="stHeaderActionElements"] {{ display: none !important; }}
html {{ font-size: 16px; }}
.block-container {{ max-width: 1180px; padding: 1.2rem 2rem 4rem; }}

.nav {{ display:flex; justify-content:space-between; align-items:center; margin-bottom: 56px; }}
.logo {{ display:flex; align-items:center; gap:9px; font-weight:700; font-size:19px; color:#111; }}
.logo-mark {{ background:#111; color:#fff; width:32px; height:32px; border-radius:10px;
             display:flex; align-items:center; justify-content:center; font-size:15px; }}
.nav-pill {{ background:#111; color:#fff; border-radius:999px; padding:8px 16px; font-size:14px; font-weight:600; }}

.hero h1 {{ font-size: clamp(44px, 6vw, 80px); line-height: 1.02; letter-spacing: -0.045em;
           font-weight: 700; text-align: center; color: #111; margin: 0; padding: 0; }}
.accent {{ color: {ACCENT}; }}
.rotator {{ display:inline-block; height:1.04em; overflow:hidden; vertical-align:bottom; }}
.rotator span {{ display:block; color:{ACCENT}; animation: spin 9s infinite; }}
@keyframes spin {{
  0%, 28% {{ transform: translateY(0); }}
  33%, 61% {{ transform: translateY(-100%); }}
  66%, 94% {{ transform: translateY(-200%); }}
  100% {{ transform: translateY(0); }} }}
.hero p {{ text-align:center; color:#555; font-size:18px; margin: 22px 0 8px; }}

.steps {{ display:flex; justify-content:center; gap:8px; margin: 22px 0 18px; flex-wrap: wrap; }}
.step {{ background:#f4f4f5; color:#666; border-radius:999px; padding:6px 15px 6px 6px;
        font-size:14px; font-weight:500; display:flex; align-items:center; gap:8px; }}
.step b {{ background:#e4e4e7; color:#555; border-radius:50%; width:24px; height:24px;
          display:inline-flex; align-items:center; justify-content:center; font-size:12px; }}
.step.done b {{ background:#111; color:#fff; }}
.step.on {{ background:#111; color:#fff; }}
.step.on b {{ background:{ACCENT}; color:#fff; }}

/* link box as a rounded pill */
[data-testid="stTextInputRootElement"], [data-testid="stTextInput"] div[data-baseweb="input"],
[data-testid="stTextInput"] div[data-baseweb="base-input"] {{ border-radius:999px !important;
    background:#f4f4f5 !important; border-color:#f4f4f5 !important; }}
[data-testid="stTextInputRootElement"]:focus-within {{ border-color:{ACCENT} !important; }}
[data-testid="stTextInput"] input {{ background:transparent; padding: 16px 24px; font-size: 16px; }}

/* buttons: black pills, blue on hover */
.stButton button, [data-testid="stFormSubmitButton"] button, [data-testid="stDownloadButton"] button {{
    border-radius: 999px !important; font-weight: 600 !important; padding: 11px 24px !important; font-size: 15px !important; }}
button[kind="primary"], button[kind="primaryFormSubmit"] {{
    background:#111 !important; border-color:#111 !important; color:#fff !important; }}
button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {{
    background:{ACCENT} !important; border-color:{ACCENT} !important; }}

/* all videos are shown vertical 9:16, like a phone */
[data-testid="stVideo"] {{ aspect-ratio: 9 / 16; width: 220px !important; max-width: 100%; height: auto;
    object-fit: cover; border-radius: 18px; background:#000; display:block; margin: 0 auto 10px; }}
.made-tag {{ text-align:center; font-size:13px; font-weight:600; color:#16a34a; margin:-4px 0 6px; }}
.changed-tag {{ text-align:center; font-size:13px; color:#b45309; margin:-4px 0 6px; }}
[data-testid="stImage"] img {{ border-radius: 18px; }}

/* cards */
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 22px !important; }}
.section-title {{ font-size: 32px; font-weight: 700; letter-spacing: -0.03em; margin: 56px 0 4px; color:#111; }}
.muted {{ color:#666; }}
.small {{ font-size: 13px; margin-top: 6px; }}
.why {{ color:#555; font-size:13px; line-height:1.4; display:-webkit-box; -webkit-line-clamp:2;
        -webkit-box-orient:vertical; overflow:hidden; }}
/* compact clip cards */
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlock"] {{ gap: 0.45rem; }}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stWidgetLabel"] p {{ font-size: 13px; }}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stSlider"] {{ padding-bottom: 0; }}
[data-testid="stVerticalBlockBorderWrapper"] [data-baseweb="select"] > div {{ min-height: 36px; }}
.sample {{ background:#18181b; border-radius:16px; padding:22px 10px; text-align:center; font-size:1.35em; }}

/* the black results panel */
.st-key-results {{ background:#0b0b0c; border-radius: 30px; padding: 34px 28px; margin-top: 50px; }}
.st-key-results, .st-key-results p, .st-key-results div {{ color:#fff; }}
.st-key-results [data-testid="stDownloadButton"] button {{ background:#fff !important; color:#111 !important;
    border: none !important; width: 100%; }}
.st-key-results [data-testid="stDownloadButton"] button:hover {{ background:{ACCENT} !important; color:#fff !important; }}
.results-title {{ font-size: 32px; font-weight: 700; letter-spacing:-0.03em; text-align:center; margin-bottom: 18px; }}

.foot {{ text-align:center; color:#999; font-size:13px; margin-top: 70px; }}
</style>
""", unsafe_allow_html=True)

settings = load_settings()
names = list(STYLES)
clips = st.session_state.get("clips", [])
made = st.session_state.get("made", {})
step = 3 if made else (2 if clips else 1)

# ---------- Top bar and hero ----------
st.markdown("""
<div class='nav'>
  <div class='logo'><div class='logo-mark'>✂</div>Clip Finder</div>
  <div class='nav-pill'>Reels · Shorts · 9:16</div>
</div>
<div class='hero'>
  <h1>Turn <span class='rotator'><span>podcasts</span><span>interviews</span><span>lectures</span></span><br>
  into <span class='accent'>clips</span><br>that go viral.</h1>
  <p>Paste a YouTube link. AI finds the best moments, you pick, it cuts and captions them.</p>
</div>
""", unsafe_allow_html=True)


def pill(n, text):
    state = "on" if n == step else ("done" if n < step else "")
    return f"<div class='step {state}'><b>{n}</b>{text}</div>"


st.markdown("<div class='steps'>" + pill(1, "Paste a link") + pill(2, "Pick & style")
            + pill(3, "Clips ready") + "</div>", unsafe_allow_html=True)

# ---------- Link box ----------
_, mid, _ = st.columns([1, 6, 1])
with mid:
    with st.form("link_form", border=False):
        box, many, btn = st.columns([5, 2, 1.3], vertical_alignment="center")
        url = box.text_input("YouTube link", placeholder="🔗  Paste a YouTube link here",
                             label_visibility="collapsed")
        count = many.selectbox("How many clips", ["Auto"] + list(range(1, 11)),
                               format_func=lambda n: "Auto (AI decides)" if n == "Auto"
                               else f"{n} clip" + ("s" if n > 1 else ""),
                               label_visibility="collapsed")
        go = btn.form_submit_button("Get clips", type="primary", use_container_width=True)

if go and url:
    video_id = get_video_id(url)
    if not video_id:
        st.error("That doesn't look like a YouTube link.")
    else:
        try:
            with st.spinner("Reading the video and finding the best moments..."):
                language, parts = get_transcript(video_id)
                found = find_clips(parts, None if count == "Auto" else count)
            link = f"https://www.youtube.com/watch?v={video_id}"
            pool = workers()
            with st.spinner(f"Getting {len(found)} previews..."):
                downloads = {i: pool.submit(download_clip, link, clip, i)
                             for i, clip in enumerate(found, 1)}
                raws = {i: d.result() for i, d in downloads.items()}
            # write captions for every clip so each preview plays with them
            jobs = {i: pool.submit(listen_clip, raw, i) for i, raw in raws.items()}
            with st.spinner("Writing captions for every clip..."):
                for attempt in range(2):   # if Gemini fails on a clip, try that clip once more
                    for i, job in list(jobs.items()):
                        try:
                            job.result()
                        except Exception as e:
                            with open("errors.log", "a", encoding="utf-8") as log:
                                log.write(f"captions clip {i}, try {attempt + 1}: {e!r}\n")
                            if attempt == 0:
                                jobs[i] = pool.submit(listen_clip, raws[i], i)
            st.session_state.update(clips=found, language=language, link=link, raws=raws,
                                    jobs=jobs, made={})
            st.rerun()
        except Exception as e:
            st.error(f"Something went wrong: {e}")

# ---------- Pick, style and make ----------
BOX_H = 220 * 16 / 9   # the clip player is 220 px wide, 9:16


def cue_css(i, style, size):
    """CSS that draws the browser captions like the burned-in style (for the live preview)."""
    s = STYLES[style]
    k = BOX_H / 1280
    px = s["size"] * 1.35 * size * k
    o = max(1, round(s["outline"] * size * k))
    color = {"&H0000FFFF": "#ffeb00", "&H0000FF7F": "#7fff00"}.get(s["color"], "#ffffff")
    shadow = ",".join(f"{x}px {y}px 0 #000" for x in (-o, 0, o) for y in (-o, 0, o))
    box = s["mode"] == "box"
    css = (f".st-key-vid_{i} video::cue {{ color:{color}; background:{'rgba(0,0,0,.6)' if box else 'transparent'};"
           f" font-family:'{s['font']}', Arial, sans-serif; font-weight:{600 if s['font'] == 'Arial' else 900};"
           f" font-size:{px:.1f}px; line-height:1.15; white-space:normal; text-shadow:{'none' if box else shadow}; }}")
    if s["mode"] == "karaoke":
        css = css.replace(f"color:{color};", "color:#ffffff;", 1)
        css += f" .st-key-vid_{i} video::cue(b) {{ color:#ffeb00; }}"
    return css


def frame_css(i, zoom):
    """Show the same part of the picture the finished 9:16 clip will show."""
    wide = 0.31640625 / zoom          # share of the 16:9 picture's width that fits
    tall = min(1.0, 1 / zoom)         # share of its height
    return (f".st-key-vid_{i} video {{ object-fit:contain !important;"
            f" object-view-box: inset({(1 - tall) * 50:.2f}% {(1 - wide) * 50:.2f}%); }}")


def remember(i):
    """The last look you chose becomes the default for new clips."""
    ss = st.session_state
    save_settings(favourite=ss[f"style_{i}"], zoom=ss[f"zoom_{i}"], size=ss[f"size_{i}"],
                  position=ss[f"pos_{i}"])


if clips:
    section("Pick and style your clips",
            "Tick the clips you want. Each clip has its own caption style, zoom, size and position, "
            f"and its video shows the result live. Transcript: {st.session_state['language']}.")
    made = st.session_state.setdefault("made", {})
    for k in [k for k, v in made.items() if not isinstance(v, tuple)]:
        del made[k]   # left over from the old version of the app
    fav = settings.get("favourite", "Karaoke")
    chosen, css = {}, []
    cols = st.columns(3)
    for i, clip in enumerate(clips, 1):
        with cols[(i - 1) % 3]:
            with st.container(border=True):
                video_area = st.container()
                picked = st.checkbox(f"**{clip['title']}**", key=f"pick_{i}")
                st.markdown(f"<div class='muted small'>{int(clip['end'] - clip['start'])} s · "
                            f"from {mmss(clip['start'])}</div>"
                            f"<div class='why'>{clip['why']}</div>", unsafe_allow_html=True)
                style = st.selectbox("Caption style", names, index=names.index(fav), key=f"style_{i}",
                                     on_change=remember, args=(i,))
                z, sz = st.columns(2)
                zoom = z.slider("Zoom", 0.56, 2.0, float(settings.get("zoom", 1.0)), 0.02,
                                key=f"zoom_{i}", on_change=remember, args=(i,),
                                help="1.0 fills the frame. Higher = closer. Lower = more of the picture.")
                size = sz.slider("Caption size", 0.5, 2.0, float(settings.get("size", 1.0)), 0.05,
                                 key=f"size_{i}", on_change=remember, args=(i,))
                position = st.slider("Caption position (top → bottom)", 5, 95,
                                     int(settings.get("position", 70)), key=f"pos_{i}",
                                     on_change=remember, args=(i,))
                look = (style, zoom, size, position)
                if picked:
                    chosen[i] = look

                with video_area:
                    raw = st.session_state["raws"].get(i)
                    done = made.get(i)
                    if done and done[1] == look and os.path.exists(done[0]):
                        st.video(done[0])
                        st.markdown("<div class='made-tag'>✓ Clip made</div>", unsafe_allow_html=True)
                        with open(done[0], "rb") as f:
                            st.download_button("Download", f, file_name=os.path.basename(done[0]),
                                               key=f"download_{i}", use_container_width=True)
                    elif raw and os.path.exists(raw):
                        job = st.session_state["jobs"].get(i)
                        subs = None
                        if job and job.done() and not job.exception():
                            subs = write_vtt(job.result(), style, f"subs_{i}.vtt", position)
                        with st.container(key=f"vid_{i}"):
                            st.video(raw, subtitles=subs)
                        css.append(cue_css(i, style, size) + frame_css(i, zoom))
                        if done:
                            st.markdown("<div class='changed-tag'>Changed: make it again to update</div>",
                                        unsafe_allow_html=True)
    if css:
        st.markdown("<style>" + "\n".join(css) + "</style>", unsafe_allow_html=True)

    # ---------- Make ----------
    todo = {i: look for i, look in chosen.items() if made.get(i, (None, None))[1] != look}
    st.write("")
    _, centre, _ = st.columns([2, 2, 2])
    with centre:
        label = f"✨ Make {len(todo)} clip(s)" if todo or not chosen else "✓ All ticked clips are made"
        make = st.button(label, type="primary", disabled=not todo, use_container_width=True)
    for msg in st.session_state.pop("errors", []):
        st.error(msg)
    if make:
        errors = []
        pool = workers()
        jobs = st.session_state.setdefault("jobs", {})
        for i in todo:
            if i not in jobs:
                jobs[i] = pool.submit(listen_clip, st.session_state["raws"][i], i)
        with st.spinner(f"Making {len(todo)} clip(s) at the same time..."):
            tasks = {pool.submit(make_one, st.session_state["raws"][i], jobs[i], look[0], i,
                                 look[1], look[2], look[3]): i
                     for i, look in todo.items()}
            progress = st.progress(0.0)
            for n, task in enumerate(as_completed(tasks), 1):
                i = tasks[task]
                try:
                    made[i] = (task.result(), todo[i])
                except Exception as e:
                    errors.append(f"Clip {i}: something went wrong: {e}")
                progress.progress(n / len(tasks), text=f"{n} of {len(tasks)} done")
        st.session_state["errors"] = errors
        st.rerun()

st.markdown("<div class='foot'>Built by Bhuvana Chandra Mudavath · Python, Streamlit, "
            "Gemini and ffmpeg</div>", unsafe_allow_html=True)
