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
    return main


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
