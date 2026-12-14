import json
import os

# Load GEMINI_API_KEY from the private .env file (never uploaded to GitHub)
_env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env):
    for _line in open(_env, encoding="utf-8"):
        if "=" in _line and not _line.startswith("#"):
            _k, _v = _line.strip().split("=", 1)
            os.environ.setdefault(_k, _v)

import subprocess
import sys

from google import genai
from google.genai import types

from cut import find_ffmpeg

MODEL = "gemini-3.5-flash-lite"   # if you get a 404, copy the current model name from AI Studio


def ask_gemini(**kwargs):
    """Call Gemini, and if it is busy (503/429), wait and try again up to 4 times."""
    import time
    client = genai.Client()
    for attempt in range(5):
        try:
            return client.models.generate_content(**kwargs)
        except Exception as e:
            busy = any(code in str(e) for code in ("503", "429", "UNAVAILABLE", "overloaded"))
            if not busy or attempt == 4:
                raise
            time.sleep(5 * 2 ** attempt)   # 5, 10, 20, 40 seconds


def extract_audio(video, out="audio.mp3"):
    """Take only the sound out of the video (small mono file)."""
    subprocess.run(
        [find_ffmpeg(), "-y", "-v", "error", "-i", video,
         "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", out],
        check=True,
    )
    return out


def listen(audio_path):
    """Gemini listens to the audio and returns caption lines in English letters."""
    with open(audio_path, "rb") as f:
        data = f.read()
    prompt = (
        "Listen to this audio. The speaker talks in Telugu, Hindi and English and switches "
        "between them. Write down everything that is said, split into short caption lines of "
        "at most 8 words each.\n"
        "Write every line in English letters only, the way a native speaker would type it in "
        "a chat message. Example: Telugu 'ఏం చేస్తున్నావ్' becomes 'em chestunav'. "
        "Keep English words in normal English spelling. Do not translate.\n"
        "Give the start and end time of each line in seconds from the beginning of the audio "
        "(numbers like 12.4). If a part is silent or unclear, skip it and do not invent words.\n"
        'Return a JSON list like [{"start": 0.5, "end": 3.2, "text": "..."}].'
    )
    response = ask_gemini(
        model=MODEL,
        contents=[types.Part.from_bytes(data=data, mime_type="audio/mp3"), prompt],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    items = json.loads(response.text)
    if isinstance(items, dict):   # sometimes the list comes wrapped in an object
        items = next((v for v in items.values() if isinstance(v, list)), [])
    lines = []
    for item in items:
        try:
            start, end = float(item["start"]), float(item["end"])
            text = str(item["text"]).strip()
        except (KeyError, ValueError, TypeError):
            continue   # skip a badly formed line instead of losing the whole piece
        if text and end > start:
            lines.append((start, end, text))
    lines.sort()
    return lines


def srt_time(seconds):
    millis = int(round(seconds * 1000))
    h, rest = divmod(millis, 3600000)
    m, rest = divmod(rest, 60000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(lines, path):
    with open(path, "w", encoding="utf-8") as f:
        for number, (start, end, text) in enumerate(lines, 1):
            f.write(f"{number}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n\n")


def burn(video, srt, out):
    style = "FontSize=11,Bold=1,Outline=2,Alignment=2,MarginV=110"
    command = [
        find_ffmpeg(), "-y", "-i", video,
        "-vf", f"subtitles={srt}:force_style='{style}'",
        "-c:v", "libx264", "-c:a", "aac", out,
    ]
    subprocess.run(command, check=True)
    print("Saved:", out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python captions.py video.mp4 output.mp4")
        sys.exit(1)
    video, out = sys.argv[1], sys.argv[2]
    audio = extract_audio(video)
    lines = listen(audio)
    for start, end, text in lines:
        print(f"[{start:6.1f}s - {end:6.1f}s] {text}")
    write_srt(lines, "captions.srt")
    burn(video, "captions.srt", out)
