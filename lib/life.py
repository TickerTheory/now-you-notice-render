"""Make the person look alive instead of posed: a layer added on top of every shot, after the shot has set its pose.

- breathing (chest and shoulders), a slow weight shift in the hips, small head movements that settle on a new
  direction every couple of seconds (the eyes stay where the shot put them, as real eyes do when the head moves)
- the body joins in when a hand is raised: that shoulder lifts, the chest turns and leans a little toward it, and
  the head tilts to meet a hand near the face
- expressions: the MakeHuman model has no smile or brow shapes, so add_expressions() builds two from the face
  geometry (brow_up, smile). face(arm, brow, smile) sets them.

Everything is a function of time only, so any frame can be rendered alone, in any order, with motion blur.
Measured on this rig (person faces -y): spine X+ bends forward, Y turns, Z+ leans to the person's right (-x);
head X+ nods down, Y turns, Z tilts; clavicle_l Z+ and clavicle_r Z- lift the shoulder.
"""
import math
import random
from mathutils import Matrix, Quaternion, Vector


# ------------------------------------------------------------------------------------------------- expressions
def _fall(d, r):
    if d >= r:
        return 0.0
    k = 1 - (d / r) ** 2
    return k * k


def _brow(p, s, wide=False):
    """Weight of a vertex for one brow (s = +1 left, -1 right)."""
    if p.y > -0.095 or p.z < 1.548:
        return 0.0
    dx, dz = (p.x - s * 0.034) / (0.034 if wide else 0.028), (p.z - 1.566) / 0.024
    w = _fall(math.hypot(dx, dz), 1.0)
    return w * min(1.0, (p.z - 1.548) / 0.010)       # the eyelids below the brow stay put


def _smile(p, s):
    if p.y > -0.10:
        return Vector()
    corner = Vector((s * 0.026, -0.136, 1.487))
    cheek = Vector((s * 0.033, -0.128, 1.506))
    w1, w2 = _fall((p - corner).length, 0.026), _fall((p - cheek).length, 0.020)
    return Vector((s * 0.0042, 0.0036, 0.0055)) * w1 + Vector((s * 0.0010, -0.0025, 0.0032)) * w2


def add_expressions(arm):
    """Build brow_up and smile shape keys on the face (and brow_up on the eyebrows). Safe to call twice."""
    for o in arm.children:
        if o.type != "MESH":
            continue
        n = o.name
        body, brows = n.endswith("Body"), n.endswith("Eyebrows")
        if not (body or brows):
            continue
        if not o.data.shape_keys:
            o.shape_key_add(name="Basis", from_mix=False)
        kb = o.data.shape_keys.key_blocks
        base = [v.co.copy() for v in kb[0].data]
        if "brow_up" not in kb:
            k = o.shape_key_add(name="brow_up", from_mix=False)
            for i, p in enumerate(base):
                w = max(_brow(p, 1, brows), _brow(p, -1, brows))
                k.data[i].co = p + Vector((0, 0.0010 * w, 0.0075 * w))
        if body and "smile" not in kb:
            k = o.shape_key_add(name="smile", from_mix=False)
            for i, p in enumerate(base):
                k.data[i].co = p + _smile(p, 1) + _smile(p, -1)
        for nm in ("brow_up", "smile"):
            if nm in kb:
                kb[nm].slider_min, kb[nm].slider_max = 0.0, 1.0


def face(arm, brow=0.0, smile=0.0):
    for o in arm.children:
        keys = o.data.shape_keys if o.type == "MESH" else None
        if not keys:
            continue
        for nm, v in (("brow_up", brow), ("smile", smile)):
            if nm in keys.key_blocks:
                keys.key_blocks[nm].value = max(0.0, min(1.0, v))


def beats(t, marks):
    """marks: [(start, end, brow, smile)]. Each eases in over 0.25 s and out over 0.4 s. Returns (brow, smile)."""
    b = s = 0.0
    for a, z, bw, sm in marks:
        if a - 0.01 <= t <= z + 0.4:
            k = min(1.0, (t - a) / 0.25) if t < a + 0.25 else (1.0 if t <= z else 1 - (t - z) / 0.4)
            k = max(0.0, k)
            k = k * k * (3 - 2 * k)
            b, s = max(b, bw * k), max(s, sm * k)
    return b, s


# ------------------------------------------------------------------------------------------------- body
def _n(t, seed, f):
    """Smooth, uneven drift in about -1..1."""
    return (math.sin(t * f + seed * 1.7) + 0.55 * math.sin(t * f * 2.13 + seed * 3.1)
            + 0.3 * math.sin(t * f * 3.71 + seed * 5.3)) / 1.85


random.seed(11)
_GAZE = []
_g = -1.0
while _g < 200:
    _GAZE.append((_g, random.uniform(-7, 7), random.uniform(-2.5, 3.0)))
    _g += random.uniform(1.4, 3.2)


def _gaze(t):
    """Head direction (yaw, pitch in degrees): holds, then turns to a new one in about 0.5 s with a small settle."""
    yaw = pitch = 0.0
    prev = (0.0, 0.0)
    for gt, y, p in _GAZE:
        if gt > t:
            break
        f = min(1.0, (t - gt) / 0.5)
        f = 1 - (1 - f) ** 3 + 0.06 * math.sin(math.pi * f) * (1 - f)    # quick start, gentle landing
        yaw, pitch = prev[0] + (y - prev[0]) * f, prev[1] + (p - prev[1]) * f
        prev = (y, p)
    return yaw, pitch


_LEFT = {}    # bone -> (value we wrote, value before) so a pose left in place is never added to twice


def _q(pb):
    if pb.rotation_mode == "QUATERNION":
        return pb.rotation_quaternion.copy()
    if pb.rotation_mode == "AXIS_ANGLE":
        a = pb.rotation_axis_angle
        return Quaternion((a[1], a[2], a[3]), a[0])
    return pb.rotation_euler.to_quaternion()


def _set(pb, q):
    if pb.rotation_mode == "QUATERNION":
        pb.rotation_quaternion = q
    elif pb.rotation_mode == "AXIS_ANGLE":
        ax, ang = q.to_axis_angle()
        pb.rotation_axis_angle = (ang, *ax)
    else:
        pb.rotation_euler = q.to_euler(pb.rotation_mode, pb.rotation_euler)


def _undo(arm):
    for key, (wrote, before) in list(_LEFT.items()):
        a, b = key
        if a != arm.name or b not in arm.pose.bones:
            continue
        pb = arm.pose.bones[b]
        if _q(pb).rotation_difference(wrote).angle < 1e-6:     # the shot did not reset this bone: take ours off
            _set(pb, before)
    _LEFT.clear()


def _add(arm, bone, x=0.0, y=0.0, z=0.0):
    pb = arm.pose.bones.get(bone)
    if pb is None or (abs(x) + abs(y) + abs(z)) < 1e-4:
        return
    before = _q(pb)
    d = (Quaternion((0, 1, 0), math.radians(y)) @ Quaternion((1, 0, 0), math.radians(x))
         @ Quaternion((0, 0, 1), math.radians(z)))
    new = before @ d
    _set(pb, new)
    _LEFT[(arm.name, bone)] = (_q(pb), before)


def _head_matrix(arm):
    return arm.matrix_world @ arm.pose.bones["head"].matrix


def apply(arm, t, amount=1.0, head=1.0, reach=(), follow=(), view_layer=None, lying=False):
    """Add life to the pose the shot has just set.
    amount: the whole layer (0 = off). head: head movement only (lower it while a hand holds something to the head).
    reach: [(target object, side)] active hand targets, side +1 left / -1 right; the body leans into them.
    follow: objects (hand targets, held props) that should move with the head when they are close to it,
    so a hand on the nose or the top of the head stays exactly where it was placed."""
    _undo(arm)
    if amount <= 0 or arm.hide_render:
        return
    vl = view_layer
    if vl is not None:
        vl.update()
    h0 = _head_matrix(arm)
    a = amount
    # breathing: about 15 breaths a minute, never exactly regular
    br = math.sin(2 * math.pi * t / 4.1 + 0.8 * math.sin(t * 0.23))
    _add(arm, "spine_03", x=-0.9 * br * a)
    _add(arm, "spine_02", x=-0.4 * br * a)
    _add(arm, "clavicle_l", z=0.9 * br * a)
    _add(arm, "clavicle_r", z=-0.9 * br * a)
    if not lying:
        # weight shift: the hips drift and the chest counters, so the head stays roughly level
        sw = _n(t, 1, 0.21)
        _add(arm, "pelvis", z=1.1 * sw * a, y=0.9 * _n(t, 2, 0.15) * a)
        _add(arm, "spine_01", z=-0.6 * sw * a)
        _add(arm, "spine_03", z=-0.4 * sw * a)
    # the body reaches with the hand
    lean_y = lean_z = 0.0
    for tgt, side in reach:
        if tgt is None:
            continue
        p = arm.matrix_world.inverted() @ tgt.matrix_world.to_translation()
        up = max(0.0, min(1.0, (p.z - 1.05) / 0.35))
        fwd = max(0.0, min(1.0, (-p.y - 0.15) / 0.35))
        _add(arm, "clavicle_l" if side > 0 else "clavicle_r", z=side * 4.0 * up * a)
        lean_y += side * 3.0 * max(up, fwd) * a         # turn the chest toward the working hand
        lean_z += -side * 1.6 * up * a                  # and lean a touch toward it
        _add(arm, "spine_02", x=1.5 * fwd * a)
    if lean_y or lean_z:
        _add(arm, "spine_03", y=lean_y, z=lean_z)
    # head: settles on a new direction now and then, plus a little drift; neck carries 40 % of the turn
    yaw, pitch = _gaze(t)
    hy = (yaw + 1.2 * _n(t, 4, 0.33)) * a * head - lean_y * 0.6
    hx = (pitch + 1.0 * _n(t, 5, 0.29)) * a * head
    hz = (0.9 * _n(t, 6, 0.24)) * a * head - lean_z * 0.5
    for tgt, side in reach:                              # tilt to meet a hand at the face
        if tgt is None:
            continue
        p = arm.matrix_world.inverted() @ tgt.matrix_world.to_translation()
        near = max(0.0, 1 - (Vector((p.x, p.y, p.z - 1.52)).length - 0.08) / 0.12)
        hz += -side * 3.0 * near * a
    _add(arm, "neck_01", x=0.4 * hx, y=0.4 * hy, z=0.4 * hz)
    _add(arm, "head", x=0.6 * hx, y=0.6 * hy, z=0.6 * hz)
    if follow and vl is not None:
        vl.update()
        h1 = _head_matrix(arm)
        move = h1 @ h0.inverted()
        c = h0.to_translation()
        for o in follow:
            if o is not None and (o.matrix_world.to_translation() - c).length < 0.24:
                o.matrix_world = move @ o.matrix_world


def clear_body(arm, ik, scale, out=0.06):
    """The adult build is broader through the chest and hips than the poses were made for: a hand held low by the
    side would sit inside the ribs, hips or thigh. Move each active low hand target out from the body (person's own
    space, metres; scale = metres per armature unit), fading out as the hand rises past the waist."""
    import bpy
    bpy.context.view_layer.update()          # the shot has just moved the targets: read where they are now
    mw = arm.matrix_world
    inv = mw.inverted()
    for bone, item in ik.items():
        c, tgt = item[0], item[1]
        if c.influence <= 0 or not bone.startswith("hand"):
            continue
        side = 1 if bone.endswith("_l") else -1
        p = (inv @ tgt.matrix_world.to_translation()) * scale    # inv already holds the armature's scale
        low = max(0.0, min(1.0, (1.25 - p.z) / 0.25))
        near = max(0.0, min(1.0, (0.40 - side * p.x) / 0.12))     # only hands close in to the body (thighs included)
        if low * near <= 0:
            continue
        p.x += side * out * low * near
        tgt.location = mw @ (p / scale)
