"""sci-001 "Your Nostrils Take Turns Breathing", rendered in Blender (style A: clean 3D).

    python videos/sci_001.py -- OUT_DIR [--part P --parts N] [--times 1.0,12.5 ...] [--draft] [--cues]

Every frame is set by code from the time t (seconds), and every shot is placed on the narration's word times.
The nose is the real anatomy (Z-Anatomy / BodyParts3D, CC BY-SA 4.0) fitted inside the person's head.

Facts on screen follow the script's sources: Hasegawa & Kern 1977 (clear cycle in 72% of people), the cycle
first described in 1895 (Kayser), shifts of roughly a couple of hours that vary a lot, longer shifts asleep
(one study), control thought to run through the brain and the nerves to the nose, purpose unproven.
The resting side is drawn "partly blocked": air still passes, only less of it.
"""
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
os.environ.setdefault("NYN_FONT", os.path.join(HERE, "..", "assets", "fonts", "Inter-ExtraBold.otf"))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bedroom as B  # noqa: E402  (builds the room)
import human  # noqa: E402
import life  # noqa: E402  (breathing, weight shift, head, the body joining arm moves, expressions)
import look as LOOK  # noqa: E402  (shared colour grade and camera move)

WORDS = json.load(open(os.path.join(HERE, "..", "audio", "sci-001-words.json")))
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


def WA(word, after):
    """Start time of this word's first use after a time."""
    return min(w["start"] for w in WORDS if w["word"].lower().strip(",.:?!") == word.lower() and w["start"] > after)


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
random.seed(7)


# ------------------------------------------------------------------------------------------------- helpers
def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def ramp(t, t0, t1):
    return smooth((t - t0) / (t1 - t0)) if t1 > t0 else float(t >= t0)


def lin(t, t0, t1):
    return min(max((t - t0) / (t1 - t0), 0.0), 1.0) if t1 > t0 else float(t >= t0)


def pop(t, t0, d=0.35):
    """0 -> 1 with a small overshoot, for things that pop in."""
    x = lin(t, t0, t0 + d)
    if x <= 0:
        return 0.0
    return 1 + 0.18 * math.sin(x * math.pi) * (1 - x) * 2 if x < 1 else 1.0


def lerp(a, b, f):
    if isinstance(a, (tuple, list, Vector)):
        return Vector(a).lerp(Vector(b), f)
    return a + (b - a) * f


def look(o, target):
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()


def emitting(m, strength):
    m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength


def base_color(m, c):
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*c, 1)
    p.inputs["Emission Color"].default_value = (*c, 1)


def ghost_mat(name, color, alpha, emit=0.0):
    m = B.mat(name, color, rough=0.45, emit=emit)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Alpha"].default_value = alpha
    m.surface_render_method = "BLENDED"
    return m


# ------------------------------------------------------------------------------------------------- the person
H = 1.780
you = human.person(name="you", shirt=(0.16, 0.36, 0.78), pants=(0.32, 0.34, 0.42))
life.add_expressions(you)
LIFE = {"amount": 1.0, "head": 1.0}


def _hide_mouth_inside():
    """The x-ray face showed the inside of the mouth as a big dark open ring (a gaping mask). The lips stay closed in
    every shot, so hide the mouth's inside surfaces: faces behind the lips, or facing back into the head, in a small
    box around the mouth. The outer skin of the lips and chin is untouched."""
    body = next(o for o in you.children if "body" in o.name.lower() and o.type == "MESH")
    mw = body.matrix_world
    hb = you.matrix_world @ you.data.bones["head"].head_local
    lips = min((mw @ v.co for v in body.data.vertices
                if abs((mw @ v.co).x) < 0.02 and hb.z - 0.08 < (mw @ v.co).z < hb.z - 0.01), key=lambda p: p.y)
    from mathutils.bvhtree import BVHTree
    vg = body.vertex_groups.new(name="mouth_inside")
    bvh = BVHTree.FromPolygons([mw @ v.co for v in body.data.vertices], [tuple(f.vertices) for f in body.data.polygons])

    def skin(p, d, reach):
        hit = bvh.ray_cast(p + d * 0.002, d, reach)
        return hit[0] is not None

    pick = []
    for v in body.data.vertices:
        p = mw @ v.co
        if abs(p.x) < 0.04 and lips.z - 0.050 < p.z < lips.z + 0.012 and lips.y + 0.004 < p.y < lips.y + 0.11:
            # truly inside the mouth: skin above, below and in front of it. The skin under the chin has nothing below.
            if skin(p, Vector((0, 0, -1)), 0.045) and skin(p, Vector((0, 0, 1)), 0.06) and skin(p, Vector((0, -1, 0)), 0.06):
                pick.append(v.index)
    vg.add(pick, 1.0, "REPLACE")
    m = body.modifiers.new("hide mouth inside", "MASK")
    m.vertex_group, m.invert_vertex_group = vg.name, True
    return len(pick)


MOUTH_HIDDEN = _hide_mouth_inside()
bpy.context.view_layer.update()
_dg = bpy.context.evaluated_depsgraph_get()
_body = next(o for o in you.children if o.name.endswith("Body"))
_ev = _body.evaluated_get(_dg)
RAW_TOP = max((_ev.matrix_world @ v.co).z for v in _ev.data.vertices)
K = H / RAW_TOP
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

CLIPS = {n: bpy.data.actions[n] for n in ("walk", "idle_breathe")}


def pose(clip=None, clip_t=0.0):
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


def arms(right=None, left=None, pole_r=None, pole_l=None):
    """right/left: None (follow the clip) or a wrist point in the person's own space (metres, feet at 0, facing -y)."""
    mw = you.matrix_world
    side = {"hand_r": (right, -1, pole_r), "hand_l": (left, 1, pole_l)}
    for bone, (p, sgn, pl) in side.items():
        c, tgt, pole = ik[bone]
        c.influence = 0.0 if p is None else 1.0
        if p is not None:
            tgt.location = mw @ (Vector(p) / K)
            pole.location = mw @ (Vector(pl or (sgn * 0.9, 0.3, 1.2)) / K)


random.seed(3)
BLINKS = []
_bt = 1.1
while _bt < 120:
    BLINKS.append(_bt)
    _bt += random.uniform(2.6, 5.2)


def alive(t):
    """Blinks every few seconds and small shifts of gaze, like a person, not a statue."""
    b = 0.0
    for bt in BLINKS:
        d = t - bt
        if 0 <= d < 0.22:
            b = math.sin(math.pi * d / 0.22)
    human.morph(you, "blink_left", b)
    human.morph(you, "blink_right", b)
    g = 0.5 + 0.5 * math.sin(t * 0.37 + 1.0)
    human.morph(you, "look_left", 0.10 * g)
    human.morph(you, "look_right", 0.10 * (1 - g))


def stand_at(x, y, heading=0.0, z=0.0, lying=False):
    you.location = (x, y, z)
    you.rotation_euler = (math.radians(-90), 0, 0) if lying else (0, 0, heading)
    you.scale = (K, K, K)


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


for o in you.children:
    for m in o.data.materials:
        if "Body" in o.name:
            detail(m, 900, 0.06, (0.38, 0.58))
            p = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if p:
                p.inputs["Subsurface Weight"].default_value = 0.18
                p.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
                p.inputs["Subsurface Scale"].default_value = 0.01
        elif "jeans" in o.name:
            detail(m, 1800, 0.25, (0.80, 0.95))
def _plain_shirt(m, color):
    """Drop the stock print (it reads as a logo) and keep a plain cotton tee with a fine weave."""
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for inp in ("Base Color", "Normal", "Alpha"):
        for l in list(p.inputs[inp].links):
            nt.links.remove(l)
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
            for l in list(p.inputs["Base Color"].links):
                nt.links.remove(l)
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


for o in you.children:
    if "tshirt" in o.name:
        _plain_shirt(o.data.materials[0], (0.022, 0.06, 0.19))
    elif o.name.endswith("Eyes"):
        _eyes(o)
    elif "Hair" in o.name:
        _hair(o)
for name, sc, bm in (("wall", 60, 0.04), ("trim", 120, 0.02), ("door", 90, 0.03), ("sheet", 700, 0.12),
                     ("blanket", 500, 0.18), ("rug", 900, 0.35), ("curtain", 400, 0.15), ("wood", 200, 0.05)):
    detail(B.MATS.get(name), sc, bm)


# ------------------------------------------------------------------------------------------------- see-through skin
def _xray_shader(nt, strength=1.4):
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    rng = nt.nodes.new("ShaderNodeMapRange")
    rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = 0.15, 0.9
    rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = 0.03, 0.75
    nt.links.new(lw.outputs["Facing"], rng.inputs["Value"])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.45, 0.85, 1.0, 1)
    em.inputs["Strength"].default_value = strength
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(rng.outputs["Result"], mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    return mix.outputs[0], em.inputs["Strength"]


XRAY_FACTORS, XRAY_GLOW = [], []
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
        xs, glow = _xray_shader(nt)
        nt.links.new(xs, mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        XRAY_FACTORS.append(mix.inputs["Fac"])
        XRAY_GLOW.append(glow)
        m.surface_render_method = "BLENDED"


def xray(f, glow=1.4):
    for s in XRAY_FACTORS:
        s.default_value = f
    for g in XRAY_GLOW:
        g.default_value = glow
    for o in you.children:
        if any(k in o.name for k in ("Eye", "Hair", "Teeth", "Tongue")):
            o.hide_render = f > 0.5


# ------------------------------------------------------------------------------------------------- the real nose (Z-Anatomy), fitted into the head
GHOST_BONE = ghost_mat("ghost bone", (0.93, 0.88, 0.78), 0.12, emit=0.1)
NASAL_BONE = ghost_mat("nasal bone", (0.95, 0.90, 0.80), 0.30, emit=0.1)
CARTILAGE = ghost_mat("cartilage", (0.70, 0.85, 1.0), 0.16, emit=0.15)
LINING = ghost_mat("lining", (1.0, 0.45, 0.50), 0.10, emit=0.3)


def _tissue_mat(name):
    m = B.mat(name, (0.95, 0.42, 0.45), rough=0.35, emit=0.6, sss=0.3)
    # Partly see-through, like the rest of the x-ray: the air behind the swollen lining must still show.
    m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.55
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    return m


TISSUE = {+1: _tissue_mat("tissue left"), -1: _tissue_mat("tissue right")}

with bpy.data.libraries.load(os.path.join(HERE, "..", "assets", "nose.blend")) as (src, dst):
    dst.objects = list(src.objects)
NOSE = {}
for o in dst.objects:
    if o is None:
        continue
    o.name = o.name.replace(".001", "")
    bpy.context.collection.objects.link(o)
    o.data.materials.clear()
    for p in o.data.polygons:
        p.use_smooth = True
    NOSE[o.name] = o
for n, o in NOSE.items():
    if "cartilage" in n:
        o.data.materials.append(CARTILAGE)
    elif n.startswith("Mucosa"):
        o.data.materials.append(LINING)
    elif n.startswith(("Nasal bone", "Vomer", "Inferior nasal concha", "Ethmoid")):
        o.data.materials.append(NASAL_BONE)
    else:
        o.data.materials.append(GHOST_BONE)
NOSE["Mandible"].hide_render = True

# the swelling lining on each lower turbinate (a copy of the bone, scaled about its own centre)
SWELL = {}
for sx, side in ((+1, "l"), (-1, "r")):
    bone = NOSE[f"Inferior nasal concha bone.{side}"]
    me = bone.data.copy()
    c = sum((v.co for v in me.vertices), Vector()) / len(me.vertices)
    me.transform(Matrix.Translation(-c))
    o = bpy.data.objects.new(f"turbinate lining {side}", me)
    bpy.context.collection.objects.link(o)
    o.location = c
    me.materials.clear()
    me.materials.append(TISSUE[sx])
    sub = o.modifiers.new("smooth", "SUBSURF")
    sub.levels = sub.render_levels = 1
    SWELL[sx] = o
    bone.hide_render = True

LAB = Vector((80.0, 0.0, 0.0))
ROOT = bpy.data.objects.new("nose root", None)
bpy.context.collection.objects.link(ROOT)


def _fit_nose():
    """Scale and place the atlas skull so its nose sits just inside this person's nose, then ride the head bone."""
    stand_at(*LAB.xy)
    pose(None)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = _body.evaluated_get(dg)
    vs = [ev.matrix_world @ v.co for v in ev.data.vertices]
    head = [v for v in vs if v.z > H - 0.32]
    tip = min((v for v in head if abs(v.x - LAB.x) < 0.012), key=lambda v: v.y)
    band = [v for v in head if tip.z + 0.03 < v.z < tip.z + 0.05 and v.y < tip.y + 0.12]
    width = max(v.x for v in band) - min(v.x for v in band)
    s = tip.z / 1.553          # both bodies are adults of about the same build: scale by nose height
    fit = Matrix.Translation(tip + Vector((0, 0.0045, 0.002))) @ Matrix.Scale(s, 4) @ Matrix.Translation((0, 0.116, -1.553))
    ROOT.parent = you
    ROOT.parent_type = "BONE"
    ROOT.parent_bone = "head"
    bpy.context.view_layer.update()
    ROOT.matrix_world = fit
    bpy.context.view_layer.update()
    for o in list(NOSE.values()) + list(SWELL.values()):
        o.parent = ROOT
        o.matrix_parent_inverse = Matrix.Identity(4)
    return s


NOSE_S = _fit_nose()
NOSE_OBJS = list(NOSE.values()) + list(SWELL.values())


def nose_world(p):
    return ROOT.matrix_world @ Vector(p)


# ------------------------------------------------------------------------------------------------- airflow: glowing streaks through each passage
def _path(sx):
    return [(sx * 0.010, -0.116, 1.544), (sx * 0.009, -0.106, 1.552),
            (sx * 0.0075, -0.090, 1.566), (sx * 0.0065, -0.072, 1.575), (sx * 0.0062, -0.056, 1.577),
            (sx * 0.0055, -0.042, 1.574), (sx * 0.004, -0.030, 1.568)]


def _dense(pts, n=240):
    pts = [Vector(p) for p in pts]
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for k in range(n // (len(pts) - 1)):
            u = k / (n // (len(pts) - 1))
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u))
    out.append(pts[-1])
    acc = [0.0]
    for a, b in zip(out, out[1:]):
        acc.append(acc[-1] + (b - a).length)
    return out, [x / acc[-1] for x in acc]


PATHS = {sx: _dense(_path(sx)) for sx in (+1, -1)}


def _at(sx, u):
    pts, acc = PATHS[sx]
    lo, hi = 0, len(acc) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if acc[mid] < u:
            lo = mid
        else:
            hi = mid
    f = (u - acc[lo]) / max(acc[hi] - acc[lo], 1e-9)
    p = pts[lo].lerp(pts[hi], f)
    return p, (pts[hi] - pts[lo]).normalized()


AIR = {sx: B.mat(f"air {sx}", (0.05, 0.75, 1.0), emit=4.0) for sx in (+1, -1)}
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=0.0008)
_streak = bpy.context.object.data
bpy.data.objects.remove(bpy.context.object)
N_AIR = 90
PARTICLES = {}
for sx in (+1, -1):
    me = _streak.copy()
    me.materials.append(AIR[sx])
    lst = []
    for i in range(N_AIR):
        o = bpy.data.objects.new(f"air {sx} {i}", me)
        bpy.context.collection.objects.link(o)
        o.parent = ROOT
        o.rotation_mode = "QUATERNION"
        o["phase"] = (i * 0.618034) % 1.0
        o["jit"] = (random.uniform(-1, 1), random.uniform(-1, 1))
        o["size"] = random.uniform(0.7, 1.25)
        lst.append(o)
    PARTICLES[sx] = lst
FLOW_CLOCK = {+1: 0.0, -1: 0.0}
AIR_SPREAD = [1.0]   # wider streams for the head-on cross-section, where a thin stream is seen end-on as a dot


def airflow(t, flow_l, flow_r, show=True):
    """flow 0..1 per side (person's left = +x). The resting side keeps a clearly visible, smaller flow: partly blocked."""
    for sx, f in ((+1, flow_l), (-1, flow_r)):
        f = min(max(f, 0.0), 1.0)
        # "Partly blocked" must read as a real, smaller flow, not a trickle that looks shut: the resting side keeps
        # about half the streams at two-thirds of the speed, so OPEN > PARTLY is clear but both visibly carry air.
        count = int(round(N_AIR * (0.45 + 0.55 * f)))
        speed = 0.42 + 0.43 * f
        emitting(AIR[sx], 3.0 + 2.0 * f)
        for i, o in enumerate(PARTICLES[sx]):
            vis = show and i < count
            o.hide_render = not vis
            if not vis:
                continue
            u = (o["phase"] + t * speed) % 1.0
            p, d = _at(sx, u)
            jx, jz = o["jit"]
            spread = (0.0016 + 0.0012 * f) * AIR_SPREAD[0]
            o.location = p + Vector((jx * spread * 0.6, 0, jz * spread))
            o.rotation_quaternion = d.to_track_quat("Z", "Y")
            fade = min(u / 0.06, (1 - u) / 0.25, 1.0)
            sz = o["size"] * (0.75 + 0.25 * f) * max(fade, 0.05)
            o.scale = (sz, sz, sz * (3.0 + 1.7 * f))


def swell(sx, amount, flush=0.0):
    """amount 0 (shrunk, open passage) .. 1 (filled with blood, puffed up)."""
    o = SWELL[sx]
    o.scale = (1.05 + 0.75 * amount, 1.04 + 0.06 * amount, 1.05 + 0.45 * amount)
    c = Vector((0.98, 0.62, 0.62)).lerp(Vector((0.85, 0.08, 0.14)), amount)
    base_color(TISSUE[sx], tuple(c))
    emitting(TISSUE[sx], 0.4 + 0.8 * amount + 3.0 * flush)


def nose_state(t, open_left, show_air=True):
    """open_left 1: left passage open, right resting. 0: the other way round."""
    swell(+1, 1 - open_left)
    swell(-1, open_left)
    airflow(t, open_left, 1 - open_left, show_air)


def show_nose(on, cut=None):
    """cut: +1 or -1 removes that side's outer bones, for a look inside from that side."""
    for n, o in NOSE.items():
        if n.startswith(("Mandible", "Inferior nasal concha")):
            o.hide_render = True
            continue
        hide = not on
        if cut and on:
            side = ".l" if cut > 0 else ".r"
            if n.endswith(side) and not n.startswith("Inferior"):
                hide = True
            if n.startswith(("Frontal", "Sphenoid")):
                hide = True
        o.hide_render = hide
    for o in SWELL.values():
        o.hide_render = not on
    if not on:
        for lst in PARTICLES.values():
            for o in lst:
                o.hide_render = True


# ------------------------------------------------------------------------------------------------- floating labels (in the scene, turned to face the camera)
LBL_W = B.mat("label white", (1.0, 0.97, 0.92), emit=3.0)
LBL_TEAL = B.mat("label teal", (0.25, 0.95, 0.85), emit=4.0)
LBL_RED = B.mat("label red", (1.0, 0.32, 0.30), emit=4.0)
LBL_DIM = B.mat("label dim", (0.6, 0.65, 0.75), emit=1.5)


def label(body, m, size=0.01):
    o = B.text(body, (0, 0, 0), size, m)
    o.data.extrude = 0.0
    o.hide_render = True
    return o


TAG_OPEN = label("OPEN", LBL_TEAL)
TAG_REST = label("RESTING", LBL_RED)
TAG_BLOCK = label("PARTLY BLOCKED", LBL_RED)
TAG_BRAIN = label("BRAIN", LBL_W)
TAG_THEORY = label("LEADING THEORY", LBL_DIM)
TAGS = [TAG_OPEN, TAG_REST, TAG_BLOCK, TAG_BRAIN, TAG_THEORY]


def tag(o, where, alpha, size, k=1.0):
    """Place a label at a world point, facing the camera; alpha grows it in; k scales it (1 = the old small size)."""
    o.hide_render = alpha < 0.05
    o.location = Vector(where)
    g = k * (0.85 + 0.15 * min(alpha, 1.0))
    o.scale = (g, g, g)
    o.rotation_euler = (CAM.location - o.location).to_track_quat("Z", "Y").to_euler()
    o.data.size = size * max(alpha, 0.001)


# ------------------------------------------------------------------------------------------------- the lab (a dark set for the x-ray head)
DOME_M = bpy.data.materials.new("lab dome")
DOME_M.use_nodes = True
_nt = DOME_M.node_tree
_nt.nodes.clear()
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_sep = _nt.nodes.new("ShaderNodeSeparateXYZ")
_nt.links.new(_tc.outputs["Generated"], _sep.inputs[0])
_cr = _nt.nodes.new("ShaderNodeValToRGB")
_cr.color_ramp.elements[0].position, _cr.color_ramp.elements[0].color = 0.35, (0.004, 0.006, 0.014, 1)
_cr.color_ramp.elements[1].position, _cr.color_ramp.elements[1].color = 0.62, (0.020, 0.050, 0.085, 1)
_nt.links.new(_sep.outputs["Z"], _cr.inputs[0])
_em = _nt.nodes.new("ShaderNodeEmission")
_nt.links.new(_cr.outputs[0], _em.inputs[0])
_out = _nt.nodes.new("ShaderNodeOutputMaterial")
_nt.links.new(_em.outputs[0], _out.inputs[0])
bpy.ops.mesh.primitive_uv_sphere_add(radius=5, location=LAB + Vector((0, 0, 1.6)), segments=32, ring_count=16)
DOME = bpy.context.object
DOME.data.materials.append(DOME_M)
DOME.visible_shadow = False


def lab_light(kind, energy, color, loc, target, size=0.6):
    ld = bpy.data.lights.new("lab " + kind, kind)
    ld.energy, ld.color = energy, color
    if kind == "AREA":
        ld.size = size
    o = bpy.data.objects.new("lab " + kind, ld)
    bpy.context.collection.objects.link(o)
    o.location = loc
    look(o, target)
    o.visible_camera = False
    return o


HEAD_Z = 1.62
LAB_KEY = lab_light("AREA", 14, (1.0, 0.92, 0.85), LAB + Vector((0.7, -0.9, 2.0)), LAB + Vector((0, -0.08, HEAD_Z)))
LAB_RIM = lab_light("AREA", 10, (0.5, 0.75, 1.0), LAB + Vector((-0.6, 0.7, 2.0)), LAB + Vector((0, -0.08, HEAD_Z)))
LAB_FILL = lab_light("AREA", 5, (0.7, 0.8, 1.0), LAB + Vector((-0.8, -0.6, 1.5)), LAB + Vector((0, -0.08, HEAD_Z)))

# brain signal: a glow deep in the head and a nerve path down to the lining
SIGNAL_M = B.mat("signal", (1.0, 0.85, 0.35), emit=10.0)
BRAIN_M = B.mat("brain glow", (1.0, 0.75, 0.35), emit=6.0)
BRAIN_GLOW = B.ball((0, 0, 0), 0.0035, BRAIN_M)
BRAIN_GLOW.parent = ROOT
BRAIN_GLOW.location = (0.0, -0.012, 1.612)
NERVE_PTS = {sx: [(0.0, -0.012, 1.612), (sx * 0.004, -0.025, 1.600), (sx * 0.008, -0.040, 1.588),
                  (sx * 0.010, -0.052, 1.575), (sx * 0.010, -0.060, 1.566)] for sx in (+1, -1)}
NERVE_DENSE = {sx: _dense(NERVE_PTS[sx], 120) for sx in (+1, -1)}
NERVE_M = ghost_mat("nerve", (1.0, 0.85, 0.40), 0.55, emit=1.5)
NERVES = {}
for sx in (+1, -1):
    cu = bpy.data.curves.new(f"nerve {sx}", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.0006
    cu.bevel_resolution = 2
    sp = cu.splines.new("POLY")
    pts = NERVE_DENSE[sx][0]
    sp.points.add(len(pts) - 1)
    for k, p in enumerate(pts):
        sp.points[k].co = (*p, 1)
    o = bpy.data.objects.new(f"nerve {sx}", cu)
    o.data.materials.append(NERVE_M)
    bpy.context.collection.objects.link(o)
    o.parent = ROOT
    NERVES[sx] = o
SIGNALS = []
for k in range(6):
    o = B.ball((0, 0, 0), 0.0016, SIGNAL_M)
    o.parent = ROOT
    SIGNALS.append(o)


def nerve_at(sx, u):
    pts, acc = NERVE_DENSE[sx]
    i = min(range(len(acc)), key=lambda j: abs(acc[j] - u))
    return pts[i]


# ------------------------------------------------------------------------------------------------- the board (a dark set for charts and numbers)
BOARD = Vector((160.0, 0.0, 1.0))
BOARD_BG = bpy.data.materials.new("board backdrop")
BOARD_BG.use_nodes = True
_nt = BOARD_BG.node_tree
_nt.nodes.clear()
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_grad = _nt.nodes.new("ShaderNodeTexGradient")
_grad.gradient_type = "SPHERICAL"
_map = _nt.nodes.new("ShaderNodeMapping")
_map.inputs["Location"].default_value = (0.5, 0.0, 0.5)
_map.inputs["Scale"].default_value = (1.1, 1.0, 1.1)
_nt.links.new(_tc.outputs["UV"], _map.inputs[0])
_sub = _nt.nodes.new("ShaderNodeVectorMath")
_sub.operation = "SUBTRACT"
_sub.inputs[1].default_value = (0.5, 0.55, 0.0)
_nt.links.new(_tc.outputs["UV"], _sub.inputs[0])
_nt.links.new(_sub.outputs[0], _grad.inputs[0])
_cr = _nt.nodes.new("ShaderNodeValToRGB")
_cr.color_ramp.elements[0].position, _cr.color_ramp.elements[0].color = 0.0, (0.004, 0.006, 0.013, 1)
_cr.color_ramp.elements[1].position, _cr.color_ramp.elements[1].color = 0.75, (0.030, 0.060, 0.100, 1)
_nt.links.new(_grad.outputs["Color"], _cr.inputs[0])
_em = _nt.nodes.new("ShaderNodeEmission")
_nt.links.new(_cr.outputs[0], _em.inputs[0])
_out = _nt.nodes.new("ShaderNodeOutputMaterial")
_nt.links.new(_em.outputs[0], _out.inputs[0])
bpy.ops.mesh.primitive_plane_add(size=1, location=BOARD + Vector((0, 0.6, 0)), rotation=(math.radians(90), 0, 0))
BACKDROP = bpy.context.object
BACKDROP.scale = (5, 6, 1)
BACKDROP.data.materials.append(BOARD_BG)
BOARD_KEY = lab_light("AREA", 60, (1.0, 0.95, 0.9), BOARD + Vector((0.4, -2.0, 1.6)), BOARD, size=2.0)

BOARD_OBJS = []


def bobj(o):
    BOARD_OBJS.append(o)
    o.hide_render = True
    return o


def btext(body, x, z, size, m, align="CENTER"):
    o = B.text(body, BOARD + Vector((x, -0.01, z)), size, m, align=align)
    o.data.extrude = 0.004
    return bobj(o)


TEAL_M = B.mat("teal", (0.20, 0.90, 0.80), rough=0.35, emit=2.5)
RED_M = B.mat("red", (1.0, 0.33, 0.28), rough=0.35, emit=2.5)
WHITE_M = B.mat("white", (0.95, 0.95, 0.97), rough=0.35, emit=1.8)
GRAY_M = B.mat("gray", (0.22, 0.25, 0.32), rough=0.5, emit=0.25)
GOLD_M = B.mat("gold", (1.0, 0.78, 0.30), rough=0.35, emit=2.5)
CARD_M = B.mat("card", (0.035, 0.045, 0.07), rough=0.4)
STAMP_M = B.mat("stamp", (0.95, 0.15, 0.15), rough=0.5, emit=3.0)


def _curve(name, pts, m, depth=0.007):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = depth
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for k, p in enumerate(pts):
        sp.points[k].co = (*p, 1)
    o = bpy.data.objects.new(name, cu)
    o.data.materials.append(m)
    bpy.context.collection.objects.link(o)
    return bobj(o)


# chart: left and right airflow trade places while the total stays flat
GX0, GX1, GZ0, GZ1 = -0.31, 0.31, 0.12, 0.62


def _flow_l(u):
    return 0.5 + 0.36 * math.sin(2 * math.pi * (u * 1.6 - 0.15))


def _gpt(u, v):
    return BOARD + Vector((GX0 + (GX1 - GX0) * u, -0.02, GZ0 + (GZ1 - GZ0) * v * 0.62))


CH_L = _curve("chart left", [_gpt(k / 200, _flow_l(k / 200)) for k in range(201)], TEAL_M)
CH_R = _curve("chart right", [_gpt(k / 200, 1 - _flow_l(k / 200)) for k in range(201)], RED_M)
CH_T = _curve("chart total", [_gpt(k / 200, 1.48) for k in range(201)], WHITE_M, 0.009)
CH_AX = _curve("chart axis", [_gpt(0, -0.05), _gpt(1, -0.05)], GRAY_M, 0.003)
CH_DOTS = [bobj(B.ball((0, 0, 0), 0.016, m)) for m in (TEAL_M, RED_M, WHITE_M)]
CH_T_L = btext("TOTAL", GX0, GZ0 + (GZ1 - GZ0) * 0.62 * 1.48 + 0.06, 0.055, WHITE_M, "LEFT")
CH_L_L = btext("LEFT SIDE", GX0, GZ0 - 0.08, 0.042, TEAL_M, "LEFT")
CH_R_L = btext("RIGHT SIDE", GX1, GZ0 - 0.08, 0.042, RED_M, "RIGHT")
CH_STEADY = btext("STAYS STEADY", 0.0, GZ1 + 0.28, 0.060, WHITE_M)
CH_GRID = [_curve(f"grid {k}", [_gpt(0, v), _gpt(1, v)], GRAY_M, 0.0015) for k, v in enumerate((0.25, 0.5, 0.75, 1.0, 1.25))]

# study: 100 people, 72 light up
FIG = []
random.seed(11)
_order = list(range(100))
random.shuffle(_order)
for k in range(100):
    i, j = k % 10, k // 10
    x, z = -0.36 + i * 0.08, 0.62 - j * 0.085
    body = bobj(B.cyl(BOARD + Vector((x, 0, z - 0.012)), 0.018, 0.04, GRAY_M, bevel=0.012, verts=20))
    headb = bobj(B.ball(BOARD + Vector((x, 0, z + 0.024)), 0.0135, GRAY_M))
    FIG.append((body, headb))
FIG_LIT = set(_order[:72])
ST_NUM = btext("0%", 0.0, 0.92, 0.20, TEAL_M)
ST_T = btext("1977 STUDY", 0.0, 1.12, 0.075, WHITE_M)
ST_SUB = btext("HAD A CLEAR CYCLE", 0.0, -0.18, 0.045, WHITE_M)

# 1895: an old journal page
PAGE_M = B.mat("old paper", (0.86, 0.79, 0.62), rough=0.9)
INK_M = B.mat("old ink", (0.12, 0.09, 0.07), rough=0.7)
PAGE = bobj(B.box(BOARD + Vector((0, 0.02, 0.42)), (0.78, 0.01, 1.05), PAGE_M, 0.004, "page"))
PG_YEAR = btext("1895", 0.0, 0.70, 0.19, INK_M)
PG_T = btext("THE NASAL CYCLE", 0.0, 0.52, 0.042, INK_M)
PG_SUB = btext("FIRST DESCRIBED", 0.0, 1.08, 0.05, GOLD_M)
PG_LINES = []
for k in range(9):
    w = 0.60 if k % 4 != 3 else 0.38
    PG_LINES.append(bobj(B.box(BOARD + Vector((-0.30 + w / 2, 0.0, 0.40 - k * 0.055)), (w, 0.004, 0.012), INK_M, 0, "line")))
for o in (PG_YEAR, PG_T):
    o.location.y = BOARD.y + 0.01

# timeline: shifts while awake (about two hours, uneven) and asleep (about twice as long)
TL_X0, TL_X1 = -0.27, 0.35
AWAKE = [1.6, 2.4, 1.2, 3.0, 1.8, 2.0]          # hours, alternating sides; sums to 12
ASLEEP = [4.2, 3.4, 4.4]                         # one study: shifts about twice as long asleep
TL_BLOCKS = []


def _tl_row(blocks, z, hours):
    out = []
    x = TL_X0
    for k, h in enumerate(blocks):
        w = (TL_X1 - TL_X0) * h / hours
        zz = z if k % 2 == 0 else z - 0.075
        m = TEAL_M if k % 2 == 0 else RED_M
        o = bobj(B.box(BOARD + Vector((x + w / 2, 0, zz)), (w - 0.008, 0.02, 0.062), m, 0.012, "block"))
        o["x0"], o["w"] = x, w
        out.append(o)
        x += w
    return out


TL_A = _tl_row(AWAKE, 0.62, 12.0)
TL_N = _tl_row(ASLEEP, 0.08, 12.0)
TL_LBL = [btext("AWAKE", 0.04, 0.80, 0.07, WHITE_M), btext("ASLEEP", 0.04, 0.26, 0.07, WHITE_M)]
TL_SIDES = [btext("L", -0.30, 0.62, 0.05, TEAL_M, "RIGHT"), btext("R", -0.30, 0.545, 0.05, RED_M, "RIGHT"),
            btext("L", -0.30, 0.08, 0.05, TEAL_M, "RIGHT"), btext("R", -0.30, 0.005, 0.05, RED_M, "RIGHT")]
TL_HRS = [btext("ABOUT 2 HOURS, BUT IT VARIES", 0.04, 0.40, 0.042, WHITE_M), btext("ABOUT TWICE AS LONG", 0.04, -0.14, 0.048, GOLD_M)]


def timeline(row, grow, alpha=1.0):
    for k, o in enumerate(row):
        f = min(max((grow * (TL_X1 - TL_X0) - (o["x0"] - TL_X0)) / o["w"], 0.0), 1.0)
        o.hide_render = f < 0.02 or alpha < 0.05
        o.scale.x = max(f, 0.001)
        o.location.x = BOARD.x + o["x0"] + o["w"] * f / 2


# three guesses and a stamp
CARDS = []
for k, (word, m) in enumerate((("REST", TEAL_M), ("GERM DEFENSE", GOLD_M), ("BETTER SMELL", RED_M))):
    z = 0.78 - k * 0.30
    card = bobj(B.box(BOARD + Vector((0, 0.01, z)), (0.86, 0.02, 0.22), CARD_M, 0.03, "card"))
    bar = bobj(B.box(BOARD + Vector((-0.40, -0.005, z)), (0.025, 0.02, 0.16), m, 0.008, "card bar"))
    txt = btext(word, -0.34, z, 0.075, WHITE_M, "LEFT")
    CARDS.append((card, bar, txt, z))
STAMP_Z = 1.10                      # above the three cards: it never covers a guess
STAMP_T = btext("UNPROVEN", 0.0, STAMP_Z, 0.13, STAMP_M)
STAMP_BOX = []
for (w, h, dx, dz) in ((0.86, 0.016, 0, 0.11), (0.86, 0.016, 0, -0.11), (0.016, 0.236, -0.42, 0), (0.016, 0.236, 0.42, 0)):
    STAMP_BOX.append(bobj(B.box(BOARD + Vector((dx, -0.03, STAMP_Z + dz)), (w, 0.01, h), STAMP_M, 0, "stamp edge")))
STAMP_ALL = [STAMP_T] + STAMP_BOX
for o in STAMP_ALL:
    o["home"] = o.location.copy()

QMARK = label("?", LBL_W, 0.05)


def stamp(f, settle):
    """f: 0 hidden .. 1 slammed down; settle: tiny bounce after."""
    s = 1.0 + 1.2 * (1 - f) - 0.04 * math.sin(settle * math.pi) * (1 - settle)
    rot = Matrix.Rotation(math.radians(-10), 4, "Y")
    c = BOARD + Vector((0, 0, STAMP_Z))
    for o in STAMP_ALL:
        o.hide_render = f < 0.02
        rel = rot @ ((Vector(o["home"]) - c) * s)
        o.location = c + rel + Vector((0, -0.04 * f, 0))
        o.rotation_euler = (math.radians(90) if o.type == "FONT" else 0, math.radians(-10), 0)
        o.scale = (s, s, s) if o.type == "FONT" else (s, 1, s)


# ------------------------------------------------------------------------------------------------- the room: a wall clock, light and the bed
MX = B.POST_X
WC = B.box((MX - 0.22, B.WY - 0.015, 1.98), (0.24, 0.03, 0.10), B.CLOCK_FACE, 0.006, "wall clock")
WC_TXT = B.text("6:30", (MX - 0.22, B.WY - 0.032, 1.98), 0.042, B.CLOCK_DIGITS)
B.CLOCK.data.size = 0.04


def clock(h, m):
    ampm = "AM" if h % 24 < 12 else "PM"
    hh = h % 12 or 12
    s = f"{hh}:{m:02d}"
    WC_TXT.data.body = f"{s} {ampm}"
    WC_TXT.data.size = 0.045
    B.CLOCK.data.body = s


def clock_between(t, t0, t1, a, b):
    f = ramp(t, t0, t1)
    m0, m1 = a[0] * 60 + a[1], b[0] * 60 + b[1]
    mm = int(m0 + (m1 - m0) * f)
    clock(mm // 60, mm % 60)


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
SUN.rotation_euler = (math.radians(-72), 0, math.radians(195))
SUN.data.angle = math.radians(2)
SUN_ROOM = SUN.rotation_euler.copy()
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
FACE = light("AREA", 0, (1.0, 0.90, 0.80), 0.5)
WORLD = bpy.data.worlds.new("w")
S.world = WORLD
WORLD.use_nodes = True
BG = WORLD.node_tree.nodes["Background"]


def daylight(d):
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


def lab_world():
    daylight(0)
    BG.inputs[0].default_value = (0.005, 0.008, 0.015, 1)
    BG.inputs[1].default_value = 0.3


DUVET_M = B.mat("duvet over you", (0.90, 0.40, 0.30), rough=0.85)
detail(DUVET_M, 500, 0.18)
SLEEP_Z = 0.62
STAND = (MX - 0.32, 2.05)


def asleep():
    stand_at(B.BED_X, 0.40, z=SLEEP_Z, lying=True)
    pose(None)
    arms((-0.24, 0.05, 0.95), (0.24, 0.05, 0.95))
    human.morph(you, "blink_left", 1)
    human.morph(you, "blink_right", 1)


# a duvet that drapes over him in folds (built once, from his sleeping pose), not a flat slab
def _drape():
    """A grid over the bed; each point drops onto his body or the mattress, then the heights are softened."""
    from mathutils.bvhtree import BVHTree
    asleep()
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


SLEEP_DUVET = _drape()[0]
SLEEP_DUVET.hide_render = True
ROOM_DUVET = [o for o in bpy.data.objects if o.name.startswith("duvet") and o.type == "MESH" and o is not SLEEP_DUVET]


# ------------------------------------------------------------------------------------------------- camera
CAM_DATA = bpy.data.cameras.new("cam")
CAM = bpy.data.objects.new("cam", CAM_DATA)
bpy.context.collection.objects.link(CAM)
S.camera = CAM
CAM_DATA.sensor_fit = "VERTICAL"
CAM_DATA.sensor_height = 36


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


CAM_TARGET = [None]


def camera(loc, target, lens, focus=None, fstop=4.0):
    CAM_TARGET[0] = Vector(target)
    CAM.location = Vector(loc)
    look(CAM, target)
    CAM_DATA.lens = lens
    CAM_DATA.clip_start = 0.005 if loc is not None else 0.005
    CAM_DATA.clip_end = 300
    CAM_DATA.dof.use_dof = focus is not None
    if focus is not None:
        CAM_DATA.dof.focus_distance = focus
        CAM_DATA.dof.aperture_fstop = fstop


def drift(t, t0, t1, a, b, focus_pt=None, fstop=4.0, ease=False):
    f = ramp(t, t0, t1) if ease else lin(t, t0, t1)
    loc, tgt, lens = lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)
    camera(loc, tgt, lens, focus=(Vector(loc) - Vector(focus_pt)).length if focus_pt else None, fstop=fstop)


def orbit(t, t0, t1, center, r, a0, a1, z0, z1, lens, aim_dz=0.0):
    """Move around a point: angle a (degrees, 0 = straight in front, + = toward the person's left)."""
    f = lin(t, t0, t1)
    a = math.radians(lerp(a0, a1, f))
    c = Vector(center)
    loc = c + Vector((math.sin(a) * r, -math.cos(a) * r, lerp(z0, z1, f)))
    camera(loc, c + Vector((0, 0, aim_dz)), lens)


def board_cam(t, t0, t1, z=0.45, d0=2.9, d1=2.6, x0=0.0, x1=0.0):
    f = lin(t, t0, t1)
    c = BOARD + Vector((lerp(x0, x1, f), 0, z))
    camera(c + Vector((0, -lerp(d0, d1, f), 0.02)), c, 50)


# ------------------------------------------------------------------------------------------------- what each shot sets up
def hide_all():
    show_nose(False)
    for o in TAGS + [QMARK, BRAIN_GLOW] + list(NERVES.values()) + SIGNALS + BOARD_OBJS:
        o.hide_render = True
    for o in (LAB_KEY, LAB_RIM, LAB_FILL, BOARD_KEY):
        o.hide_render = True
    for o in MOTES:
        o.hide_render = True
    HANDHELD[0] = 1.0
    human.morph(you, "look_left", 0)
    human.morph(you, "look_right", 0)
    xray(0)
    SLEEP_DUVET.hide_render = True
    for o in ROOM_DUVET:
        o.hide_render = False
    SUN.rotation_euler = SUN_ROOM
    FACE.data.energy = 0
    arms(None, None)
    for c, _, _ in ik.values():
        c.use_rotation = False
    curl(-1, 0)
    curl(+1, 0)
    human.morph(you, "blink_left", 0)
    human.morph(you, "blink_right", 0)


MOTE_M = B.mat("mote", (0.55, 0.80, 1.0), emit=1.2)
MOTES = []
random.seed(5)
for k in range(70):
    o = B.ball((0, 0, 0), random.uniform(0.0015, 0.004), MOTE_M)
    o["home"] = (random.uniform(-0.9, 0.9), random.uniform(0.15, 1.6), random.uniform(1.0, 2.3))
    o["speed"] = random.uniform(0.004, 0.012)
    o.hide_render = True
    MOTES.append(o)


def motes(t):
    """Dust drifting in the dark behind the head, far out of focus: gives the dark set depth."""
    for o in MOTES:
        hx, hy, hz = o["home"]
        o.hide_render = False
        o.location = LAB + Vector((hx + 0.02 * math.sin(t * 0.3 + hy * 7), hy, (hz + o["speed"] * t) % 1.3 + 1.0))


def lab(t, sway=True):
    """The person at the lab, x-rayed; returns the nose tip and the head centre in world space."""
    lab_world()
    for o in (LAB_KEY, LAB_RIM, LAB_FILL):
        o.hide_render = False
    stand_at(LAB.x, LAB.y, heading=0.04 * math.sin(t * 0.7) if sway else 0.0)
    pose("idle_breathe", t)
    arms(None, None)
    xray(1.0, 0.75)
    show_nose(True)
    HANDHELD[0] = 0.5
    LIFE["head"] = 0.4         # the labels and the camera aim are placed on the nose: keep the head calm here
    bpy.context.view_layer.update()
    return nose_world((0, -0.116, 1.553)), nose_world((0, -0.060, 1.570))


def board(t):
    lab_world()
    BOARD_KEY.hide_render = False
    HANDHELD[0] = 0.35


def head_cam(t, t0, t1, a0, a1, r0, r1, dz0=0.0, dz1=0.0, lens=55, aim=(0, -0.085, 1.560)):
    f = lin(t, t0, t1)
    c = nose_world(aim)
    a = math.radians(lerp(a0, a1, f))
    r = lerp(r0, r1, f) * NOSE_S
    loc = c + Vector((math.sin(a) * r, -math.cos(a) * r, lerp(dz0, dz1, f) * NOSE_S))
    camera(loc, c - Vector((0, 0, 0.012 * NOSE_S)), lens, focus=(loc - c).length, fstop=11)


def nose_tags(open_left, alpha, swapped=False, spread=0.040, k=1.5):
    """OPEN beside the open nostril, RESTING beside the other (on the screen, the person's left is on the right)."""
    lo, ro = nose_world((spread, -0.100, 1.532)), nose_world((-spread, -0.100, 1.532))   # beside the nostrils, inside the frame
    a_open, a_rest = (lo, ro) if open_left > 0.5 else (ro, lo)
    tag(TAG_OPEN, a_open, alpha, 0.0068 * NOSE_S, k=k)      # readable on a phone
    tag(TAG_REST, a_rest, alpha, 0.0068 * NOSE_S, k=k)


# ------------------------------------------------------------------------------------------------- shots, each placed on the narration
def s_hook(t, t0, t1):
    """0: 'Right now, one of your nostrils is probably doing less work.'  Frame 1: inside the open side, air pouring
    through; the camera swings round to the front and the resting side shows up red and nearly still."""
    lab(t, sway=False)
    f = ramp(t, t0 + 0.6, W("doing"))
    show_nose(True, cut=+1 if f < 0.55 else None)
    xray(1.0, 0.10 + 0.65 * f)
    nose_state(t + 1.5, 1.0)
    nose_tags(1.0, ramp(t, W("doing") - 0.15, W("doing") + 0.2), spread=0.028, k=1.3)   # the angled hook view: keep both inside
    a0 = lerp(72, 16, f)
    head_cam(t, t0, t1, a0, a0, lerp(0.24, 0.30, f), lerp(0.24, 0.30, f), lerp(-0.03, 0.01, f), lerp(-0.03, 0.01, f),
             lens=50, aim=(0.004, -0.075, 1.568))


FINGERS = ("middle", "ring", "pinky")


def curl(side, amount):
    """Fold the middle, ring and little fingers and tuck the thumb; the index stays straight to press."""
    sfx = "_r" if side < 0 else "_l"
    for f in FINGERS:
        for k, a in (("01", 70), ("02", 85), ("03", 60)):
            pb = you.pose.bones[f"{f}_{k}{sfx}"]
            pb.rotation_mode = "XYZ"
            pb.rotation_euler = (math.radians(a * amount), 0, 0)
    for k, a in (("02", 35), ("03", 30)):
        pb = you.pose.bones[f"thumb_{k}{sfx}"]
        pb.rotation_mode = "XYZ"
        pb.rotation_euler = (math.radians(a * amount), 0, 0)


PRESS_IN, PRESS_BACK, PRESS_POLE = 0.75, 0.85, (0.55, -1.00, 0.85)   # adult chest: forearm further out and forward


_PRESS_FIX = {}


def press(side, f, relaxed_start=False):
    """Bring one hand up so the index fingertip presses that nostril shut (f: 0 hand down .. 1 pressing)."""
    sfx = "_r" if side < 0 else "_l"
    c, tgt, pole = ik["hand" + sfx]
    mw = you.matrix_world
    bones = you.data.bones
    wrist0 = mw @ bones["hand" + sfx].head_local
    tip0 = mw @ bones["index_03" + sfx].tail_local
    reach = tip0 - wrist0
    tip = mw @ (Vector((side * 0.020, -0.152, 1.632)) / K)
    # The finger comes to the nostril from the side and a little in front, so the wrist sits out and forward and the
    # forearm runs down and away in front of the chest (a straight-up finger hung the forearm through his chest).
    want = mw.to_3x3().normalized() @ Vector((-side * PRESS_IN, PRESS_BACK, 1.0)).normalized()
    rq = reach.normalized().rotation_difference(want)
    rest_rot = (mw @ bones["hand" + sfx].matrix_local).to_quaternion()
    down = mw @ (Vector((side * 0.21, -0.03, 0.85)) / K)
    wrist = down.lerp(tip - rq @ reach, f) + mw.to_3x3().normalized() @ Vector((side * 0.07, -0.30, 0.0)) * math.sin(math.pi * f)
    c.influence = 1.0
    # the wrist keeps its natural angle on the way up and only turns the finger to the nostril near the face
    # (turning it from the start folded the wrist back into his hip for a few frames)
    turn = smooth(min(1.0, max(0.0, (f - 0.4) / 0.6)))
    c.use_rotation = turn > 0.0
    c.orient_weight = max(turn, 0.001)
    tgt.location = wrist
    tgt.rotation_mode = "QUATERNION"
    tgt.rotation_quaternion = rq @ rest_rot
    pole_press = Vector(PRESS_POLE) * Vector((side, 1, 1))
    # The elbow rises with the hand, never ahead of it (a raised elbow over a low hand is a 'chicken wing').
    pole_press = Vector((side * 0.9, 0.3, 1.2)).lerp(pole_press, smooth(min(1.0, f * (1.6 if relaxed_start else 2.2))))
    pole.location = mw @ (pole_press / K)
    curl(side, f)
    # The solver trades a little reach for the hand's angle, so the wrist needs a small nudge for the tip to land.
    # Measure that nudge once in the final pose, then add it evenly over the lift (no jump, no short cut through him).
    key = (side, tuple(round(x, 3) for x in mw.translation), round(mw.to_euler().z, 3))
    if f >= 1.0 or key in _PRESS_FIX:
        if key not in _PRESS_FIX:
            base = tgt.location.copy()
            for _ in range(4):
                bpy.context.view_layer.update()
                got = mw @ you.pose.bones["index_03" + sfx].tail
                tgt.location += (tip - got)
            _PRESS_FIX[key] = mw.inverted().to_3x3() @ (tgt.location - base)
            tgt.location = base
        tgt.location += mw.to_3x3() @ _PRESS_FIX[key] * smooth(f)
    elif f > 0.0:
        press(side, 1.0, relaxed_start)          # measure the nudge in the final pose, then pose this moment again
        press(side, f, relaxed_start)
        return


def s_press(t, t0, t1, side, press_at=None, where=None, heading=-8.0):
    """1/2: 'Press one side shut and sniff.' 'Then switch.'  in the bedroom, morning."""
    daylight(1.0)
    alive(t)
    clock(7, 10)
    stand_at(*(where or STAND), heading=math.radians(heading))
    pose(None)
    you.location.z = 0.003 * math.sin(t * 1.6)
    bpy.context.view_layer.update()
    arms(None, None)
    pa = t0 + 0.05 if press_at is None else press_at
    press(side, ramp(t, pa, pa + 0.8), relaxed_start=press_at is not None)   # about 0.8 s, a natural lift
    other = -side
    sfx = "_r" if other < 0 else "_l"
    c, tgt, pole = ik["hand" + sfx]
    c.influence, c.use_rotation = 1.0, False
    tgt.location = you.matrix_world @ (Vector((other * 0.21, -0.03, 0.85)) / K)
    pole.location = you.matrix_world @ (Vector((other * 0.9, 0.3, 1.2)) / K)
    curl(other, 0.3)
    FACE.data.energy = 18
    FACE.location = Vector((STAND[0] + 0.3, STAND[1] - 1.0, 1.9))
    look(FACE, (STAND[0], STAND[1], 1.6))
    c = Vector((STAND[0], STAND[1] - 0.10, 1.55))
    drift(t, t0, t1, (c + Vector((0.30, -0.95, 0.05)), c + Vector((0, 0, 0.0)), 42),
          (c + Vector((0.24, -0.80, 0.04)), c + Vector((0, 0, 0.01)), 44), focus_pt=c, fstop=2.8)


def s_press_r(t, t0, t1):
    (s_press_pov if POV else s_press)(t, t0, t1, -1)


def s_press_l(t, t0, t1):
    (s_press_pov if POV else s_press)(t, t0, t1, +1)


# ------------------------------------------------------------------------------------------------- first person (--pov)
POV = "--pov" in args or os.environ.get("POV", "") == "1"
_HEAD_BONE = you.data.bones["head"]
_EYES = next(o for o in you.children if o.name.endswith("Eyes"))
bpy.context.view_layer.update()
_eb = [_EYES.matrix_world @ Vector(c) for c in _EYES.bound_box]
_EYE_ARM = you.matrix_world.inverted() @ (sum(_eb, Vector()) / 8.0)
POV_HIDE = [o for o in you.children if o.type == "MESH" and any(
    k in o.name for k in ("Hair", "Eyebrows", "Eyelashes", "Eyes", "Teeth", "Tongue"))]
POV_SHOWN = {o.name: o.hide_render for o in POV_HIDE}


def pov_cam(t, pitch=-24.0, yaw=0.0, lens=18.0, focus=None):
    """The camera is the viewer's own eyes: it sits where his eyes are and turns with his head."""
    bpy.context.view_layer.update()
    pb = you.pose.bones["head"]
    rel = pb.matrix @ _HEAD_BONE.matrix_local.inverted()
    eye = you.matrix_world @ (rel @ _EYE_ARM)
    rot = you.matrix_world.to_3x3().normalized() @ rel.to_3x3().normalized()
    fwd = rot @ Vector((0, -1, 0))
    side = rot @ Vector((1, 0, 0))
    d = Matrix.Rotation(-math.radians(pitch), 3, side) @ Matrix.Rotation(math.radians(yaw), 3, Vector((0, 0, 1))) @ fwd
    camera(eye + fwd * 0.012, eye + d, lens, focus=focus, fstop=2.2)
    CAM_DATA.clip_start = 0.03
    for o in POV_HIDE:
        o.hide_render = True


POV_STAND = (-0.55, 0.85)     # middle of the room, facing the window wall (the room has no fourth wall behind him)


_BODY_M = next(o for o in you.children if o.name.endswith("Body"))
_HEADVG = _BODY_M.vertex_groups.get("head")
POV_MASK = None
if _HEADVG is not None:      # in first person the inside of his own head would fill the bottom of the frame
    POV_MASK = _BODY_M.modifiers.new("pov: no head", "MASK")
    POV_MASK.vertex_group, POV_MASK.invert_vertex_group, POV_MASK.threshold = "head", True, 0.5
    POV_MASK.show_render = POV_MASK.show_viewport = False


def s_press_pov(t, t0, t1, side, press_at=None):
    """1/2 in first person: the viewer's own hand comes up and the index finger closes one nostril."""
    s_press(t, t0, t1, side, press_at, where=POV_STAND, heading=180.0 - 22.0)
    if POV_MASK is not None:
        POV_MASK.show_render = True
    f = ramp(t, t0, t0 + 0.6)
    pov_cam(t, pitch=lerp(-10.0, -34.0, f), yaw=side * 6.0, lens=17, focus=lerp(1.5, 0.11, f))
    CAM_DATA.dof.aperture_fstop = 6.0


def s_feel(t, t0, t1):
    """3: 'Good chance one side feels more open.'  back inside: one side bright, one side dim."""
    lab(t)
    nose_state(t, 1.0)
    nose_tags(1.0, ramp(t, t0 + 0.4, t0 + 0.8))
    head_cam(t, t0, t1, -20, -10, 0.26, 0.22, 0.02, 0.01, lens=50)


def s_shifts(t, t0, t1):
    """4: 'That's because your nostrils work in shifts.'  a slow arc across the front."""
    lab(t)
    nose_state(t, 1.0)
    nose_tags(1.0, 1.0)
    head_cam(t, t0, t1, 12, -12, 0.34, 0.32, 0.03, 0.03, lens=50, aim=(0, -0.08, 1.565))


def slice_cam(t, t0, t1, depth=-0.068, push=0.004):
    """Look straight into the face with everything in front of the depth cut away: a cross-section of the nose."""
    f = lin(t, t0, t1)
    eye = nose_world((0.0, -0.20 + push * f, 1.566))
    camera(eye, nose_world((0.0, 0.0, 1.566)), 50)
    CAM_DATA.clip_start = (nose_world((0, depth, 1.566)) - eye).length


def s_swell(t, t0, t1):
    """5: 'On the side taking a break, spongy tissue fills with blood and puffs up, so it's partly blocked.'
    a slice through both passages: the resting side's lining swells red, its stream thins."""
    lab(t, sway=False)
    xray(1.0, 0.25)
    f = ramp(t, W("fills") - 0.1, W("puffs") + 0.6)
    flush = 0.0
    for beat in (W("blood"), W("blood") + 0.55):
        flush = max(flush, math.exp(-((t - beat) / 0.16) ** 2))
    swell(-1, 0.15 + 0.85 * f, flush)
    swell(+1, 0.0)
    AIR_SPREAD[0] = 2.8
    airflow(t, 1.0, 1.0 - 0.86 * f)
    tag(TAG_BLOCK, nose_world((-0.006, -0.060, 1.590)), ramp(t, W("partly") - 0.1, W("partly") + 0.25), 0.0032 * NOSE_S, k=1.5)
    slice_cam(t, t0, t1)


def s_other(t, t0, t1):
    """6: 'The other side shrinks and carries more air.'  look inside the open side."""
    lab(t, sway=False)
    show_nose(True, cut=+1)
    xray(1.0, 0.10)
    f = ramp(t, t0 + 0.2, W("carries"))
    swell(+1, 0.35 * (1 - f))
    swell(-1, 1.0)
    airflow(t, 0.55 + 0.45 * f, 0.14)
    head_cam(t, t0, t1, 74, 64, 0.25, 0.22, -0.03, -0.025, lens=50, aim=(0.004, -0.075, 1.568))


def s_swap(t, t0, t1):
    """7/8: 'Then they swap. Your turn.'  the two sides trade places."""
    lab(t)
    f = ramp(t, t0 + 0.15, W("turn") + 0.3)
    nose_state(t, 1.0 - f)
    nose_tags(1.0 - f, 1.0 - min(1.0, 4 * f * (1 - f)) * 0.95)
    head_cam(t, t0, t1, 0, 0, 0.30, 0.27, 0.02, 0.02, lens=50)


def s_chart(t, t0, t1):
    """9: 'Total airflow usually stays fairly steady, so you rarely notice the handoff.'"""
    board(t)
    g = lin(t, t0 + 0.2, t1 - 0.4)
    for o in (CH_L, CH_R, CH_T):
        o.hide_render = g <= 0.005
        o.data.bevel_factor_end = max(g, 0.005)
    CH_AX.hide_render = False
    for o in CH_GRID:
        o.hide_render = False
    for o, v in zip(CH_DOTS, (_flow_l(g), 1 - _flow_l(g), 1.48)):
        o.hide_render = g <= 0.005
        o.location = _gpt(g, v)
    for o in (CH_T_L, CH_L_L, CH_R_L):
        o.hide_render = False
    CH_STEADY.hide_render = t < W("steady") - 0.1
    board_cam(t, t0, t1, z=0.40, d0=2.05, d1=1.9)


def s_later(t, t0, t1):
    """10a: 'Try it again later today,'  the same view of his face as the test, the clock runs on to the afternoon,
    the light swings round, and his finger comes back up to try again."""
    s_press(t, t0, t1, +1, press_at=t1 - 0.75)
    loc, tgt = CAM.location.copy(), Vector((STAND[0] + 0.10, STAND[1] - 0.10, 1.60))   # pan a little right: keep the clock whole
    camera(loc + Vector((0.08, 0, 0.02)), tgt, CAM.data.lens, focus=(loc - tgt).length, fstop=2.8)
    clock_between(t, t0 + 0.1, t1 - 0.6, (7, 10), (13, 40))
    SUN.rotation_euler = (SUN_ROOM.x + math.radians(30) * ramp(t, t0, t1), SUN_ROOM.y, SUN_ROOM.z + math.radians(40) * ramp(t, t0, t1))


def s_switched(t, t0, t1):
    """10b: '... and the open side may have switched.'  now the right side carries the air."""
    lab(t)
    nose_state(t, 0.0)
    nose_tags(0.0, ramp(t, W("switched") - 0.2, W("switched") + 0.2))
    head_cam(t, t0, t1, -16, -24, 0.27, 0.24, 0.01, 0.01, lens=50)


def s_study(t, t0, t1):
    """11: 'A 1977 study found a clear cycle in 72 percent of people.'"""
    board(t)
    f = lin(t, W("clear") - 0.1, W("people") + 0.2)
    n = int(round(72 * smooth(f)))
    lit = set(_order[:n])
    for k, (bd, hd) in enumerate(FIG):
        a = pop(t, t0 + 0.02 * (k % 10) + 0.015 * (k // 10), 0.3)
        for o in (bd, hd):
            o.hide_render = a < 0.05
            o.scale = (a, a, a)
            o.data.materials[0] = TEAL_M if k in lit else GRAY_M
    ST_NUM.data.body = f"{n}%"
    for o in (ST_NUM, ST_T):
        o.hide_render = False
    ST_SUB.hide_render = t < W("people") - 0.2
    board_cam(t, t0, t1, z=0.47, d0=3.05, d1=2.85)


def s_1895(t, t0, t1):
    """12: 'Doctors first described it back in 1895.'"""
    board(t)
    for o in [PAGE, PG_YEAR, PG_T] + PG_LINES:
        o.hide_render = False
    PG_SUB.hide_render = t < W("first") - 0.05
    f = lin(t, t0, t1)
    c = BOARD + Vector((0, 0, 0.55))
    camera(c + Vector((0.18 - 0.22 * f, -2.25 + 0.25 * f, 0.10 - 0.05 * f)), c, 50)


def s_brain(t, t0, t1):
    """13: 'Your brain is thought to set the schedule, sending signals down your nerves.'"""
    lab(t, sway=False)
    xray(1.0, 0.7)
    nose_state(t, 0.0)
    BRAIN_GLOW.hide_render = False
    emitting(BRAIN_M, 5.0 + 6.0 * (0.5 + 0.5 * math.sin(t * 5)))
    g = ramp(t, W("signals") - 0.3, W("nerves") + 0.2)
    for sx, o in NERVES.items():
        o.hide_render = g < 0.02
        o.data.bevel_factor_end = max(g, 0.01)
    t_sig = W("signals") - 0.1
    for k, o in enumerate(SIGNALS):
        sx = +1 if k % 2 == 0 else -1
        u = (t - t_sig - 0.22 * (k // 2)) / 0.7
        o.hide_render = not (0 <= u <= 1)
        if 0 <= u <= 1:
            o.location = nerve_at(sx, u)
    tag(TAG_BRAIN, nose_world((0.0, -0.012, 1.640)), ramp(t, W("brain") - 0.05, W("brain") + 0.3), 0.010 * NOSE_S)
    tag(TAG_THEORY, nose_world((0.0, -0.012, 1.629)), ramp(t, W("thought") - 0.05, W("thought") + 0.3), 0.0062 * NOSE_S)
    head_cam(t, t0, t1, 52, 40, 0.40, 0.34, 0.03, 0.02, lens=50, aim=(0, -0.045, 1.590))


def s_hours(t, t0, t1):
    """14a: 'Shifts change every couple of hours,'  back with him in the room: the clock races through the day and the
    sunlight swings round (time passing shown in the world, not only on a card), a slow push in (reason: hours go by)."""
    daylight(1.0)
    alive(t)
    clock_between(t, t0 + 0.1, t1 - 0.1, (9, 0), (15, 0))
    stand_at(*STAND, heading=math.radians(-8))
    pose(None)
    you.location.z = 0.003 * math.sin(t * 1.6)
    bpy.context.view_layer.update()
    for side in (-1, 1):
        sfx = "_r" if side < 0 else "_l"
        c, tgt, pole = ik["hand" + sfx]
        c.influence, c.use_rotation = 1.0, False
        tgt.location = you.matrix_world @ (Vector((side * 0.21, -0.03, 0.85)) / K)
        pole.location = you.matrix_world @ (Vector((side * 0.9, 0.3, 1.2)) / K)
        curl(side, 0.3)
    f = ramp(t, t0, t1)
    SUN.rotation_euler = (SUN_ROOM.x + math.radians(30) * f, SUN_ROOM.y, SUN_ROOM.z + math.radians(40) * f)
    FACE.data.energy = 18
    FACE.location = Vector((STAND[0] + 0.3, STAND[1] - 1.0, 1.9))
    look(FACE, (STAND[0], STAND[1], 1.6))
    c = Vector((STAND[0] + 0.06, STAND[1] - 0.10, 1.58))
    drift(t, t0, t1, (c + Vector((0.42, -1.25, 0.04)), c + Vector((0.04, 0, 0.0)), 40),
          (c + Vector((0.34, -1.05, 0.03)), c + Vector((0.04, 0, 0.01)), 42), focus_pt=c, fstop=2.8)


def s_couple(t, t0, t1):
    """14: 'Shifts change every couple of hours, though it varies a lot.'"""
    board(t)
    timeline(TL_A, lin(t, t0 + 0.05, t1 - 0.35))
    for o in TL_LBL[:1] + TL_SIDES[:2]:
        o.hide_render = False
    TL_HRS[0].hide_render = False
    board_cam(t, t0, t1, z=0.55, d0=1.95, d1=1.85)


def s_bed(t, t0, t1):
    """15a: 'Asleep, ...'  night, in bed."""
    daylight(0)
    clock(1, 20)
    asleep()
    SLEEP_DUVET.hide_render = False
    for o in ROOM_DUVET:
        o.hide_render = True
    head = Vector((B.BED_X, 2.02, 0.70))
    drift(t, t0, t1, (head + Vector((0.50, -0.38, 0.62)), head, 36), (head + Vector((0.42, -0.30, 0.56)), head, 38),
          focus_pt=head, fstop=2.8)


def s_asleep(t, t0, t1):
    """15b: '... one study found the shifts run about twice as long.'"""
    board(t)
    timeline(TL_A, 1.0)
    timeline(TL_N, lin(t, t0 + 0.1, W("twice") + 0.6))
    for o in TL_LBL + TL_SIDES + TL_HRS[:1]:
        o.hide_render = False
    TL_HRS[1].hide_render = t < W("twice") - 0.05
    board_cam(t, t0, t1, z=0.33, d0=2.25, d1=2.12)


def s_why(t, t0, t1):
    """16/17: 'So what's it all for? Nobody knows yet.'  a slow turn round the head."""
    lab(t)
    nose_state(t, 0.5 + 0.5 * math.cos((t - t0) * 0.9))
    QMARK.hide_render = False
    a = ramp(t, W("knows") - 0.2, W("knows") + 0.3)
    tag(QMARK, nose_world((0.035, -0.125, 1.640)), 0.45 + 0.55 * a, 0.06 * NOSE_S)
    head_cam(t, t0, t1, -40, 10, 0.42, 0.36, 0.06, 0.04, lens=50, aim=(0, -0.08, 1.585))


def s_guesses(t, t0, t1):
    """18/19: 'Rest, germ defense, better smell: all unproven guesses.'"""
    board(t)
    for (card, bar, txt, z), w in zip(CARDS, ("rest", "germ", "better")):
        a = pop(t, W(w) - 0.08)
        for o in (card, bar, txt):
            o.hide_render = a < 0.05
            o.scale = (a, a, a)
    sf = ramp(t, W("unproven") - 0.12, W("unproven") + 0.02)
    stamp(sf, lin(t, W("unproven") + 0.02, W("unproven") + 0.35))
    shake = 0.01 * math.exp(-((t - W("unproven") - 0.03) / 0.08) ** 2) * math.sin(t * 90)
    board_cam(t, t0, t1, z=0.38 + shake, d0=3.2, d1=3.05)     # stamp, cards and caption each get their own space


def s_end(t, t0, t1):
    """20: 'Your nose works in shifts, and nobody knows the job.'  the sides keep trading, the camera pulls back."""
    lab(t)
    nose_state(t, 0.5 + 0.5 * math.cos((t - t0) * 1.1))
    head_cam(t, t0, END, 6, -6, 0.26, 0.46, 0.01, 0.05, lens=50, aim=(0, -0.07, 1.575))


# ------------------------------------------------------------------------------------------------- facts in the 3D scene (owner, Dec 22)
# No flat chart cards: every number and idea is shown with real things in a real space.
NEW_LIGHTS = []

# -- "Total airflow usually stays fairly steady": both passages join behind the nose and go down the throat as one
# stream. The two sides keep trading; the joined stream below never changes.
THROAT_PTS = [(0.0, -0.030, 1.568), (0.0, -0.022, 1.556), (0.0, -0.017, 1.535), (0.0, -0.017, 1.510),
              (0.0, -0.019, 1.485), (0.0, -0.021, 1.460)]
THROAT = _dense(THROAT_PTS, 180)
AIR_T = B.mat("air total", (0.75, 0.95, 1.0), emit=4.5)
THROAT_P = []
for i in range(110):
    me = _streak.copy()
    me.materials.append(AIR_T)
    o = bpy.data.objects.new(f"air total {i}", me)
    bpy.context.collection.objects.link(o)
    o.parent = ROOT
    o.rotation_mode = "QUATERNION"
    o["phase"] = (i * 0.618034) % 1.0
    o["jit"] = (random.uniform(-1, 1), random.uniform(-1, 1))
    o.hide_render = True
    THROAT_P.append(o)


def throat_air(t, show=True):
    pts, acc = THROAT
    for o in THROAT_P:
        o.hide_render = not show
        if not show:
            continue
        u = (o["phase"] + t * 0.55) % 1.0
        i = min(int(u * (len(pts) - 1)), len(pts) - 2)
        p = pts[i].lerp(pts[i + 1], u * (len(pts) - 1) - i)
        d = (pts[i + 1] - pts[i]).normalized()
        jx, jz = o["jit"]
        o.location = p + Vector((jx * 0.0028, jz * 0.0016, 0))
        o.rotation_quaternion = d.to_track_quat("Z", "Y")
        fade = min(u / 0.08, (1 - u) / 0.2, 1.0)
        sz = 1.25 * max(fade, 0.05)
        o.scale = (sz, sz, sz * 4.0)


TAG_TOTAL = label("TOTAL: STEADY", LBL_W)
TAG_HOURS = label("ABOUT 2 HOURS, BUT IT VARIES", LBL_W)
TAG_TWICE = label("SHIFTS RUN ABOUT TWICE AS LONG", LBL_W)
TAG_ASLEEP = label("ASLEEP", LBL_DIM)
TAG_REST2 = label("REST?", LBL_TEAL)
LBL_GOLD = B.mat("label gold", (1.0, 0.80, 0.30), emit=4.0)
TAG_GERM = label("GERM DEFENSE?", LBL_GOLD)
TAG_SMELL = label("BETTER SMELL?", LBL_RED)
LBL_STAMP = B.mat("label stamp", (1.0, 0.12, 0.12), emit=6.0)
TAG_UNPROVEN = label("UNPROVEN", LBL_STAMP)
TAGS += [TAG_TOTAL, TAG_HOURS, TAG_TWICE, TAG_ASLEEP, TAG_REST2, TAG_GERM, TAG_SMELL, TAG_UNPROVEN]


def s_chart3d(t, t0, t1):
    """9: 'Total airflow usually stays fairly steady, so you rarely notice the handoff.'"""
    lab(t, sway=False)
    LIFE["head"] = 0.3
    xray(1.0, 0.45)
    ol = 0.5 + 0.5 * math.cos(2 * math.pi * (t - t0) / 2.7)
    nose_state(t, ol)
    nose_tags(ol, 1.0 - min(1.0, 3.5 * ol * (1 - ol)) * 0.95, spread=0.050, k=1.9)
    throat_air(t, True)
    tag(TAG_TOTAL, nose_world((0.0, -0.065, 1.442)), ramp(t, W("total") - 0.1, W("total") + 0.25), 0.0068 * NOSE_S, k=1.8)
    head_cam(t, t0, t1, 24, 34, 0.38, 0.35, -0.015, -0.02, lens=50, aim=(0, -0.060, 1.515))


# -- "A 1977 study found a clear cycle in 72 percent of people": a crowd of 100 on a floor; 72 light up.
CROWD = Vector((200.0, 0.0, 0.0))
FLOOR_M = B.mat("crowd floor", (0.015, 0.02, 0.035), rough=0.22)
bobj(B.box(CROWD + Vector((0, 0.8, -0.01)), (9, 9, 0.02), FLOOR_M, 0, "crowd floor"))
PERSON_DIM = B.mat("crowd person", (0.30, 0.33, 0.40), rough=0.45, emit=0.15)
CROWD_FIG = []
random.seed(21)
for k in range(100):
    i, j = k % 10, k // 10
    x = -1.0 + i * 0.222 + random.uniform(-0.03, 0.03)
    y = j * 0.24 + random.uniform(-0.03, 0.03)
    s = random.uniform(0.92, 1.08)
    bd = bobj(B.cyl(CROWD + Vector((x, y, 0.12 * s)), 0.055 * s, 0.24 * s, PERSON_DIM, bevel=0.04, verts=20))
    hd = bobj(B.ball(CROWD + Vector((x, y, 0.29 * s)), 0.045 * s, PERSON_DIM))
    CROWD_FIG.append((bd, hd))
_corder = list(range(100))
random.shuffle(_corder)
CR_NUM = bobj(B.text("0%", CROWD + Vector((0, 2.75, 0.80)), 0.75, TEAL_M))
CR_NUM.data.extrude = 0.05
CR_T = bobj(B.text("1977 STUDY", CROWD + Vector((0, 2.75, 1.45)), 0.22, WHITE_M))
CR_SUB = bobj(B.text("HAD A CLEAR CYCLE", CROWD + Vector((0, 2.75, 0.22)), 0.16, WHITE_M))
CR_KEY = lab_light("AREA", 260, (0.85, 0.9, 1.0), CROWD + Vector((0.8, -0.6, 3.2)), CROWD + Vector((0, 1.0, 0)), size=3.0)
CR_RIM = lab_light("AREA", 120, (0.4, 0.7, 1.0), CROWD + Vector((-1.5, 3.8, 2.0)), CROWD + Vector((0, 1.0, 0.2)), size=2.0)
NEW_LIGHTS += [CR_KEY, CR_RIM]


def s_crowd(t, t0, t1):
    """11: 'A 1977 study found a clear cycle in 72 percent of people.'"""
    lab_world()
    CR_KEY.hide_render = CR_RIM.hide_render = False
    HANDHELD[0] = 0.6
    f = lin(t, W("clear") - 0.1, W("people") + 0.2)
    n = int(round(72 * smooth(f)))
    lit = set(_corder[:n])
    for k, (bd, hd) in enumerate(CROWD_FIG):
        a = pop(t, t0 + 0.012 * (k % 10) + 0.03 * (k // 10), 0.3)
        for o in (bd, hd):
            o.hide_render = a < 0.05
            o.scale = (1, 1, max(a, 0.001)) if o is bd else (a, a, a)
            o.data.materials[0] = TEAL_M if k in lit else PERSON_DIM
    CR_NUM.data.body = f"{n}%"
    CR_NUM.hide_render = CR_T.hide_render = False
    CR_SUB.hide_render = t < W("people") - 0.2
    g = lin(t, t0, t1)
    c = CROWD + Vector((0, 1.3, 0.55))
    camera(c + Vector((0.9 - 1.3 * g, -3.3 + 0.5 * g, 1.55 - 0.35 * g)), c + Vector((0, 0, 0.05 * g)), 32,
           focus=4.0, fstop=8)


# -- "Doctors first described it back in 1895": an old journal open on a desk under a lamp.
DESK = Vector((240.0, 0.0, 0.0))
DESK_WOOD = B.mat("old desk", (0.30, 0.16, 0.08), rough=0.45, coat=0.3)
detail(DESK_WOOD, 300, 0.08)
COVER_M = B.mat("book cover", (0.35, 0.06, 0.05), rough=0.6)
detail(PAGE_M, 900, 0.05)
bobj(B.box(DESK + Vector((0, 0.2, 0.725)), (1.6, 0.9, 0.05), DESK_WOOD, 0.01, "desk top"))
bobj(B.box(DESK + Vector((0, 0.8, 1.2)), (3, 0.05, 1.6), B.mat("study wall", (0.10, 0.08, 0.07), rough=0.9), 0, "study wall"))
BOOK_PARTS3 = []
for side, ang in ((-1, 7), (1, -7)):
    BOOK_PARTS3.append(bobj(B.box(DESK + Vector((side * 0.118, 0.12, 0.758)), (0.25, 0.33, 0.012), COVER_M, 0.004, "cover",
                                  rot=(0, math.radians(ang), 0))))
    BOOK_PARTS3.append(bobj(B.box(DESK + Vector((side * 0.112, 0.12, 0.772)), (0.225, 0.31, 0.016), PAGE_M, 0.003, "pages",
                                  rot=(0, math.radians(ang), 0))))
RP = DESK + Vector((0.112, 0.12, 0.781))           # right page surface
BK_YEAR = bobj(B.text("1895", RP + Vector((0, 0.065, 0.0016)), 0.07, INK_M, rot=(0, -7, 0)))
BK_T = bobj(B.text("THE NASAL CYCLE", RP + Vector((0, 0.018, 0.0016)), 0.017, INK_M, rot=(0, -7, 0)))
for o in (BK_YEAR, BK_T):
    o.data.extrude = 0.0
    o.visible_shadow = False         # printed on the page: no raised letters casting a second, ghost number
for side, y0, n in ((-1, 0.25, 9), (1, 0.10, 5)):     # handwriting lines; the right page has the title above them
    for k in range(n):
        w = 0.17 if k % 4 != 3 else 0.10
        bobj(B.box(DESK + Vector((side * 0.112, y0 - k * 0.022, 0.7825)), (w, 0.004, 0.0012), INK_M, 0, "ink line",
                   rot=(0, math.radians(-7 * side), 0)))
INKWELL = bobj(B.cyl(DESK + Vector((0.36, 0.30, 0.78)), 0.03, 0.06, B.mat("inkwell", (0.02, 0.03, 0.05), rough=0.1, coat=1), verts=32))
PEN = bobj(B.cyl(DESK + Vector((0.30, 0.02, 0.757)), 0.0045, 0.17, B.mat("pen", (0.08, 0.06, 0.05), rough=0.3),
                 rot=(math.radians(90), 0, math.radians(35)), verts=16))
BULB_M = B.mat("desk bulb", (1.0, 0.75, 0.40), emit=20.0)
bobj(B.ball(DESK + Vector((-0.42, 0.42, 1.12)), 0.03, BULB_M))
bobj(B.cyl(DESK + Vector((-0.42, 0.42, 0.93)), 0.008, 0.38, B.METAL, verts=16))
bobj(B.cyl(DESK + Vector((-0.42, 0.42, 0.755)), 0.07, 0.015, B.METAL, verts=32))
DESK_LAMP = lab_light("POINT", 35, (1.0, 0.68, 0.38), DESK + Vector((-0.40, 0.38, 1.08)), DESK, 0.05)
DESK_FILL = lab_light("AREA", 6, (0.5, 0.65, 1.0), DESK + Vector((0.6, -0.8, 1.4)), DESK + Vector((0, 0.1, 0.78)), 1.0)
NEW_LIGHTS += [DESK_LAMP, DESK_FILL]
TAG_FIRST = bobj(B.text("FIRST DESCRIBED", RP + Vector((-0.11, 0.30, 0.16)), 0.030, GOLD_M))
TAG_FIRST.data.extrude = 0.002


def s_journal(t, t0, t1):
    """12: 'Doctors first described it back in 1895.'"""
    lab_world()
    DESK_LAMP.hide_render = DESK_FILL.hide_render = False
    DESK_LAMP.data.energy = 35 * (1 + 0.03 * math.sin(t * 13) * math.sin(t * 7.1))   # a little warm flicker
    HANDHELD[0] = 0.8
    for o in BOARD_OBJS:
        if o.location.x > DESK.x - 5:
            o.hide_render = False
    TAG_FIRST.hide_render = t < W("first") - 0.05
    TAG_FIRST.rotation_euler = (math.radians(90), 0, 0)
    g = lin(t, t0, t1)
    c = RP + Vector((-0.05, 0.08, 0.0))
    camera(c + Vector((0.20 - 0.16 * g, -0.62 + 0.14 * g, 0.40 - 0.08 * g)), c + Vector((0, 0.02, 0.04)), 40,
           focus=(Vector((0.2, -0.6, 0.4))).length * (1 - 0.2 * g), fstop=2.8)


# -- "though it varies a lot": the sides swap at uneven times.
SWAPS = [0.0, 0.16, 0.30, 0.68, 0.80]             # fractions of the shot: uneven gaps


def s_varies(t, t0, t1):
    lab(t, sway=False)
    LIFE["head"] = 0.3
    f = lin(t, t0, t1)
    state = ol = 1.0
    for s in SWAPS[1:]:
        d = smooth(min(max((f - s) / 0.07, 0.0), 1.0))
        if d <= 0:
            break
        ol = state + (1 - 2 * state) * d
        if d >= 1:
            state = 1 - state
    nose_state(t, ol)
    nose_tags(ol, 1.0 - min(1.0, 3.5 * ol * (1 - ol)) * 0.95, spread=0.034, k=1.3)
    tag(TAG_HOURS, nose_world((0.0, -0.110, 1.600)), ramp(t, t0 + 0.05, t0 + 0.35), 0.0050 * NOSE_S, k=1.2)
    head_cam(t, t0, t1, -6, 6, 0.33, 0.30, 0.02, 0.02, lens=50, aim=(0, -0.085, 1.570))


# -- "Asleep, one study found the shifts run about twice as long": in bed, an x-ray glow on the sleeping face; the
# clock runs on through the night and the sides swap only once, slowly.
def s_asleep3d(t, t0, t1):
    daylight(0)
    clock_between(t, t0, t1, (1, 20), (5, 20))      # the bedside clock runs on through the night
    asleep()
    SLEEP_DUVET.hide_render = False
    for o in ROOM_DUVET:
        o.hide_render = True
    bpy.context.view_layer.update()
    head = Vector((B.BED_X, 2.02, 0.70))
    clk = Vector((B.NX + 0.10, 2.13, 0.70))
    tgt = head.lerp(clk, 0.35)
    tag(TAG_ASLEEP, tgt + Vector((0.05, -0.10, 0.36)), ramp(t, t0 + 0.1, t0 + 0.4), 0.050, k=1.0)
    tag(TAG_TWICE, tgt + Vector((0.05, -0.10, 0.27)), ramp(t, W("twice") - 0.2, W("twice") + 0.15), 0.036, k=1.0)
    g = lin(t, t0, t1)
    camera(tgt + Vector((0.45 - 0.06 * g, -0.62 + 0.08 * g, 0.98 - 0.05 * g)), tgt + Vector((0, 0, 0.02)), 30,
           focus=(Vector((0.45, -0.62, 0.98))).length, fstop=4.0)     # high enough to clear the duvet


# -- "Rest, germ defense, better smell: all unproven guesses": each guess acted out in the nose, then a stamp.
GERM_M = B.mat("germ", (0.45, 0.95, 0.25), emit=3.0)
GERMS = []
random.seed(31)
for k in range(9):
    g = B.ball((0, 0, 0), 0.0016, GERM_M)
    g.parent = ROOT
    g["off"] = (random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1))
    g["d"] = random.uniform(0, 0.35)
    g.hide_render = True
    GERMS.append(g)
SCENT_M = B.mat("scent", (1.0, 0.45, 0.80), emit=5.0)
SCENT = []
for k in range(14):
    s = B.ball((0, 0, 0), 0.0017, SCENT_M)
    s.parent = ROOT
    s["ph"] = (k * 0.618) % 1.0
    s["j"] = (random.uniform(-1, 1), random.uniform(-1, 1))
    s.hide_render = True
    SCENT.append(s)
SMELL_PTS = _dense([(0.006, -0.112, 1.548), (0.006, -0.095, 1.562), (0.005, -0.075, 1.578), (0.004, -0.058, 1.592),
                    (0.003, -0.048, 1.600)], 120)


def s_guesses3d(t, t0, t1):
    lab(t, sway=False)
    LIFE["head"] = 0.3
    xray(1.0, 0.5)
    nose_state(t, 1.0)
    # rest: the resting side glows and breathes slowly
    tr, tg, ts = W("rest"), W("germ"), W("better")
    pulse = 0.5 + 0.5 * math.sin((t - tr) * 4.0)
    swell(-1, 1.0, 0.6 * pulse * ramp(t, tr - 0.1, tr + 0.2))
    tag(TAG_REST2, nose_world((-0.040, -0.095, 1.555)), ramp(t, tr - 0.1, tr + 0.15), 0.0066 * NOSE_S, k=1.5)
    # germ defense: germs drift toward the open nostril and are caught at its entrance
    for g in GERMS:
        u = ramp(t, tg - 0.1 + g["d"], tg + 0.7 + g["d"])
        g.hide_render = t < tg - 0.1 + g["d"]
        ox, oy, oz = g["off"]
        start = Vector((0.010 + ox * 0.03, -0.20 + oy * 0.02, 1.535 + oz * 0.02))
        stop = Vector((0.010 + ox * 0.004, -0.117, 1.546 + oz * 0.003))
        p = start.lerp(stop, u)
        if u >= 1:
            p += Vector((math.sin(t * 23 + ox * 9), 0, math.sin(t * 19 + oz * 7))) * 0.0006
        g.location = p
        g.scale = (1, 1, 1) if u < 1 else (1.15, 1.15, 1.15)
    tag(TAG_GERM, nose_world((0.050, -0.125, 1.520)), ramp(t, tg - 0.1, tg + 0.15), 0.0066 * NOSE_S, k=1.5)
    # better smell: scent drifts up the open side to the smell patch at the roof of the nose
    pts, acc = SMELL_PTS
    for s in SCENT:
        on = t >= ts - 0.1
        s.hide_render = not on
        if not on:
            continue
        u = (s["ph"] + (t - ts) * 0.6) % 1.0
        i = min(int(u * (len(pts) - 1)), len(pts) - 2)
        jx, jz = s["j"]
        s.location = pts[i].lerp(pts[i + 1], u * (len(pts) - 1) - i) + Vector((jx * 0.0015, 0, jz * 0.0015))
    tag(TAG_SMELL, nose_world((0.045, -0.085, 1.615)), ramp(t, ts - 0.1, ts + 0.15), 0.0066 * NOSE_S, k=1.5)
    # unproven: slams down across the middle
    tu = W("unproven")
    a = ramp(t, tu - 0.12, tu + 0.02)
    shake = 0.004 * math.exp(-((t - tu - 0.03) / 0.08) ** 2) * math.sin(t * 90)
    TAG_UNPROVEN.hide_render = a < 0.05
    if a >= 0.05:
        tag(TAG_UNPROVEN, nose_world((0.0, -0.150, 1.655)), 1.0, 0.0125 * NOSE_S, k=1.0 + 1.2 * (1 - a))
    head_cam(t, t0, t1, 14, 4, 0.40, 0.37, 0.03 + shake, 0.03 + shake, lens=50, aim=(0, -0.085, 1.570))


SHOTS = [
    (0.0, s_hook),
    (SENT[1][0] - 0.08, s_press_r),
    (SENT[2][0] - 0.08, s_press_l),
    (SENT[3][0] - 0.08, s_feel),
    (SENT[4][0] - 0.08, s_shifts),
    (SENT[5][0] - 0.08, s_swell),
    (SENT[6][0] - 0.08, s_other),
    (SENT[7][0] - 0.08, s_swap),
    (SENT[9][0] - 0.08, s_chart3d),
    (SENT[10][0] - 0.08, s_later),
    (WA("and", SENT[10][0]) - 0.08, s_switched),
    (SENT[11][0] - 0.08, s_crowd),
    (SENT[12][0] - 0.08, s_journal),
    (SENT[13][0] - 0.08, s_brain),
    (SENT[14][0] - 0.08, s_hours),
    (W("though") - 0.08, s_varies),
    (SENT[15][0] - 0.08, s_bed),
    (WA("one", SENT[15][0]) - 0.06, s_asleep3d),
    (SENT[16][0] - 0.08, s_why),
    (SENT[18][0] - 0.08, s_guesses3d),
    (SENT[20][0] - 0.08, s_end),
]
SHOTS = [(max(0.0, a), f) for a, f in SHOTS]
CUTS = [a for a, _ in SHOTS[1:]]


# Reactions on the face, placed on the narration: (start, end, brow up, smile)
FACE_BEATS = [
    (W("sniff") + 0.1, SENT[2][0] + 0.4, 0.45, 0.0),        # testing: which side is open?
    (SENT[10][0] + 0.3, WA("and", SENT[10][0]) - 0.1, 0.35, 0.35),   # trying again later
]


def frame(t):
    AIR_SPREAD[0] = 1.0
    hide_all()
    for o in POV_HIDE:
        o.hide_render = POV_SHOWN[o.name]
    if POV_MASK is not None:
        POV_MASK.show_render = False
    CAM_DATA.clip_start = 0.005
    LIFE["amount"], LIFE["head"] = 1.0, 1.0
    CAM_TARGET[0] = None
    for o in NEW_LIGHTS + THROAT_P + GERMS + SCENT:
        o.hide_render = True
    for i, (t0, fn) in enumerate(SHOTS):
        t1 = SHOTS[i + 1][0] if i + 1 < len(SHOTS) else END
        if t < t1 or i == len(SHOTS) - 1:
            fn(t, t0, t1)
            if abs(you.rotation_euler.x) < 0.5:
                life.clear_body(you, ik, K)
            reach = [(ik[b][1], -1 if b.endswith("r") else 1) for b in ik if ik[b][0].influence > 0]
            life.apply(you, t, LIFE["amount"], LIFE["head"], reach=reach, follow=[ik[b][1] for b in ik],
                       view_layer=bpy.context.view_layer, lying=abs(you.rotation_euler.x) > 0.5)
            life.face(you, *life.beats(t, FACE_BEATS))
            if fn not in (s_swell,):                       # the cross-section is cut at an exact depth: keep it still
                LOOK.camera_life(CAM, CAM_TARGET[0], t, t0, t1, i)
            for o in TAGS + [QMARK]:          # labels turn to the camera this shot has just placed
                if not o.hide_render:
                    o.rotation_euler = (CAM.location - o.location).to_track_quat("Z", "Y").to_euler()
            keep_tags_in_frame()
            handheld(t, HANDHELD[0] * 1.5)
            return


def keep_tags_in_frame(margin=0.06):
    """No label is ever cut by the edge of the picture: slide any that pokes out back inside, along the camera's
    own left-right (and up-down) direction, keeping its size."""
    from bpy_extras.object_utils import world_to_camera_view
    for _ in range(3):
        bpy.context.view_layer.update()
        moved = False
        cm = CAM.matrix_world.to_3x3().normalized()
        right, up = cm @ Vector((1, 0, 0)), cm @ Vector((0, 1, 0))
        for o in TAGS + [QMARK]:
            if o.hide_render:
                continue
            pts = [world_to_camera_view(S, CAM, o.matrix_world @ Vector(c)) for c in o.bound_box]
            x0, x1 = min(p.x for p in pts), max(p.x for p in pts)
            y0, y1 = min(p.y for p in pts), max(p.y for p in pts)
            dx = (margin - x0) if x0 < margin else ((1 - margin) - x1 if x1 > 1 - margin else 0.0)
            dy = (margin - y0) if y0 < margin else ((1 - margin) - y1 if y1 > 1 - margin else 0.0)
            if dx == 0.0 and dy == 0.0:
                continue
            depth = max(0.01, sum(p.z for p in pts) / len(pts))
            vf = CAM.data.view_frame(scene=S)                       # the frame's corners at distance 1 (|z| = 1)
            dist1 = abs(vf[0].z)
            fw = (max(v.x for v in vf) - min(v.x for v in vf)) / dist1 * depth
            fh = (max(v.y for v in vf) - min(v.y for v in vf)) / dist1 * depth
            o.location += right * dx * fw + up * dy * fh
            moved = True
        if not moved:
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

if "--cues" in args:
    print(json.dumps({"cuts": [round(c, 3) for c in CUTS],
                      "shots": [(round(a, 3), f.__name__) for a, f in SHOTS],
                      "words": {w: round(W(w), 3) for w in ("sniff", "switch", "blood", "puffs", "partly", "swap", "turn",
                                                             "steady", "switched", "72", "1895", "signals", "nerves",
                                                             "twice", "rest", "germ", "better", "unproven")}}))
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
