"""Turn rendered frames + narration + sound effects into the finished Short.

    python tools/finish.py FRAMES_DIR VOICE WORDS_JSON SOUND_JSON OUT.mp4 [--fps 24]

Captions: 2-3 words at a time in white; the word being spoken turns yellow, using the narration's real word times.
Sound: the voice on top, a quiet bed underneath, and each effect at its cue (SOUND_JSON: cues of
[seconds, sound name in audio/sfx, gain dB, optional length to loop to]). Levelled to -14 LUFS.
"""
import json
import os
import re
import subprocess
import sys

frames, voice, words_path, sound_path, out = sys.argv[1:6]
fps = int(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 24
film = "--film" in sys.argv          # light grain and a lens vignette, like a camera, not a screen grab
out_fps = max(fps, 30)
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
font_dir = os.path.join(root, "assets", "fonts")
sfx_dir = os.path.join(root, "audio", "sfx")
words = json.load(open(words_path))
sound = json.load(open(sound_path))
n_frames = len([f for f in os.listdir(frames) if f.startswith("f_") and f.endswith(".png")])
end = n_frames / fps


def ts(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


# --- captions: sentences -> chunks of up to 3 words, breaking after , : . ? !
sentences, cur = [], []
for w in words:
    cur.append(w)
    if w["word"][-1] in ".?!:":
        sentences.append(cur)
        cur = []
if cur:
    sentences.append(cur)
chunks = []
for s in sentences:
    c = []
    for w in s:
        c.append(w)
        if len(c) == 3 or (len(c) >= 2 and re.search(r"[,:]$", w["word"])):
            chunks.append(c)
            c = []
    if c:
        if len(c) == 1 and chunks and len(chunks[-1]) < 3 and chunks[-1][-1] in s:
            chunks[-1] += c
        else:
            chunks.append(c)
WHITE, YELLOW = r"{\c&HFFFFFF&}", r"{\c&H00D7FF&}"
events = []
for ci, c in enumerate(chunks):
    nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else c[-1]["end"] + 0.4
    for k, w in enumerate(c):
        a = w["start"] if k else min(w["start"], c[0]["start"])
        b = c[k + 1]["start"] if k + 1 < len(c) else min(nxt, w["end"] + 0.35)
        line = " ".join((YELLOW if j == k else WHITE) + x["word"] for j, x in enumerate(c))
        events.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{line}")

# --- series tag and follow prompt in the last seconds (SOUND_JSON "end_tag": {"title": "NOW YOU NOTICE", "sub": "Follow to notice more"}); never a number
tag = sound.get("end_tag")
if tag:
    a = max(0.0, end - 3.2)          # the last ~3 s, at the top: it can share the screen with the closing line
    txt = r"{\fad(400,0)\fs64\b1}" + tag["title"]
    if tag.get("sub"):
        txt += r"\N{\fs46\b0\c&H00D7FF&}" + tag["sub"]
    events.append(f"Dialogue: 1,{ts(a)},{ts(end)},Tag,,0,0,0,,{txt}")

ass = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter ExtraBold,82,&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,0,0,0,0,100,100,0,0,1,5,2,2,90,90,560,1
Style: Tag,Inter ExtraBold,64,&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,0,0,0,0,100,100,2,0,1,4,2,8,90,90,240,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n"
ass_path = os.path.abspath(out) + ".ass"
open(ass_path, "w").write(ass)

# --- sound
def bed_drop(bed):
    """The background ducks for a moment just before the main reveal (owner's rule): down over 0.15 s about 0.6 s
    before 'drop_at', held low, back up over 0.45 s just after. Voice and effects are untouched."""
    a = bed.get("drop_at")
    if a is None:
        return ""
    lo = 0.06
    e = (f"if(lt(t,{a - 0.6:.3f}),1,if(lt(t,{a - 0.45:.3f}),1-(1-{lo})*(t-{a - 0.6:.3f})/0.15,"
         f"if(lt(t,{a + 0.15:.3f}),{lo},if(lt(t,{a + 0.6:.3f}),{lo}+(1-{lo})*(t-{a + 0.15:.3f})/0.45,1))))")
    return f"volume='{e}':eval=frame,"


inputs = ["-framerate", str(fps), "-i", os.path.join(frames, "f_%04d.png"), "-i", voice,
          "-stream_loop", "-1", "-i", os.path.join(sfx_dir, sound["bed"]["sound"] + ".mp3")]
parts = [f"[1:a]aresample=48000,volume=0dB[v]",
         f"[2:a]aresample=48000,atrim=0:{end:.3f},volume={sound['bed']['db']}dB,{bed_drop(sound['bed'])}"
         f"afade=t=in:d=1,afade=t=out:st={end - 1.5:.3f}:d=1.5[bed]"]
labels = ["[v]", "[bed]"]
for i, cue in enumerate(sound["cues"]):
    at, name, db = cue[0], cue[1], cue[2]
    length = cue[3] if len(cue) > 3 else None
    idx = 3 + i
    if length:
        inputs += ["-stream_loop", "-1"]
    inputs += ["-i", os.path.join(sfx_dir, name + ".mp3")]
    trim = f"atrim=0:{length},afade=t=in:d=0.6,afade=t=out:st={length - 1.2}:d=1.2," if length else ""
    ms = int(at * 1000)
    parts.append(f"[{idx}:a]aresample=48000,{trim}volume={db}dB,adelay={ms}|{ms}[s{i}]")
    labels.append(f"[s{i}]")
parts.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=first,"
             f"apad=whole_dur={end:.3f},atrim=0:{end:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[a]")
look = "vignette=angle=PI/6:mode=forward,noise=c0s=5:c0f=t+u," if film else ""
parts.append(f"[0:v]scale=1080:1920:flags=lanczos,{look}subtitles={ass_path}:fontsdir={font_dir},fps={out_fps},format=yuv420p[vid]")
cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(parts),
       "-map", "[vid]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
       "-c:a", "aac", "-b:a", "192k", "-t", f"{end:.3f}", "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
print("wrote", out, f"{end:.2f} s")
