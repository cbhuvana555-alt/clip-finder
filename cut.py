import shutil
import subprocess
import sys


def find_ffmpeg():
    """Use ffmpeg from the PC if installed, otherwise the copy that pip installed."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def to_seconds(t):
    """Turn '04:16' or '1:02:30' or '75' into seconds."""
    seconds = 0.0
    for part in str(t).split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def cut(video, start, end, out):
    begin = to_seconds(start)
    length = to_seconds(end) - begin
    command = [
        find_ffmpeg(), "-y",
        "-ss", str(begin),          # where to start
        "-i", video,                # the big video
        "-t", str(length),          # how long the clip is
        "-c:v", "libx264", "-c:a", "aac",
        out,
    ]
    subprocess.run(command, check=True)
    print("Saved:", out)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print("Usage: python cut.py video.mp4 START END output.mp4")
        print("Example: python cut.py talk.mp4 00:10 00:50 clip1.mp4")
        sys.exit(1)
    cut(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
