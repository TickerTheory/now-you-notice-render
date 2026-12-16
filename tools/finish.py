"""Turn rendered frames + the voice track into the finished Short.

    python tools/finish.py FRAMES_DIR AUDIO CAPTIONS_JSON OUT.mp4 [--fps 24]

Captions: 2-3 words at a time in white, the word being spoken turns yellow (no box, no bounce).
Word times are spread across each sentence in proportion to word length (the voice file has sentence
times only). Audio is levelled to -14 LUFS, the usual loudness for Shorts.
"""
import json
import os
import re
import subprocess
import sys

frames, audio, caps, out = sys.argv[1:5]
fps = int(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 24
font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts")
sentences = json.load(open(caps))


def ts(t):
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h}:{m:02d}:{t % 60:05.2f}"


def chunks(words):
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == 3 or (len(cur) == 2 and re.search(r"[,.?!]$", w)):
            out.append(cur)
            cur = []
    if cur:
        if len(cur) == 1 and out and len(out[-1]) < 3:
            out[-1] += cur
        else:
            out.append(cur)
    return out


WHITE, YELLOW = r"{\c&HFFFFFF&}", r"{\c&H00D7FF&}"
events = []
for s in sentences:
    words = s["text"].split()
    weights = [len(re.sub(r"\W", "", w)) + 2 for w in words]
    span, total = s["end"] - s["start"], sum(weights)
    t, times = s["start"], []
    for wgt in weights:
        times.append((t, t + span * wgt / total))
        t += span * wgt / total
    i = 0
    for c in chunks(words):
        for k in range(len(c)):
            a, b = times[i + k]
            if k == len(c) - 1 and i + k == len(words) - 1:
                b = s["end"] + 0.12
            line = " ".join((YELLOW if j == k else WHITE) + w for j, w in enumerate(c))
            events.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{line}")
        i += len(c)

ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter ExtraBold,82,&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,0,0,0,0,100,100,0,0,1,5,2,2,90,90,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n"
ass_path = os.path.abspath(out) + ".ass"
open(ass_path, "w").write(ass)

cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(frames, "f_%04d.png"),
       "-i", audio,
       "-vf", f"scale=1080:1920:flags=lanczos,subtitles={ass_path}:fontsdir={font_dir},fps=30,format=yuv420p",
       "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
       "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
       "-shortest", "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
print("wrote", out)
