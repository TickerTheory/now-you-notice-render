"""sci-002 "You're Taller in the Morning", rendered in Blender (style A: clean 3D).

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

FPS, END = 24, 57.0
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
    ampm = "AM" if h < 12 else "PM"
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


# ------------------------------------------------------------------------------------------------- the bed scene extras
SLEEP_DUVET = B.box((B.BED_X, 1.0, 0.66), (1.04, 1.25, 0.12), B.BLANKET, 0.05, "duvet over you")
SLEEP_DUVET.hide_render = True

# ------------------------------------------------------------------------------------------------- the disc close-up set (far from the room)
MACRO = Vector((40.0, 0.0, 1.0))
SPONGE = None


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
for name in ("Vertebra L3", "Vertebra L4", "Intervertebral disc L3-L4", "Nucleus pulposus L3-L4"):
    src_o = next(o for o in SPINE if o.name.startswith(name))
    o = src_o.copy()
    o.data = src_o.data.copy()
    o.parent = None
    bpy.context.collection.objects.link(o)
    o.data.transform(src_o.matrix_world)
    o.matrix_world = Matrix()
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
MAC_TOP = MAC["Vertebra L3"]
if os.environ.get("DEBUG_MACRO"):
    bpy.context.view_layer.update()
    for n, o in MAC.items():
        zs = [(o.matrix_world @ Vector(c)) for c in o.bound_box]
        print("MAC", n, o.hide_render, [round(min(v[i] for v in zs), 2) for i in range(3)], [round(max(v[i] for v in zs), 2) for i in range(3)], len(o.data.vertices), [m.name for m in o.data.materials])

MAC_DISC = [MAC["Intervertebral disc L3-L4"], MAC["Nucleus pulposus L3-L4"]]
BACKDROP = B.mat("inside", (0.10, 0.03, 0.03), rough=0.9, emit=0.6)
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
_wp.inputs["Roughness"].default_value = 0.02
_wp.inputs["Transmission Weight"].default_value = 1.0
_wp.inputs["IOR"].default_value = 1.33
_wp.inputs["Base Color"].default_value = (0.8, 0.93, 1.0, 1)
DROPS = []
for i in range(36):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.03, location=MACRO, segments=16, ring_count=8)
    d = bpy.context.object
    B.obj_finish(d, WATER)
    DROPS.append(d)


def drops(t, mode):
    """mode 'out': water seeps out of the squeezed disc; 'in': it soaks back; None: hidden."""
    for i, d in enumerate(DROPS):
        if mode is None:
            d.hide_render = True
            continue
        a = i * 2.39996
        phase = ((t * 0.45 + i / len(DROPS)) % 1.0)
        r = 0.55 + phase * 0.9 if mode == "out" else 1.45 - phase * 0.9
        z = (math.sin(i * 1.7) * 0.06)
        d.location = MACRO + Vector((math.cos(a) * r, math.sin(a) * r * 0.8, z))
        s = (1 - abs(phase - 0.5) * 2) ** 0.5
        d.scale = (s, s, s * 1.2)
        d.hide_render = s < 0.05


# ------------------------------------------------------------------------------------------------- the run (a street far from the room)
RUNY = -60.0
ASPHALT = B.mat("asphalt", (0.12, 0.12, 0.13), rough=0.9)
GRASS = B.mat("grass", (0.20, 0.42, 0.16), rough=0.95)
PAVE = B.mat("pavement", (0.55, 0.53, 0.50), rough=0.85)
SIGN = B.mat("sign", (0.10, 0.45, 0.25), rough=0.5)
B.box((0, RUNY, -0.05), (200, 3.0, 0.1), ASPHALT, 0, "road")
B.box((0, RUNY - 2.2, -0.02), (200, 1.4, 0.06), PAVE, 0, "pavement far")
B.box((0, RUNY - 12.0, -0.06), (200, 18.0, 0.1), GRASS, 0, "grass far")
B.box((0, RUNY + 2.2, -0.02), (200, 1.4, 0.06), PAVE, 0, "pavement near")
for i in range(-12, 13):
    x = i * 8.0
    B.ball((x + 1.5, RUNY - 6.0 - (i % 3), 1.8 + (i % 2) * 0.5), 1.4 + (i % 3) * 0.3, B.PLANT, scale=(1, 1, 1.2))
    B.cyl((x + 1.5, RUNY - 6.0 - (i % 3), 0.6), 0.12, 1.2, B.WOOD)
    B.box((x + 5.0, RUNY - 14.0, 2.5), (5.0, 4.0, 5.0), B.WALL2, 0.02, "house")
    B.box((x, RUNY - 1.6, 0.01), (2.0, 0.12, 0.01), PAVE, 0, "kerb line")
B.cyl((3.0, RUNY - 1.7, 1.0), 0.03, 2.0, B.METAL)
_sign = B.box((3.0, RUNY - 1.69, 2.1), (0.7, 0.03, 0.42), SIGN, 0.01, "km sign")
B.text("25 KM", (3.0, RUNY - 1.71, 2.1), 0.2, B.LABEL)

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
    CAM_DATA.dof.use_dof = focus is not None
    if focus is not None:
        CAM_DATA.dof.focus_distance = focus
        CAM_DATA.dof.aperture_fstop = fstop


def cam_path(t, t0, t1, a, b):
    """a, b: (loc, target, lens). Smooth move from a to b."""
    f = ramp(t, t0, t1)
    loc, tgt, lens = lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)
    return loc, tgt, lens


# ------------------------------------------------------------------------------------------------- the shots
POST = (MX, POST_FRONT)
STAND = (MX - 0.12, 2.37)


def hide_marks():
    for o in MARKS + LABELS + [BR]:
        o.hide_render = True
    tape(0, 0, 0)


def frame(t):
    hide_marks()
    xray(0)
    drops(t, None)
    MLIGHT.data.energy = MFILL.data.energy = 0
    SLEEP_DUVET.hide_render = True
    human.morph(you, "blink_left", 0)
    human.morph(you, "blink_right", 0)
    head_mark_z = lambda h: h + 0.001  # noqa: E731  the pencil line sits on the crown

    # A 0-4.0  hook: just after waking, the head sinks below this morning's mark within the hour
    if t < 4.0:
        daylight(1.0)
        clock_between(t, 1.0, 3.4, (6, 30), (7, 30))
        h = H_MORNING - FIRST_HOUR * ramp(t, 1.0, 3.4)
        stand_at(*STAND, h)
        pose("idle_breathe", t)
        arms(None, None)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        loc, tgt, lens = cam_path(t, 0, 4.0, ((0.40, 1.70, 1.775), (0.07, 2.42, 1.755), 60), ((0.50, 1.52, 1.775), (0.05, 2.42, 1.74), 50))
        camera(loc, tgt, lens, focus=(Vector(loc) - Vector((MX - 0.05, 2.40, 1.77))).length, fstop=2.8)
        return

    # B 4.0-6.85  "Mark your height on the doorframe at sunrise": walk from the bed, turn, mark
    if t < 6.85:
        daylight(1.0)
        clock(6, 30)
        start, end = Vector((-1.05, 1.35)), Vector(STAND)
        f = ramp(t, 4.0, 5.25)
        p = start.lerp(end, (t - 4.0) / 1.25) if t < 5.25 else end
        d = end - start
        walk_heading = math.atan2(d.y, d.x) + math.pi / 2
        turn = ramp(t, 5.2, 5.65)
        stand_at(p.x, p.y, H_MORNING, heading=walk_heading * (1 - turn))
        if t < 5.3:
            pose("walk", t - 4.0)
            arms(None, None)
        else:
            pose("idle_breathe", t)
            up = ramp(t, 5.7, 6.1)
            arms(Vector(HAND_DOWN_R).lerp(Vector(HAND_ON_HEAD), up) if up > 0 else None, None)
        show_mark(M_MORN, head_mark_z(H_MORNING), ramp(t, 6.15, 6.7))
        del f
        loc, tgt, lens = cam_path(t, 4.0, 6.85, ((1.15, -0.85, 1.45), (-0.35, 2.0, 1.05), 26), ((0.95, -0.55, 1.50), (-0.05, 2.25, 1.20), 28))
        camera(loc, tgt, lens)
        return

    # C 6.85-8.7  "Then again at bedtime": the day goes by in two seconds; you shrink, the lamp comes on
    if t < 8.7:
        d = 1 - ramp(t, 7.0, 8.4)
        daylight(d)
        clock_between(t, 7.0, 8.4, (6, 30), (22, 30))
        stand_at(*STAND, H_MORNING - LOSS * ramp(t, 7.0, 8.4))
        pose("idle_breathe", t)
        arms(None, None)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        loc, tgt, lens = cam_path(t, 6.85, 8.7, ((0.95, -0.55, 1.50), (-0.05, 2.25, 1.20), 28), ((0.80, 0.05, 1.55), (0.0, 2.3, 1.30), 30))
        camera(loc, tgt, lens)
        return

    # D 8.7-11.45  "The night mark sits a little lower": mark at bedtime, step aside, both lines show
    if t < 11.45:
        daylight(0)
        clock(22, 30)
        step = ramp(t, 10.1, 10.9)
        stand_at(STAND[0] - 0.55 * step, STAND[1] - 0.15 * step, H_NIGHT)
        if 10.05 < t < 10.95:
            pose("walk", t - 10.05)
            arms(None, None)
        else:
            pose("idle_breathe", t)
            up = ramp(t, 8.8, 9.2) * (1 - ramp(t, 9.85, 10.1))
            arms(Vector(HAND_DOWN_R).lerp(Vector(HAND_ON_HEAD) - Vector((0, 0, LOSS)), up) if up > 0 else None, None)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_NIGHT, head_mark_z(H_NIGHT), ramp(t, 9.25, 9.8))
        put(L_WAKE, LX, H_MORNING - 0.0023, ramp(t, 10.6, 11.0))
        put(L_BED, LX, H_NIGHT - 0.0023, ramp(t, 10.7, 11.1))
        loc, tgt, lens = cam_path(t, 8.7, 11.45, ((0.75, 0.75, 1.72), (0.05, 2.4, 1.62), 34), ((MX + 0.20, POST_FRONT - 0.50, 1.772), (MX - 0.03, POST_FRONT, 1.770), 50))
        camera(loc, tgt, lens, focus=(Vector(loc) - Vector((MX, POST_FRONT, 1.77))).length, fstop=4)
        return

    zc = (H_MORNING + H_NIGHT) / 2
    near = (MX - 0.03, POST_FRONT - 0.46, zc + 0.01)

    # E 11.45-16.3  "A 1985 study put the gap at about 19 millimeters"
    if t < 16.3:
        daylight(0)
        clock(22, 30)
        stand_at(STAND[0] - 0.55, STAND[1] - 0.15, H_NIGHT)
        pose("idle_breathe", t)
        arms(None, None)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_NIGHT, head_mark_z(H_NIGHT), 1.0)
        g = ramp(t, 12.0, 13.0)
        BR.hide_render = g < 0.02
        BR.scale.z = max(LOSS * g, 0.0001)
        BR.location = (BRX, POST_FRONT - 0.003, H_MORNING - LOSS * g / 2)
        n = int(round(19 * ramp(t, 13.0, 14.6)))
        L_19.data.body = f"{n} mm"
        put(L_19, LX, zc - 0.0035, ramp(t, 12.9, 13.2))
        put(L_STUDY, LX, zc - 0.012, ramp(t, 13.4, 13.8))
        loc, tgt, lens = cam_path(t, 11.45, 16.3, (near, (MX - 0.03, POST_FRONT, zc), 50), ((MX - 0.035, POST_FRONT - 0.36, zc), (MX - 0.035, POST_FRONT, zc), 55))
        camera(loc, tgt, lens, focus=(Vector(loc) - Vector((MX, POST_FRONT, zc))).length, fstop=4)
        return

    # F 16.3-20.7  "Pinch your fingers that far apart. That's what the day takes."  a real tape measure
    if t < 20.7:
        daylight(0)
        clock(22, 30)
        stand_at(STAND[0] - 0.55, STAND[1] - 0.15, H_NIGHT)
        pose("idle_breathe", t)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_NIGHT, head_mark_z(H_NIGHT), 1.0)
        slide = ramp(t, 16.4, 17.2)
        tape(TX, head_mark_z(H_MORNING) + 0.08 * (1 - slide), slide)
        L_19.data.body = "19 mm"
        put(L_19, LX - 0.012, zc - 0.0035, ramp(t, 17.3, 17.6))
        emitting(ORANGE, 2.5 + 3.0 * max(0, math.sin((t - 19.0) * 6)) * ramp(t, 19.0, 19.3) * (1 - ramp(t, 20.3, 20.6)))
        loc, tgt, lens = cam_path(t, 16.3, 20.7, ((MX - 0.035, POST_FRONT - 0.36, zc + 0.003), (MX - 0.035, POST_FRONT, zc), 55), ((MX - 0.04, POST_FRONT - 0.33, zc), (MX - 0.04, POST_FRONT, zc), 55))
        camera(loc, tgt, lens, focus=(Vector(loc) - Vector((MX - 0.05, POST_FRONT, zc))).length, fstop=5.6)
        return
    emitting(ORANGE, 2.5)

    # G 20.7-24.05  "And over half of it goes in that first hour."
    if t < 24.05:
        daylight(0.6)
        clock(7, 30)
        stand_at(STAND[0] - 0.55, STAND[1] - 0.15, H_NIGHT)
        pose("idle_breathe", t)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_NIGHT, head_mark_z(H_NIGHT), 1.0)
        show_mark(M_HOUR, head_mark_z(H_MORNING - FIRST_HOUR), ramp(t, 21.0, 21.6))
        fill = ramp(t, 21.0, 21.6)
        BR.hide_render = fill < 0.02
        BR.scale.z = max(FIRST_HOUR * fill, 0.0001)
        BR.location = (BRX, POST_FRONT - 0.003, H_MORNING - FIRST_HOUR * fill / 2)
        put(L_WAKE, LX, H_MORNING - 0.0023, 1.0)
        put(L_HOUR, LX, H_MORNING - FIRST_HOUR - 0.0023, ramp(t, 21.7, 22.1))
        put(L_BED, LX, H_NIGHT - 0.0023, 1.0)
        camera((MX - 0.035, POST_FRONT - 0.36, zc), (MX - 0.035, POST_FRONT, zc), 55, focus=0.36, fstop=5.6)
        return

    # H 24.05-28.4  "So a check at waking and one mid-morning won't match."
    if t < 28.4:
        daylight(0.9)
        clock(10, 0)
        stand_at(STAND[0] - 0.55, STAND[1] - 0.15, H_NIGHT)
        pose("idle_breathe", t)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_MID, head_mark_z(H_MIDMORNING), ramp(t, 24.4, 25.0))
        put(L_WAKE, LX, H_MORNING - 0.0023, 1.0)
        put(L_MID, LX, H_MIDMORNING - 0.0023, ramp(t, 25.0, 25.4))
        put(L_NOT, LX - 0.045, (H_MORNING + H_MIDMORNING) / 2 - 0.004, ramp(t, 26.0, 26.3))
        camera((MX - 0.035, POST_FRONT - 0.36, zc), (MX - 0.035, POST_FRONT, zc), 55, focus=0.36, fstop=5.6)
        return

    # I 28.4-32.5  "The reason is the discs between the bones of your spine."  your body turns to glass
    if t < 32.5:
        daylight(1.0)
        clock(10, 0)
        stand_at(-0.30, 1.30, H_MORNING)
        pose("idle_breathe", t)
        arms(None, None)
        xray(ramp(t, 28.7, 29.7))
        pulse = ramp(t, 30.4, 30.8) * (1 - ramp(t, 31.6, 32.2))
        emitting(DISC, 1.5 + 5.0 * pulse)
        a = math.radians(lerp(20, 75, ramp(t, 28.4, 32.5)))
        r = 1.35
        c = Vector((-0.30, 1.30, 1.15))
        camera(c + Vector((math.sin(a) * r, -math.cos(a) * r, 0.15)), c, 32)
        return
    emitting(DISC, 1.5)

    # J/K 32.5-38.25  "Picture wet sponges. Standing up squeezes them, and water seeps out."  one real disc, close
    if t < 38.25:
        daylight(1.0)
        MLIGHT.data.energy, MFILL.data.energy = 220, 60
        squeeze = ramp(t, 34.8, 36.2)
        MAC_TOP.location = MAC_HOME["Vertebra L3"] + Vector((0, 0, -0.0015 * SCALE_MACRO * squeeze))
        for o in MAC_DISC:
            o.scale = (1 + 0.03 * squeeze, 1 + 0.03 * squeeze, 1 - 0.10 * squeeze)
        drops(t, "out" if t > 35.0 else None)
        a = math.radians(lerp(-30, 25, ramp(t, 32.5, 38.25)))
        r = lerp(2.6, 2.2, ramp(t, 32.5, 38.25))
        camera(MACRO + Vector((math.sin(a) * r, -math.cos(a) * r, 0.55)), MACRO + Vector((0, 0, -0.05)), 45,
               focus=r, fstop=8)
        return

    # L 38.25-41.4  "Lying down at night, they soak it back up."  asleep, the discs fill and glow
    if t < 41.4:
        daylight(0)
        clock(23, 40)
        stand_at(B.BED_X, 0.40, H_NIGHT + LOSS * ramp(t, 38.6, 41.2), z=0.60, lying=True)
        pose(None)
        arms((-0.24, 0.02, 0.92), (0.24, 0.02, 0.92))
        human.morph(you, "blink_left", 1)
        human.morph(you, "blink_right", 1)
        xray(ramp(t, 38.4, 39.0))
        SLEEP_DUVET.hide_render = ramp(t, 38.4, 39.0) > 0.3
        emitting(DISC, 1.5 + 4.0 * ramp(t, 39.0, 40.6))
        camera((B.BED_X + 0.75, 0.55, 1.95), (B.BED_X, 1.35, 0.62), 28)
        return
    emitting(DISC, 1.5)

    # M 41.4-46.55  "Volunteers were measured before and after a 25 kilometer run."
    if t < 46.55:
        daylight(1.0)
        x = -8.0 + 2.9 * (t - 41.4)
        stand_at(x, RUNY, H_MORNING, heading=math.radians(90))
        pose("run", t)
        arms(None, None)
        camera((x - 1.2, RUNY + 3.6, 1.15), (x + 0.6, RUNY, 1.0), 32)
        return

    # N 46.55-50.55  "Just being up and about mattered more than the run."
    if t < 50.55:
        daylight(0.3)
        clock(21, 0)
        stand_at(STAND[0] - 0.55, STAND[1] - 0.15, H_NIGHT)
        pose("idle_breathe", t)
        show_mark(M_MORN, head_mark_z(H_MORNING), 1.0)
        show_mark(M_RUN, head_mark_z(H_RUN), ramp(t, 46.8, 47.3))
        show_mark(M_DAY, head_mark_z(H_NIGHT), ramp(t, 47.9, 48.4))
        put(L_WAKE, LX, H_MORNING - 0.0023, 1.0)
        put(L_RUN, LX, H_RUN - 0.0023, ramp(t, 47.2, 47.6))
        put(L_DAY, LX, H_NIGHT - 0.0023, ramp(t, 48.3, 48.7))
        emitting(ORANGE, 2.5 + 2.5 * ramp(t, 48.6, 49.0))
        camera((MX - 0.035, POST_FRONT - 0.36, zc), (MX - 0.035, POST_FRONT, zc), 55, focus=0.36, fstop=5.6)
        return
    emitting(ORANGE, 2.5)

    # O 50.55-57  "So tonight, while you sleep, you'll quietly grow back."  then the sun comes up: the loop
    d = ramp(t, 55.2, 56.9)
    daylight(d)
    clock_between(t, 55.2, 56.9, (23, 40), (30, 30))
    stand_at(B.BED_X, 0.40, H_NIGHT + LOSS * ramp(t, 50.8, 55.0), z=0.60, lying=True)
    pose(None)
    arms((-0.24, 0.02, 0.92), (0.24, 0.02, 0.92))
    human.morph(you, "blink_left", 1)
    human.morph(you, "blink_right", 1)
    SLEEP_DUVET.hide_render = False
    loc, tgt, lens = cam_path(t, 50.55, 57.0, ((B.BED_X + 0.6, 0.9, 1.35), (B.BED_X, 1.9, 0.65), 32), ((0.6, -0.8, 1.6), (-0.6, 2.4, 1.3), 26))
    camera(loc, tgt, lens)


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
