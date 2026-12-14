"""YouTube clip finding, downloading, cutting and captioning (used by app.py)."""
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import yt_dlp
from google import genai
from google.genai import types
from youtube_transcript_api import YouTubeTranscriptApi

from caption_styles import write_ass
from captions import MODEL, ask_gemini, extract_audio, listen
from cut import find_ffmpeg


def get_video_id(link):
    match = re.search(r"(?:youtu\.be/|v=|shorts/)([A-Za-z0-9_-]{11})", link)
    return match.group(1) if match else None


def mmss(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


def get_transcript(video_id):
    """Returns (language, [(start, end, text), ...]). Prefers English, else any language."""
    available = YouTubeTranscriptApi().list(video_id)
    chosen = None
    for t in available:
        if t.language_code.startswith("en"):
            chosen = t
            break
    if chosen is None:
        chosen = next(iter(available))
    parts = [(p.start, p.start + p.duration, p.text) for p in chosen.fetch()]
    return chosen.language, parts


def how_many(count):
    """Prompt words for how many clips to pick (None = let the AI decide)."""
    if count:
        return f"Pick the {count} best moments (exactly {count} clips)."
    return ("Decide yourself how many truly good clips this video has, between 1 and 10, "
            "and pick only those. Quality over quantity: a weak moment is worse than no clip.")


def to_vtt(lines, position, out):
    """Write caption lines as a .vtt file so the clip player shows them on the video."""
    def t(x):
        h, rem = divmod(max(0.0, x), 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"
    with open(out, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for start, end, text in lines:
            f.write(f"{t(start)} --> {t(end)} line:{int(position)}% align:center\n{text}\n\n")
    return out


def find_clips(parts, count=None):
    """Gemini reads the transcript and returns complete-topic clips as JSON (count=None: AI decides 1-10)."""
    text = "\n".join(f"[{s:.1f}s] {t}" for s, e, t in parts)
    prompt = f"""You are a video editor choosing promo clips for Reels/Shorts.
Below is a transcript. Each line starts with its start time in seconds. {how_many(count)}

Rules:
- Each clip covers ONE complete topic or idea, from where it begins to where it fully finishes.
  Length is decided by the topic (20 seconds or 2 minutes are both fine). Never cut a topic short
  and never add unrelated parts.
- Start at the start of a sentence, with a strong hook.
- End only after the final sentence of the topic has finished. Lines often stop mid-sentence;
  if so, extend to the next line until the sentence ends.
- The clip must make sense without the rest of the video. Prefer teaser-style moments.
- Clips must not overlap. Write title and reason in English.
- "first" and "last" are the first and last words of the clip, copied exactly from the transcript.

Return JSON: [{{"start": seconds, "end": seconds, "title": "...", "why": "one sentence",
"first": "...", "last": "..."}}]
"end" is the start time of the line AFTER the last line of the clip.

TRANSCRIPT:
{text}"""
    response = ask_gemini(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    starts = [s for s, e, t in parts]
    clips = []
    for item in json.loads(response.text):
        # snap to real transcript line starts so we never cut in the middle of a line
        start = min(starts, key=lambda x: abs(x - float(item["start"])))
        end = min(starts + [parts[-1][1]], key=lambda x: abs(x - float(item["end"])))
        if end > start:
            clips.append({
                "start": start, "end": end,
                "title": str(item.get("title", "Clip")),
                "why": str(item.get("why", "")),
                "first": str(item.get("first", "")),
                "last": str(item.get("last", "")),
            })
    return clips[:10]


_full_lock = threading.Lock()


def download_part(link, start, end, out):
    """Get only [start, end] of the YouTube video.
    First try downloading just that part. If that fails, download the whole video once
    (kept as full_<id>.mp4 so other clips reuse it) and cut the part out locally."""
    if os.path.exists(out):
        os.remove(out)
    base = {
        "format": "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "merge_output_format": "mp4",
        "ffmpeg_location": find_ffmpeg(),
        "quiet": True,
        "noplaylist": True,
    }
    video_id = get_video_id(link)
    full = f"full_{video_id}.mp4"
    if os.path.exists(full):   # already downloaded once: just cut locally (fast)
        return cut_local(full, start, end, out)
    try:
        options = dict(base, outtmpl=out,
                       download_ranges=yt_dlp.utils.download_range_func(None, [(start, end)]),
                       force_keyframes_at_cuts=True)
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([link])
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return out
    except Exception:
        pass  # fall back to the full download below

    with _full_lock:
        if not os.path.exists(full):
            with yt_dlp.YoutubeDL(dict(base, outtmpl=full)) as ydl:
                ydl.download([link])
    return cut_local(full, start, end, out)


def cut_local(full, start, end, out):
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-ss", str(start), "-i", full,
         "-t", str(end - start), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
         "-c:a", "aac", out],
        check=True,
    )
    return out


def download_clip(link, clip, number):
    """Download only this clip's part (used for the preview and for making it)."""
    raw = f"part_{number}.mp4"
    return download_part(link, max(0.0, clip["start"] - 0.3), clip["end"] + 0.3, raw)


CHUNK = 25   # seconds. Gemini's timestamps drift on long audio, so it listens to short pieces


def audio_length(path):
    """Length of an audio file in seconds (read from ffmpeg's info text)."""
    info = subprocess.run([find_ffmpeg(), "-i", path], capture_output=True, text=True).stderr
    h, m, sec = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", info).groups()
    return int(h) * 3600 + int(m) * 60 + float(sec)


def listen_clip(raw, number):
    """Gemini listens to the clip in 25-second pieces and returns caption lines.
    One long recording made the timestamps drift (lines ran past the end of the clip),
    so each piece is timed on its own and moved to the right place."""
    audio = extract_audio(raw, f"part_{number}.mp3")
    total = audio_length(audio)
    starts = [t for t in range(0, int(total) + 1, CHUNK) if t < total - 0.5]

    def one(t):
        length = min(CHUNK, total - t)
        piece = f"part_{number}_{t}.mp3"
        subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-ss", str(t), "-t", str(CHUNK),
                        "-i", audio, "-c", "copy", piece], check=True)
        try:
            try:
                lines = listen(piece)
            except Exception:
                lines = listen(piece)   # one more try for this piece
        finally:
            if os.path.exists(piece):
                os.remove(piece)
        # keep every line inside its piece, then move it to its place in the clip
        return [(t + s, t + min(e, length), text) for s, e, text in lines if s < length]

    with ThreadPoolExecutor(max_workers=3) as pool:
        parts = list(pool.map(one, starts))
    return sorted(line for part in parts for line in part)


def video_filter(ass, zoom):
    """9:16 framing. zoom 1.0 = fill the frame (cut the sides), above 1 = closer,
    below 1 = show more of the picture on a blurred background."""
    if zoom >= 1:
        frame = f"crop=ih*9/16/{zoom}:ih/{zoom},scale=720:1280"
    else:
        h = round(1280 * zoom / 2) * 2
        frame = (f"split[a][b];[a]crop=ih*9/16:ih,scale=720:1280,boxblur=20:2[bg];"
                 f"[b]scale=-2:{h}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    return f"{frame},setsar=1,ass={ass}"


def render_clip(raw, lines, style, number, zoom=1.0, size=1.0, position=None):
    """Make the final 9:16 clip with captions burned in."""
    safe = style.lower().replace(" ", "_")
    ass = f"clip_{number}_{safe}.ass"
    out = f"clip_{number}_{safe}_9x16.mp4"
    write_ass(lines, style, ass, size, position)
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-i", raw, "-filter_complex", video_filter(ass, zoom),
         "-c:v", "libx264", "-preset", "superfast", "-crf", "22", "-threads", "0",
         "-c:a", "aac", "-movflags", "+faststart", out],
        check=True,
    )
    return out


def preview_frame(raw, style, zoom=1.0, size=1.0, position=None, out="preview.jpg"):
    """One still picture with sample captions, to check zoom, size and position quickly."""
    sample = [(0.0, 3600.0, "Hum logo ko kya lagta hai")]
    ass = out.rsplit(".", 1)[0] + ".ass"
    write_ass(sample, style, ass, size, position)
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-ss", "5", "-i", raw, "-frames:v", "1",
         "-filter_complex", video_filter(ass, zoom) + ",scale=360:640", out],
        check=True,
    )
    return out

