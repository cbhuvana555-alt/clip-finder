"""Caption styles. Each style turns caption lines into an .ass subtitle file that ffmpeg burns in.

Lines come in as (start, end, text). Word timings are estimated by sharing a line's time
between its words by length, which is close enough for short lines.
"""

STYLES = {
    "Classic": {
        "about": "White text, black outline, bottom. Clean and simple.",
        "font": "Arial", "size": 48, "color": "&H00FFFFFF", "outline": 3,
        "align": 2, "margin": 60, "words": 7, "upper": False, "mode": "line",
        "preview": "color:#fff;text-shadow:-1px -1px 0 #000,1px -1px 0 #000,-1px 1px 0 #000,1px 1px 0 #000;font-family:Arial;font-weight:600;",
    },
    "Bold Yellow": {
        "about": "Big yellow capitals with a thick outline. The classic Reels look.",
        "font": "Arial Black", "size": 60, "color": "&H0000FFFF", "outline": 5,
        "align": 2, "margin": 80, "words": 4, "upper": True, "mode": "line",
        "preview": "color:#ffeb00;text-shadow:-2px -2px 0 #000,2px -2px 0 #000,-2px 2px 0 #000,2px 2px 0 #000;font-family:'Arial Black';",
    },
    "Karaoke": {
        "about": "Each word turns yellow the moment it is spoken.",
        "font": "Arial Black", "size": 56, "color": "&H0000FFFF", "outline": 4,
        "align": 2, "margin": 80, "words": 4, "upper": True, "mode": "karaoke",
        "preview": "color:#fff;text-shadow:-2px -2px 0 #000,2px -2px 0 #000,-2px 2px 0 #000,2px 2px 0 #000;font-family:'Arial Black';",
    },
    "One Word Pop": {
        "about": "One big word at a time in the middle, with a small pop.",
        "font": "Arial Black", "size": 90, "color": "&H0000FF7F", "outline": 6,
        "align": 5, "margin": 0, "words": 1, "upper": True, "mode": "pop",
        "preview": "color:#7fff00;text-shadow:-2px -2px 0 #000,2px -2px 0 #000,-2px 2px 0 #000,2px 2px 0 #000;font-family:'Arial Black';font-size:2em;",
    },
    "Black Box": {
        "about": "White text on a dark box. Easy to read on busy videos.",
        "font": "Arial", "size": 44, "color": "&H00FFFFFF", "outline": 8,
        "align": 2, "margin": 60, "words": 7, "upper": False, "mode": "box",
        "preview": "color:#fff;background:rgba(0,0,0,.75);padding:4px 10px;font-family:Arial;font-weight:600;",
    },
}


def ass_time(seconds):
    cs = int(round(max(0.0, seconds) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean(text):
    return text.replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def word_times(start, end, words):
    """Share the time between start and end over the words, by word length."""
    total = sum(len(w) + 1 for w in words) or 1
    times, t = [], start
    for w in words:
        d = (end - start) * (len(w) + 1) / total
        times.append((t, t + d))
        t += d
    return times


def chunks(lines, size):
    """Split each line into pieces of at most `size` words, each with its own timing."""
    out = []
    for start, end, text in lines:
        words = clean(text).split()
        if not words:
            continue
        timed = list(zip(words, word_times(start, end, words)))
        for i in range(0, len(timed), size):
            part = timed[i:i + size]
            out.append((part[0][1][0], part[-1][1][1], part))
    return out


def default_position(style_name):
    """Where the style sits by default, as % from the top of the video."""
    return 50 if STYLES[style_name]["mode"] == "pop" else 70


def write_ass(lines, style_name, path, size=1.0, position=None, width=720, height=1280):
    """size: 1.0 = normal, 2.0 = twice as big. position: % from the top (centre of the text)."""
    st = STYLES[style_name]
    if position is None:
        position = default_position(style_name)
    border_style = 3 if st["mode"] == "box" else 1
    back = "&H80000000"
    outline_colour = back if st["mode"] == "box" else "&H00000000"
    secondary = "&H00FFFFFF"   # karaoke: words not yet spoken stay white
    font_size = round(st["size"] * 1.35 * size)
    outline = max(1, round(st["outline"] * size))
    per_line = min(st["words"], 5)
    place = f"{{\\an5\\pos({width // 2},{round(height * position / 100)})}}"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{st['font']},{font_size},{st['color']},{secondary},{outline_colour},{back},-1,0,0,0,100,100,0,0,{border_style},{outline},0,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for start, end, part in chunks(lines, per_line):
        words = [w.upper() if st["upper"] else w for w, _ in part]
        if st["mode"] == "karaoke":
            text = " ".join(f"{{\\k{max(1, int(round((e - s) * 100)))}}}{w}"
                            for w, (_, (s, e)) in zip(words, part))
        elif st["mode"] == "pop":
            text = "{\\fscx130\\fscy130\\t(0,120,\\fscx100\\fscy100)}" + words[0]
        else:
            text = " ".join(words)
        events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Main,,0,0,0,,{place}{text}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(events) + "\n")
    return path



def vtt_time(x):
    h, rem = divmod(max(0.0, x), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def write_vtt(lines, style_name, path, position=None):
    """Same caption pieces as the burned-in .ass file, as a .vtt file for the live preview
    in the website (the browser draws them on the video, styled with CSS)."""
    st = STYLES[style_name]
    if position is None:
        position = default_position(style_name)
    out = ["WEBVTT", ""]
    for start, end, part in chunks(lines, min(st["words"], 5)):
        words = [w.upper() if st["upper"] else w for w, _ in part]
        words = [w.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") for w in words]
        if st["mode"] == "karaoke":   # one cue per word: spoken words yellow (inside <b>), the rest white
            for k, (_, (s, e)) in enumerate(part):
                stop = part[k + 1][1][0] if k + 1 < len(part) else end
                text = "<b>" + " ".join(words[:k + 1]) + "</b> " + " ".join(words[k + 1:])
                out += [f"{vtt_time(s)} --> {vtt_time(stop)} line:{int(position)}%,center size:92%",
                        text.strip(), ""]
            continue
        elif st["mode"] == "pop":
            text = words[0]
        else:
            text = " ".join(words)
        out += [f"{vtt_time(start)} --> {vtt_time(end)} line:{int(position)}%,center size:92%", text, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return path
