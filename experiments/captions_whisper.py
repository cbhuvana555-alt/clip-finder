import json
import subprocess
import sys

from google import genai
from google.genai import types

from cut import find_ffmpeg


def load_audio(video):
    """Get the sound out of the video with ffmpeg (16 kHz mono) so Whisper can read it."""
    import numpy as np
    command = [
        find_ffmpeg(), "-v", "error", "-i", video,
        "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "1", "-ar", "16000", "-",
    ]
    raw = subprocess.run(command, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def transcribe(video):
    """Whisper (open-source speech-to-text) listens and returns timed lines.
    multilingual=True lets it switch language while the video is playing."""
    from faster_whisper import WhisperModel
    model = WhisperModel("small", compute_type="int8")
    segments, info = model.transcribe(load_audio(video), multilingual=True, vad_filter=True)
    lines = []
    for seg in segments:
        text = seg.text.strip()
        if text:
            lines.append((seg.start, seg.end, text))
    return lines


def romanize(lines):
    """Ask Gemini to write each line in English letters, the way people type it."""
    texts = [text for _, _, text in lines]
    prompt = (
        "Below is a JSON list of spoken lines. Each can be Telugu, Hindi or English.\n"
        "Rewrite every line in English letters only, the way a native speaker would type it\n"
        "in a chat message. Example: Telugu 'ఏం చేస్తున్నావ్' becomes 'em chestunav'.\n"
        "Keep English words as normal English. Do not translate. Do not add or remove lines.\n"
        "Return a JSON list of strings with exactly the same number of items.\n\n"
        + json.dumps(texts, ensure_ascii=False)
    )
    client = genai.Client()
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    result = json.loads(response.text)
    if not isinstance(result, list) or len(result) != len(texts):
        print("Romanizing did not match the lines, using the original text.")
        return texts
    return [str(item) for item in result]


def srt_time(seconds):
    millis = int(round(seconds * 1000))
    h, rest = divmod(millis, 3600000)
    m, rest = divmod(rest, 60000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(lines, texts, path):
    with open(path, "w", encoding="utf-8") as f:
        for number, ((start, end, _), text) in enumerate(zip(lines, texts), 1):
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
    lines = transcribe(video)
    texts = romanize(lines)
    for (start, end, original), roman in zip(lines, texts):
        print(f"[{start:6.1f}s] {original}  ->  {roman}")
    write_srt(lines, texts, "captions.srt")
    burn(video, "captions.srt", out)
