"""sci-002 "You're Taller in the Morning", rendered in Blender (style A: clean 3D). Version 3: 60 fps.

Version 3 (owner notes, Dec 16): no see-through body anywhere; the anatomy is its own model on a dark set. Each
measurement is done for real: a book flat on the head against the frame, left there, a pencil line under it. The
window behind shows the time of each measurement (sunrise, mid-morning, afternoon, night).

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
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
os.environ.setdefault("NYN_FONT", os.path.join(HERE, "..", "assets", "fonts", "Inter-ExtraBold.otf"))

import bpy  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # noqa: E402

import bedroom as B  # noqa: E402  (builds the room)
import human  # noqa: E402
import look as LOOK  # noqa: E402  (shared colour grade and camera move)
import life  # noqa: E402  (breathing, weight shift, head, the body joining arm moves, expressions)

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


FPS = 60
CLIP_FPS = 24        # the motion clips were baked at 24 frames per second
FILM = True          # finish adds a light film grain and lens vignette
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


def lin(t, t0, t1):
    return min(max((t - t0) / (t1 - t0), 0.0), 1.0) if t1 > t0 else float(t >= t0)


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
you = human.person(name="you", shirt=(0.16, 0.36, 0.78), pants=(0.32, 0.34, 0.42),
                   parts=human.PARTS + ["clothing_shorts.glb"])
life.add_expressions(you)
LIFE = {"amount": 1.0, "head": 1.0}      # a shot can turn the life layer down (exact measuring moves)

# ---- outfits: jeans and shoes at home; running shorts for the run; shorts and socks (no shoes) on the space station
JEANS = [o for o in you.children if "jeans" in o.name.lower()]
SHOES = [o for o in you.children if "shoes" in o.name.lower()]
SHORTS = [o for o in you.children if "shorts" in o.name.lower()]
_BODY = next(o for o in you.children if "body" in o.name.lower() and o.type == "MESH")
_SHORTS_M = bpy.data.materials.new("running shorts")
_SHORTS_M.use_nodes = True
_sb = next(n for n in _SHORTS_M.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
_sb.inputs["Base Color"].default_value = (0.045, 0.05, 0.06, 1)
_sb.inputs["Roughness"].default_value = 0.7
for _o in SHORTS:
    _o.data.materials.clear()
    _o.data.materials.append(_SHORTS_M)
SOCK = bpy.data.materials.new("socks")
SOCK.use_nodes = True
_kb = next(n for n in SOCK.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
_kb.inputs["Base Color"].default_value = (0.55, 0.56, 0.58, 1)
_kb.inputs["Roughness"].default_value = 0.95
_SKIN_M = _BODY.material_slots[0].material
_BODY.data.materials.append(_SKIN_M)               # slot for the feet: skin normally, socks in space
_FEET_SLOT = len(_BODY.data.materials) - 1
_ank = max((you.matrix_world @ you.data.bones[b].head_local).z for b in ("foot_l", "foot_r"))
_gi = {g.index for g in _BODY.vertex_groups if g.name.startswith(("foot_", "ball_", "toe"))}
_bw = _BODY.matrix_world
for _p in _BODY.data.polygons:
    _vs = [_BODY.data.vertices[i] for i in _p.vertices]
    if all((_bw @ v.co).z < _ank * 1.45 for v in _vs) and any(
            any(gg.group in _gi and gg.weight > 0.3 for gg in v.groups) or (_bw @ v.co).z < _ank * 1.2 for v in _vs):
        _p.material_index = _FEET_SLOT


_SHIRT = next(o for o in you.children if "tshirt" in o.name.lower())
_SG = {g.name: g.index for g in _SHIRT.vertex_groups}
_HEM = []                                            # shirt verts that follow the thighs: (vertex, thigh group, weight)
for _v in _SHIRT.data.vertices:
    for _g in _v.groups:
        if _g.group in (_SG.get("thigh_l"), _SG.get("thigh_r")) and _g.weight > 0.0:
            _HEM.append((_v.index, _g.group, _g.weight))


def shirt_free_of_thighs(on):
    """With the hips bent (floating), a hem that follows the thighs bulges out like a belly. While on, the hem
    follows the pelvis instead; off puts the original weights back."""
    pel = _SHIRT.vertex_groups["pelvis"]
    for vi, gi, w in _HEM:
        _SHIRT.vertex_groups[gi].add([vi], 0.0 if on else w, "REPLACE")
    if on:
        extra = {}
        for vi, gi, w in _HEM:
            extra[vi] = extra.get(vi, 0.0) + w
        for vi, w in extra.items():
            base = next((g.weight for g in _SHIRT.data.vertices[vi].groups if g.group == pel.index), 0.0)
            _PEL_BASE.setdefault(vi, base)
            pel.add([vi], min(1.0, _PEL_BASE[vi] + w), "REPLACE")
    else:
        for vi, base in _PEL_BASE.items():
            pel.add([vi], base, "REPLACE")


_PEL_BASE = {}


def loose_sleeves(k=1.0):
    """The sleeves stand a little off the arm (k=1, as built). Less in shots where it reads as shoulder pads."""
    for m in _SHIRT.modifiers:
        if m.type == "DISPLACE" and m.name.startswith("loose"):
            m.strength = 0.012 * k


def outfit(kind="home"):
    for o in JEANS:
        o.hide_render = kind != "home"
    for o in SHORTS:
        o.hide_render = kind == "home"
    for o in SHOES:
        o.hide_render = kind == "space"
    _BODY.data.materials[_FEET_SLOT] = SOCK if kind == "space" else _SKIN_M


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

# Exact arms for the measuring moves: the elbow is placed by geometry and the upper arm and forearm simply point at
# the elbow and the wrist. Nothing is left to a solver, so the elbow can never flip or swing behind the arm.
track = {}
for sd in ("l", "r"):
    pair = []
    for bone, nm in ((f"upperarm_{sd}", f"el-{sd}"), (f"lowerarm_{sd}", f"wr-{sd}")):
        e = bpy.data.objects.new(nm, None)
        bpy.context.collection.objects.link(e)
        dt = you.pose.bones[bone].constraints.new("DAMPED_TRACK")
        dt.target, dt.track_axis, dt.influence = e, "TRACK_Y", 0.0
        pair.append((dt, e))
    track[sd] = pair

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
        f = lo + (clip_t * CLIP_FPS) % (hi - lo)
        S.frame_set(int(f), subframe=f - int(f))
    else:
        ad.action = None
        for pb in you.pose.bones:
            pb.location = (0, 0, 0)
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.rotation_euler = (0, 0, 0)
            pb.scale = (1, 1, 1)
        S.frame_set(1)


def arms(right=None, left=None, pole_r=None, pole_l=None, wrist_r=False, wrist_l=False):
    """right/left: None (follow the clip) or a point in the person's own space (metres, feet at 0, facing -y).
    wrist_r / wrist_l: that target is the wrist, not the fingertips. The elbow then follows its pole reliably
    (with the fingertips as the target, the hand joins the chain and the elbow can loop behind the arm)."""
    ik["hand_r"][0].use_tail = not wrist_r
    ik["hand_l"][0].use_tail = not wrist_l
    ik["hand_r"][0].chain_count = 2 if wrist_r else 3       # upper arm and forearm only: the collarbone stays put
    ik["hand_l"][0].chain_count = 2 if wrist_l else 3
    # measured: with the wrist as target and a 2-bone chain, -90 degrees puts the elbow out at the side, toward its pole
    ik["hand_r"][0].pole_angle = math.radians(-90) if wrist_r else 0.0
    ik["hand_l"][0].pole_angle = math.radians(-90) if wrist_l else 0.0
    mw = Matrix.LocRotScale(you.location, you.rotation_euler, you.scale)   # current, even before a scene update
    side = {"hand_r": (right, -1, pole_r), "hand_l": (left, 1, pole_l)}
    for bone, (p, sgn, pl) in side.items():
        c, tgt, pole = ik[bone]
        c.influence = 0.0 if p is None else 1.0
        if p is not None and not c.use_tail:
            # a wrist right next to its shoulder folds the arm shut and the elbow snaps: keep it 26 cm away
            sh = Vector((sgn * 0.186, -0.02, 1.415))
            d = Vector(p) - sh
            if d.length < 0.26:
                p = sh + d.normalized() * 0.26
        if p is not None:
            tgt.location = mw @ (Vector(p) / K)
            pole.location = mw @ (Vector(pl or (sgn * 0.9, 0.3, 1.2)) / K)


def stand_at(x, y, height, heading=0.0, z=0.0, lying=False):
    you.location = (x, y, z)
    you.rotation_euler = (math.radians(-90), 0, 0) if lying else (0, 0, heading)
    you.scale = (K, K, K * height / H_MORNING)


HAND_ON_HEAD = (0.0, -0.04, H_MORNING + 0.03)
HAND_DOWN_R, HAND_DOWN_L = (-0.21, -0.03, 0.85), (0.21, -0.03, 0.85)

# ------------------------------------------------------------------------------------------------- a person, not a statue
random.seed(3)
BLINKS = []
_bt = 1.1
while _bt < 120:
    BLINKS.append(_bt)
    _bt += random.uniform(2.6, 5.2)


def alive(t, eyes_open=True):
    """Blinks every few seconds and small shifts of gaze."""
    b = 0.0
    for bt in BLINKS:
        d = t - bt
        if 0 <= d < 0.22:
            b = math.sin(math.pi * d / 0.22)
    if not eyes_open:
        b = 1.0
    human.morph(you, "blink_left", b)
    human.morph(you, "blink_right", b)
    g = 0.5 + 0.5 * math.sin(t * 0.37 + 1.0)
    human.morph(you, "look_left", 0.10 * g)
    human.morph(you, "look_right", 0.10 * (1 - g))


# ------------------------------------------------------------------------------------------------- surface detail
def detail(m, scale, bump, rough=None, coords="Object"):
    """Fine bump and roughness variation from noise, so surfaces stop looking like smooth plastic."""
    if m is None or not m.use_nodes:
        return
    nt = m.node_tree
    p = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if p is None or p.inputs["Normal"].is_linked:
        return
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 8.0
    nz.inputs["Roughness"].default_value = 0.6
    nt.links.new(tc.outputs[coords], nz.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.002
    nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], p.inputs["Normal"])
    if rough is not None and not p.inputs["Roughness"].is_linked:
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = rough
        nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], p.inputs["Roughness"])


def _plain_shirt(m, color):
    """Drop the stock print (it reads as a logo) and keep a plain cotton tee with a fine weave."""
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for inp in ("Base Color", "Normal", "Alpha"):
        for lk in list(p.inputs[inp].links):
            nt.links.remove(lk)
    p.inputs["Alpha"].default_value = 1.0
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = 0.92
    p.inputs["Sheen Weight"].default_value = 0.08
    detail(m, 2600, 0.30, (0.85, 0.97))


def _eyes(o):
    """Clear wet corneas and a darker iris, so the eyes catch the light instead of looking milky."""
    for m in o.data.materials:
        nt = m.node_tree
        p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        if m.name.startswith("Cornea"):
            for lk in list(p.inputs["Base Color"].links):
                nt.links.remove(lk)
            p.inputs["Base Color"].default_value = (1, 1, 1, 1)
            p.inputs["Roughness"].default_value = 0.02
            p.inputs["Alpha"].default_value = 0.0
        elif m.name.startswith("Eye"):
            p.inputs["Coat Weight"].default_value = 1.0
            p.inputs["Coat Roughness"].default_value = 0.02
        elif m.name.startswith("Iris"):
            p.inputs["Base Color"].default_value = (0.16, 0.09, 0.05, 1)
            src = p.inputs["Base Color"].links[0].from_socket if p.inputs["Base Color"].is_linked else None
            if src is not None:
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
                mix.inputs["Factor"].default_value = 1.0
                nt.links.new(src, mix.inputs["A"])
                mix.inputs["B"].default_value = (0.42, 0.26, 0.15, 1)
                nt.links.new(mix.outputs["Result"], p.inputs["Base Color"])
            p.inputs["Roughness"].default_value = 0.25


def _hair(o):
    """Real strands over the stock hair shell: a short, combed layer with clumps and flyaways."""
    mod = o.modifiers.new("strands", "PARTICLE_SYSTEM")
    ps = mod.particle_system.settings
    ps.type = "HAIR"
    ps.count = 14000
    ps.hair_length = 0.022
    ps.use_advanced_hair = True
    ps.normal_factor = 0.0012         # with advanced hair, these velocities set the strand length (metres)
    ps.tangent_factor = 0.0045
    ps.tangent_phase = 0.25
    ps.child_type = "INTERPOLATED"
    ps.rendered_child_count = int(os.environ.get("HAIR_CHILD", 6))
    ps.child_length = 0.9
    ps.clump_factor = 0.35
    ps.roughness_1 = 0.004
    ps.roughness_endpoint = 0.004
    ps.root_radius = 0.00025
    ps.tip_radius = 0.00005
    ps.radius_scale = 1.0
    hm = bpy.data.materials.new("hair strands")
    hm.use_nodes = True
    nt = hm.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    hb = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    hb.parametrization = "MELANIN"
    hb.inputs["Melanin"].default_value = 0.80
    hb.inputs["Melanin Redness"].default_value = 0.35
    hb.inputs["Random Color"].default_value = 0.12
    hb.inputs["Roughness"].default_value = 0.32
    nt.links.new(hb.outputs[0], out.inputs[0])
    o.data.materials.append(hm)
    ps.material = len(o.data.materials)


for _o in you.children:
    if _o.type != "MESH":
        continue
    for _m in _o.data.materials:
        if "Body" in _o.name:
            detail(_m, 900, 0.06, (0.38, 0.58))
            _p = next((n for n in _m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if _p:
                _p.inputs["Subsurface Weight"].default_value = 0.18
                _p.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
                _p.inputs["Subsurface Scale"].default_value = 0.01
        elif "jeans" in _o.name:
            detail(_m, 1800, 0.25, (0.80, 0.95))
for _o in you.children:
    if _o.type != "MESH":
        continue
    if "tshirt" in _o.name:
        _plain_shirt(_o.data.materials[0], (0.022, 0.06, 0.19))
        _dp = _o.modifiers.new("off the skin", "DISPLACE")
        _dp.strength, _dp.mid_level = 0.004, 0.0
    elif _o.name.endswith("Eyes"):
        _eyes(_o)
    elif "Hair" in _o.name:
        _hair(_o)
for _n, _sc, _bm in (("wall", 60, 0.04), ("trim", 120, 0.02), ("door", 90, 0.03), ("sheet", 700, 0.12),
                     ("blanket", 500, 0.18), ("rug", 900, 0.35), ("curtain", 400, 0.15), ("wood", 200, 0.05)):
    detail(B.MATS.get(_n), _sc, _bm)

FINGERS = ("index", "middle", "ring", "pinky")


def grip(side, amount, index=True):
    """Close the hand around something held (a pencil, the edge of a book)."""
    sfx = "_r" if side < 0 else "_l"
    for f in FINGERS:
        if f == "index" and not index:
            continue
        for k, a in (("01", 55), ("02", 70), ("03", 45)):
            pb = you.pose.bones.get(f"{f}_{k}{sfx}")
            if pb:
                pb.rotation_mode = "XYZ"
                pb.rotation_euler = (math.radians(a * amount), 0, 0)
    for k, a in (("02", 30), ("03", 25)):
        pb = you.pose.bones.get(f"thumb_{k}{sfx}")
        if pb:
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(a * amount), 0, 0)


# ------------------------------------------------------------------------------------------------- the real spine, on its own dark set
BONE = B.mat("bone", (0.86, 0.80, 0.68), rough=0.55, emit=0.0)
detail(BONE, 260, 0.35, (0.45, 0.70))
_bp0 = BONE.node_tree.nodes["Principled BSDF"]
_bp0.inputs["Subsurface Weight"].default_value = 0.25
_bp0.inputs["Subsurface Radius"].default_value = (1.0, 0.6, 0.4)
_bp0.inputs["Subsurface Scale"].default_value = 0.02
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
LEVEL_M = B.mat("morning level", (0.10, 0.85, 0.78), emit=1.2)
LEVEL = B.box((0, 0, 0), (0.30, 0.0025, 0.0018), LEVEL_M, 0, "morning level over his head")   # this morning's height, carried over his hair
LEVEL.hide_render = True


def crown(h):
    """Height of the book's underside (and so of the pencil line) on a person of height h: hair adds a little."""
    return h + 0.006


def show_mark(o, z, grow):
    """A pencil line drawn left to right as grow goes 0 -> 1 (it ends where the pencil tip is)."""
    o.hide_render = grow <= 0.001
    o.scale.x = max(grow, 0.001) * (MARK_X1 - MARK_X0) / 0.06
    o.location = (MARK_X0 + (MARK_X1 - MARK_X0) * grow / 2, POST_FRONT - 0.002, z)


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


# ------------------------------------------------------------------------------------------------- the book and the pencil (how a height is really marked)
COVER = B.mat("book cover", (0.05, 0.16, 0.13), rough=0.55)
detail(COVER, 1400, 0.25, (0.45, 0.65))
PAGES = B.mat("book pages", (0.90, 0.86, 0.76), rough=0.85)
detail(PAGES, 3000, 0.4)
BOOK = bpy.data.objects.new("book", None)
bpy.context.collection.objects.link(BOOK)
BOOK.rotation_mode = "QUATERNION"
BOOK_W, BOOK_D, BOOK_T = 0.235, 0.165, 0.030      # along x, along y (wall to front), thickness
_bk = [B.box((0, 0, 0), (BOOK_W, BOOK_D, 0.0035), COVER, 0.0012, "book cover bottom"),
       B.box((0, 0, 0), (BOOK_W, BOOK_D, 0.0035), COVER, 0.0012, "book cover top"),
       B.box((0, 0, 0), (BOOK_W - 0.008, 0.004, BOOK_T), COVER, 0.0015, "book spine"),
       B.box((0, 0, 0), (BOOK_W - 0.010, BOOK_D - 0.010, BOOK_T - 0.007), PAGES, 0.0005, "book pages")]
for _o, _loc in zip(_bk, ((0, 0, 0.00175), (0, 0, BOOK_T - 0.00175), (0, BOOK_D / 2 - 0.002, BOOK_T / 2),
                          (0, -0.004, BOOK_T / 2))):
    _o.location = _loc
    _o.parent = BOOK
BOOK_PARTS = _bk

WOODY = B.mat("pencil wood", (0.95, 0.70, 0.12), rough=0.5)
LEAD = B.mat("pencil lead", (0.08, 0.08, 0.09), rough=0.35)
PINK = B.mat("eraser", (0.90, 0.45, 0.45), rough=0.8)
PENCIL = bpy.data.objects.new("pencil", None)
bpy.context.collection.objects.link(PENCIL)
PENCIL.rotation_mode = "QUATERNION"
PEN_L = 0.165
bpy.ops.mesh.primitive_cylinder_add(radius=0.0036, depth=PEN_L - 0.03, vertices=6, location=(0, 0, 0.015 + (PEN_L - 0.03) / 2))
_pb = B.obj_finish(bpy.context.object, WOODY, smooth=False)
bpy.ops.mesh.primitive_cone_add(radius1=0.0036, radius2=0.0004, depth=0.017, vertices=24, location=(0, 0, 0.0085),
                                rotation=(math.radians(180), 0, 0))
_pt = B.obj_finish(bpy.context.object, PAGES)
bpy.ops.mesh.primitive_cone_add(radius1=0.0012, radius2=0.0002, depth=0.004, vertices=16, location=(0, 0, 0.002),
                                rotation=(math.radians(180), 0, 0))
_pl = B.obj_finish(bpy.context.object, LEAD)
_pe = B.cyl((0, 0, PEN_L - 0.006), 0.0037, 0.012, PINK, bevel=0.001, verts=24)
_pm = B.cyl((0, 0, PEN_L - 0.0135), 0.0039, 0.004, B.METAL, bevel=0.0005, verts=24)
PENCIL_PARTS = [_pb, _pt, _pl, _pe, _pm]
for _o in PENCIL_PARTS:
    _o.parent = PENCIL            # pencil space: tip at the origin, body along +z


def show_props(book, pencil):
    for o in BOOK_PARTS:
        o.hide_render = not book
    for o in PENCIL_PARTS:
        o.hide_render = not pencil


def _bez(a, b, c, f):
    a, b, c = Vector(a), Vector(b), Vector(c)
    return a.lerp(b, f).lerp(b.lerp(c, f), f)


def _local(p):
    """A point in the person's own space (feet at 0, facing -y, unscaled metres) to world."""
    return Vector(you.location) + Matrix.Rotation(you.rotation_euler.z, 3, "Z") @ Vector(p)


def book_on_head(h):
    """The book flat on the crown, its back edge on the door casing (it covers the post where the mark goes)."""
    return Vector((MX - 0.065, POST_FRONT - BOOK_D / 2, crown(h))), Quaternion()


MARK_X0, MARK_X1 = MX - 0.028, MX + 0.028


SHOULDER_L, SHOULDER_R = Vector((0.186, -0.02, 1.415)), Vector((-0.186, -0.02, 1.415))
# Which way each elbow bends, along the move (person space). The bend must never line up with the arm itself, or
# the elbow has no side to go to and flips. While the hand sweeps up out at his side the elbow bends slightly
# forward (never back into the wall); once the hand is up at the head the elbow points out to the side.
def _bend_l(up):
    return Vector((0.0, -1.0, 0.0)).lerp(Vector((1.0, -0.3, 0.0)), smooth(ramp(up, 0.55, 0.95))).normalized()


def _bend_r(fb, hold):
    if hold >= 1.0:
        return Vector((-1.0, -0.2, 0.0)).normalized()
    return Vector((-1.0, -0.2, 0.0)).lerp(Vector((-0.2, -1.0, 0.3)), smooth(min(1.0, (1 - hold) * 2.5))).normalized()


ARM_LOG = []


def arm_exact(sd, wrist, bend):
    """Place one arm exactly (person space): the wrist where asked, the elbow bent toward the direction bend."""
    up_b, lo_b = you.data.bones[f"upperarm_{sd}"], you.data.bones[f"lowerarm_{sd}"]
    hand_b = you.data.bones[f"hand_{sd}"]
    l1 = (lo_b.head_local - up_b.head_local).length * K
    l2 = (hand_b.head_local - lo_b.head_local).length * K
    sh = SHOULDER_L if sd == "l" else SHOULDER_R
    w = Vector(wrist)
    sgn = 1 if sd == "l" else -1                         # a low hand by the side clears the adult hips and thigh
    low = max(0.0, min(1.0, (1.20 - w.z) / 0.25)) * max(0.0, min(1.0, (0.40 - sgn * w.x) / 0.12))
    w.x += sgn * 0.05 * low
    d = w - sh
    dist = max(0.26, min(l1 + l2 - 0.01, d.length))     # never folded shut, never locked straight
    u = d.normalized()
    w = sh + u * dist
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    b = Vector(bend)
    b = b - u * b.dot(u)
    ARM_LOG.append(b.length)          # how far the bend is from lining up with the arm (checked by the probe)
    b = b.normalized()
    el = sh + u * a + b * h
    mw = Matrix.LocRotScale(you.location, you.rotation_euler, you.scale)
    ik[f"hand_{sd}"][0].influence = 0.0
    (dt1, e1), (dt2, e2) = track[sd]
    e1.location, e2.location = mw @ (el / K), mw @ (w / K)
    dt1.influence = dt2.influence = 1.0
    return el


def measure(t, tb, h, mark_obj=None, keep_book=True, carry=True):
    """One real measurement starting at time tb: the right hand lifts the book and sets it flat on the head against
    the frame, lets go and lowers; the left hand brings the pencil up and draws a line along the book's underside,
    then lowers it. h is the height now. Returns how much of the line is drawn (0..1)."""
    show_props(True, carry)
    if carry:      # the book sits on the crown and the pencil on the wall: keep the head still, the body nearly so
        LIFE["amount"], LIFE["head"] = 0.3, 0.0
    # -- the book (right hand, on the side away from the door)
    fb = ramp(t, tb, tb + 0.75)
    head_loc, head_rot = book_on_head(h)
    side_loc = _local((-0.255, -0.03, 0.78))
    side_rot = Quaternion((0, 1, 0), math.radians(90)) @ Quaternion((0, 0, 1), math.radians(90))
    mid_loc = _local((-0.22, -0.28, 1.45))
    if fb >= 1.0 or not carry:
        BOOK.location, BOOK.rotation_quaternion = head_loc, head_rot
    else:
        BOOK.location = _bez(side_loc, mid_loc, head_loc, fb)
        BOOK.rotation_quaternion = side_rot.slerp(head_rot, smooth(min(fb * 1.25, 1.0)))
    hold = 1 - ramp(t, tb + 0.80, tb + 1.25)            # let go, hand drops back to the side
    grip_pt = BOOK.location + BOOK.rotation_quaternion @ Vector((-BOOK_W / 2 - 0.055, -0.01, BOOK_T * 0.5))
    inv = Matrix.Rotation(-you.rotation_euler.z, 3, "Z")
    grip_local = inv @ (grip_pt - Vector(you.location))
    # the hand comes down the way it went up: out at his side, never in a straight line across his chest
    side_r = Vector((-0.62, -0.10, 1.30))                      # wide out at his side, arm nearly straight
    ctrl_r = side_r * 2 - (Vector(HAND_DOWN_R) + grip_local) / 2
    right = _bez(Vector(HAND_DOWN_R), ctrl_r, grip_local, hold) if carry else Vector(HAND_DOWN_R)
    hand_dir = Vector((0.0, 0.0, -1.0)).lerp(Vector((-0.9, 0.0, 0.45)).normalized(), smooth(hold)).normalized()
    right = right - hand_dir * 0.045                    # aim the wrist: the hand is 4.5 cm long
    if not carry:
        right = None
    # -- the pencil (left hand, on the door side). The arm rises OUT TO HIS SIDE (elbow leading, like the book arm),
    # the hand comes round to the front of the casing just under the book, draws, and goes back down the same way.
    # Checked against joint positions: the elbow stays in front of the wall and out past the shoulder throughout.
    up = ramp(t, tb + 0.55, tb + 1.05) * (1 - ramp(t, tb + 1.65, tb + 2.10))
    g = ramp(t, tb + 1.05, tb + 1.55)
    z = crown(h) - 0.0015
    tip_draw = Vector((lerp(MARK_X0, MARK_X1, g), POST_FRONT - 0.002, z))
    dir_draw = Vector((0.40, -0.80, -0.45)).normalized()      # pencil points back into the casing, hand below and in front
    tip_rest = _local((0.225, -0.10, 0.70))
    dir_rest = Vector((0.0, 0.25, 1.0)).normalized()
    side_pt = _local((0.65, -0.10, 1.28))                      # hand wide out at his side, arm nearly straight
    ctrl = side_pt * 2 - (tip_rest + tip_draw) / 2             # the curve passes THROUGH side_pt halfway
    tip = _bez(tip_rest, ctrl, tip_draw, smooth(up)) if up < 1 else tip_draw
    dvec = dir_rest.lerp(dir_draw, smooth(up)).normalized()
    PENCIL.location = tip
    PENCIL.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(dvec)
    wrist = tip + dvec * 0.13
    left = inv @ (wrist - Vector(you.location))
    left = left - (left - SHOULDER_L).normalized() * 0.045        # aim the wrist, not the knuckles
    if carry:
        arm_exact("l", left, _bend_l(up))
        arm_exact("r", right, _bend_r(fb, hold))
        grip(-1, 0.8 * hold)
        grip(1, 0.85)
    if mark_obj is not None:
        show_mark(mark_obj, crown(h), g)
    return g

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
MOONL.location = ((B.WX0 + B.WX1) / 2 - 0.3, B.WY + 2.2, 2.6)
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


# a daytime sky for the window (the room's own sky only goes from night to sunrise)
_sk = B.SKYM.node_tree
_dm = _sk.nodes["daymix"]
_em = next(n for n in _sk.nodes if n.type == "EMISSION")
_tc2 = _sk.nodes.new("ShaderNodeTexCoord")
_sp2 = _sk.nodes.new("ShaderNodeSeparateXYZ")
_sk.links.new(_tc2.outputs["Generated"], _sp2.inputs[0])
_noon = _sk.nodes.new("ShaderNodeValToRGB")
_noon.color_ramp.elements[0].position, _noon.color_ramp.elements[1].position = 0.40, 0.75
_noon.color_ramp.elements[0].color = (1.10, 1.18, 1.30, 1)
_noon.color_ramp.elements[1].color = (0.30, 0.52, 1.10, 1)
_sk.links.new(_sp2.outputs["Z"], _noon.inputs["Fac"])
_nm = _sk.nodes.new("ShaderNodeMix")
_nm.data_type = "RGBA"
_sk.links.new(_dm.outputs[2], _nm.inputs[6])          # colour sockets by index: the names repeat across types
_sk.links.new(_noon.outputs["Color"], _nm.inputs[7])
_sk.links.new(_nm.outputs[2], _em.inputs["Color"])
NOON_MIX = _nm.inputs["Factor"]
SUN_DISC_M = B.mat("rising sun", (1.0, 0.42, 0.10), emit=9.0)
_dawn = next(n for n in _sk.nodes if n.type == "VALTORGB" and abs(n.color_ramp.elements[0].color[0] - 1.6) < 1e-3)
_dawn.color_ramp.elements[0].position, _dawn.color_ramp.elements[1].position = 0.46, 0.66
_dawn.color_ramp.elements[0].color = (2.2, 0.80, 0.30, 1)
SUN_DISC = B.ball((0, 0, -50), 1.0, SUN_DISC_M)
SUN_DISC.visible_shadow = False
B.MOON_OBJ.visible_shadow = False


def daylight(d, noon=0.0):
    """d = 0 night, 1 sunrise; noon 0..1 turns the sunrise into full daytime (mid-morning, afternoon)."""
    B.SKY_MIX.default_value = d
    NOON_MIX.default_value = noon * d
    SUN.data.energy = (3.2 + 2.0 * noon) * d
    SUN.data.color = (1.0, 0.72 + 0.22 * noon, 0.45 + 0.43 * noon)
    SUN.rotation_euler = (math.radians(-72 + 22 * noon), 0, math.radians(195))
    LAMP.data.energy = 40 * (1 - d)
    emitting(B.LAMP, 4.0 * (1 - d) + 0.2)
    MOONL.data.energy = 140 * (1 - d)
    B.MOON_OBJ.hide_render = d > 0.5
    SUN_DISC.hide_render = not (d > 0.5 and noon < 0.3)
    emitting(B.LIT_WINDOW, 5.0 * (1 - d) + 0.3 * (1 - noon))
    emitting(B.STREETLAMP, 12 * (1 - d) + 0.5 * (1 - noon))
    STREET.data.energy = 200 * (1 - d)
    KEY.data.energy = 9 + 27 * d + 8 * noon * d
    KEY.data.color = (1.0, 0.80 + 0.1 * d + 0.06 * noon, 0.60 + 0.25 * d + 0.1 * noon)
    BG.inputs[0].default_value = (0.02 + 0.4 * d, 0.025 + 0.5 * d, 0.05 + 0.75 * d, 1)
    BG.inputs[1].default_value = 0.15 + 0.6 * d + 0.4 * noon * d
    lit = noon * d
    base_color(B.HOUSE, (0.05 + 0.40 * lit, 0.05 + 0.36 * lit, 0.08 + 0.30 * lit))
    base_color(B.TREE, (0.02 + 0.07 * lit, 0.05 + 0.16 * lit, 0.04 + 0.05 * lit))


def base_color(m, c):
    p = m.node_tree.nodes.get("Principled BSDF")
    if p is not None:
        p.inputs["Base Color"].default_value = (*c, 1)


def sky_discs():
    """Put the rising sun / the moon where this camera sees them through the window (upper panes)."""
    for o, px, r in ((SUN_DISC, B.WX0 + 0.28, 0.55), (B.MOON_OBJ, B.WX1 - 0.25, 0.35)):
        if o.hide_render:
            continue
        p = Vector((px, B.WY, B.WZ1 - 0.17))
        ray = (p - CAM.location).normalized()
        o.location = CAM.location + ray * 30.0
        o.scale = (r, r, r)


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

# the whole spine, standing on its own on the same dark set (to the side of the close-up discs)
SPINE_C = MACRO + Vector((-2.7, 2.0, 0.0))
bpy.context.view_layer.update()
_sv = [o.matrix_world @ Vector(c) for o in SPINE for c in o.bound_box]
_lo = Vector((min(v.x for v in _sv), min(v.y for v in _sv), min(v.z for v in _sv)))
_hi = Vector((max(v.x for v in _sv), max(v.y for v in _sv), max(v.z for v in _sv)))
SPINE_S = 1.9 / (_hi.z - _lo.z)
_fit = Matrix.Translation(SPINE_C) @ Matrix.Scale(SPINE_S, 4) @ Matrix.Translation(-(_lo + _hi) / 2)
for o in SPINE:
    o.matrix_world = _fit @ o.matrix_world
for o in SPINE:
    o.hide_render = True


def show_spine(on):
    for o in SPINE:
        o.hide_render = not on


BACKDROP = bpy.data.materials.new("inside the back")
BACKDROP.use_nodes = True
_bn = BACKDROP.node_tree
_bp = _bn.nodes["Principled BSDF"]
_bnoise = _bn.nodes.new("ShaderNodeTexNoise")
_bnoise.inputs["Scale"].default_value = 3.0
_bramp = _bn.nodes.new("ShaderNodeValToRGB")
_bramp.color_ramp.elements[0].color = (0.002, 0.006, 0.014, 1)
_bramp.color_ramp.elements[1].color = (0.012, 0.035, 0.065, 1)
_bn.links.new(_bnoise.outputs["Fac"], _bramp.inputs["Fac"])
_bn.links.new(_bramp.outputs["Color"], _bp.inputs["Base Color"])
_bn.links.new(_bramp.outputs["Color"], _bp.inputs["Emission Color"])
_bp.inputs["Emission Strength"].default_value = 1.0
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
_leafy = bpy.data.textures.new("leafy", "CLOUDS")
_leafy.noise_scale = 0.45
_leafy.noise_depth = 3
_prng = random.Random(11)
LEAF3 = B.mat("leaves dark", (0.06, 0.16, 0.06), rough=0.85)
TRUNK = B.mat("trunk", (0.16, 0.11, 0.08), rough=0.9)


def _crown(loc, r, m):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=r, location=loc)
    o = bpy.context.object
    d = o.modifiers.new("leafy", "DISPLACE")
    d.texture, d.strength, d.mid_level = _leafy, r * 0.55, 0.5
    o.scale = (1.0, 1.0, 0.8 + 0.3 * _prng.random())
    B.obj_finish(o, m)
    return o


for side, y0 in ((-1, RUNY - 15.0), (1, RUNY + 16.0)):        # tree lines well back from the road, both sides
    x = -130.0
    while x < 130.0:
        y = y0 + side * _prng.uniform(0, 10)
        hgt = _prng.uniform(5.0, 9.0)
        B.cyl((x, y, hgt * 0.3), 0.18, hgt * 0.6, TRUNK, verts=12)
        for k in range(_prng.randint(3, 5)):
            r = _prng.uniform(1.6, 2.8)
            _crown((x + _prng.uniform(-1.6, 1.6), y + _prng.uniform(-1.4, 1.4), hgt * 0.62 + _prng.uniform(0, 2.2)), r,
                   _prng.choice((LEAF, LEAF2, LEAF3)))
        x += _prng.uniform(3.5, 6.5)
B.box((0, RUNY + 14.0, -0.06), (240, 21.0, 0.1), GRASS, 0, "grass near")
for i in range(-9, 10):
    x = i * 14.0 + 4.0
    B.cyl((x, RUNY - 1.9, 2.0), 0.05, 4.0, B.METAL)
    B.ball((x, RUNY - 1.9, 4.05), 0.16, B.STREETLAMP)
B.cyl((3.0, RUNY - 2.0, 1.1), 0.04, 2.2, B.METAL)
B.box((3.0, RUNY - 1.98, 2.3), (0.9, 0.03, 0.5), SIGN, 0.01, "km sign")
_km = B.text("25 KM", (3.0, RUNY - 1.955, 2.3), 0.26, B.LABEL)
_km.rotation_euler = (math.radians(90), 0, math.radians(180))   # faces the runner coming toward it

# ------------------------------------------------------------------------------------------------- space: inside a station module, the Earth through a round window
SPACE = Vector((0.0, 300.0, 0.0))
MOD_W, MOD_L = 2.2, 7.0          # inside width/height and length (along x)
PANEL = B.mat("station panel", (0.74, 0.73, 0.68), rough=0.55)
detail(PANEL, 300, 0.05, (0.45, 0.65))
PANEL2 = B.mat("station panel worn", (0.62, 0.63, 0.62), rough=0.6)
detail(PANEL2, 300, 0.05, (0.5, 0.7))
KIT = B.mat("station kit", (0.20, 0.22, 0.25), rough=0.45)
CLOTH = B.mat("station bags", (0.62, 0.60, 0.52), rough=0.95)
detail(CLOTH, 900, 0.4)
RAIL = B.mat("handrail", (0.55, 0.62, 0.72), rough=0.35)
STRIP = B.mat("light strip", (1.0, 0.97, 0.92), emit=6.0)
STATION = []


def _sbox(loc, size, m, bevel=0.006, name="station"):
    o = B.box(SPACE + Vector(loc), size, m, bevel, name)
    STATION.append(o)
    return o


_rnd = random.Random(7)
H2 = MOD_W / 2
for wall in ("floor", "ceiling", "front", "back"):
    x = -MOD_L / 2 + 0.5
    while x < MOD_L / 2 - 0.4:
        for k in range(4):                       # four panels across each wall
            u = -H2 + (k + 0.5) * MOD_W / 4
            if wall == "back" and abs(x) < 1.2:
                continue                         # the cupola opening
            m = PANEL if _rnd.random() < 0.7 else PANEL2
            depth = 0.04 + 0.05 * _rnd.random()
            if wall == "floor":
                _sbox((x, u, -H2 - depth / 2), (0.985, MOD_W / 4 - 0.012, depth), m)
            elif wall == "ceiling":
                _sbox((x, u, H2 + depth / 2), (0.985, MOD_W / 4 - 0.012, depth), m)
            elif wall == "front":
                _sbox((x, -H2 - depth / 2, u), (0.985, depth, MOD_W / 4 - 0.012), m)
            else:
                _sbox((x, H2 + depth / 2, u), (0.985, depth, MOD_W / 4 - 0.012), m)
            if _rnd.random() < 0.35:            # a stowage bag or a box of kit strapped on
                bs = (0.30 + 0.2 * _rnd.random(), 0.22, 0.18 + 0.1 * _rnd.random())
                mm = CLOTH if _rnd.random() < 0.6 else KIT
                if wall == "front":
                    _sbox((x + 0.1, -H2 + 0.11, u), (bs[0], bs[1], bs[2]), mm, 0.03)
                elif wall == "ceiling" and abs(x) > 1.6:   # keep the ceiling clear over the cupola, where the camera works
                    _sbox((x + 0.1, u, H2 - 0.09), (bs[0], bs[2], 0.18), mm, 0.03)
        x += 1.0
# handrails and cables along the walls, light strips on the ceiling edges
for z in (-0.55, 0.55):
    for yy in (-H2 + 0.07,):
        o = B.cyl(SPACE + Vector((0, yy, z)), 0.016, MOD_L - 1.0, RAIL, rot=(0, math.radians(90), 0), verts=16)
        STATION.append(o)
for yy in (-H2 + 0.05, H2 - 0.05):
    STATION.append(_sbox((0, yy, H2 - 0.05), (MOD_L - 0.8, 0.10, 0.03), STRIP, 0.004, "light strip"))
for i in range(5):
    o = B.cyl(SPACE + Vector((0, -H2 + 0.04 + 0.012 * i, -H2 + 0.25 + 0.03 * i)), 0.006, MOD_L - 0.6,
              KIT if i % 2 else B.METAL, rot=(0, math.radians(90), 0), verts=10)
    STATION.append(o)
for x in (-MOD_L / 2, MOD_L / 2):            # end walls
    STATION.append(_sbox((x, 0, 0), (0.06, MOD_W + 0.2, MOD_W + 0.2), PANEL2, 0.004, "end wall"))
HULL = B.mat("station hull", (0.10, 0.10, 0.11), rough=0.7)
for loc, size in (((0, 0, -H2 - 0.14), (MOD_L, MOD_W + 0.4, 0.04)), ((0, 0, H2 + 0.14), (MOD_L, MOD_W + 0.4, 0.04)),
                  ((0, -H2 - 0.14, 0), (MOD_L, 0.04, MOD_W + 0.4))):
    _sbox(loc, size, HULL, 0, "hull")
for x0, x1 in ((-MOD_L / 2, -1.2), (1.2, MOD_L / 2)):
    _sbox(((x0 + x1) / 2, H2 + 0.14, 0), (x1 - x0, 0.04, MOD_W + 0.4), HULL, 0, "hull back")
# the cupola: six trapezoid windows and a round one on top, opening off the end of the module toward the Earth
CUP_RB, CUP_RT, CUP_H, CUP_RW = 1.0, 0.56, 0.62, 0.40
FRAME_M = B.mat("cupola frame", (0.78, 0.77, 0.73), rough=0.45)
detail(FRAME_M, 400, 0.04, (0.35, 0.55))
SHUTTER_M = B.mat("cupola shutter", (0.42, 0.43, 0.44), rough=0.4)
PANE = bpy.data.materials.new("cupola glass")
PANE.use_nodes = True
_pp = PANE.node_tree.nodes["Principled BSDF"]
_pp.inputs["Transmission Weight"].default_value = 1.0
_pp.inputs["Roughness"].default_value = 0.0
_pp.inputs["IOR"].default_value = 1.05          # thin pane: keeps the reflections, barely bends the view
_pp.inputs["Base Color"].default_value = (0.96, 0.98, 1.0, 1)


def _hexr(th, r):
    a = (th % (math.pi / 3)) - math.pi / 6
    return r * math.cos(math.pi / 6) / math.cos(a)


def _sqr(th, half):
    return half / max(abs(math.cos(th)), abs(math.sin(th)))


def _cup(p):
    return SPACE + Vector((p[0], H2 + p[1], p[2]))


def _ring(outer, inner, y_out, y_in, n=72, name="ring", m=FRAME_M, thick=0.04):
    verts, faces = [], []
    for k in range(n):
        th = 2 * math.pi * k / n
        ro, ri = outer(th), inner(th)
        verts.append(tuple(_cup((ro * math.cos(th), y_out, ro * math.sin(th)))))
        verts.append(tuple(_cup((ri * math.cos(th), y_in, ri * math.sin(th)))))
    for k in range(n):
        a, b = 2 * k, 2 * ((k + 1) % n)
        faces.append((a, b, b + 1, a + 1))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    so = o.modifiers.new("thick", "SOLIDIFY")
    so.thickness = thick
    B.obj_finish(o, m, smooth=False)
    STATION.append(o)
    return o


def _poly(pts, name, m, thick=0.0):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(_cup(p)) for p in pts], [], [tuple(range(len(pts)))])
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if thick:
        so = o.modifiers.new("thick", "SOLIDIFY")
        so.thickness = thick
    B.obj_finish(o, m, smooth=False)
    STATION.append(o)
    return o


# collar on the end wall (square wall to the hexagonal base), the six side windows, the top window
_ring(lambda th: _sqr(th, H2 + 0.05), lambda th: _hexr(th, CUP_RB), 0.0, 0.0, name="cupola collar", m=PANEL, thick=0.05)
for k in range(6):
    a0, a1 = k * math.pi / 3, (k + 1) * math.pi / 3
    corners = [(CUP_RB * math.cos(a0), 0.0, CUP_RB * math.sin(a0)), (CUP_RB * math.cos(a1), 0.0, CUP_RB * math.sin(a1)),
               (CUP_RT * math.cos(a1), CUP_H, CUP_RT * math.sin(a1)), (CUP_RT * math.cos(a0), CUP_H, CUP_RT * math.sin(a0))]
    cen = sum((Vector(c) for c in corners), Vector()) / 4
    inner = [tuple(cen + (Vector(c) - cen) * 0.74) for c in corners]
    for e in range(4):                          # the frame around this pane: four trapezoids
        _poly([corners[e], corners[(e + 1) % 4], inner[(e + 1) % 4], inner[e]], f"cupola frame {k}.{e}", FRAME_M, 0.05)
    _poly(inner, f"cupola pane {k}", PANE)
    sh = cen + (Vector(corners[0]) - cen) * 0.95 + Vector((0, -0.04, 0))   # a folded-back shutter at one corner
    _sbox((sh.x, sh.y - H2 + 0.0, sh.z), (0.10, 0.03, 0.10), SHUTTER_M, 0.01, "shutter hinge")
_ring(lambda th: _hexr(th, CUP_RT), lambda th: CUP_RW, CUP_H, CUP_H + 0.02, name="cupola top", m=FRAME_M, thick=0.05)
bpy.ops.mesh.primitive_circle_add(vertices=72, radius=CUP_RW, fill_type="NGON",
                                  location=_cup((0, CUP_H + 0.02, 0)), rotation=(math.radians(90), 0, 0))
STATION.append(B.obj_finish(bpy.context.object, PANE, smooth=False))
for k in range(6):                              # grab handles on the window frames
    a = k * math.pi / 3 + math.pi / 6
    r = (CUP_RB + CUP_RT) / 2 * 0.98
    o = B.cyl(_cup((r * math.cos(a), CUP_H / 2 - 0.05, r * math.sin(a))), 0.012, 0.22, RAIL, verts=12)
    o.rotation_euler = (0, -a, 0)
    STATION.append(o)
# laptops on arms, floating cargo, and the clutter of a lived-in module
SCREEN = B.mat("laptop screen", (0.35, 0.55, 0.85), emit=2.2)
for (lx, ly, lz, yaw) in ((-1.6, -H2 + 0.25, 0.25, 0), (1.9, -H2 + 0.25, 0.05, 0)):
    base = _sbox((lx, ly, lz), (0.34, 0.24, 0.02), KIT, 0.004, "laptop")
    scr = _sbox((lx, ly - 0.115, lz + 0.11), (0.34, 0.012, 0.22), KIT, 0.004, "laptop lid")
    glow = _sbox((lx, ly - 0.108, lz + 0.11), (0.31, 0.004, 0.19), SCREEN, 0.0, "laptop screen")
    for o in (scr, glow):
        o.rotation_euler = (math.radians(-12), 0, 0)
for k in range(10):
    x = -3.0 + 0.6 * k + 0.2 * _rnd.random()
    _sbox((x, -H2 + 0.13, -0.55 + 0.9 * _rnd.random()), (0.16 + 0.1 * _rnd.random(), 0.10, 0.10 + 0.08 * _rnd.random()),
          _rnd.choice((CLOTH, KIT, PANEL2)), 0.02, "kit")

for o in STATION:
    o.hide_render = True
STATION_LIGHTS = []
for x in (-2.0, 0.0, 2.0):
    lo = light("AREA", 0, (1.0, 0.96, 0.90), 0.8)
    lo.location = SPACE + Vector((x, -0.4, H2 - 0.15))
    look(lo, SPACE + Vector((x, -0.2, -H2)))
    STATION_LIGHTS.append(lo)


def _earth_mat():
    m = bpy.data.materials.new("earth")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n1 = nt.nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 7.0
    n1.inputs["Detail"].default_value = 14
    nt.links.new(tc.outputs["Generated"], n1.inputs["Vector"])
    land = nt.nodes.new("ShaderNodeValToRGB")
    land.color_ramp.elements[0].position, land.color_ramp.elements[1].position = 0.50, 0.53
    land.color_ramp.elements[0].color = (0.004, 0.025, 0.11, 1)
    land.color_ramp.elements[1].color = (0.09, 0.12, 0.05, 1)
    nt.links.new(n1.outputs["Fac"], land.inputs["Fac"])
    n2 = nt.nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 22.0
    n2.inputs["Detail"].default_value = 12
    nt.links.new(tc.outputs["Generated"], n2.inputs["Vector"])
    cl = nt.nodes.new("ShaderNodeValToRGB")
    cl.color_ramp.elements[0].position, cl.color_ramp.elements[1].position = 0.52, 0.68
    nt.links.new(n2.outputs["Fac"], cl.inputs["Fac"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(cl.outputs["Color"], mix.inputs["Factor"])
    nt.links.new(land.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (0.92, 0.93, 0.96, 1)
    nt.links.new(mix.outputs[2], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.55
    p.inputs["Coat Weight"].default_value = 0.2
    return m


EARTH_R = 900.0
EARTH_C = SPACE + Vector((0, 779.0, -776.0))      # seen through the cupola: the Earth fills the lower windows, its edge arcs across the top
bpy.ops.mesh.primitive_uv_sphere_add(radius=EARTH_R, location=EARTH_C, segments=256, ring_count=128)
EARTH = B.obj_finish(bpy.context.object, _earth_mat())
ATM = bpy.data.materials.new("atmosphere")
ATM.use_nodes = True
_an = ATM.node_tree
_alw = _an.nodes.new("ShaderNodeLayerWeight")
_alw.inputs["Blend"].default_value = 0.12
_aem = _an.nodes.new("ShaderNodeEmission")
_aem.inputs["Color"].default_value = (0.30, 0.55, 1.0, 1)
_aem.inputs["Strength"].default_value = 4.0
_atr = _an.nodes.new("ShaderNodeBsdfTransparent")
_amx = _an.nodes.new("ShaderNodeMixShader")
_an.links.new(_alw.outputs["Facing"], _amx.inputs["Fac"])
_an.links.new(_atr.outputs[0], _amx.inputs[1])
_an.links.new(_aem.outputs[0], _amx.inputs[2])
_aout = next(n for n in _an.nodes if n.type == "OUTPUT_MATERIAL")
_an.links.new(_amx.outputs[0], _aout.inputs["Surface"])
ATM.surface_render_method = "BLENDED"
bpy.ops.mesh.primitive_uv_sphere_add(radius=EARTH_R * 1.012, location=EARTH_C, segments=256, ring_count=128)
ATMO = B.obj_finish(bpy.context.object, ATM)
for o in (EARTH, ATMO):
    o.hide_render = True
GROW_BEFORE = B.box((0, 0, 0), (0.34, 0.006, 0.012), TEAL, 0, "height before")
GROW_AFTER = B.box((0, 0, 0), (0.34, 0.006, 0.012), BRACKET, 0, "height after")
L_GROW = B.text("+3%", (0, 0, 0), 0.14, INK)      # dark: it sits on the white cupola frame
for o in (GROW_BEFORE, GROW_AFTER, L_GROW):
    o.hide_render = True


def station(on):
    for o in STATION + [EARTH, ATMO]:
        o.hide_render = not on
    for o in STATION_LIGHTS:
        o.data.energy = 60 if on else 0

# ------------------------------------------------------------------------------------------------- the bed scene: a duvet draped over him (built once, from his sleeping pose)
DUVET_M = B.mat("duvet over you", (0.55, 0.60, 0.66), rough=0.92)
detail(DUVET_M, 500, 0.18)
SLEEP_Z = 0.62
ROOM_DUVET = [o for o in bpy.data.objects if o.name.startswith("duvet") and o.type == "MESH"]
DRAPE = []


def duvet(on):
    for o in DRAPE:
        o.hide_render = not on
    for o in ROOM_DUVET:
        o.hide_render = on



def asleep(t, grow_f):
    stand_at(B.BED_X, 0.40, H_NIGHT + LOSS * grow_f, z=SLEEP_Z, lying=True)
    pose(None)
    arms((-0.22, 0.06, 0.92), (0.22, 0.06, 0.92))
    alive(t, eyes_open=False)
    duvet(True)


def _drape():
    """A grid over the bed; each point drops onto his body or the mattress, then the heights are softened."""
    from mathutils.bvhtree import BVHTree
    asleep(0.0, 0.5)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    trees = []
    for o in you.children:
        if o.type == "MESH" and not any(k in o.name for k in ("Eye", "Teeth", "Tongue", "lash", "brow")):
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            verts = [ev.matrix_world @ v.co for v in me.vertices]
            polys = [tuple(p.vertices) for p in me.polygons]
            trees.append(BVHTree.FromPolygons(verts, polys))
            ev.to_mesh_clear()
    nx, ny = 70, 110
    x0, x1, y0, y1 = B.BED_X - 0.62, B.BED_X + 0.62, 0.22, 1.78
    top = 0.48 + 0.025
    hz = [[top] * (nx + 1) for _ in range(ny + 1)]
    floor = [[top] * (nx + 1) for _ in range(ny + 1)]
    for j in range(ny + 1):
        for i in range(nx + 1):
            x, y = x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny
            best = top
            for tr in trees:
                hit = tr.ray_cast(Vector((x, y, 2.0)), Vector((0, 0, -1)))
                if hit[0] is not None:
                    best = max(best, hit[0].z + 0.03)
            floor[j][i] = best
            edge = abs(x - B.BED_X) - 0.50
            if edge > 0:                         # past the mattress edge the duvet hangs down
                floor[j][i] = top - edge * 2.2
            hz[j][i] = floor[j][i]
    for _ in range(45):                          # soften into folds that rest on him, never through him
        nh = [row[:] for row in hz]
        for j in range(1, ny):
            for i in range(1, nx):
                avg = (hz[j - 1][i] + hz[j + 1][i] + hz[j][i - 1] + hz[j][i + 1]) / 4
                nh[j][i] = max(floor[j][i], 0.5 * hz[j][i] + 0.5 * avg)
        hz = nh
    verts, faces = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x, y = x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny
            wob = 0.002 * math.sin(i * 0.5 + j * 0.17) * math.sin(j * 0.11 + i * 0.07)
            verts.append((x, y, hz[j][i] + wob))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    me = bpy.data.meshes.new("duvet drape")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("duvet drape", me)
    bpy.context.collection.objects.link(o)
    sol = o.modifiers.new("thick", "SOLIDIFY")
    sol.thickness = 0.03
    sol.offset = 1.0
    o.modifiers.new("soft", "SUBSURF").render_levels = 1
    B.obj_finish(o, DUVET_M)
    return [o]


DRAPE = _drape()


# ------------------------------------------------------------------------------------------------- camera
CAM_DATA = bpy.data.cameras.new("cam")
CAM = bpy.data.objects.new("cam", CAM_DATA)
bpy.context.collection.objects.link(CAM)
S.camera = CAM
CAM_DATA.sensor_fit = "VERTICAL"
CAM_DATA.sensor_height = 36


CAM_TARGET = [None]


def camera(loc, target, lens, focus=None, fstop=4.0):
    CAM_TARGET[0] = Vector(target)
    CAM.location = Vector(loc)
    look(CAM, target)
    CAM_DATA.lens = lens
    CAM_DATA.clip_start = 0.005
    CAM_DATA.clip_end = 3000
    CAM_DATA.dof.use_dof = focus is not None
    if focus is not None:
        CAM_DATA.dof.focus_distance = focus
        CAM_DATA.dof.aperture_fstop = fstop


HANDHELD = [1.0]


def handheld(t, amount):
    """A calm operator's hands: slow, uneven drift of a few hundredths of a degree, never a shake."""
    if amount <= 0:
        return
    rx = 0.0011 * math.sin(1.31 * t + 0.4) + 0.0006 * math.sin(2.87 * t + 1.9) + 0.00025 * math.sin(5.3 * t + 0.2)
    rz = 0.0013 * math.sin(1.07 * t + 2.2) + 0.0005 * math.sin(3.41 * t + 0.7) + 0.0002 * math.sin(6.7 * t + 1.3)
    ry = 0.0005 * math.sin(0.83 * t + 0.9)
    CAM.rotation_euler = (Matrix.Rotation(rz * amount, 4, "Z") @ CAM.rotation_euler.to_matrix().to_4x4()
                          @ Matrix.Rotation(rx * amount, 4, "X") @ Matrix.Rotation(ry * amount, 4, "Z")).to_euler()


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
STAND = (MX - 0.12, 2.335)         # a step off the casing trim: the adult back and shoulders clear it
ASIDE = (STAND[0] - 0.55, STAND[1] - 0.15)
LBL = 0.0125
L_WAKE.data.body = "6:30 AM"
L_HOUR.data.body = "7:30 AM"
L_MID.data.body = "10:00 AM"
L_BED.data.body = "10:30 PM"
L_RUN.data.body = "AFTER RUN"
L_DAY.data.body = "NORMAL DAY"
L_NOW = label("3:40 PM", LBL)
LABELS.append(L_NOW)
for _o in (L_WAKE, L_HOUR, L_MID, L_RUN, L_DAY, L_BED):
    _o.data.size = LBL
L_19.data.size = 0.017
L_STUDY.data.size = 0.0095
L_NOT.data.size = 0.03
LX = MX - 0.040        # labels end here (right-aligned), on the wall left of the marks
BRX = MX - 0.034
TX = MX - 0.036
ZC = H_MORNING - 0.004
CLOSE_C = Vector((MX - 0.040, POST_FRONT, ZC))


def close(t, t0, t1, dx=0.0, push=0.05):
    """The doorframe close-up: lines, labels and tape fill the frame; a slow push so the picture is never still."""
    a = (CLOSE_C + Vector((dx, -0.44, 0.004)), CLOSE_C + Vector((dx * 0.3, 0, 0)), 58)
    b = (CLOSE_C + Vector((dx * 0.6, -0.44 + push, 0.0)), CLOSE_C + Vector((dx * 0.2, 0, 0)), 58)
    drift(t, t0, t1, a, b, focus_pt=CLOSE_C, fstop=8)
    HANDHELD[0] = 0.35


def tag(o, z, where, alpha, x=None):
    """A pencil label beside a line: 'above' it, 'below' it, or level with it ('mid')."""
    base = {"above": z + 0.004, "below": z - 0.017, "mid": z - 0.005}[where]
    put(o, LX if x is None else x, base, alpha)


def hide_all():
    outfit("home")
    shirt_free_of_thighs(False)
    loose_sleeves(1.0)
    for o in MARKS + LABELS + [BR, GUIDE, GROW_BEFORE, GROW_AFTER, L_GROW, LEVEL]:
        o.hide_render = True
    tape(0, 0, 0)
    show_props(False, False)
    show_spine(False)
    station(False)
    drops(0, None)
    duvet(False)
    for o in MAC.values():
        o.hide_render = False
    MLIGHT.data.energy = MFILL.data.energy = 0
    SPACE_FAC.default_value = 0
    all_room_lights(True)
    for k in ik.values():
        k[0].influence = 0.0
        k[0].use_tail, k[0].chain_count, k[0].pole_angle, k[0].use_rotation = True, 3, 0.0, False
    for pair in track.values():
        for dt, _ in pair:
            dt.influence = 0.0
    grip(-1, 0)
    grip(1, 0)
    emitting(DISC, 1.5)
    emitting(ORANGE, 2.5)
    emitting(TEAL, 2.5)
    human.morph(you, "look_up", 0)
    squeeze(0)
    HANDHELD[0] = 1.0
    you.hide_render = False
    for o in you.children:
        o.hide_render = False
    outfit("home")   # after the unhide above, or the running shorts show over his jeans


def bracket(z_top, length, grow):
    BR.hide_render = grow < 0.02
    BR.scale.z = max(length * grow, 0.0001)
    BR.location = (BRX, POST_FRONT - 0.003, z_top - length * grow / 2)


def nobody():
    you.hide_render = True
    for o in you.children:
        o.hide_render = True


def idle(t, x, y, h, heading=0.0):
    stand_at(x, y, h, heading=heading)
    pose("idle_breathe", t)
    alive(t)


WIDE_A = ((1.25, 0.72, 1.72), (-0.45, 2.46, 1.55), 24)
WIDE_B = ((1.08, 0.95, 1.72), (-0.40, 2.46, 1.58), 25)


def wide_window(t, t0=None, t1=None, span=None):
    """The window on the left, the doorframe and him on the right: one slow move across morning, day and night."""
    f = lin(t, *(span or (SENT[2][0] - 0.1, W("little") - 0.1)))
    loc, tgt, lens = lerp(WIDE_A[0], WIDE_B[0], f), lerp(WIDE_A[1], WIDE_B[1], f), lerp(WIDE_A[2], WIDE_B[2], f)
    camera(loc, tgt, lens, focus=(Vector(loc) - Vector((STAND[0], STAND[1], 1.6))).length, fstop=4.0)
    HANDHELD[0] = 0.6


# ------------------------------------------------------------------------------------------------- shots, each placed on the narration
def s_hook(t, t0, t1):
    """0: 'Right now, you're shorter than you were this morning.'  Frame 1 is the news itself: close on the top of his
    head, this morning's glowing line carried over his hair, a clear gap between them. The camera then pulls back
    (start: the gap; end: his face and the 3:40 PM clock; reason: first what changed, then who and when)."""
    daylight(1.0, noon=0.9)
    clock(15, 40)
    h = H_MORNING - 0.85 * LOSS
    idle(t + 2, *STAND, h)
    arms(None, None)
    human.morph(you, "look_up", 0.55 * ramp(t, t0 + 0.9, t0 + 1.7))
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    emitting(TEAL, 2.5 + 2.0 * (0.5 + 0.5 * math.sin(t * 5.0)) * (1 - ramp(t, 1.2, 2.0)))
    # the morning level over his head: from behind his crown to the casing, at his head's depth
    x0, x1 = STAND[0] - 0.13, MX - 0.035
    LEVEL.hide_render = False
    LEVEL.scale.x = (x1 - x0) / 0.30
    LEVEL.location = ((x0 + x1) / 2, STAND[1] - 0.05, crown(H_MORNING))
    put(L_WAKE, MX + 0.029, crown(H_MORNING) + 0.004, 1.0)
    gap = Vector((STAND[0] + 0.02, STAND[1] - 0.05, crown(H_MORNING) - 0.012))
    c = Vector((MX - 0.08, POST_FRONT - 0.07, crown(H_MORNING) - 0.085))
    tight = (gap + Vector((0.09, -0.42, 0.035)), gap + Vector((0.01, 0, -0.004)), 50)
    wide = (c + Vector((0.30, -0.98, 0.10)), c + Vector((0.01, 0, 0.02)), 44)    # whole head, the line and the whole clock
    f = smooth(ramp(t, t0 + 0.35, t1 - 0.15))
    loc, tgt, lens = lerp(tight[0], wide[0], f), lerp(tight[1], wide[1], f), lerp(tight[2], wide[2], f)
    camera(loc, tgt, lens, focus=(Vector(loc) - lerp(gap, c + Vector((-0.03, 0.03, 0.03)), f)).length, fstop=3.2)
    HANDHELD[0] = 0.5


def s_wake_head(t, t0, t1):
    """1a: 'You lose most of today's height ...'  just up: sunrise in the window, the clock beside the door."""
    daylight(1.0)
    clock_between(t, t0, SENT[1][1], (6, 30), (7, 30))
    idle(t, *STAND, H_MORNING - FIRST_HOUR * ramp(t, t0 + 0.3, SENT[1][1]))
    arms(None, None)
    drift(t, t0, t1, ((0.46, 1.58, 1.775), (0.05, 2.42, 1.75), 52), ((0.50, 1.50, 1.775), (0.05, 2.42, 1.74), 50),
          focus_pt=(STAND[0], STAND[1], 1.70), fstop=2.8)


def s_wake_clock(t, t0, t1):
    """1b: '... within an hour of waking.'  the clock races while he settles lower."""
    daylight(1.0)
    clock_between(t, SENT[1][0], SENT[1][1], (6, 30), (7, 30))
    idle(t, *STAND, H_MORNING - FIRST_HOUR * ramp(t, SENT[1][0] + 0.3, SENT[1][1]))
    arms(None, None)
    drift(t, t0, t1, ((0.55, 1.20, 1.86), (-0.02, 2.45, 1.86), 40), ((0.50, 1.32, 1.84), (-0.02, 2.45, 1.84), 42),
          focus_pt=(MX - 0.2, 2.45, 1.95), fstop=3.5)


def s_measure_morning(t, t0, t1):
    """2: 'Mark your height on the doorframe at sunrise.'  sun just up in the window; book, pencil, line."""
    daylight(1.0)
    clock(6, 30)
    idle(t, *STAND, H_MORNING)
    measure(t, t0 + 0.25, H_MORNING, M_MORN)
    wide_window(t)


def s_timelapse(t, t0, t1):
    """3: 'Then again at bedtime.'  the day goes by in the window; the morning line waits on the frame."""
    f = ramp(t, t0 + 0.05, t1 - 0.05)
    d = 1 - smooth(max(0.0, (f - 0.55) / 0.45))
    noon = math.sin(math.pi * min(f / 0.8, 1.0))
    daylight(d, noon=noon)
    clock_between(t, t0 + 0.05, t1 - 0.05, (6, 30), (22, 30))
    nobody()
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    wide_window(t)


def s_bedtime(t, t0, t1):
    """4a: 'The night mark ...'  dark window, the moon; the same book and pencil, a lower line."""
    daylight(0)
    clock(22, 30)
    idle(t, *STAND, H_NIGHT)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    measure(t, t0 + 0.05, H_NIGHT, M_NIGHT)
    wide_window(t)


def s_bedtime_close(t, t0, t1):
    """4b: '... sits a little lower.'  the two lines, labelled with their times."""
    daylight(0)
    clock(22, 30)
    idle(t, *ASIDE, H_NIGHT)
    marks_night()
    tag(L_WAKE, crown(H_MORNING), "above", ramp(t, t0 + 0.1, t0 + 0.4))
    tag(L_BED, crown(H_NIGHT), "below", ramp(t, W("lower") - 0.3, W("lower")))
    close(t, t0, t1)


def marks_night():
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_NIGHT, crown(H_NIGHT), 1.0)


def s_study(t, t0, t1):
    """5a: 'A 1985 study put the gap ...'  the bracket grows between the lines."""
    daylight(0)
    clock(22, 30)
    idle(t, *ASIDE, H_NIGHT)
    marks_night()
    bracket(crown(H_MORNING), LOSS, ramp(t, t0 + 0.2, t0 + 1.2))
    put(L_STUDY, LX, ZC - 0.018, ramp(t, W("1985") - 0.1, W("1985") + 0.15))
    close(t, t0, t1, dx=0.01)


def s_19mm(t, t0, t1):
    """5b: '... at about 19 millimeters.'  the count lands on 19 as he says it."""
    daylight(0)
    clock(22, 30)
    idle(t, *ASIDE, H_NIGHT)
    marks_night()
    bracket(crown(H_MORNING), LOSS, 1.0)
    n = int(round(19 * ramp(t, t0, W("19") + 0.15)))
    L_19.data.body = f"{n} mm"
    put(L_19, LX, ZC - 0.008, 1.0)
    put(L_STUDY, LX, ZC - 0.022, 1.0)
    a = (CLOSE_C + Vector((0.02, -0.40, 0.01)), CLOSE_C + Vector((-0.012, 0, 0)), 58)
    b = (CLOSE_C + Vector((0.01, -0.34, 0.0)), CLOSE_C + Vector((-0.012, 0, 0)), 58)
    drift(t, t0, t1, a, b, focus_pt=CLOSE_C, fstop=8)
    HANDHELD[0] = 0.35


_PINCH = {}


def pinch(t, alpha, x_tip):
    """'Pinch your fingers that far apart.'  his right hand comes in from the doorway: index fingertip on this morning's
    line, thumb tip on tonight's, 19 mm apart, the back of the hand to us (index on top, thumb below, like a real
    hand turned sideways). Solved, not guessed: the wrist and the thumb are walked until both tips land."""
    from mathutils import Quaternion
    stand_at(MX + 0.40, STAND[1] - 0.14, H_NIGHT)
    pose("idle_breathe", t)
    alive(t)
    bpy.context.view_layer.update()
    for f in ("middle", "ring", "pinky"):                  # the other fingers fold away
        for k, a in (("01", 62), ("02", 80), ("03", 50)):
            pb = you.pose.bones[f"{f}_{k}_r"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(a), 0, 0)
    top = Vector((x_tip, POST_FRONT - 0.014, crown(H_MORNING)))
    bot = Vector((x_tip, POST_FRONT - 0.014, crown(H_NIGHT)))
    mw = you.matrix_world
    c, tgt, pole = ik["hand_r"]
    c.influence, c.use_rotation, c.orient_weight = 1.0, True, 1.0
    # wanted hand frame: bone axis pointing left and a little up, back of the hand to the camera (palm to the wall)
    bones = you.data.bones
    ml = bones["hand_r"].matrix_local
    yax = (ml.to_3x3() @ Vector((0, 1, 0))).normalized()
    across = (bones["index_01_r"].head_local - bones["pinky_01_r"].head_local).normalized()
    palm = yax.cross(across).normalized()                  # one of the two palm normals in rest space
    rest_q = (mw.to_quaternion() @ ml.to_quaternion())
    want_y = Vector((-1.0, 0.0, 0.30)).normalized()
    want_palm = Vector((0.0, -1.0, 0.0))                 # palm to us: the folded fingers curl toward the camera, not into the wall
    rest_y_w = (mw.to_3x3().normalized() @ yax).normalized()
    rest_p_w = (mw.to_3x3().normalized() @ palm).normalized()
    q1 = rest_y_w.rotation_difference(want_y)
    p1 = q1 @ rest_p_w
    p1 = (p1 - want_y * p1.dot(want_y)).normalized()
    wp = (want_palm - want_y * want_palm.dot(want_y)).normalized()
    ang = math.atan2(p1.cross(wp).dot(want_y), p1.dot(wp))
    q = Quaternion(want_y, ang) @ q1
    tgt.rotation_mode = "QUATERNION"
    tgt.rotation_quaternion = q @ rest_q
    pole.location = mw @ (Vector((-0.2, -0.9, 0.9)) / K)
    tgt.location = (top + bot) / 2 + Vector((0.13, -0.02, -0.03))
    def fingers(ix, tx, tz):
        for k, f in (("01", 1.0), ("02", 1.2), ("03", 0.8)):
            pb = you.pose.bones[f"index_{k}_r"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(ix * f), 0, 0)
        for k, e in (("01", (tx, 0, tz)), ("02", (10, 0, 0)), ("03", (8, 0, 0))):
            pb = you.pose.bones[f"thumb_{k}_r"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = tuple(math.radians(v) for v in e)

    def tips():
        bpy.context.view_layer.update()
        ye = you.evaluated_get(bpy.context.evaluated_depsgraph_get())     # the solved pose, not the rest pose
        return ye.matrix_world @ ye.pose.bones["index_03_r"].tail, ye.matrix_world @ ye.pose.bones["thumb_03_r"].tail

    if "best" not in _PINCH:      # the gap depends only on the finger angles: search once, keep the answer
        best = None
        for ix in (8, 20, 32, 44):
            for tx in range(-10, 75, 10):
                for tz in range(-20, 65, 10):
                    fingers(ix, tx, tz)
                    it, th = tips()
                    if it.z <= th.z + 0.008:               # index above the thumb, like a real sideways pinch
                        continue
                    err = abs((it - th).length - 0.019) + 0.0004 * ix / 10
                    if best is None or err < best[0]:
                        best = (err, ix, tx, tz)
        _PINCH["best"] = best[1:]
        print("pinch fingers", best, flush=True)
    fingers(*_PINCH["best"])
    for _ in range(4):
        it, th = tips()
        tgt.location += (top + bot) / 2 - (it + th) / 2
    # the folded fingers curl toward the wall: pull the whole hand back until every knuckle clears the casing
    for _ in range(3):
        bpy.context.view_layer.update()
        ye = you.evaluated_get(bpy.context.evaluated_depsgraph_get())
        deep = max((ye.matrix_world @ getattr(ye.pose.bones[f"{f}_{k}_r"], e)).y
                   for f in ("middle", "ring", "pinky", "index", "thumb") for k in ("01", "02", "03") for e in ("head", "tail"))
        over = deep + 0.016 - POST_FRONT                    # finger radius plus a hair of air
        if over <= 0:
            break
        tgt.location.y -= over
    bpy.context.view_layer.update()
    # the hand slides in from the right as alpha goes 0 -> 1
    tgt.location += Vector((0.25 * (1 - smooth(alpha)), 0, -0.10 * (1 - smooth(alpha))))


def s_tape(t, t0, t1):
    """6: 'Pinch your fingers that far apart.'  his hand comes in and pinches the gap between the two lines, the tape
    beside it says 19 mm (start: the two lines; end: fingers spanning them; reason: the viewer copies the pinch)."""
    daylight(0)
    clock(22, 30)
    marks_night()
    slide = ramp(t, t0, t0 + 0.6)
    tape(TX, crown(H_MORNING) + 0.08 * (1 - slide), slide)
    L_19.data.body = "19 mm"
    put(L_19, LX - 0.004, ZC - 0.008, ramp(t, t0 + 0.7, t0 + 0.9))
    pinch(t, ramp(t, W("fingers") - 0.25, W("fingers") + 0.35), MX + 0.004)
    close(t, t0, t1, dx=0.004, push=0.08)


def s_daytakes(t, t0, t1):
    """7: 'That's what the day takes.'  him, at night, the two lines behind him, the dark window."""
    daylight(0)
    clock(22, 30)
    idle(t, *ASIDE, H_NIGHT, heading=math.radians(25))
    arms(None, None)
    marks_night()
    drift(t, t0, t1, ((0.40, 0.95, 1.62), (-0.28, 2.35, 1.66), 30), ((0.34, 1.05, 1.64), (-0.26, 2.35, 1.68), 31),
          focus_pt=(ASIDE[0], ASIDE[1], 1.65), fstop=2.8)


def s_firsthour(t, t0, t1):
    """8: 'And over half of it goes in that first hour.'"""
    daylight(0)
    clock(22, 30)
    idle(t, *ASIDE, H_NIGHT)
    marks_night()
    g = ramp(t, W("half") - 0.1, W("half") + 0.4)
    show_mark(M_HOUR, crown(H_MORNING - FIRST_HOUR), g)
    bracket(crown(H_MORNING), FIRST_HOUR, g)
    tag(L_WAKE, crown(H_MORNING), "above", 1.0)
    tag(L_HOUR, crown(H_MORNING - FIRST_HOUR), "mid", ramp(t, W("first") - 0.2, W("first") + 0.1))
    tag(L_BED, crown(H_NIGHT), "below", 1.0)
    close(t, t0, t1, dx=0.0)


def s_midmorning_room(t, t0, t1):
    """9a: 'So a check at waking ...'  10 AM, full daylight in the window, the book and pencil again."""
    daylight(1.0, noon=1.0)
    clock(10, 0)
    idle(t, *STAND, H_MIDMORNING)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    measure(t, t0 + 0.05, H_MIDMORNING, M_MID)
    wide_window(t, span=(t0, t1 + 4.0))


def s_midmorning_marks(t, t0, t1):
    """9b: '... and one mid-morning won't match.'"""
    daylight(1.0, noon=1.0)
    clock(10, 0)
    idle(t, *ASIDE, H_MIDMORNING)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_MID, crown(H_MIDMORNING), 1.0)
    tag(L_WAKE, crown(H_MORNING), "above", 1.0)
    tag(L_MID, crown(H_MIDMORNING), "below", ramp(t, t0, t0 + 0.3))
    put(L_NOT, LX - 0.004, crown(H_MORNING) - 0.019, ramp(t, W("won't") - 0.15, W("won't") + 0.1))
    close(t, t0, t1, dx=-0.005)


def _dark_set():
    MLIGHT.data.energy, MFILL.data.energy = 220, 60
    all_room_lights(False)
    nobody()


def s_spine(t, t0, t1):
    """10: 'The reason is the discs between the bones of your spine.'  the real spine on its own, the discs light."""
    daylight(1.0)
    _dark_set()
    for o in MAC.values():
        o.hide_render = True
    show_spine(True)
    pulse = ramp(t, W("discs") - 0.1, W("discs") + 0.3) * (1 - 0.5 * ramp(t, W("bones") - 0.1, W("bones") + 0.4))
    emitting(DISC, 1.5 + 7.0 * pulse)
    f = lin(t, t0, t1)
    a = math.radians(lerp(-25, 20, f))
    c = SPINE_C + Vector((0, 0, lerp(0.35, -0.25, smooth(f))))
    r = lerp(2.4, 1.6, f)
    camera(c + Vector((math.sin(a) * r, -math.cos(a) * r, 0.12)), c, 50, focus=r, fstop=4.0)
    HANDHELD[0] = 0.5


def _macro_cam(t, t0, t1, a0, a1, r0, r1, z=0.18):
    _dark_set()
    f = lin(t, t0, t1)
    a = math.radians(lerp(a0, a1, f))
    r = lerp(r0, r1, f)
    camera(MACRO + Vector((math.sin(a) * r, -math.cos(a) * r, z)), MACRO, 45, focus=r, fstop=5.6)
    HANDHELD[0] = 0.5


def s_sponge(t, t0, t1):
    """11: 'Picture wet sponges.'"""
    daylight(1.0)
    drops(t, "out", 0.35)
    _macro_cam(t, t0, t1, -35, -10, 3.0, 2.5, z=0.45)


def s_squeeze(t, t0, t1):
    """12: 'Standing up squeezes them, and water seeps out.'"""
    daylight(1.0)
    f = ramp(t, W("squeezes") - 0.1, W("squeezes") + 1.0)
    squeeze(f)
    GUIDE.hide_render = True             # a thin line across the bone read as a glitch
    GUIDE.location = MACRO + Vector((0, -0.42, DISC_TOP - MACRO.z))
    drops(t, "out" if t > W("water") - 0.2 else None)
    _macro_cam(t, t0, t1, -10, 8, 2.2, 2.0, z=0.10)


def s_lie_down(t, t0, t1):
    """13a: 'Lying down at night, ...'  asleep under the duvet, the moon in the window."""
    daylight(0)
    clock(23, 40)
    asleep(t, 0.2)
    drift(t, t0, t1, ((B.BED_X + 0.95, 0.60, 1.55), (B.BED_X, 1.55, 0.70), 30),
          ((B.BED_X + 0.85, 0.75, 1.50), (B.BED_X, 1.65, 0.70), 32), focus_pt=(B.BED_X, 1.9, 0.70), fstop=2.8)


def s_soak(t, t0, t1):
    """13b: '... they soak it back up.'  the disc fills again, the water comes back in; cool night light."""
    daylight(0)
    f = 1 - ramp(t, t0 + 0.2, t1)
    squeeze(f)
    drops(t, "in")
    _macro_cam(t, t0, t1, 12, 30, 2.1, 2.3, z=0.12)
    MLIGHT.data.energy, MFILL.data.energy = 120, 110


def s_run_side(t, t0, t1):
    """14a: 'Volunteers were measured before and after ...'  tracking beside the runner, long lens."""
    daylight(1.0, noon=0.4)
    all_room_lights(False)
    SUN.rotation_euler = (math.radians(-58), 0, math.radians(140))
    x = -10.0 + 2.9 * (t - t0)
    stand_at(x, RUNY, H_MORNING, heading=math.radians(90))
    pose("run", t)
    alive(t)
    arms(None, None)
    outfit("run")
    loose_sleeves(0.35)
    grip(-1, 0.55)                       # loose fists, like a runner, not open flapping palms
    grip(1, 0.55)
    camera((x - 0.5, RUNY + 4.6, 1.15), (x + 0.25, RUNY, 1.05), 75, focus=4.65, fstop=1.6)
    HANDHELD[0] = 1.6


def s_run_front(t, t0, t1):
    """14b: '... a 25 kilometer run.'  low and in front, long lens, the 25 KM sign passes."""
    daylight(1.0, noon=0.4)
    all_room_lights(False)
    SUN.rotation_euler = (math.radians(-58), 0, math.radians(140))
    x = 3.0 - 2.9 * (W("kilometer") + 0.6 - t)
    stand_at(x, RUNY - 0.4, H_MORNING, heading=math.radians(90))
    pose("run", t)
    alive(t)
    arms(None, None)
    outfit("run")
    loose_sleeves(0.35)
    grip(-1, 0.55)                       # loose fists, like a runner, not open flapping palms
    grip(1, 0.55)
    camera((x + 7.5, RUNY + 0.9, 0.55), (x, RUNY - 0.4, 1.05), 85, focus=7.6, fstop=2.0)
    HANDHELD[0] = 1.4


def s_run_marks(t, t0, t1):
    """15: 'Just being up and about mattered more than the run.'"""
    daylight(0.3)
    clock(21, 0)
    idle(t, *ASIDE, H_NIGHT)
    show_mark(M_MORN, crown(H_MORNING), 1.0)
    show_mark(M_RUN, crown(H_RUN), ramp(t, t0 + 0.2, t0 + 0.7))
    show_mark(M_DAY, crown(H_NIGHT), ramp(t, W("mattered") - 0.2, W("mattered") + 0.3))
    tag(L_WAKE, crown(H_MORNING), "above", 1.0)
    tag(L_RUN, crown(H_RUN), "mid", ramp(t, t0 + 0.6, t0 + 0.9))
    tag(L_DAY, crown(H_NIGHT), "below", ramp(t, W("mattered"), W("mattered") + 0.3))
    emitting(ORANGE, 2.5 + 2.5 * ramp(t, W("mattered"), W("mattered") + 0.4))
    close(t, t0, t1, dx=0.005)


def _space(t):
    daylight(0)
    all_room_lights(False)
    B.MOON_OBJ.hide_render = True
    SUN_DISC.hide_render = True
    SPACE_FAC.default_value = 1.0
    station(True)
    SUN.data.energy = 6.0
    SUN.data.color = (1.0, 0.97, 0.93)
    SUN.data.angle = math.radians(0.6)
    SUN.rotation_euler = Vector((-0.55, -0.35, -0.55)).to_track_quat("-Z", "Y").to_euler()   # from the right, beyond the Earth
    for k, o in enumerate(STATION_LIGHTS):
        o.data.energy = 35
        o.data.color = (1.0, 0.93, 0.84)
    # the pencil from the bedroom drifts past him, turning slowly: the surest sign there is no "down"
    show_props(False, True)
    PENCIL.location = SPACE + Vector((-0.42 + 0.035 * t, 0.05, 0.62 + 0.02 * math.sin(t * 0.8)))
    PENCIL.rotation_quaternion = (Quaternion((0.3, 0.2, 1.0), t * 0.55) @ Quaternion((1, 0, 0), 1.2))


def _float(t, h, dz=0.0):
    """Weightless: the relaxed 'neutral body' posture (arms drifting up in front, hips and knees bent), slowly
    turning and bobbing, never a standing pose lifted off the floor."""
    z = SPACE.z - 0.78 + dz + 0.035 * math.sin(t * 0.55)
    stand_at(SPACE.x + 0.10, SPACE.y + 0.15, h, heading=math.radians(-10 + 6 * math.sin(t * 0.21)), z=z)
    you.rotation_euler.x = math.radians(-14 + 4 * math.sin(t * 0.33))       # leaning back a little, as people float
    you.rotation_euler.y = math.radians(5 * math.sin(t * 0.27 + 1))
    pose(None)
    sw = lambda k, ph: k * math.sin(t * 0.5 + ph)
    for nm, deg in (("thigh_l", -42 + sw(4, 0.0)), ("thigh_r", -36 + sw(4, 1.3)), ("calf_l", 58 + sw(5, 0.4)),
                    ("calf_r", 50 + sw(5, 2.0)), ("spine_01", 7), ("spine_02", 5), ("neck_01", 6 + sw(2, 0.7)),
                    ("foot_l", 22), ("foot_r", 18)):
        pb = you.pose.bones[nm]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(deg), 0, 0)
    # the rig rests with its legs splayed; draw the knees in to about hip width, feet a little closer
    you.pose.bones["thigh_l"].rotation_euler.z = math.radians(12)
    you.pose.bones["thigh_r"].rotation_euler.z = math.radians(-12)
    arms(None, None)
    # angles solved against joint positions: elbows forward of the shoulders and below them, hands drifting at chest height
    for nm, rot in (("upperarm_l", (40 + sw(4, 0.3), 0, -10)), ("upperarm_r", (36 + sw(4, 1.6), 0, 12)),
                    ("lowerarm_l", (30 + sw(5, 0.9), 0, 0)), ("lowerarm_r", (36 + sw(5, 2.4), 0, 0)),
                    ("hand_l", (10, 0, 0)), ("hand_r", (12, 0, 0))):
        pb = you.pose.bones[nm]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = tuple(math.radians(a) for a in rot)
    grip(-1, 0.30)
    grip(1, 0.35)
    alive(t)


def s_space(t, t0, t1):
    """16: 'Astronauts get it worse: ...'  floating in the cupola, the Earth filling the windows behind him."""
    _space(t)
    outfit("space")
    shirt_free_of_thighs(True)
    loose_sleeves(0.35)
    _float(t, H_MORNING)
    drift(t, t0, t1, (SPACE + Vector((0.50, -0.90, 0.45)), SPACE + Vector((0.02, 0.9, -0.02)), 19),   # start inside the module: at -1.00 the lens sat in the wall (black)
          (SPACE + Vector((0.40, -0.88, 0.42)), SPACE + Vector((0.03, 0.9, 0.0)), 20),
          focus_pt=SPACE + Vector((0.10, 0.15, 0.35)), fstop=4.0)
    HANDHELD[0] = 0.7


def s_space_grow(t, t0, t1):
    """17: '... with no gravity squeezing their spines, they can grow about 3 percent taller in space.'"""
    _space(t)
    outfit("space")
    shirt_free_of_thighs(True)
    loose_sleeves(0.35)
    g = ramp(t, W("grow") - 0.2, W("percent") + 0.3)
    h = H_MORNING * (1 + 0.03 * g)
    _float(t, h, dz=-0.30)    # drifted lower, clear of the ceiling, so the bars and the cupola read
    bpy.context.view_layer.update()
    head = you.matrix_world @ you.pose.bones["head"].tail
    head0 = head - Vector((0, 0, H_MORNING * 0.03 * g * 0.92))
    side = Vector((head.x + 0.26, head.y - 0.10, 0))
    GROW_BEFORE.hide_render = t < W("grow") - 0.3
    GROW_BEFORE.location = (side.x, side.y, head0.z + 0.06)
    GROW_AFTER.hide_render = g < 0.02
    GROW_AFTER.location = (side.x, side.y - 0.01, head.z + 0.06)
    L_GROW.hide_render = t < W("percent") - 0.3
    L_GROW.location = (side.x, side.y - 0.02, head.z + 0.14)
    L_GROW.rotation_euler = (math.radians(90), 0, 0)
    c = head + Vector((0.12, 0.05, -0.04))       # between his face and the bars, so the label, bars and face all sit in frame
    cy = (SPACE.y - 0.92) - c.y                 # stay inside the module (its front wall is 1.1 m from the centre line)
    drift(t, t0, t1, (c + Vector((0.24, cy, -0.10)), c - Vector((0, 0, 0.10)), 21), (c + Vector((0.20, cy + 0.10, -0.09)), c - Vector((0, 0, 0.08)), 22),
          focus_pt=head, fstop=3.2)
    HANDHELD[0] = 0.7


def s_sleep(t, t0, t1):
    """18: 'So tonight, while you sleep, you'll quietly grow back.'  then the sun comes up in the window."""
    d = ramp(t, END - 1.6, END - 0.2)
    daylight(d)
    clock_between(t, END - 1.6, END - 0.2, (23, 40), (30, 30))
    asleep(t, ramp(t, t0 + 0.5, t1 - 1.0))
    loc, tgt, lens = cam_path(t, t0, END, ((B.BED_X + 0.6, 0.9, 1.35), (B.BED_X, 1.9, 0.65), 32),
                              ((0.6, -0.8, 1.6), (-0.6, 2.4, 1.3), 26))
    camera(loc, tgt, lens, focus=(Vector(loc) - Vector((B.BED_X, 1.9, 0.7))).length, fstop=4.0)



def s_grow_back(t, t0, t1):
    """18b: '... you'll quietly grow back.'  the promise, shown: the disc soaks its water back up and rises to full
    height, the bones above lift with it (start: squeezed; end: full; reason: this is what happens tonight)."""
    daylight(0)
    f = 1 - smooth(ramp(t, t0 + 0.1, W("back") + 0.6))
    squeeze(f)
    drops(t, "in")
    emitting(DISC, 1.5 + 4.0 * ramp(t, W("grow") - 0.1, W("grow") + 0.3) * (1 - ramp(t, W("back") + 0.4, W("back") + 1.0)))
    _macro_cam(t, t0, t1, 22, 34, 2.35, 2.05, z=0.12)
    MLIGHT.data.energy, MFILL.data.energy = 120, 110

SHOTS = [
    (0.0, s_hook),
    (SENT[1][0] - 0.1, s_wake_head),
    (W("within") - 0.05, s_wake_clock),
    (SENT[2][0] - 0.1, s_measure_morning),
    (SENT[3][0] - 0.05, s_timelapse),
    (SENT[4][0] - 0.05, s_bedtime),
    (W("little") - 0.1, s_bedtime_close),
    (SENT[5][0] - 0.15, s_study),
    (W("gap") - 0.05, s_19mm),
    (SENT[6][0] - 0.1, s_tape),
    (SENT[7][0] - 0.1, s_daytakes),
    (SENT[8][0] - 0.1, s_firsthour),
    (SENT[9][0] - 0.15, s_midmorning_room),
    (W("mid-morning") - 0.05, s_midmorning_marks),
    (SENT[10][0] - 0.1, s_spine),
    (SENT[11][0] - 0.05, s_sponge),
    (SENT[12][0] - 0.05, s_squeeze),
    (SENT[13][0] - 0.15, s_lie_down),
    (W("they", 0) - 0.05, s_soak),
    (SENT[14][0] - 0.1, s_run_side),
    (W("after") - 0.1, s_run_front),
    (SENT[15][0] - 0.1, s_run_marks),
    (SENT[16][0] - 0.15, s_space),
    (SENT[17][0] - 0.02, s_space_grow),
    (SENT[18][0] - 0.2, s_sleep),
    (W("you'll") + 0.2, s_grow_back),
]
SHOTS = [(max(0.0, a), f) for a, f in SHOTS]
CUTS = [a for a, _ in SHOTS[1:]]


# Reactions on the face, placed on the narration: (start, end, brow up, smile)
FACE_BEATS = [
    (0.55, 2.6, 0.65, 0.0),                       # "you're shorter than you were this morning": that's news
    (W("lower") - 0.3, W("lower") + 1.6, 0.7, 0.1),   # the night mark really is lower
    (W("pinch") + 0.3, SENT[8][0] - 0.2, 0.2, 0.35),  # fingers 19 mm apart: a small, amused look
    (W("grow") - 0.3, SENT[18][0] - 0.3, 0.45, 0.7),   # "grow about 3 percent taller in space"
    (W("grow", 1) - 0.2, END, 0.0, 0.4),          # asleep and growing back: content
]


_HANG = set()


def hang_reset():
    """Undo last frame's outward aim before the next shot poses the arms (a shot sets its own aim each frame)."""
    for sd in list(_HANG):
        for dt, _ in track[sd]:
            dt.influence = 0.0
    _HANG.clear()


def hang_clear():
    """An arm hanging from the idle clip was posed for a slimmer body: the hand sat inside the thigh. Point the upper
    arm and forearm a little outward (exact aim, no solver) so the hand hangs beside the leg, touching at most."""
    if abs(you.rotation_euler.x) > 0.5 or you.hide_render:
        return
    bpy.context.view_layer.update()
    mw = you.matrix_world
    inv = mw.inverted()
    for sd, side in (("l", 1), ("r", -1)):
        if ik["hand_" + sd][0].influence > 0 or any(dt.influence > 0 for dt, _ in track[sd]):
            continue
        pb = you.pose.bones
        el = inv @ (mw @ pb["lowerarm_" + sd].head)
        wr = inv @ (mw @ pb["hand_" + sd].head)
        low = max(0.0, min(1.0, (1.25 * 1.0 / K - wr.z) / (0.25 / K)))
        if low <= 0:
            continue
        el.x += side * 0.020 / K * low
        wr.x += side * 0.050 / K * low
        (dt1, e1), (dt2, e2) = track[sd]
        e1.location, e2.location = mw @ el, mw @ wr
        dt1.influence = dt2.influence = 1.0
        _HANG.add(sd)


def frame(t):
    hang_reset()
    hide_all()
    LIFE["amount"], LIFE["head"] = 1.0, 1.0
    CAM_TARGET[0] = None
    for i, (t0, fn) in enumerate(SHOTS):
        t1 = SHOTS[i + 1][0] if i + 1 < len(SHOTS) else END
        if t < t1 or i == len(SHOTS) - 1:
            fn(t, t0, t1)
            if fn not in (s_run_side, s_run_front):        # those two already track a runner at full speed
                LOOK.camera_life(CAM, CAM_TARGET[0], t, t0, t1, i)   # every shot keeps moving, lands on its framing
            handheld(t, HANDHELD[0] * 1.5)
            sky_discs()
            if abs(you.rotation_euler.x) < 0.5:
                life.clear_body(you, ik, K)
            hang_clear()
            reach = [(ik[b][1], -1 if b.endswith("r") else 1) for b in ik if ik[b][0].influence > 0]
            reach += [(track[sd][1][1], 1 if sd == "l" else -1) for sd in track if track[sd][1][0].influence > 0]
            life.apply(you, t, LIFE["amount"], LIFE["head"], reach=reach, view_layer=bpy.context.view_layer,
                       lying=abs(you.rotation_euler.x) > 0.5)
            life.face(you, *life.beats(t, FACE_BEATS))
            return


if "--dbg" in args:
    exec(open(opt("--dbg")).read()); sys.exit(0)
if "--check" in args:   # frame-by-frame motion audit (joints, skin passing through, jolts); no rendering
    import motioncheck  # noqa: E402
    if opt("--inspect"):   # grey close-ups of the character alone at these times
        motioncheck.inspect(you, frame, [float(x) for x in opt("--inspect").split(",")], OUT)
    else:
        motioncheck.run(you, frame, END, float(opt("--fps", "15")), [a for a, _ in SHOTS] + list(CUTS), OUT)
    sys.exit(0)

if "--cues" in args:   # print shot start times for the sound mix, then stop
    print(json.dumps({"cuts": [round(c, 3) for c in CUTS],
                      "shots": [(round(a, 3), f.__name__) for a, f in SHOTS]}))
    sys.exit(0)

# ------------------------------------------------------------------------------------------------- render settings and loop
S.render.engine = "CYCLES"
S.cycles.device = "CPU"
S.cycles.samples = 8 if DRAFT else int(os.environ.get("SAMPLES", 28))
S.cycles.use_denoising = True
S.render.use_persistent_data = os.environ.get("PERSIST", "1") == "1"   # keep the unchanged set between frames (much faster)
S.cycles.max_bounces = int(os.environ.get("BOUNCES", 6))
S.cycles.transparent_max_bounces = int(os.environ.get("TBOUNCES", 32))
S.render.resolution_x, S.render.resolution_y = 720, 1280
S.render.resolution_percentage = 50 if DRAFT else 100
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.render.image_settings.file_format = "PNG"
S.render.film_transparent = False
try:
    tree = bpy.data.node_groups.new("finish", "CompositorNodeTree")
    S.compositing_node_group = tree
    rl = tree.nodes.new("CompositorNodeRLayers")
    gl = tree.nodes.new("CompositorNodeGlare")
    out = tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    go = tree.nodes.new("NodeGroupOutput")
    for k, v in (("Type", "Bloom"), ("Quality", os.environ.get("GLARE_Q", "High"))):
        if k in gl.inputs:
            gl.inputs[k].default_value = v
    if "Threshold" in gl.inputs:
        gl.inputs["Threshold"].default_value = 1.0
    if "Strength" in gl.inputs:
        gl.inputs["Strength"].default_value = 0.6
    if "Size" in gl.inputs:
        gl.inputs["Size"].default_value = 0.5
    tree.links.new(rl.outputs["Image"], gl.inputs["Image"])
    tree.links.new(LOOK.grade(tree, gl.outputs["Image"]), go.inputs[0])
    S.render.use_compositing = True
except Exception as e:      # an older Blender: render without the glow
    print("no glow:", e, flush=True)
os.makedirs(OUT, exist_ok=True)

# --style paint (or STYLE=paint): the painted look, same scenes and animation (lib/paint.py)
if (opt("--style") or os.environ.get("STYLE", "")) == "paint":
    import paint  # noqa: E402
    paint.apply(S, you)
    _frame_plain = frame

    def frame(t):   # noqa: F811
        _frame_plain(t)
        paint.proportions(you)

# Motion blur: each frame is the average of several moments inside a half-frame shutter, never across a cut.
SUBS = 1 if DRAFT else int(os.environ.get("MBLUR", 2))
if SUBS > 1:
    S.cycles.samples = max(8, round(S.cycles.samples * 1.0 / SUBS))
SHUTTER = 0.5 / FPS


def shot_range(t):
    for i, (t0, fn) in enumerate(SHOTS):
        t1 = SHOTS[i + 1][0] if i + 1 < len(SHOTS) else END
        if t < t1 or i == len(SHOTS) - 1:
            return t0, t1
    return 0.0, END


def render_one(t, path):
    frame(t)
    bpy.context.view_layer.update()
    S.render.filepath = path
    bpy.ops.render.render(write_still=True)


def render_blurred(t, path):
    if SUBS <= 1:
        render_one(t, path)
        return
    import numpy as np
    t0, t1 = shot_range(t)
    acc = None
    for k in range(SUBS):
        ts = t + SHUTTER * (k / (SUBS - 1) - 0.5)
        ts = min(max(ts, t0), t1 - 1e-4)
        sub = path[:-4] + f".sub{k}.png"
        render_one(ts, sub)
        img = bpy.data.images.load(sub)
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        w, h = img.size
        bpy.data.images.remove(img)
        os.remove(sub)
        acc = px if acc is None else acc + px
    out = bpy.data.images.new("blurred", w, h, alpha=True)
    out.pixels.foreach_set(acc / SUBS)
    out.filepath_raw = path
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)


if TIMES:
    todo = [(f"t{t:05.2f}", t) for t in TIMES]
else:
    # --only "7.0-10.2,27-29.5": re-render just those seconds; the rest of the frames are reused from an earlier run
    ONLY = [tuple(float(x) for x in r.split("-")) for r in opt("--only", "").split(",") if r.strip()]
    pick = [i for i in range(FRAMES) if not ONLY or any(a <= i / FPS <= b for a, b in ONLY)]
    todo = [(f"f_{i + 1:04d}", i / FPS) for k, i in enumerate(pick) if k % PARTS == PART]
for name, t in todo:
    path = os.path.join(OUT, name + ".png")
    if os.path.exists(path) and os.path.getsize(path) > 0:
        continue
    render_blurred(t, path)
    print("rendered", name, f"t={t:.2f}", flush=True)
