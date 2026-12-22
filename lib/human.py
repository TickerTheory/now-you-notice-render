"""Load a realistic, rigged person into the current Blender scene.

The person comes from the CC0 build of MakeHuman assets published by
github.com/kblood/CharacterCreator (output/*.glb: body, clothes, hair and
walk/idle clips; all CC0, commercial use allowed, no attribution needed).
fetch() downloads the files once into blender/assets/human (git-ignored).
"""
import os, urllib.request
import bpy

BASE = "https://raw.githubusercontent.com/kblood/CharacterCreator/master/output/"
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "human")
PARTS = ["base_body_anim.glb", "clothing_tshirt.glb", "clothing_jeans.glb",
         "clothing_shoes.glb", "hair_short02.glb"]


def fetch(parts=PARTS, folder=HERE):
    os.makedirs(folder, exist_ok=True)
    for p in parts:
        path = os.path.join(folder, p)
        if not os.path.exists(path):
            urllib.request.urlretrieve(BASE + p, path)
    return folder


def person(name="Zach", parts=PARTS, folder=None, shirt=None, pants=None, hair=None, skin=None):
    """Import body + outfit, put every mesh on ONE armature, return the armature.
    shirt/pants/hair/skin: optional RGB tints (0..1)."""
    folder = folder or fetch(parts)
    main = None
    for p in parts:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=os.path.join(folder, p))
        new = set(bpy.data.objects) - before
        arm = next(o for o in new if o.type == "ARMATURE")
        for o in [o for o in new if o.type == "MESH" and o.parent is None]:
            new.discard(o)                                 # glTF bone-shape helper
            bpy.data.objects.remove(o)
        if main is None:
            main = arm
            continue
        for o in new:
            if o.type == "MESH":
                o.parent = main
                for m in o.modifiers:
                    if m.type == "ARMATURE":
                        m.object = main
        bpy.data.objects.remove(arm)
    main.name = name
    for o in main.children:
        o.name = f"{name}_{o.name.split('.')[0]}"
        for slot in o.material_slots:
            _tint(slot.material, o.name, shirt, pants, hair, skin)
    if main.animation_data:
        main.animation_data.action = None
    for pb in main.pose.bones:                     # rest pose (A-pose), not the last clip frame
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)
        pb.scale = (1, 1, 1)
    for o in main.children:                        # the import leaves every morph at 1.0
        keys = o.data.shape_keys
        if keys:
            for k in keys.key_blocks[1:]:
                k.value = 0.0
    hide_under(main, "tshirt")
    return main


def hide_under(arm, cloth="tshirt", reach=0.08, edge=0.035, arm_edge=0.075):
    """Mask the skin that sits under a garment, so it can never poke through the cloth when the arms move.
    Skin within `edge` of the garment's openings (collar, sleeves, hem) is kept, so no gap shows there."""
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    body = next((o for o in arm.children if o.type == "MESH" and "body" in o.name.lower()), None)
    garm = next((o for o in arm.children if o.type == "MESH" and cloth in o.name), None)
    if not body or not garm:
        return 0
    gm, bm = garm.matrix_world, body.matrix_world
    gverts = [gm @ v.co for v in garm.data.vertices]
    tree = BVHTree.FromPolygons(gverts, [tuple(f.vertices) for f in garm.data.polygons])
    count = {}
    for f in garm.data.polygons:
        for e in f.edge_keys:
            count[e] = count.get(e, 0) + 1
    rim = {v for e, n in count.items() if n == 1 for v in e}
    kd = KDTree(max(len(rim), 1))
    for i in rim:
        kd.insert(gverts[i], i)
    kd.balance()
    arm_groups = {g.index for g in body.vertex_groups if "upperarm" in g.name.lower()}
    shoulders = [arm.matrix_world @ arm.data.bones[b].head_local for b in ("upperarm_l", "upperarm_r") if b in arm.data.bones]
    hide = []
    for v in body.data.vertices:
        w = bm @ v.co
        loc, nrm, _, dist = tree.find_nearest(w, reach)
        if loc is None:
            continue
        on_arm = sum(g.weight for g in v.groups if g.group in arm_groups) > 0.5
        if on_arm and shoulders and min((w - s).length for s in shoulders) > 0.13:
            continue   # past the sleeve: hiding it left a small hole above the elbow (the 'dark mark')
        if rim and kd.find(w)[2] < (arm_edge if on_arm else edge):   # sleeves ride up when the arms lift: keep more skin
            continue
        if (w - loc).dot(nrm) < 0.004:             # behind (inside) the cloth surface
            hide.append(v.index)
    vg = body.vertex_groups.new(name="under_" + cloth)
    vg.add(hide, 1.0, "REPLACE")
    m = body.modifiers.new("hide under " + cloth, "MASK")
    m.vertex_group = vg.name
    m.invert_vertex_group = True
    for g in ("upperarm_l", "upperarm_r"):          # sleeves sit a touch looser, so a raised arm stays inside them
        if g in garm.vertex_groups:
            d = garm.modifiers.new("loose " + g, "DISPLACE")
            d.vertex_group, d.strength, d.mid_level, d.direction = g, 0.012, 0.0, "NORMAL"
    return len(hide)


def morph(arm, name, value):
    """Set one morph (blink_left, look_up, ...) on every mesh that has it."""
    for o in arm.children:
        if o.type != "MESH":
            continue
        keys = o.data.shape_keys
        if keys and name in keys.key_blocks:
            keys.key_blocks[name].value = value


def _tint(mat, obj, shirt, pants, hair, skin):
    if not mat or not mat.use_nodes:
        return
    pick = (shirt if "tshirt" in obj else pants if "jeans" in obj
            else hair if "Hair" in obj else skin if "Body" in obj else None)
    if pick is None:
        return
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return
    inp = bsdf.inputs["Base Color"]
    if inp.is_linked:      # keep the texture detail, multiply by the tint
        nt = mat.node_tree
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        src = inp.links[0].from_socket
        nt.links.new(src, mix.inputs["A"])
        mix.inputs["B"].default_value = (*pick, 1)
        nt.links.new(mix.outputs["Result"], inp)
    else:
        inp.default_value = (*pick, 1)


def clip(arm, name, start=1, speed=1.0):
    """Put a baked clip (walk, idle, idle_breathe, run ...) on the armature as an NLA strip."""
    act = bpy.data.actions[name]
    arm.animation_data_create()
    track = arm.animation_data.nla_tracks.new()
    strip = track.strips.new(name, int(start), act)
    strip.scale = 1.0 / speed
    return strip


def bone(arm, name):
    return arm.pose.bones[name]
