"""Motion check: a frame-by-frame audit of the character, run without rendering.

    python videos/sci_00X.py -- OUT --check [--fps 15]

For every checked moment it poses the scene exactly as the render would, then measures:
  joints   elbows and knees bending the wrong way or twisting off their hinge, wrists and the neck bent too far,
           the back bent too far
  contact  hand and forearm skin sinking into the torso, head, legs or the other arm, or into big set pieces
           (walls, floors, beds, desks)
  smooth   sudden jolts: a hand or the head changing speed faster than a real body moves, inside one shot

It prints a short report and writes OUT/motioncheck.json. A clean video prints "motion check: clean".
"""
from __future__ import annotations

import json
import math
import os

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from bpy_extras.object_utils import world_to_camera_view


def _seen(pt):
    """True if this world point is inside the active camera's picture (and in front of it)."""
    sc = bpy.context.scene
    if sc.camera is None:
        return True
    v = world_to_camera_view(sc, sc.camera, pt)
    return v.z > 0 and -0.02 <= v.x <= 1.02 and -0.02 <= v.y <= 1.02

DEEP = 0.015          # skin more than 1.5 cm inside another surface counts as passing through it
HINGES = {"lowerarm_l": "upperarm_l", "lowerarm_r": "upperarm_r", "calf_l": "thigh_l", "calf_r": "thigh_r"}
BENDS = {   # bone: (parent, most a real body allows, in degrees)
    "hand_l": ("lowerarm_l", 80), "hand_r": ("lowerarm_r", 80),
    "head": ("spine_03", 85),          # head + neck together against the chest
    "foot_l": ("calf_l", 55), "foot_r": ("calf_r", 55),
}
TORSO = {"pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r",
         "thigh_l", "calf_l", "foot_l", "ball_l", "thigh_r", "calf_r", "foot_r", "ball_r"}
JOLT_HAND, JOLT_HEAD = 60.0, 25.0    # m/s^2, body-relative; a fast real gesture stays under these


def _rel(arm, child, parent):
    """Rotation of child against parent, relative to the rest pose (constraints included)."""
    pb, pp = arm.pose.bones[child], arm.pose.bones[parent]
    rest = pp.bone.matrix_local.inverted() @ pb.bone.matrix_local
    pose = pp.matrix.inverted() @ pb.matrix
    return (rest.inverted() @ pose).to_quaternion()


def _angle(q):
    return math.degrees(2 * math.acos(min(1.0, abs(q.w))))


def _parts(body):
    """Vertex index sets: hand+forearm per side, upper arm per side, and the rest of the body."""
    names = {g.index: g.name for g in body.vertex_groups}
    side = {"l": set(), "r": set()}
    upper = {"l": set(), "r": set()}
    rest = set()
    for v in body.data.vertices:
        if not v.groups:
            continue
        g = max(v.groups, key=lambda x: x.weight)
        n = names.get(g.group, "")
        PART_OF[v.index] = n
        if n in TORSO:
            rest.add(v.index)
        elif n.startswith("upperarm_"):
            upper[n[-1]].add(v.index)
        elif n.endswith(("_l", "_r")):
            side[n[-1]].add(v.index)
    return side, upper, rest


PART_OF = {}   # vertex index -> bone group name (filled by _parts)


def _tree(coords, polys, keep):
    faces = [p for p in polys if all(i in keep for i in p)]
    used = sorted({i for f in faces for i in f})
    remap = {o: n for n, o in enumerate(used)}
    return _T(BVHTree.FromPolygons([coords[i] for i in used], [[remap[i] for i in f] for f in faces]), faces)


class _T:   # BVHTree has no attributes of its own; keep the face list beside it
    def __init__(self, tree, faces):
        self.tree, self.faces = tree, faces


def _inside(tree, pts, limit=DEEP, near=0.06):
    """(depth, part): how deep the deepest point sits under the surface (0 if none deeper than limit), and which part."""
    faces = getattr(tree, "faces", None)
    tree = getattr(tree, "tree", tree)
    worst, part = 0.0, ""
    for p in pts:
        hit = tree.find_nearest(p, near)
        if hit[0] is None:
            continue
        loc, nor, idx, dist = hit
        if (p - loc).dot(nor) < 0 and dist > limit and dist > worst:
            worst = dist
            part = PART_OF.get(faces[idx][0], "") if faces else ""
    return worst, part


def _big_props(arm):
    mine = set(arm.children_recursive) | {arm}
    out = []
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or o in mine or o.hide_render or not o.visible_get():
            continue
        if max(o.dimensions) > 0.45:            # walls and floors are flat planes: keep them too
            out.append(o)
    return out


def run(arm, frame, end, fps, shots, out_dir):
    """arm: the character. frame(t): poses the scene. shots: shot start times (jolts are not checked across a cut)."""
    body = next(o for o in arm.children if o.name.endswith("_Body"))
    for m in body.modifiers:     # skin hidden under clothes is still skin: keep every vertex so indices line up
        if m.type in ("MASK", "DECIMATE", "WELD"):
            m.show_viewport = False
    side, upper, rest = _parts(body)
    polys = [tuple(p.vertices) for p in body.data.polygons]
    dg = bpy.context.evaluated_depsgraph_get()
    cuts = sorted(shots)
    issues, track = [], {}
    n = int(end * fps)
    hinge_axis = {}
    samples = []
    span = [float(x) for x in os.environ.get("MC_SPAN", "").split("-") if x]   # MC_SPAN=3.4-7.5: only these seconds
    for k in range(n):
        t = k / fps
        if span and not (span[0] <= t <= span[1]):
            samples.append(None)
            continue
        frame(t)
        bpy.context.view_layer.update()
        if not body.visible_get() or body.hide_render:
            samples.append(None)
            continue
        dg = bpy.context.evaluated_depsgraph_get()
        ev = body.evaluated_get(dg)
        mesh = ev.to_mesh()
        mw = body.matrix_world
        coords = [mw @ v.co for v in mesh.vertices]
        if len(coords) != len(body.data.vertices):
            raise RuntimeError(f"body mesh changed size ({len(coords)} vs {len(body.data.vertices)}): {[m.type for m in body.modifiers]}")
        ev.to_mesh_clear()
        # joints
        rec = {"t": round(t, 3), "hinge": {}, "bend": {}}
        for b, p in HINGES.items():   # where the lower bone points, in the upper bone's own frame
            up, lo = arm.pose.bones[p], arm.pose.bones[b]
            d = (up.matrix.to_3x3().inverted() @ (lo.tail - lo.head)).normalized()
            rec["hinge"][b] = d[:]
        for b, (p, lim) in BENDS.items():
            if b == "head":
                q = _rel(arm, "neck_01", "spine_03") @ _rel(arm, "head", "neck_01")
            else:
                q = _rel(arm, b, p)
            a = _angle(q)
            if a > lim and _seen(arm.matrix_world @ arm.pose.bones[b].head):
                rec["bend"][b] = round(a)
        back = _angle(_rel(arm, "spine_01", "pelvis") @ _rel(arm, "spine_02", "spine_01") @ _rel(arm, "spine_03", "spine_02"))
        if back > 70:
            rec["bend"]["back"] = round(back)
        # contact: each hand/forearm against the body (minus its own upper arm) and the other arm
        rec["contact"] = {}
        body_tree = _tree(coords, polys, rest)
        for s, o in (("l", "r"), ("r", "l")):
            pts = [p for p in [coords[i] for i in side[s]][::3] if _seen(p)]
            if not pts:
                continue
            d, part = _inside(body_tree, pts)
            other = _tree(coords, polys, side[o] | upper[o])
            d2, part2 = _inside(other, pts)
            if max(d, d2) > 0:
                rec["contact"][f"arm_{s} into {part if d >= d2 else part2}"] = round(max(d, d2) * 100, 1)
        hand_pts = [p for p in [coords[i] for s in "lr" for i in side[s]][::4] if _seen(p)] or [coords[next(iter(side["l"]))]]
        lo = Vector([min(p[j] for p in hand_pts) for j in range(3)]) - Vector((0.3,) * 3)
        hi = Vector([max(p[j] for p in hand_pts) for j in range(3)]) + Vector((0.3,) * 3)
        whole = []
        for o in arm.children:
            if o.type != "MESH" or o.hide_render or o.name.endswith(("_Eyes", "_Teeth", "_Tongue", "_Eyelashes", "_Eyebrows")):
                continue
            if o is body:
                pts = coords[::5]
            else:
                oe = o.evaluated_get(dg)
                om = oe.to_mesh()
                pts = [o.matrix_world @ v.co for v in om.vertices][::2]
                oe.to_mesh_clear()
            pts = [p for p in pts if _seen(p)]
            if pts:
                whole.append((o.name.split("_")[-1].lower(), pts))
        allp = [p for _, ps in whole for p in ps] + hand_pts
        lo = Vector([min(p[j] for p in allp) for j in range(3)]) - Vector((0.3,) * 3)
        hi = Vector([max(p[j] for p in allp) for j in range(3)]) + Vector((0.3,) * 3)
        for prop in _big_props(arm):
            bb = [prop.matrix_world @ Vector(c) for c in prop.bound_box]
            if any(max(c[j] for c in bb) < lo[j] or min(c[j] for c in bb) > hi[j] for j in range(3)):
                continue
            pe = prop.evaluated_get(dg)
            pm = pe.to_mesh()
            tr = BVHTree.FromPolygons([prop.matrix_world @ v.co for v in pm.vertices], [tuple(p.vertices) for p in pm.polygons])
            pe.to_mesh_clear()
            d, _ = _inside(tr, hand_pts, limit=0.02)
            if d:
                rec["contact"][f"hand into {prop.name}"] = round(d * 100, 1)
            # the whole person, clothes and hair included: shoulders, back, head, elbows, feet into walls and furniture
            for nm, pts in whole:
                d, _ = _inside(tr, pts, limit=0.015)
                if d:
                    rec["contact"][f"{nm} into {prop.name}"] = round(d * 100, 1)
        # smoothness: positions relative to the pelvis
        pel = arm.matrix_world @ arm.pose.bones["pelvis"].head
        rec["pos"] = {b: (arm.matrix_world @ arm.pose.bones[b].tail - pel)[:] for b in ("hand_l", "hand_r", "head")}
        rec["seen"] = {b: _seen(arm.matrix_world @ arm.pose.bones[b].tail) for b in ("hand_l", "hand_r", "head",
                                                                                         "lowerarm_l", "lowerarm_r", "calf_l", "calf_r")}
        samples.append(rec)

    # hinge: an elbow or knee bends one way only. The upper bone's +Y runs along it; the bend direction is where the
    # lower bone leans off that line. Most bent moments share one direction (the real one); a big bend far from it
    # is bending the wrong way. Forearm roll is natural and not counted.
    for b in HINGES:
        rows = [(s, Vector(s["hinge"][b])) for s in samples if s]
        lean = [Vector((v.x, 0, v.z)) for _, v in rows if math.degrees(math.acos(max(-1, min(1, v.y)))) > 30]
        if not lean:
            continue
        ref = sum(lean, Vector()).normalized()
        for s, v in rows:
            bend = math.degrees(math.acos(max(-1, min(1, v.y))))
            if not s["seen"].get(b, True):
                continue
            if bend > 155:
                s["bend"][f"{b} too far"] = round(bend)
            if bend > 15:
                off = math.degrees(Vector((v.x, 0, v.z)).normalized().angle(ref))
                if off > 75:
                    s["bend"][f"{b} wrong way"] = round(bend)

    def cut_between(a, b):
        return any(a < c <= b for c in cuts)

    for k in range(2, len(samples)):
        a, b, c = samples[k - 2], samples[k - 1], samples[k]
        if not (a and b and c) or cut_between(a["t"], c["t"]):
            continue
        for bone, lim in (("hand_l", JOLT_HAND), ("hand_r", JOLT_HAND), ("head", JOLT_HEAD)):
            acc = (Vector(c["pos"][bone]) - 2 * Vector(b["pos"][bone]) + Vector(a["pos"][bone])).length * fps * fps
            if acc > lim and b["seen"].get(bone, True):
                b.setdefault("jolt", {})[bone] = round(acc)

    for s in samples:
        if not s:
            continue
        found = {**s["bend"], **s["contact"], **{f"{k} jolt": v for k, v in s.get("jolt", {}).items()}}
        if found:
            issues.append({"t": s["t"], **found})
    report = _summarise(issues)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "motioncheck.json"), "w") as f:
        json.dump({"fps": fps, "issues": issues, "summary": report}, f, indent=1)
    print("motion check:", "clean" if not report else "", flush=True)
    for line in report:
        print("  " + line, flush=True)
    return issues


def _summarise(issues):
    """Group the same problem over neighbouring moments into one line: 'hand_l into body 12.0-12.6 s (max 3.1)'."""
    spans = {}
    for i in issues:
        for k, v in i.items():
            if k == "t":
                continue
            spans.setdefault(k, []).append((i["t"], v))
    out = []
    for k, pts in spans.items():
        group = [pts[0]]
        for p in pts[1:] + [None]:
            if p and p[0] - group[-1][0] < 0.4:
                group.append(p)
                continue
            out.append((group[0][0], f"{k} {group[0][0]:.1f}-{group[-1][0]:.1f} s (max {max(g[1] for g in group)})"))
            group = [p] if p else []
    return [line for _, line in sorted(out)]


def inspect(arm, frame, times, out_dir):
    """Quick grey renders of the character alone from the front, side and back at each time (to see a flagged moment)."""
    import bpy as _b
    sc = _b.context.scene
    mine = set(arm.children_recursive) | {arm}
    cam_data = _b.data.cameras.new("inspect")
    cam_data.lens = 35
    cam = _b.data.objects.new("inspect", cam_data)
    sc.collection.objects.link(cam)
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "OBJECT"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 600, 800, 100
    sc.use_nodes = False if hasattr(sc, "use_nodes") else None
    try:
        sc.render.use_compositing = False
    except Exception:
        pass
    os.makedirs(out_dir, exist_ok=True)
    for t in times:
        frame(t)
        hidden = []
        for o in sc.objects:
            if o.type == "MESH" and o not in mine and not o.hide_render:
                o.hide_render = True
                hidden.append(o)
        for o in arm.children:
            o.color = (0.85, 0.55, 0.45, 1) if o.name.endswith("_Body") else (0.35, 0.45, 0.7, 1)
        _b.context.view_layer.update()
        mw = arm.matrix_world
        centre = mw @ arm.pose.bones["spine_02"].head
        fwd = (mw.to_3x3() @ Vector((0, -1, 0))).normalized()
        side = (mw.to_3x3() @ Vector((1, 0, 0))).normalized()
        up = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
        frames = []
        for name, d in (("front", fwd), ("side", side), ("back", -fwd), ("side2", -side)):
            cam.location = centre + d * 2.6 + up * 0.1
            cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
            sc.camera = cam
            path = os.path.join(out_dir, f"i{t:05.2f}_{name}.png")
            sc.render.filepath = path
            _b.ops.render.render(write_still=True)
            frames.append(path)
        for o in hidden:
            o.hide_render = False
        print("inspect", t, frames, flush=True)
