"""The painted look (owner's pick, 2026-12-21): stylized 3D with painted shading and ink outlines.

Same scenes, same rig and animation as the clean-3D version; only the finish changes:
- the person gets cartoon proportions (bigger eyes, smaller nose and jaw, slightly larger head),
- surfaces are shaded in soft painted bands (toon shading mixed with a little of the original),
  with a faint brush-stroke variation in colour and a little more saturation,
- dark ink outlines around shapes (Freestyle),
- a brush-stroke filter over the whole frame (anisotropic Kuwahara) that turns smooth gradients into strokes.

Glowing parts (light lines, water drops, labels) and see-through parts (glass, corneas) are left as they are.
"""
import bpy

FACE = {                       # shape keys that ship with the MakeHuman body (values 0..1, eye size allowed up to 1.6)
    "face_eye_size_incr": 1.6,
    "age_child": 0.22,         # rounder, younger face
    "face_nose_length_decr": 0.7,
    "face_nose_width_decr": 0.35,
    "face_chin_decr": 0.45,
    "face_jaw_width_decr": 0.35,
    "face_cheekbones_decr": 0.4,
    "face_lips_decr": 0.25,
    "face_forehead_incr": 0.3,
}
HEAD_SCALE = 1.12
HAND_SCALE = 1.06
INK = (0.07, 0.045, 0.06)


def stylize(person):
    """Cartoon proportions on every mesh of the person (they all share the same shape keys)."""
    for o in person.children:
        keys = o.data.shape_keys.key_blocks if o.type == "MESH" and o.data.shape_keys else None
        if not keys:
            continue
        for k, v in FACE.items():
            if k in keys:
                keys[k].slider_max = max(keys[k].slider_max, v)
                keys[k].value = v


def proportions(person):
    """Called after every frame is posed: a slightly bigger head and hands, like an animated-film character."""
    pb = person.pose.bones
    if "head" in pb:
        pb["head"].scale = (HEAD_SCALE,) * 3
    for h in ("hand_l", "hand_r"):
        if h in pb:
            pb[h].scale = (HAND_SCALE,) * 3


def _skip(m):
    n = m.node_tree.nodes
    p = next((x for x in n if x.type == "BSDF_PRINCIPLED"), None)
    if p is None:
        return True
    if p.inputs["Emission Strength"].default_value > 0.01 and any(
            c > 0.01 for c in p.inputs["Emission Color"].default_value[:3]):
        return True
    if p.inputs["Alpha"].default_value < 0.99 or p.inputs["Alpha"].is_linked:
        return True
    if p.inputs["Transmission Weight"].default_value > 0.05:
        return True
    return False


def eyes(person):
    for o in person.children:
        if o.type != "MESH" or "Eyes" not in o.name:
            continue
        for s in o.material_slots:
            m = s.material
            if m is None or not m.use_nodes:
                continue
            p = next((x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"), None)
            if p is None:
                continue
            n = m.name.lower()
            if "iris" in n:
                p.inputs["Emission Color"].default_value = (0.35, 0.20, 0.10, 1)
                p.inputs["Emission Strength"].default_value = 0.35
            elif "cornea" not in n:
                p.inputs["Base Color"].default_value = (0.95, 0.95, 0.97, 1)
                p.inputs["Emission Color"].default_value = (0.95, 0.95, 0.97, 1)
                p.inputs["Emission Strength"].default_value = 0.25
            m["painted"] = True


def paint_material(m, toon=0.6):
    if m is None or not m.use_nodes or m.get("painted") or _skip(m):
        return
    nt = m.node_tree
    p = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL" and x.is_active_output), None) \
        or next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        return
    # colour: original base colour, a little more saturated, with faint brush-stroke variation
    bc = p.inputs["Base Color"]
    hsv = nt.nodes.new("ShaderNodeHueSaturation")
    hsv.inputs["Saturation"].default_value = 1.18
    hsv.inputs["Value"].default_value = 1.04
    if bc.is_linked:
        nt.links.new(bc.links[0].from_socket, hsv.inputs["Color"])
    else:
        hsv.inputs["Color"].default_value = bc.default_value
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (14.0, 14.0, 70.0)     # long thin noise = brush strokes
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 3.0
    nz.inputs["Detail"].default_value = 2.0
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    stroke = nt.nodes.new("ShaderNodeMix")
    stroke.data_type = "RGBA"
    stroke.blend_type = "OVERLAY"
    stroke.inputs["Factor"].default_value = 0.22
    nt.links.new(hsv.outputs["Color"], stroke.inputs[6])
    nt.links.new(nz.outputs["Fac"], stroke.inputs[7])
    nt.links.new(stroke.outputs[2], bc)
    # shading: painted bands (toon) mixed with a little of the original soft shading
    tn = nt.nodes.new("ShaderNodeBsdfToon")
    tn.inputs["Size"].default_value = 0.62
    tn.inputs["Smooth"].default_value = 0.12
    nt.links.new(stroke.outputs[2], tn.inputs["Color"])
    p.inputs["Roughness"].default_value = max(0.55, p.inputs["Roughness"].default_value)
    if "Specular IOR Level" in p.inputs:
        p.inputs["Specular IOR Level"].default_value = 0.25
    if "Coat Weight" in p.inputs:
        p.inputs["Coat Weight"].default_value = 0.0
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = toon
    surf = out.inputs["Surface"]
    src = surf.links[0].from_socket if surf.is_linked else p.outputs["BSDF"]
    nt.links.new(src, mix.inputs[1])
    nt.links.new(tn.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], surf)
    m["painted"] = True


def _collection(name, objs):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    if c.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(c)
    for o in objs:
        if o.name not in c.objects:
            c.objects.link(o)
    return c


def ink(scene, person, thickness=1.6):
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "RELATIVE"   # scales with the output size, so drafts look the same
    scene.render.line_thickness = thickness
    vl = scene.view_layers[0]
    vl.use_freestyle = True
    fs = vl.freestyle_settings
    fs.crease_angle = 2.2
    face = [o for o in person.children if o.type == "MESH" and any(
        k in o.name for k in ("Eyes", "Eyebrows", "Eyelashes", "Teeth", "Tongue", "Hair"))]
    no_ink = _collection("no ink", face)
    hair = _collection("hair ink", [o for o in face if "Hair" in o.name])
    for ls in list(fs.linesets):
        fs.linesets.remove(ls)

    def lineset(name, coll, exclusive, contour_only):
        ls = fs.linesets.new(name)
        ls.select_by_visibility = True
        ls.select_by_edge_types = True
        ls.select_silhouette = not contour_only
        ls.select_border = False
        ls.select_crease = False
        ls.select_external_contour = True
        ls.select_by_collection = True
        ls.collection = coll
        ls.collection_negation = "EXCLUSIVE" if exclusive else "INCLUSIVE"
        ls.linestyle = bpy.data.linestyles.new(name)
        ls.linestyle.color = INK
        ls.linestyle.alpha = 0.85
        ls.linestyle.thickness = 1.0
        ls.linestyle.chaining = "PLAIN"
    lineset("ink", no_ink, True, False)
    lineset("hair ink", hair, False, True)


def brush_filter(scene, size=5):
    """Insert a brush-stroke filter right after the render, before the glow."""
    tree = scene.compositing_node_group
    if tree is None:
        return
    rl = next(n for n in tree.nodes if n.bl_idname == "CompositorNodeRLayers")
    link = rl.outputs["Image"].links[0] if rl.outputs["Image"].links else None
    kw = tree.nodes.new("CompositorNodeKuwahara")
    kw.inputs["Size"].default_value = size * scene.render.resolution_percentage / 100.0
    if "Sharpness" in kw.inputs:
        kw.inputs["Sharpness"].default_value = 0.6
    tree.links.new(rl.outputs["Image"], kw.inputs["Image"])
    if link is not None:
        to = link.to_socket
        tree.links.remove(link)
        tree.links.new(kw.outputs["Image"], to)


def apply(scene, person):
    stylize(person)
    for m in bpy.data.materials:
        paint_material(m)
    ink(scene, person)
    eyes(person)
    brush_filter(scene)
    scene.view_settings.look = "AgX - Punchy" if "AgX - Punchy" in [
        i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items] else scene.view_settings.look
