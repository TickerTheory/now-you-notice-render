"""sci-002 "You're Taller in the Morning", rendered in Blender (style A: clean 3D). Version 2.

    python videos/sci_002.py -- OUT_DIR [--part P --parts N] [--times 1.0,12.5 ...] [--draft]

Every frame is set by code from the time t (seconds): camera, light, clock, pose, marks. Frames are split
between runners by index (frame i goes to part i % N), so each runner gets a fair mix of easy and hard shots.
--times renders only those moments (for checking); --draft renders small and fast.

Facts on screen follow the script's sources (Tyrrell, Reilly & Troup 1985; Leatt, Reilly & Troup c.1986):
about 19 mm lost over the day, more than half of it in the first hour after getting up, and an ordinary day
costing more height than a 25 km run. Everything is drawn at real size; nothing is exaggerated.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
os.environ.setdefault("NYN_FONT", os.path.join(HERE, "..", "assets", "fonts", "Inter-ExtraBold.otf"))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bedroom as B  # noqa: E402  (builds the room)
import human  # noqa: E402

import json  # noqa: E402

# Narration with exact word times (ElevenLabs, Zach). Shots are placed on these times, not hard-coded seconds.
WORDS = json.load(open(os.path.join(HERE, "..", "audio", "sci-002-words.json")))
SENT = []
_cur = []
for _w in WORDS:
    _cur.append(_w)
    if _w["word"][-1] in ".:?!":
        SENT.append((_cur[0]["start"], _cur[-1]["end"]))
        _cur = []


def W(word, nth=0):
    """Start time of the nth time this word is spoken."""
    hits = [w["start"] for w in WORDS if w["word"].lower().strip(",.:?!") == word.lower()]
    return hits[nth]


FPS = 24
END = round(WORDS[-1]["end"] + 0.65, 2)
FRAMES = int(END * FPS)

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["out"]
OUT = args[0]


def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default


PART, PARTS = int(opt("--part", 0)), int(opt("--parts", 1))
TIMES = [float(x) for x in opt("--times", "").split(",") if x]
DRAFT = "--draft" in args
S = B.S


# ------------------------------------------------------------------------------------------------- helpers
def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def ramp(t, t0, t1):
    return smooth((t - t0) / (t1 - t0)) if t1 > t0 else float(t >= t0)


def lerp(a, b, f):
    if isinstance(a, (tuple, list, Vector)):
        return Vector(a).lerp(Vector(b), f)
    return a + (b - a) * f


def look(o, target):
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()


def emitting(m, strength):
    m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength


# ------------------------------------------------------------------------------------------------- heights
H_MORNING = 1.780           # metres, on getting up
LOSS = 0.019                # over the whole day (Tyrrell et al. 1985)
FIRST_HOUR = 0.011          # "more than half" of it in the first hour
H_NIGHT = H_MORNING - LOSS
H_RUN = H_MORNING - 0.008   # after the run: less than an ordinary day (shown only as higher, no number on screen)
H_MIDMORNING = H_MORNING - 0.014

# ------------------------------------------------------------------------------------------------- the person
you = human.person(name="you", shirt=(0.16, 0.36, 0.78), pants=(0.32, 0.34, 0.42))
bpy.context.view_layer.update()
_dg = bpy.context.evaluated_depsgraph_get()
_body = next(o for o in you.children if o.name.endswith("Body"))
_ev = _body.evaluated_get(_dg)
RAW_TOP = max((_ev.matrix_world @ v.co).z for v in _ev.data.vertices)
K = H_MORNING / RAW_TOP
you.scale = (K, K, K)
you.animation_data_create()
you.rotation_mode = "XYZ"

ik = {}
for bone, chain in (("hand_r", 3), ("hand_l", 3)):
    c = you.pose.bones[bone].constraints.new("IK")
    tgt = bpy.data.objects.new(f"ik-{bone}", None)
    pole = bpy.data.objects.new(f"pole-{bone}", None)
    for o in (tgt, pole):
        bpy.context.collection.objects.link(o)
    c.target, c.pole_target, c.chain_count = tgt, pole, chain
    ik[bone] = (c, tgt, pole)

CLIPS = {n: bpy.data.actions[n] for n in ("walk", "run", "idle_breathe")}


def pose(clip=None, clip_t=0.0):
    """Choose the clip and its time; with no clip, the rest pose. Sets the scene frame for the armature only."""
    ad = you.animation_data
    if clip:
        act = CLIPS[clip]
        if ad.action != act:
            ad.action = act
            if act.slots:
                ad.action_slot = act.slots[0]
        lo, hi = act.frame_range
        f = lo + (clip_t * FPS) % (hi - lo)
        S.frame_set(int(f), subframe=f - int(f))
    else:
        ad.action = None
        for pb in you.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
        S.frame_set(1)


def arms(right=None, left=None):
    """right/left: None (follow the clip) or a point in the person's own space (metres, feet at 0, facing -y)."""
    mw = you.matrix_world
    side = {"hand_r": (right, -1), "hand_l": (left, 1)}
    for bone, (p, sgn) in side.items():
        c, tgt, pole = ik[bone]
        c.influence = 0.0 if p is None else 1.0
        if p is not None:
            tgt.location = mw @ (Vector(p) / K)
            pole.location = mw @ (Vector((sgn * 0.9, 0.3, 1.2)) / K)


def stand_at(x, y, height, heading=0.0, z=0.0, lying=False):
    you.location = (x, y, z)
    you.rotation_euler = (math.radians(-90), 0, 0) if lying else (0, 0, heading)
    you.scale = (K, K, K * height / H_MORNING)


HAND_ON_HEAD = (0.0, -0.04, H_MORNING + 0.03)
HAND_DOWN_R, HAND_DOWN_L = (-0.21, -0.03, 0.85), (0.21, -0.03, 0.85)

# ------------------------------------------------------------------------------------------------- see-through body and the real spine
def _xray_shader(nt):
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = 0.15, 0.9
    rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = 0.05, 0.85
    nt.links.new(lw.outputs["Facing"], rng.inputs["Value"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.45, 0.85, 1.0, 1)
    em.inputs["Strength"].default_value = 1.4
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(rng.outputs["Result"], mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    return mix.outputs[0]


XRAY_FACTORS = []
for o in you.children:
    for m in o.data.materials:
        if m is None or not m.use_nodes or m.get("xray"):
            continue
        m["xray"] = True
        nt = m.node_tree
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        src = out.inputs["Surface"].links[0].from_socket
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(src, mix.inputs[1])
        nt.links.new(_xray_shader(nt), mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        XRAY_FACTORS.append(mix.inputs["Fac"])
        m.surface_render_method = "BLENDED"


def xray(f):
    for s in XRAY_FACTORS:
        s.default_value = f
    for o in you.children:
        if "Eye" in o.name or "Hair" in o.name or "Teeth" in o.name or "Tongue" in o.name:
            o.hide_render = f > 0.5
    for o in SPINE:
        o.hide_render = f < 0.02


BONE = B.mat("bone", (0.93, 0.88, 0.78), rough=0.45, emit=0.15)
DISC = B.mat("disc", (0.30, 0.72, 1.0), rough=0.25, emit=1.5)
with bpy.data.libraries.load(os.path.join(HERE, "..", "assets", "spine.blend")) as (src, dst):
    dst.objects = list(src.objects)
SPINE = [o for o in dst.objects if o is not None]
for o in SPINE:
    bpy.context.collection.objects.link(o)
    o.data.materials.clear()
    o.data.materials.append(DISC if ("disc" in o.name or "Nucleus" in o.name) else BONE)
    for p in o.data.polygons:
        p.use_smooth = True


def _fit_spine():
    """Scale and place the atlas spine (Z-Anatomy, sacrum to atlas) inside this person, then parent it."""
    stand_at(0, 0, H_MORNING)
    pose(None)
    bpy.context.view_layer.update()
    mw = you.matrix_world
    pelvis = mw @ you.pose.bones["pelvis"].head
    neck = mw @ you.pose.bones["head"].head
    zs = [(o.matrix_world @ Vector(c)) for o in SPINE for c in o.bound_box]
    z0, z1 = min(v.z for v in zs), max(v.z for v in zs)
    ymax = max(v.y for v in zs)
    xc = sum(v.x for v in zs) / len(zs)
    s = (neck.z - (pelvis.z - 0.07)) / (z1 - z0)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = _body.evaluated_get(dg)
    back = max((ev.matrix_world @ v.co).y for v in ev.data.vertices
               if abs((ev.matrix_world @ v.co).x) < 0.05 and 1.0 < (ev.matrix_world @ v.co).z < 1.3)
    fit = (Matrix.Translation((pelvis.x, back - 0.012, pelvis.z - 0.07)) @ Matrix.Scale(s, 4)
           @ Matrix.Translation((-xc, -ymax, -z0)))
    inv = mw.inverted()
    for o in SPINE:
        o.matrix_world = fit @ o.matrix_world
        o.parent = you
        o.matrix_parent_inverse = inv


_fit_spine()
DISCS = [o for o in SPINE if "disc" in o.name or "Nucleus" in o.name]

# ------------------------------------------------------------------------------------------------- marks on the door post
POST_FRONT = B.WY - 0.045           # front face of the casing
MX = B.POST_X                       # mark centre (the casing is 0.10 wide)
TEAL = B.mat("morning mark", (0.10, 0.85, 0.78), emit=2.5)
ORANGE = B.mat("night mark", (1.0, 0.42, 0.08), emit=2.5)
WHITE = B.mat("other mark", (0.62, 0.45, 1.0), emit=2.5)
INK = B.mat("label ink", (0.05, 0.05, 0.07), rough=0.5)
YELLOW = B.mat("tape", (1.0, 0.80, 0.10), rough=0.45)
BRACKET = B.mat("bracket", (1.0, 0.97, 0.9), emit=2.0)


def mark(m, name):
    o = B.box((MX, POST_FRONT - 0.002, 0), (0.06, 0.003, 0.0018), m, 0, name)
    return o


M_MORN, M_NIGHT, M_HOUR, M_MID, M_RUN, M_DAY = (mark(TEAL, "mark morning"), mark(ORANGE, "mark night"),
                                                 mark(WHITE, "mark first hour"), mark(WHITE, "mark mid-morning"),
                                                 mark(WHITE, "mark after run"), mark(ORANGE, "mark normal day"))
MARKS = [M_MORN, M_NIGHT, M_HOUR, M_MID, M_RUN, M_DAY]


def show_mark(o, z, grow):
    """A pencil line drawn left to right as grow goes 0 -> 1."""
    o.hide_render = grow <= 0.001
    o.scale.x = max(grow, 0.001)
    o.location = (MX - 0.03 * (1 - grow), POST_FRONT - 0.002, z)


def label(body, size=0.0065, m=INK, align="RIGHT"):
    o = B.text(body, (0, 0, 0), size, m, align=align)
    o.data.extrude = 0.0002
    return o


L_19 = label("19 mm", 0.010)
L_STUDY = label("1985 STUDY", 0.0045)
L_WAKE = label("WAKING", 0.0055)
L_HOUR = label("1 HOUR UP", 0.0055)
L_MID = label("MID-MORNING", 0.0055)
L_NOT = label("≠", 0.012)
L_RUN = label("AFTER 25 KM RUN", 0.0055)
L_DAY = label("NORMAL DAY", 0.0055)
L_BED = label("BEDTIME", 0.0055)
LABELS = [L_19, L_STUDY, L_WAKE, L_HOUR, L_MID, L_NOT, L_RUN, L_DAY, L_BED]
BR = B.box((0, 0, 0), (0.0015, 0.002, 1.0), INK, 0, "bracket")


def put(o, x, z, alpha):
    o.hide_render = alpha < 0.05
    o.location = (x, POST_FRONT - 0.003, z)
    o.scale = (1, 1, 1) if o.type != "FONT" else (max(alpha, 0.001),) * 3


BRX = MX - 0.045          # bracket, on the wall left of the marks
TX = MX - 0.045           # tape blade centre
LX = MX - 0.060           # labels end here (right-aligned)

# A real tape measure: yellow blade with millimetre ticks, laid against the post
TAPE = []
_tape = B.box((0, 0, 0), (0.016, 0.0015, 0.06), YELLOW, 0.0004, "tape blade")
TAPE.append(_tape)
for mm in range(0, 61):
    L = 0.006 if mm % 10 == 0 else 0.0045 if mm % 5 == 0 else 0.003
    TAPE.append(B.box((0, 0, 0), (L, 0.0008, 0.00035), INK, 0, f"tick {mm}"))
TAPE_ORIGIN = []


def tape(x, z_top, alpha):
    """Blade with its top edge at z_top; tick k is k mm below the top (the 0 is at the morning mark)."""
    for o in TAPE:
        o.hide_render = alpha < 0.05
    TAPE[0].location = (x, POST_FRONT - 0.004, z_top - 0.03 + 0.002)
    for mm, o in enumerate(TAPE[1:]):
        o.location = (x - 0.008 + o.dimensions.x / 2, POST_FRONT - 0.005, z_top - mm / 1000.0)


# ------------------------------------------------------------------------------------------------- a wall clock beside the door (tells the time in close shots)
WC = B.box((MX - 0.20, B.WY - 0.015, 1.98), (0.16, 0.03, 0.07), B.CLOCK_FACE, 0.006, "wall clock")
WC_TXT = B.text("6:30", (MX - 0.20, B.WY - 0.032, 1.98), 0.042, B.CLOCK_DIGITS)
B.CLOCK.data.size = 0.04


def clock(h, m):
    ampm = "AM" if h % 24 < 12 else "PM"
    hh = h % 12 or 12
    s = f"{hh}:{m:02d}"
    WC_TXT.data.body = f"{s} {ampm}"
    WC_TXT.data.size = 0.03
    B.CLOCK.data.body = s


def clock_between(t, t0, t1, a, b):
    """Rolls the clock from a=(h,m) to b=(h,m) between t0 and t1, in whole minutes."""
    f = ramp(t, t0, t1)
    m0, m1 = a[0] * 60 + a[1], b[0] * 60 + b[1]
    mm = int(m0 + (m1 - m0) * f)
    clock(mm // 60, mm % 60)


# ------------------------------------------------------------------------------------------------- light
def light(kind, energy, color, size=0.5):
    ld = bpy.data.lights.new(kind, kind)
    ld.energy, ld.color = energy, color
    if kind == "AREA":
        ld.size = size
    o = bpy.data.objects.new(kind, ld)
    bpy.context.collection.objects.link(o)
    o.visible_camera = o.visible_glossy = o.visible_transmission = False
    return o


SUN = light("SUN", 0, (1.0, 0.72, 0.45))
SUN.rotation_euler = (math.radians(-72), 0, math.radians(195))   # low, from the window side (+y)
SUN.data.angle = math.radians(2)
LAMP = light("POINT", 0, (1.0, 0.62, 0.32), 0.05)
LAMP.location = (B.NX - 0.08, 2.33, 0.90)
MOONL = light("AREA", 0, (0.45, 0.55, 1.0), 0.9)
MOONL.location = ((B.WX0 + B.WX1) / 2, B.WY + 0.4, 1.9)
look(MOONL, (-0.6, 1.2, 0.6))
HALL = light("POINT", 60, (1.0, 0.72, 0.42), 0.05)
HALL.location = (1.35, 3.45, 1.75)
KEY = light("AREA", 26, (1.0, 0.80, 0.60), 2.0)
KEY.location = (1.4, -0.7, 2.3)
look(KEY, (0.0, 2.3, 1.4))
RIM = light("AREA", 8, (0.6, 0.7, 1.0), 0.6)
RIM.location = (0.9, 1.8, 2.7)
look(RIM, (0.0, 2.3, 1.7))
STREET = light("POINT", 200, (1.0, 0.6, 0.3), 0.1)
STREET.location = (-2.6, 6.8, 1.0)
WORLD = bpy.data.worlds.new("w")
S.world = WORLD
WORLD.use_nodes = True
BG = WORLD.node_tree.nodes["Background"]


def daylight(d):
    """d = 0 night, 1 morning sun."""
    B.SKY_MIX.default_value = d
    SUN.data.energy = 3.2 * d
    LAMP.data.energy = 40 * (1 - d)
    emitting(B.LAMP, 4.0 * (1 - d) + 0.2)
    MOONL.data.energy = 90 * (1 - d)
    B.MOON_OBJ.hide_render = d > 0.5
    emitting(B.LIT_WINDOW, 5.0 * (1 - d) + 0.3)
    emitting(B.STREETLAMP, 12 * (1 - d) + 0.5)
    STREET.data.energy = 200 * (1 - d)
    KEY.data.energy = 26 + 10 * d
    KEY.data.color = (1.0, 0.80 + 0.1 * d, 0.60 + 0.25 * d)
    BG.inputs[0].default_value = (0.02 + 0.4 * d, 0.025 + 0.5 * d, 0.05 + 0.75 * d, 1)
    BG.inputs[1].default_value = 0.15 + 0.6 * d


SUN_ROOM = SUN.rotation_euler.copy()

# stars for the space shot, mixed into the world only there
_wn = WORLD.node_tree
_tc = _wn.nodes.new("ShaderNodeTexCoord")
_vor = _wn.nodes.new("ShaderNodeTexVoronoi")
_vor.inputs["Scale"].default_value = 420
_wn.links.new(_tc.outputs["Generated"], _vor.inputs["Vector"])
_star = _wn.nodes.new("ShaderNodeMapRange")
_star.inputs["From Min"].default_value, _star.inputs["From Max"].default_value = 0.06, 0.0
_star.inputs["To Min"].default_value, _star.inputs["To Max"].default_value = 0.0, 6.0
_wn.links.new(_vor.outputs["Distance"], _star.inputs["Value"])
_bg2 = _wn.nodes.new("ShaderNodeBackground")
_wn.links.new(_star.outputs["Result"], _bg2.inputs["Strength"])
_wmix = _wn.nodes.new("ShaderNodeMixShader")
_wout = next(n for n in _wn.nodes if n.type == "OUTPUT_WORLD")
_wn.links.new(BG.outputs[0], _wmix.inputs[1])
_wn.links.new(_bg2.outputs[0], _wmix.inputs[2])
_wn.links.new(_wmix.outputs[0], _wout.inputs["Surface"])
SPACE_FAC = _wmix.inputs["Fac"]


def all_room_lights(on):
    for o in (LAMP, MOONL, HALL, KEY, RIM, STREET):
        o.hide_render = not on


# ------------------------------------------------------------------------------------------------- the bed scene extras
DUVET_M = B.mat("duvet over you", (0.90, 0.40, 0.30), rough=0.85)
DUVET_M.surface_render_method = "BLENDED"
SLEEP_DUVET = B.box((B.BED_X, 1.15, 0.68), (1.06, 1.60, 0.20), DUVET_M, 0.06, "duvet over you")
SLEEP_DUVET.hide_render = True
SLEEP_Z = 0.62


def duvet(alpha):
    SLEEP_DUVET.hide_render = alpha < 0.02
    DUVET_M.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = alpha


# ------------------------------------------------------------------------------------------------- the disc close-up set (far from the room)
MACRO = Vector((40.0, 0.0, 1.0))


def _sponge_mat():
    m = bpy.data.materials.new("wet sponge disc")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.35, 0.70, 0.95, 1)
    p.inputs["Roughness"].default_value = 0.12
    p.inputs["Coat Weight"].default_value = 1.0
    p.inputs["Subsurface Weight"].default_value = 0.3
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 45
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], p.inputs["Normal"])
    p.inputs["Emission Color"].default_value = (0.3, 0.7, 1.0, 1)
    p.inputs["Emission Strength"].default_value = 0.4
    return m


SPONGE_M = _sponge_mat()
MAC = {}
for name in ("Vertebra L2", "Vertebra L3", "Vertebra L4", "Vertebra L5", "Intervertebral disc L2-L3",
             "Intervertebral disc L3-L4", "Nucleus pulposus L3-L4", "Intervertebral disc L4-L5"):
    src_o = next((o for o in SPINE if o.name.startswith(name)), None)
    if src_o is None:
        continue
    o = src_o.copy()
    o.data = src_o.data.copy()
    o.parent = None
    bpy.context.collection.objects.link(o)
    MAC[name] = o
bpy.context.view_layer.update()
_disc = MAC["Intervertebral disc L3-L4"]
_c = sum((_disc.matrix_world @ v.co for v in _disc.data.vertices), Vector()) / len(_disc.data.vertices)
SCALE_MACRO = 14.0
for name, o in MAC.items():
    o.data.transform(o.matrix_world)
    o.matrix_world = Matrix()
    o.data.transform(Matrix.Translation(-_c))
    o.data.transform(Matrix.Scale(SCALE_MACRO, 4))
    o.location = MACRO
    o.hide_render = False
    o.data.materials.clear()
    o.data.materials.append(SPONGE_M if ("disc" in name or "Nucleus" in name) else BONE)
for o in MAC.values():   # origin to the middle of each piece, so squashing happens in place
    lc = sum((Vector(c) for c in o.bound_box), Vector()) / 8
    o.data.transform(Matrix.Translation(-lc))
    o.location = o.location + lc
bpy.context.view_layer.update()
_bb = [_disc.matrix_world @ Vector(c) for c in _disc.bound_box]
_shift = MACRO - sum(_bb, Vector()) / 8
for o in MAC.values():
    o.location = o.location + _shift
MAC_HOME = {n: o.location.copy() for n, o in MAC.items()}
DISC_TOP = max((_disc.matrix_world @ Vector(c)).z for c in _disc.bound_box) + _shift.z
DISC_H = _disc.dimensions.z
ABOVE = [n for n in MAC if n in ("Vertebra L2", "Vertebra L3", "Intervertebral disc L2-L3")]
MAC_DISC = [MAC["Intervertebral disc L3-L4"], MAC["Nucleus pulposus L3-L4"]]

BACKDROP = bpy.data.materials.new("inside the back")
BACKDROP.use_nodes = True
_bn = BACKDROP.node_tree
_bp = _bn.nodes["Principled BSDF"]
_bnoise = _bn.nodes.new("ShaderNodeTexNoise")
_bnoise.inputs["Scale"].default_value = 3.0
_bramp = _bn.nodes.new("ShaderNodeValToRGB")
_bramp.color_ramp.elements[0].color = (0.01, 0.03, 0.07, 1)
_bramp.color_ramp.elements[1].color = (0.05, 0.13, 0.22, 1)
_bn.links.new(_bnoise.outputs["Fac"], _bramp.inputs["Fac"])
_bn.links.new(_bramp.outputs["Color"], _bp.inputs["Base Color"])
_bn.links.new(_bramp.outputs["Color"], _bp.inputs["Emission Color"])
_bp.inputs["Emission Strength"].default_value = 1.2
bpy.ops.mesh.primitive_uv_sphere_add(radius=6, location=MACRO, segments=48, ring_count=24)
B.obj_finish(bpy.context.object, BACKDROP)
MLIGHT = light("AREA", 0, (1.0, 0.92, 0.85), 2.0)
MLIGHT.location = MACRO + Vector((1.6, -2.2, 1.8))
look(MLIGHT, MACRO)
MFILL = light("AREA", 0, (0.4, 0.6, 1.0), 2.0)
MFILL.location = MACRO + Vector((-2.0, 1.0, -0.5))
look(MFILL, MACRO)
WATER = bpy.data.materials.new("water")
WATER.use_nodes = True
_wp = WATER.node_tree.nodes["Principled BSDF"]
_wp.inputs["Roughness"].default_value = 0.03
_wp.inputs["Transmission Weight"].default_value = 0.6
_wp.inputs["IOR"].default_value = 1.33
_wp.inputs["Base Color"].default_value = (0.65, 0.88, 1.0, 1)
_wp.inputs["Emission Color"].default_value = (0.55, 0.85, 1.0, 1)
_wp.inputs["Emission Strength"].default_value = 1.6
DROPS = []
for i in range(40):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.028, location=MACRO, segments=16, ring_count=8)
    d = bpy.context.object
    B.obj_finish(d, WATER)
    DROPS.append(d)
GUIDE_M = B.mat("before line", (1.0, 1.0, 1.0), emit=3.0)
GUIDE = B.box((0, 0, 0), (1.15, 0.004, 0.006), GUIDE_M, 0, "disc top before")
GUIDE.hide_render = True


def drops(t, mode, strength=1.0):
    """mode 'out': water seeps out of the squeezed disc; 'in': it soaks back; None: hidden."""
    for i, d in enumerate(DROPS):
        if mode is None or i >= len(DROPS) * strength:
            d.hide_render = True
            continue
        a = i * 2.39996
        phase = ((t * 0.45 + i / len(DROPS)) % 1.0)
        r = 0.42 + phase * 0.9 if mode == "out" else 1.32 - phase * 0.9
        z = (math.sin(i * 1.7) * 0.05)
        d.location = MACRO + Vector((math.cos(a) * r, math.sin(a) * r * 0.8, z))
        s = (1 - abs(phase - 0.5) * 2) ** 0.5
        d.scale = (s, s, s * 1.2)
        d.hide_render = s < 0.05


def squeeze(f):
    """f 0..1: the disc loses about a tenth of its height (true scale), the bones above come down with it."""
    for n in ABOVE:
        MAC[n].location = MAC_HOME[n] + Vector((0, 0, -0.10 * DISC_H * f))
    for o in MAC_DISC:
        o.scale = (1 + 0.025 * f, 1 + 0.025 * f, 1 - 0.10 * f)
    disc = MAC["Intervertebral disc L3-L4"]
    disc.location = MAC_HOME["Intervertebral disc L3-L4"] + Vector((0, 0, -0.05 * DISC_H * f))


# ------------------------------------------------------------------------------------------------- the run (a street far from the room)
RUNY = -60.0
ASPHALT = B.mat("asphalt", (0.10, 0.10, 0.11), rough=0.85)
LINE = B.mat("road line", (0.92, 0.90, 0.82), rough=0.6)
GRASS = B.mat("grass", (0.16, 0.36, 0.12), rough=0.95)
PAVE = B.mat("pavement", (0.55, 0.53, 0.50), rough=0.85)
SIGN = B.mat("sign", (0.08, 0.40, 0.22), rough=0.5)
LEAF = B.mat("leaves", (0.13, 0.30, 0.10), rough=0.8)
LEAF2 = B.mat("leaves light", (0.22, 0.42, 0.14), rough=0.8)
ROOF = B.mat("roof", (0.30, 0.16, 0.12), rough=0.7)
BRICK = B.mat("brick", (0.55, 0.32, 0.24), rough=0.8)
GLASSD = B.mat("window dark", (0.10, 0.14, 0.18), rough=0.1)
B.box((0, RUNY, -0.05), (240, 3.6, 0.1), ASPHALT, 0, "road")
for i in range(-60, 61):
    B.box((i * 2.0, RUNY, 0.001), (1.0, 0.10, 0.004), LINE, 0, "lane dash")
B.box((0, RUNY - 2.6, 0.0), (240, 1.6, 0.12), PAVE, 0.01, "pavement far")
B.box((0, RUNY + 2.6, 0.0), (240, 1.6, 0.12), PAVE, 0.01, "pavement near")
B.box((0, RUNY - 14.0, -0.06), (240, 21.0, 0.1), GRASS, 0, "grass far")
for i in range(-15, 16):
    x = i * 7.0
    tx, ty = x + 1.5, RUNY - 5.0 - (i % 3) * 0.8
    B.cyl((tx, ty, 1.2), 0.11, 2.4, B.WOOD)
    for k in range(6):   # a crown of overlapping clumps, not one ball
        a = k * 1.05 + i
        rr = 0.75 + 0.25 * math.sin(k * 2.3 + i)
        B.ball((tx + math.cos(a) * 0.7, ty + math.sin(a) * 0.6, 2.7 + 0.45 * math.sin(k * 1.7)), rr,
               LEAF if k % 2 else LEAF2, scale=(1, 1, 0.85))
    hx, hy = x + 4.2, RUNY - 12.5
    B.box((hx, hy, 1.6), (5.0, 4.2, 3.2), BRICK if i % 2 else B.WALL2, 0.02, "house")
    B.box((hx, hy, 3.55), (5.3, 2.4, 0.9), ROOF, 0.01, "roof", rot=(30, 0, 0))
    B.box((hx, hy + 0.0, 3.55), (5.3, 2.4, 0.9), ROOF, 0.01, "roof", rot=(-30, 0, 0))
    for wx in (-1.4, 1.4):
        B.box((hx + wx, hy + 2.11, 2.2), (0.9, 0.04, 0.8), GLASSD, 0.01, "window")
    B.box((hx, hy + 2.11, 0.9), (0.9, 0.04, 1.8), B.DOOR, 0.01, "door")
    if i % 2 == 0:
        B.cyl((x + 4.0, RUNY - 1.9, 2.0), 0.05, 4.0, B.METAL)
        B.ball((x + 4.0, RUNY - 1.9, 4.05), 0.16, B.STREETLAMP)
B.cyl((3.0, RUNY - 2.0, 1.1), 0.04, 2.2, B.METAL)
B.box((3.0, RUNY - 1.98, 2.3), (0.9, 0.03, 0.5), SIGN, 0.01, "km sign")
_km = B.text("25 KM", (3.0, RUNY - 1.955, 2.3), 0.26, B.LABEL)
_km.rotation_euler = (math.radians(90), 0, math.radians(180))   # faces the runner coming toward it

# ------------------------------------------------------------------------------------------------- space (an astronaut, far from everything)
SPACE = Vector((0.0, 300.0, 0.0))


def _earth_mat():
    m = bpy.data.materials.new("earth")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 2.2
    n1.inputs["Detail"].default_value = 8
    land = nt.nodes.new("ShaderNodeValToRGB")
    land.color_ramp.elements[0].position, land.color_ramp.elements[1].position = 0.46, 0.50
    land.color_ramp.elements[0].color = (0.01, 0.05, 0.20, 1)
    land.color_ramp.elements[1].color = (0.10, 0.16, 0.06, 1)
    nt.links.new(n1.outputs["Fac"], land.inputs["Fac"])
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 5.0
    n2.inputs["Detail"].default_value = 6
    cl = nt.nodes.new("ShaderNodeValToRGB")
    cl.color_ramp.elements[0].position, cl.color_ramp.elements[1].position = 0.55, 0.72
    nt.links.new(n2.outputs["Fac"], cl.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(cl.outputs["Color"], mix.inputs["Factor"])
    nt.links.new(land.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (0.95, 0.96, 1.0, 1)
    nt.links.new(mix.outputs[2], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.6
    return m


EARTH_C = SPACE + Vector((0, 110.0, -88.0))
bpy.ops.mesh.primitive_uv_sphere_add(radius=75, location=EARTH_C, segments=96, ring_count=48)
B.obj_finish(bpy.context.object, _earth_mat())
ATM = bpy.data.materials.new("atmosphere")
ATM.use_nodes = True
_an = ATM.node_tree
_alw = _an.nodes.new("ShaderNodeLayerWeight")
_alw.inputs["Blend"].default_value = 0.25
_aem = _an.nodes.new("ShaderNodeEmission")
_aem.inputs["Color"].default_value = (0.35, 0.6, 1.0, 1)
_aem.inputs["Strength"].default_value = 3.0
_atr = _an.nodes.new("ShaderNodeBsdfTransparent")
_amx = _an.nodes.new("ShaderNodeMixShader")
_an.links.new(_alw.outputs["Facing"], _amx.inputs["Fac"])
_an.links.new(_atr.outputs[0], _amx.inputs[1])
_an.links.new(_aem.outputs[0], _amx.inputs[2])
_aout = next(n for n in _an.nodes if n.type == "OUTPUT_MATERIAL")
_an.links.new(_amx.outputs[0], _aout.inputs["Surface"])
ATM.surface_render_method = "BLENDED"
bpy.ops.mesh.primitive_uv_sphere_add(radius=76.5, location=EARTH_C, segments=96, ring_count=48)
B.obj_finish(bpy.context.object, ATM)
GROW_BEFORE = B.box((0, 0, 0), (0.34, 0.006, 0.008), TEAL, 0, "height before")
GROW_AFTER = B.box((0, 0, 0), (0.34, 0.006, 0.008), BRACKET, 0, "height after")
L_GROW = B.text("+3%", (0, 0, 0), 0.11, BRACKET)
for o in (GROW_BEFORE, GROW_AFTER, L_GROW):
    o.hide_render = True

# ------------------------------------------------------------------------------------------------- camera
CAM_DATA = bpy.data.cameras.new("cam")
CAM = bpy.data.objects.new("cam", CAM_DATA)
bpy.context.collection.objects.link(CAM)
S.camera = CAM
CAM_DATA.sensor_fit = "VERTICAL"
CAM_DATA.sensor_height = 36


def camera(loc, target, lens, focus=None, fstop=4.0):
    CAM.location = Vector(loc)
    look(CAM, target)
    CAM_DATA.lens = lens
    CAM_DATA.clip_start = 0.005
    CAM_DATA.clip_end = 300
    CAM_DATA.dof.use_dof = focus is not None
    if focus is not None:
        CAM_DATA.dof.focus_distance = focus
        CAM_DATA.dof.aperture_fstop = fstop


def cam_path(t, t0, t1, a, b):
    """a, b: (loc, target, lens). Smooth move from a to b."""
    f = ramp(t, t0, t1)
    return lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)


def drift(t, t0, t1, a, b, focus_pt=None, fstop=4.0):
    """A slow, steady move from a to b (linear, so the picture never stops)."""
    f = min(max((t - t0) / (t1 - t0), 0), 1)
    loc, tgt, lens = lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)
    camera(loc, tgt, lens, focus=(Vector(loc) - Vector(focus_pt)).length if focus_pt else None, fstop=fstop)


# ------------------------------------------------------------------------------------------------- marks, labels and the close-up framing
STAND = (MX - 0.12, 2.37)
ASIDE = (STAND[0] - 0.55, STAND[1] - 0.15)
HAND_DOWN_R = (-0.21, -0.03, 0.85)
LBL = 0.011
for _o in (L_WAKE, L_HOUR, L_MID, L_RUN, L_DAY, L_BED):
    _o.data.size = LBL
L_RUN.data.body = "AFTER RUN"
L_19.data.size = 0.016
L_STUDY.data.size = 0.009
L_NOT.data.size = 0.03
LX = MX - 0.048        # labels end here (right-aligned), on the wall left of the marks
BRX = MX - 0.038
TX = MX - 0.038
ZC = H_MORNING - 0.012
CLOSE_C = Vector((MX - 0.045, POST_FRONT, ZC))


def close(t, t0, t1, dx=0.0, push=0.06):
    """The doorframe close-up: lines, labels and tape all fit; a slow push so the picture is never still."""
    a = (CLOSE_C + Vector((dx, -0.52, 0.004)), CLOSE_C + Vector((dx * 0.3, 0, 0)), 55)
    b = (CLOSE_C + Vector((dx * 0.6, -0.52 + push, 0.0)), CLOSE_C + Vector((dx * 0.2, 0, 0)), 55)
    drift(t, t0, t1, a, b, focus_pt=CLOSE_C, fstop=8)


def tag(o, z, where, alpha, x=None):
    """A pencil label beside a line: 'above' it, 'below' it, or level with it ('mid')."""
    base = {"above": z + 0.004, "below": z - 0.016, "mid": z - 0.004}[where]
    put(o, LX if x is None else x, base, alpha)


def crown(h):
    return h + 0.001


def hide_all():
    for o in MARKS + LABELS + [BR, GUIDE, GROW_BEFORE, GROW_AFTER, L_GROW]:
        o.hide_render = True
    tape(0, 0, 0)
    xray(0)
    drops(0, None)
    duvet(0)
    MLIGHT.data.energy = MFILL.data.energy = 0
    SPACE_FAC.default_value = 0
    SUN.rotation_euler = SUN_ROOM
    all_room_lights(True)
    human.morph(you, "blink_left", 0)
    human.morph(you, "blink_right", 0)
    emitting(DISC, 1.5)
    emitting(ORANGE, 2.5)
    squeeze(0)


def bracket(z_top, length, grow):
    BR.hide_render = grow < 0.02
    BR.scale.z = max(length * grow, 0.0001)
    BR.location = (BRX, POST_FRONT - 0.003, z_top - length * grow / 2)


def asleep(t, grow_f):
    stand_at(B.BED_X, 0.40, H_NIGHT + LOSS * grow_f, z=SLEEP_Z, lying=True)
    pose(None)
    arms((-0.24, 0.05, 0.95), (0.24, 0.05, 0.95))
    human.morph(you, "blink_left", 1)
    human.morph(you, "blink_right", 1)


# ------------------------------------------------------------------------------------------------- shots, each placed on the narration
def s_hook(t, t0, t1):
    """0: 'Right now, you're shorter than you were this morning.'  Frame 1 is already inside the body."""
    daylight(1.0)
    clock(15, 40)
    stand_at(*STAND, H_MORNING - LOSS * 0.7 - 0.004 * ramp(t, t0, t1))
    pose("idle_breathe", t + 3)
    arms(None, None)
    xray(1.0)
    pulse = 0.5 + 0.5 * math.sin(t * 7.0)
    emitting(DISC, 3.0 + 5.0 * pulse)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    c = Vector((STAND[0], STAND[1], 1.42))
    drift(t, t0, t1, (c + Vector((0.55, -0.95, 0.12)), c + Vector((0, 0, 0.05)), 30),
          (c + Vector((0.40, -0.72, 0.16)), c + Vector((0, 0, 0.12)), 30))


def s_wake_head(t, t0, t1):
    """1a: 'You lose most of today's height ...'  head beside this morning's line."""
    daylight(1.0)
    clock_between(t, t0, SENT[1][1], (6, 30), (7, 30))
    stand_at(*STAND, H_MORNING - FIRST_HOUR * ramp(t, t0 + 0.3, SENT[1][1]))
    pose("idle_breathe", t)
    arms(None, None)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    tag(L_WAKE, H_MORNING, "above", ramp(t, t0 + 0.2, t0 + 0.5))
    drift(t, t0, t1, ((0.46, 1.58, 1.775), (0.05, 2.42, 1.75), 52), ((0.50, 1.50, 1.775), (0.05, 2.42, 1.74), 50),
          focus_pt=(MX - 0.05, 2.40, 1.77), fstop=2.8)


def s_wake_clock(t, t0, t1):
    """1b: '... within an hour of waking.'  the clock races while he settles lower."""
    daylight(1.0)
    clock_between(t, SENT[1][0], SENT[1][1], (6, 30), (7, 30))
    stand_at(*STAND, H_MORNING - FIRST_HOUR * ramp(t, SENT[1][0] + 0.3, SENT[1][1]))
    pose("idle_breathe", t)
    arms(None, None)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    drift(t, t0, t1, ((0.55, 1.20, 1.86), (-0.02, 2.45, 1.86), 40), ((0.50, 1.32, 1.84), (-0.02, 2.45, 1.84), 42),
          focus_pt=(MX - 0.2, 2.45, 1.95), fstop=3.5)


def s_walk(t, t0, t1):
    """2: 'Mark your height on the doorframe at sunrise.'"""
    daylight(1.0)
    clock(6, 30)
    start, end = Vector((-1.05, 1.35)), Vector(STAND)
    tw = t0 + 1.25
    p = start.lerp(end, (t - t0) / 1.25) if t < tw else end
    d = end - start
    walk_heading = math.atan2(d.y, d.x) + math.pi / 2
    turn = ramp(t, tw - 0.05, tw + 0.4)
    stand_at(p.x, p.y, H_MORNING, heading=walk_heading * (1 - turn))
    if t < tw + 0.05:
        pose("walk", t - t0)
        arms(None, None)
    else:
        pose("idle_breathe", t)
        up = ramp(t, tw + 0.45, tw + 0.85)
        arms(Vector(HAND_DOWN_R).lerp(Vector(HAND_ON_HEAD), up) if up > 0 else None, None)
    show_mark(M_MORN, crown(H_MORNING), ramp(t, tw + 0.9, tw + 1.4))
    loc, tgt, lens = cam_path(t, t0, t1, ((1.15, -0.85, 1.45), (-0.35, 2.0, 1.05), 26), ((0.85, -0.25, 1.55), (-0.05, 2.25, 1.30), 30))
    camera(loc, tgt, lens)


def s_timelapse(t, t0, t1):
    """3: 'Then again at bedtime.'  the day passes in a second and a half."""
    d = 1 - ramp(t, t0 + 0.1, t1 - 0.1)
    daylight(d)
    clock_between(t, t0 + 0.1, t1 - 0.1, (6, 30), (22, 30))
    stand_at(*STAND, H_MORNING - LOSS * ramp(t, t0 + 0.1, t1 - 0.1))
    pose("idle_breathe", t)
    arms(None, None)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    drift(t, t0, t1, ((0.85, -0.25, 1.55), (-0.05, 2.25, 1.30), 30), ((0.75, 0.30, 1.60), (0.0, 2.3, 1.40), 32))


def s_bedtime(t, t0, t1):
    """4: 'The night mark sits a little lower.'  mark, step aside, both lines."""
    daylight(0)
    clock(22, 30)
    step = ramp(t, t0 + 1.2, t0 + 2.0)
    stand_at(STAND[0] - 0.55 * step, STAND[1] - 0.15 * step, H_NIGHT)
    if t0 + 1.15 < t < t0 + 2.05:
        pose("walk", t - t0)
        arms(None, None)
    else:
        pose("idle_breathe", t)
        up = ramp(t, t0, t0 + 0.3) * (1 - ramp(t, t0 + 0.95, t0 + 1.15))
        arms(Vector(HAND_DOWN_R).lerp(Vector(HAND_ON_HEAD) - Vector((0, 0, LOSS)), up) if up > 0 else None, None)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_NIGHT, crown(H_NIGHT), ramp(t, t0 + 0.35, t0 + 0.85))
    tag(L_WAKE, H_MORNING, "above", ramp(t, t0 + 1.8, t0 + 2.1))
    tag(L_BED, H_NIGHT, "below", ramp(t, t0 + 1.9, t0 + 2.2))
    loc, tgt, lens = cam_path(t, t0, t1, ((0.75, 0.75, 1.72), (0.05, 2.4, 1.62), 34),
                              (CLOSE_C + Vector((0.02, -0.75, 0.0)), CLOSE_C, 55))
    camera(loc, tgt, lens, focus=(Vector(loc) - CLOSE_C).length, fstop=5.6)


def marks_night():
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_NIGHT, crown(H_NIGHT), 1.0)


def s_study(t, t0, t1):
    """5a: 'A 1985 study put the gap ...'  the bracket grows between the lines."""
    daylight(0)
    clock(22, 30)
    stand_at(*ASIDE, H_NIGHT)
    pose("idle_breathe", t)
    marks_night()
    bracket(crown(H_MORNING), LOSS, ramp(t, t0 + 0.2, t0 + 1.2))
    put(L_STUDY, LX, ZC - 0.016, ramp(t, W("1985") - 0.1, W("1985") + 0.15))
    close(t, t0, t1, dx=0.01)


def s_19mm(t, t0, t1):
    """5b: '... at about 19 millimeters.'  the count lands on 19 as he says it."""
    daylight(0)
    clock(22, 30)
    stand_at(*ASIDE, H_NIGHT)
    pose("idle_breathe", t)
    marks_night()
    bracket(crown(H_MORNING), LOSS, 1.0)
    n = int(round(19 * ramp(t, t0, W("19") + 0.15)))
    L_19.data.body = f"{n} mm"
    put(L_19, LX, ZC - 0.006, 1.0)
    put(L_STUDY, LX, ZC - 0.020, 1.0)
    a = (CLOSE_C + Vector((0.02, -0.46, 0.01)), CLOSE_C + Vector((-0.012, 0, 0)), 55)
    b = (CLOSE_C + Vector((0.01, -0.42, 0.0)), CLOSE_C + Vector((-0.012, 0, 0)), 55)
    drift(t, t0, t1, a, b, focus_pt=CLOSE_C, fstop=8)


def s_tape(t, t0, t1):
    """6: 'Pinch your fingers that far apart.'  a real tape measure slides in."""
    daylight(0)
    clock(22, 30)
    stand_at(*ASIDE, H_NIGHT)
    pose("idle_breathe", t)
    marks_night()
    slide = ramp(t, t0, t0 + 0.6)
    tape(TX, crown(H_MORNING) + 0.08 * (1 - slide), slide)
    L_19.data.body = "19 mm"
    put(L_19, LX - 0.004, ZC - 0.006, ramp(t, t0 + 0.7, t0 + 0.9))
    close(t, t0, t1, dx=-0.01, push=0.10)


def s_daytakes(t, t0, t1):
    """7: 'That's what the day takes.'  him, at night, the two lines behind him."""
    daylight(0)
    clock(22, 30)
    stand_at(*ASIDE, H_NIGHT, heading=math.radians(25))
    pose("idle_breathe", t)
    arms(None, None)
    marks_night()
    drift(t, t0, t1, ((0.40, 0.95, 1.62), (-0.28, 2.35, 1.66), 30), ((0.34, 1.05, 1.64), (-0.26, 2.35, 1.68), 31),
          focus_pt=(ASIDE[0], ASIDE[1], 1.65), fstop=2.8)


def s_firsthour(t, t0, t1):
    """8: 'And over half of it goes in that first hour.'"""
    daylight(0.15)
    clock(22, 30)
    stand_at(*ASIDE, H_NIGHT)
    pose("idle_breathe", t)
    marks_night()
    g = ramp(t, W("half") - 0.1, W("half") + 0.4)
    show_mark(M_HOUR, crown(H_MORNING - FIRST_HOUR), g)
    bracket(crown(H_MORNING), FIRST_HOUR, g)
    tag(L_WAKE, H_MORNING, "above", 1.0)
    tag(L_HOUR, H_MORNING - FIRST_HOUR, "mid", ramp(t, W("first") - 0.2, W("first") + 0.1))
    tag(L_BED, H_NIGHT, "below", 1.0)
    close(t, t0, t1, dx=0.0)


def s_midmorning_room(t, t0, t1):
    """9a: 'So a check at waking ...'  morning light, 10 AM, hand on head again."""
    daylight(1.0)
    clock(10, 0)
    stand_at(*STAND, H_MIDMORNING)
    pose("idle_breathe", t)
    up = ramp(t, t0 + 0.2, t0 + 0.6)
    arms(Vector(HAND_DOWN_R).lerp(Vector(HAND_ON_HEAD) - Vector((0, 0, 0.014)), up) if up > 0 else None, None)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    drift(t, t0, t1, ((0.85, 0.55, 1.70), (0.0, 2.35, 1.70), 34), ((0.75, 0.70, 1.72), (0.0, 2.35, 1.74), 36))


def s_midmorning_marks(t, t0, t1):
    """9b: '... and one mid-morning won't match.'"""
    daylight(1.0)
    clock(10, 0)
    stand_at(*ASIDE, H_MIDMORNING)
    pose("idle_breathe", t)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_MID, crown(H_MIDMORNING), ramp(t, t0, t0 + 0.5))
    tag(L_WAKE, H_MORNING, "above", 1.0)
    tag(L_MID, H_MIDMORNING, "below", ramp(t, t0 + 0.3, t0 + 0.6))
    put(L_NOT, LX - 0.004, H_MORNING - 0.018, ramp(t, W("won't") - 0.15, W("won't") + 0.1))
    close(t, t0, t1, dx=-0.005)


def s_xray(t, t0, t1):
    """10: 'The reason is the discs between the bones of your spine.'"""
    daylight(1.0)
    clock(10, 0)
    stand_at(-0.30, 1.30, H_MORNING)
    pose("idle_breathe", t)
    arms(None, None)
    xray(ramp(t, t0, t0 + 0.8))
    pulse = ramp(t, W("discs") - 0.1, W("discs") + 0.3) * (1 - ramp(t, W("bones") - 0.1, W("bones") + 0.3))
    emitting(DISC, 1.5 + 6.0 * pulse)
    a = math.radians(lerp(15, 80, (t - t0) / (t1 - t0)))
    c = Vector((-0.30, 1.30, 1.15))
    r = lerp(1.45, 1.05, (t - t0) / (t1 - t0))
    camera(c + Vector((math.sin(a) * r, -math.cos(a) * r, 0.15)), c + Vector((0, 0, 0.05)), 32)


def _macro_cam(t, t0, t1, a0, a1, r0, r1, z=0.18):
    MLIGHT.data.energy, MFILL.data.energy = 220, 60
    all_room_lights(False)
    f = (t - t0) / (t1 - t0)
    a = math.radians(lerp(a0, a1, f))
    r = lerp(r0, r1, f)
    camera(MACRO + Vector((math.sin(a) * r, -math.cos(a) * r, z)), MACRO + Vector((0, 0, 0.0)), 45, focus=r, fstop=5.6)


def s_sponge(t, t0, t1):
    """11: 'Picture wet sponges.'"""
    daylight(1.0)
    _macro_cam(t, t0, t1, -35, -10, 3.0, 2.5, z=0.45)


def s_squeeze(t, t0, t1):
    """12: 'Standing up squeezes them, and water seeps out.'"""
    daylight(1.0)
    f = ramp(t, W("squeezes") - 0.1, W("squeezes") + 1.0)
    squeeze(f)
    GUIDE.hide_render = f < 0.05
    GUIDE.location = MACRO + Vector((0, -0.42, DISC_TOP - MACRO.z))
    drops(t, "out" if t > W("water") - 0.2 else None)
    _macro_cam(t, t0, t1, -10, 8, 2.2, 2.0, z=0.10)


def s_soak(t, t0, t1):
    """13: 'Lying down at night, they soak it back up.'"""
    daylight(0)
    clock(23, 40)
    asleep(t, ramp(t, t0 + 0.5, t1))
    x = ramp(t, t0 + 0.4, t0 + 1.0)
    xray(x)
    duvet(1.0 - 0.8 * x)
    emitting(DISC, 1.5 + 4.0 * ramp(t, t0 + 1.0, t1))
    drift(t, t0, t1, ((B.BED_X + 0.95, 0.60, 1.85), (B.BED_X, 1.45, 0.62), 28), ((B.BED_X + 0.80, 0.85, 1.75), (B.BED_X, 1.55, 0.62), 30))


def s_run_side(t, t0, t1):
    """14a: 'Volunteers were measured before and after ...'  tracking beside the runner."""
    daylight(1.0)
    all_room_lights(False)
    SUN.rotation_euler = (math.radians(-50), 0, math.radians(140))
    x = -10.0 + 2.9 * (t - t0)
    stand_at(x, RUNY, H_MORNING, heading=math.radians(90))
    pose("run", t)
    arms(None, None)
    camera((x - 0.4, RUNY + 3.2, 1.05), (x + 0.3, RUNY, 1.0), 50, focus=3.25, fstop=2.8)


def s_run_front(t, t0, t1):
    """14b: '... a 25 kilometer run.'  low and in front, the 25 KM sign passes."""
    daylight(1.0)
    all_room_lights(False)
    SUN.rotation_euler = (math.radians(-50), 0, math.radians(140))
    x = 3.0 - 2.9 * (W("kilometer") + 0.6 - t)
    stand_at(x, RUNY - 0.4, H_MORNING, heading=math.radians(90))
    pose("run", t)
    arms(None, None)
    camera((x + 4.2, RUNY + 0.9, 0.45), (x, RUNY - 0.4, 1.05), 40, focus=4.3, fstop=3.5)


def s_run_marks(t, t0, t1):
    """15: 'Just being up and about mattered more than the run.'"""
    daylight(0.3)
    clock(21, 0)
    stand_at(*ASIDE, H_NIGHT)
    pose("idle_breathe", t)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_RUN, crown(H_RUN), ramp(t, t0 + 0.2, t0 + 0.7))
    show_mark(M_DAY, crown(H_NIGHT), ramp(t, W("mattered") - 0.2, W("mattered") + 0.3))
    tag(L_WAKE, H_MORNING, "above", 1.0)
    tag(L_RUN, H_RUN, "mid", ramp(t, t0 + 0.6, t0 + 0.9))
    tag(L_DAY, H_NIGHT, "below", ramp(t, W("mattered"), W("mattered") + 0.3))
    emitting(ORANGE, 2.5 + 2.5 * ramp(t, W("mattered"), W("mattered") + 0.4))
    close(t, t0, t1, dx=0.005)


def _space(t):
    daylight(0)
    all_room_lights(False)
    B.MOON_OBJ.hide_render = True
    SPACE_FAC.default_value = 1.0
    SUN.data.energy = 4.0
    SUN.rotation_euler = (math.radians(60), 0, math.radians(-25))


def s_space(t, t0, t1):
    """16: 'Astronauts get it worse: ...'  floating above the Earth."""
    _space(t)
    stand_at(SPACE.x, SPACE.y, H_MORNING, heading=math.radians(-20 + 8 * (t - t0)), z=SPACE.z - 0.9)
    you.rotation_euler.x = math.radians(8 * math.sin(t * 0.6))
    pose(None)
    arms((-0.45, -0.05, 1.05), (0.45, -0.05, 1.10))
    drift(t, t0, t1, (SPACE + Vector((0.4, -3.6, 0.6)), SPACE + Vector((0, 0, 0.0)), 32),
          (SPACE + Vector((0.2, -3.0, 0.5)), SPACE + Vector((0, 0, 0.05)), 32))


def s_space_grow(t, t0, t1):
    """17: '... with no gravity squeezing their spines, they can grow about 3 percent taller in space.'"""
    _space(t)
    g = ramp(t, W("grow") - 0.2, W("percent") + 0.3)
    h = H_MORNING * (1 + 0.03 * g)
    stand_at(SPACE.x, SPACE.y, h, heading=math.radians(-20 + 8 * (t - SENT[16][0])), z=SPACE.z - 0.9)
    pose(None)
    arms((-0.45, -0.05, 1.05), (0.45, -0.05, 1.10))
    xray(ramp(t, t0, t0 + 0.8))
    emitting(DISC, 1.5 + 4.0 * g)
    top0 = SPACE.z - 0.9 + H_MORNING + 0.005
    side = SPACE + Vector((0.32, -0.25, 0))
    GROW_BEFORE.hide_render = t < W("grow") - 0.3
    GROW_BEFORE.location = (side.x, side.y, top0)
    GROW_AFTER.hide_render = g < 0.02
    GROW_AFTER.location = (side.x, side.y - 0.01, SPACE.z - 0.9 + h + 0.005)
    L_GROW.hide_render = t < W("percent") - 0.3
    L_GROW.location = (side.x, side.y - 0.02, top0 + 0.11)
    drift(t, t0, t1, (SPACE + Vector((0.55, -2.4, 0.55)), SPACE + Vector((0.15, 0, 0.25)), 32),
          (SPACE + Vector((0.45, -1.9, 0.62)), SPACE + Vector((0.15, 0, 0.35)), 32))


def s_sleep(t, t0, t1):
    """18: 'So tonight, while you sleep, you'll quietly grow back.'  then the sun comes up."""
    d = ramp(t, END - 1.6, END - 0.2)
    daylight(d)
    clock_between(t, END - 1.6, END - 0.2, (23, 40), (30, 30))
    asleep(t, ramp(t, t0 + 0.5, t1 - 1.0))
    duvet(1.0)
    loc, tgt, lens = cam_path(t, t0, END, ((B.BED_X + 0.6, 0.9, 1.35), (B.BED_X, 1.9, 0.65), 32),
                              ((0.6, -0.8, 1.6), (-0.6, 2.4, 1.3), 26))
    camera(loc, tgt, lens)


SHOTS = [
    (0.0, s_hook),
    (SENT[1][0] - 0.1, s_wake_head),
    (W("within") - 0.05, s_wake_clock),
    (SENT[2][0] - 0.1, s_walk),
    (SENT[3][0] - 0.05, s_timelapse),
    (SENT[4][0] - 0.1, s_bedtime),
    (SENT[5][0] - 0.15, s_study),
    (W("gap") - 0.05, s_19mm),
    (SENT[6][0] - 0.1, s_tape),
    (SENT[7][0] - 0.1, s_daytakes),
    (SENT[8][0] - 0.1, s_firsthour),
    (SENT[9][0] - 0.15, s_midmorning_room),
    (W("one") - 0.05, s_midmorning_marks),
    (SENT[10][0] - 0.1, s_xray),
    (SENT[11][0] - 0.05, s_sponge),
    (SENT[12][0] - 0.05, s_squeeze),
    (SENT[13][0] - 0.15, s_soak),
    (SENT[14][0] - 0.1, s_run_side),
    (W("after") - 0.1, s_run_front),
    (SENT[15][0] - 0.1, s_run_marks),
    (SENT[16][0] - 0.15, s_space),
    (SENT[17][0] - 0.02, s_space_grow),
    (SENT[18][0] - 0.2, s_sleep),
]
SHOTS = [(max(0.0, a), f) for a, f in SHOTS]
CUTS = [a for a, _ in SHOTS[1:]]


def frame(t):
    hide_all()
    for i, (t0, fn) in enumerate(SHOTS):
        t1 = SHOTS[i + 1][0] if i + 1 < len(SHOTS) else END
        if t < t1 or i == len(SHOTS) - 1:
            fn(t, t0, t1)
            return


if "--cues" in args:   # print shot start times for the sound mix, then stop
    print(json.dumps({"cuts": [round(c, 3) for c in CUTS],
                      "shots": [(round(a, 3), f.__name__) for a, f in SHOTS]}))
    sys.exit(0)

# ------------------------------------------------------------------------------------------------- render settings and loop
S.render.engine = "CYCLES"
S.cycles.device = "CPU"
S.cycles.samples = 8 if DRAFT else int(os.environ.get("SAMPLES", 28))
S.cycles.use_denoising = True
S.cycles.max_bounces = 6
S.render.resolution_x, S.render.resolution_y = 720, 1280
S.render.resolution_percentage = 50 if DRAFT else 100
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.render.image_settings.file_format = "PNG"
S.render.film_transparent = False
os.makedirs(OUT, exist_ok=True)

if TIMES:
    todo = [(f"t{t:05.2f}", t) for t in TIMES]
else:
    todo = [(f"f_{i + 1:04d}", i / FPS) for i in range(FRAMES) if i % PARTS == PART]
for name, t in todo:
    path = os.path.join(OUT, name + ".png")
    if os.path.exists(path) and os.path.getsize(path) > 0:
        continue
    frame(t)
    bpy.context.view_layer.update()
    S.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", name, f"t={t:.2f}", flush=True)
