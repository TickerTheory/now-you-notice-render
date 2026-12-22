"""The Now You Notice bedroom: walls with a real window and door, the street outside, a lit hallway,
bed, nightstand, rug and plant. Importing this module builds the room in a fresh scene.

Everything is made from code. Materials that change with the time of day are exposed as module names
(SKY_MIX, CLOCK, MOON_OBJ ...) so a video script can set them per frame.
"""
import math
import os

import bpy
from mathutils import Vector

FONT = os.environ.get("NYN_FONT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts", "Inter-ExtraBold.otf"))
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
MATS = {}


def mat(name, color, rough=0.6, emit=0.0, sss=0.0, coat=0.0, alpha=1.0, toon=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Coat Weight"].default_value = coat
    if sss:
        p.inputs["Subsurface Weight"].default_value = sss
        p.inputs["Subsurface Radius"].default_value = (0.3, 0.15, 0.1)
    if emit:
        p.inputs["Emission Color"].default_value = (*color, 1)
        p.inputs["Emission Strength"].default_value = emit
    if alpha < 1:
        p.inputs["Alpha"].default_value = alpha
    m.diffuse_color = (*(toon or color), alpha)   # what the toon (Workbench) render shows
    MATS[name] = m
    return m


def obj_finish(o, m, bevel=0.0, smooth=True, subsurf=0):
    bpy.context.view_layer.objects.active = o
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width, b.segments, b.limit_method = bevel, 3, "NONE"
    if subsurf:
        s = o.modifiers.new("sub", "SUBSURF")
        s.levels = s.render_levels = subsurf
    if smooth and o.type == "MESH":
        for poly in o.data.polygons:
            poly.use_smooth = True
    o.data.materials.append(m)
    return o


def box(loc, size, m, bevel=0.01, name="box", rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return obj_finish(o, m, bevel, smooth=False)


def cyl(loc, r, depth, m, rot=(0, 0, 0), bevel=0.005, verts=48):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc, rotation=rot, vertices=verts)
    return obj_finish(bpy.context.object, m, bevel)


def ball(loc, r, m, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=48, ring_count=24)
    o = bpy.context.object
    o.scale = scale
    return obj_finish(o, m)


FONT_DATA = bpy.data.fonts.load(FONT)


def text(body, loc, size, m, rot=(90, 0, 0), align="CENTER"):
    bpy.ops.object.text_add(location=loc, rotation=tuple(math.radians(a) for a in rot))
    o = bpy.context.object
    o.data.body, o.data.font, o.data.size = body, FONT_DATA, size
    o.data.extrude = size * 0.04
    o.data.align_x, o.data.align_y = align, "CENTER"
    o.data.materials.append(m)
    return o


# ---------------------------------------------------------------- palette
WALL = mat("wall", (0.78, 0.74, 0.86), rough=0.85, toon=(0.62, 0.62, 0.80))
WALL2 = mat("wall side", (0.86, 0.78, 0.70), rough=0.85, toon=(0.85, 0.72, 0.62))
FLOOR = mat("floor", (0.55, 0.36, 0.22), rough=0.45, coat=0.2)
TRIM = mat("trim", (0.95, 0.93, 0.88), rough=0.5)
DOOR = mat("door", (0.93, 0.90, 0.84), rough=0.55)
HALL = mat("hall", (0.03, 0.03, 0.05), rough=1)
SKIN = mat("skin", (0.88, 0.58, 0.42), rough=0.5, sss=0.2, toon=(0.96, 0.70, 0.55))
HAIR = mat("hair", (0.16, 0.10, 0.07), rough=0.6)
SHIRT = mat("shirt", (0.20, 0.45, 0.80), rough=0.8, toon=(0.25, 0.52, 0.90))
PANTS = mat("pajamas", (0.22, 0.22, 0.32), rough=0.85)
EYE_W = mat("eye white", (0.97, 0.97, 0.97), rough=0.2, coat=1)
EYE_D = mat("eye dark", (0.03, 0.03, 0.04), rough=0.1, coat=1)
PENCIL = mat("pencil", (1.0, 0.75, 0.10), rough=0.4)
NIGHT_MARK = mat("night mark", (1.0, 0.45, 0.10), emit=3.0, toon=(1.0, 0.45, 0.10))
DAY_MARK = mat("morning mark", (0.15, 0.85, 0.80), emit=3.0, toon=(0.15, 0.85, 0.80))
LABEL = mat("label", (1.0, 0.97, 0.9), emit=2.0)
MOON = mat("moon", (0.92, 0.95, 1.0), emit=8.0)
BED = mat("sheet", (0.92, 0.92, 0.96), rough=0.8)
BLANKET = mat("blanket", (0.90, 0.40, 0.30), rough=0.85)
WOOD = mat("wood", (0.50, 0.30, 0.17), rough=0.5)
LAMP = mat("lamp shade", (1.0, 0.80, 0.50), emit=4.0)
CLOCK_FACE = mat("clock face", (0.05, 0.05, 0.06), rough=0.3)
CLOCK_DIGITS = mat("clock digits", (1.0, 0.25, 0.20), emit=6.0)
RUG = mat("rug", (0.20, 0.30, 0.34), rough=0.95)
PLANT = mat("plant", (0.20, 0.55, 0.30), rough=0.7)
POT = mat("pot", (0.85, 0.45, 0.30), rough=0.6)
POSTER = mat("poster", (0.98, 0.80, 0.30), rough=0.7)
SPINE_BONE = mat("vertebra", (0.98, 0.95, 0.88), rough=0.4, emit=0.4)
SPINE_DISC = mat("disc", (0.30, 0.70, 1.0), rough=0.2, emit=2.5)


# ---------------------------------------------------------------- the room (back wall inner face y=2.5, left wall x=-2.0)
def node_mat(name, build, toon):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(build(nt), out.inputs["Surface"])
    m.diffuse_color = (*toon, 1)
    return m


def _planks(nt):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset, br.squash = 0.5, 1.0
    br.inputs["Color1"].default_value = (0.42, 0.25, 0.13, 1)
    br.inputs["Color2"].default_value = (0.55, 0.34, 0.18, 1)
    br.inputs["Mortar"].default_value = (0.16, 0.09, 0.05, 1)
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.004
    br.inputs["Brick Width"].default_value = 1.4
    br.inputs["Row Height"].default_value = 0.14
    nt.links.new(tc.outputs["Object"], br.inputs["Vector"])
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Roughness"].default_value = 0.38
    p.inputs["Coat Weight"].default_value = 0.25
    nt.links.new(br.outputs["Color"], p.inputs["Base Color"])
    return p.outputs[0]


def _sky(nt):
    """Sky: night (deep blue with stars) mixed with sunrise (warm horizon, pale blue above) by node "daymix"."""
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    night = nt.nodes.new("ShaderNodeValToRGB")
    night.color_ramp.elements[0].color = (0.22, 0.24, 0.52, 1)
    night.color_ramp.elements[1].color = (0.03, 0.04, 0.14, 1)
    nt.links.new(sep.outputs["Z"], night.inputs["Fac"])
    dawn = nt.nodes.new("ShaderNodeValToRGB")
    dawn.color_ramp.elements[0].color = (1.6, 0.75, 0.38, 1)
    dawn.color_ramp.elements[1].color = (0.45, 0.62, 1.0, 1)
    dawn.color_ramp.elements[0].position = 0.38
    dawn.color_ramp.elements[1].position = 0.62
    nt.links.new(sep.outputs["Z"], dawn.inputs["Fac"])
    st = nt.nodes.new("ShaderNodeTexNoise")
    st.inputs["Scale"].default_value = 900
    nt.links.new(tc.outputs["Generated"], st.inputs["Vector"])
    thr = nt.nodes.new("ShaderNodeMapRange")
    thr.inputs["From Min"].default_value, thr.inputs["From Max"].default_value = 0.70, 0.74
    nt.links.new(st.outputs["Fac"], thr.inputs["Value"])
    stars = nt.nodes.new("ShaderNodeMix")
    stars.data_type, stars.blend_type = "RGBA", "ADD"
    nt.links.new(thr.outputs["Result"], stars.inputs["Factor"])
    nt.links.new(night.outputs["Color"], stars.inputs["A"])
    stars.inputs["B"].default_value = (1.5, 1.5, 1.6, 1)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.name = "daymix"
    mix.data_type = "RGBA"
    nt.links.new(stars.outputs["Result"], mix.inputs["A"])
    nt.links.new(dawn.outputs["Color"], mix.inputs["B"])
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(mix.outputs["Result"], em.inputs["Color"])
    return em.outputs[0]


def _glass(nt):
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Roughness"].default_value = 0.02
    p.inputs["Transmission Weight"].default_value = 1.0
    p.inputs["IOR"].default_value = 1.45
    return p.outputs[0]


FLOOR = node_mat("floor planks", _planks, (0.50, 0.31, 0.17))
SKYM = node_mat("sky", _sky, (0.05, 0.06, 0.18))
SKY_MIX = SKYM.node_tree.nodes["daymix"].inputs["Factor"]   # 0 night, 1 sunrise
GLASS = node_mat("glass", _glass, (0.7, 0.8, 0.9))
WATER_GLASS = GLASS
LIT_WINDOW = mat("lit window", (1.0, 0.72, 0.38), emit=5.0)
HOUSE = mat("house", (0.05, 0.05, 0.08), rough=0.9, toon=(0.08, 0.08, 0.14))
TREE = mat("tree", (0.02, 0.05, 0.04), rough=0.9, toon=(0.05, 0.10, 0.08))
STREETLAMP = mat("street lamp", (1.0, 0.65, 0.30), emit=12.0)
CURTAIN = mat("curtain", (0.62, 0.20, 0.18), rough=0.9, toon=(0.70, 0.28, 0.24))
METAL = mat("metal", (0.75, 0.70, 0.62), rough=0.3)
METAL.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1.0
HALL_WALL = mat("hall wall", (0.80, 0.70, 0.58), rough=0.85)
SCONCE = mat("sconce", (1.0, 0.82, 0.55), emit=6.0)
BOOK1, BOOK2, BOOK3 = (mat("book a", (0.15, 0.30, 0.55), rough=0.7), mat("book b", (0.75, 0.55, 0.20), rough=0.7),
                       mat("book c", (0.55, 0.18, 0.20), rough=0.7))
PHONE = mat("phone", (0.02, 0.02, 0.03), rough=0.2, coat=1)
PHONE_SCREEN = mat("phone screen", (0.35, 0.55, 1.0), emit=1.2)
PAPER = mat("paper", (0.95, 0.93, 0.88), rough=0.8)
PHOTO = mat("photo", (0.35, 0.55, 0.70), rough=0.5)

T = 0.12                       # wall thickness
WY = 2.5                       # inner face of the back wall


def wall_piece(x0, x1, z0, z1, name="back wall"):
    box(((x0 + x1) / 2, WY + T / 2, (z0 + z1) / 2), (x1 - x0, T, z1 - z0), WALL, 0, name)


box((0.75, 0.06, -0.05), (5.5, 5.12, 0.1), FLOOR, 0, "floor")                 # y -2.5 .. 2.62
box((1.2, 3.16, -0.05), (2.6, 1.08, 0.1), FLOOR, 0, "hall floor")           # behind the door only
box((-2.05, 0.0, 1.5), (0.1, 5.0, 3.2), WALL2, 0, "left wall")
box((0.75, 0.0, 3.1), (5.5, 5.0, 0.08), TRIM, 0, "ceiling")
# window opening x -1.75..-0.85, z 1.10..2.20; door opening x 0.25..1.15, z 0..2.10
WX0, WX1, WZ0, WZ1 = -1.75, -0.85, 1.10, 2.20
DX0, DX1, DH = 0.25, 1.15, 2.1
wall_piece(-2.0, WX0, 0, 3.1)
wall_piece(WX0, WX1, 0, WZ0)
wall_piece(WX0, WX1, WZ1, 3.1)
wall_piece(WX1, DX0, 0, 3.1)
wall_piece(DX0, DX1, DH, 3.1)
wall_piece(DX1, 3.5, 0, 3.1)
for x0, x1 in ((-2.0, WX1 - 0.9), (WX1, DX0 - 0.1), (DX1 + 0.1, 3.5)):
    box(((x0 + x1) / 2, WY - 0.015, 0.06), (x1 - x0, 0.03, 0.12), TRIM, 0.004, "baseboard")

# -- the window: frame, sill, glass, curtains on a rod, and a real street outside
for (x, z, w, h) in ((WX0 - 0.03, (WZ0 + WZ1) / 2, 0.07, WZ1 - WZ0 + 0.12), (WX1 + 0.03, (WZ0 + WZ1) / 2, 0.07, WZ1 - WZ0 + 0.12),
                     ((WX0 + WX1) / 2, WZ1 + 0.03, WX1 - WX0 + 0.13, 0.07), ((WX0 + WX1) / 2, (WZ0 + WZ1) / 2, 0.03, WZ1 - WZ0),
                     ((WX0 + WX1) / 2, WZ0 + (WZ1 - WZ0) * 0.62, WX1 - WX0, 0.03)):
    box((x, WY - 0.01, z), (w, 0.05, h), TRIM, 0, "window frame")
box(((WX0 + WX1) / 2, WY - 0.06, WZ0 - 0.02), (WX1 - WX0 + 0.24, 0.18, 0.04), TRIM, 0.006, "sill")
cyl(((WX0 + WX1) / 2, WY - 0.12, WZ1 + 0.16), 0.012, WX1 - WX0 + 0.9, METAL, rot=(0, math.radians(90), 0))


def curtain(x0, x1, z0, z1, folds=7):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=60, y_subdivisions=4, size=1, location=((x0 + x1) / 2, WY - 0.12, (z0 + z1) / 2),
                                    rotation=(math.radians(90), 0, 0))
    o = bpy.context.object
    o.scale = (x1 - x0, z1 - z0, 1)
    bpy.ops.object.transform_apply(scale=True, rotation=True)
    for v in o.data.vertices:   # soft vertical folds, deeper toward the hem
        u = (v.co.x + (x1 - x0) / 2) / (x1 - x0)
        v.co.y += 0.035 * math.sin(u * folds * 2 * math.pi)
    sol = o.modifiers.new("thick", "SOLIDIFY")
    sol.thickness = 0.01
    return obj_finish(o, CURTAIN)


curtain(WX0 - 0.42, WX0 + 0.06, 0.55, WZ1 + 0.16)
curtain(WX1 - 0.06, WX1 + 0.40, 0.55, WZ1 + 0.16)
# outside: houses across the street with lit windows, trees, a street lamp and the sky with the moon
box((-1.0, 16, -3.0), (40, 30, 0.1), HOUSE, 0, "street")
for i, (x, w, h) in enumerate(((-15.0, 3.0, 5.6), (-11.6, 3.2, 6.6), (-8.2, 3.0, 5.0), (-5.0, 3.0, 6.2), (-18.5, 3.2, 7.0))):
    y = 18.0
    box((x, y, -3 + h / 2), (w, 3.0, h), HOUSE, 0, "house")
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=w * 0.75, depth=1.4, location=(x, y, -3 + h + 0.7),
                                    rotation=(0, 0, math.radians(45)))
    obj_finish(bpy.context.object, HOUSE, smooth=False).scale = (1.0, 0.62, 1)
    row = 0
    z = -1.6
    while z < -3 + h - 0.6:
        for k, dx in enumerate((-0.75, 0.75)):
            if (i * 7 + row * 3 + k) % 4 != 0:
                box((x + dx, y - 1.52, z), (0.6, 0.02, 0.75), LIT_WINDOW, 0, "lit window")
        z += 1.3
        row += 1
for x, y, r in ((-9.0, 8.0, 1.4), (-0.4, 8.5, 1.7), (2.8, 7.8, 1.2)):
    ball((x, y, -1.2 + r), r, TREE, scale=(1, 1, 1.25))
cyl((-2.6, 7.0, -1.0), 0.05, 4.0, HOUSE)
ball((-2.6, 7.0, 1.0), 0.14, STREETLAMP)
cyl((-9.5, 12.0, -1.0), 0.05, 4.0, HOUSE)
ball((-9.5, 12.0, 1.0), 0.16, STREETLAMP)
box((-1.0, 40, 6), (120, 0.1, 50), SKYM, 0, "sky")
MOON_OBJ = ball((-17.0, 30, 6.5), 1.1, MOON)

# -- the doorway: casing, an open door with panels, lever handle and hinges, and a lit hallway behind
for x in (DX0 - 0.05, DX1 + 0.05):
    box((x, WY - 0.02, DH / 2 + 0.03), (0.10, 0.05, DH + 0.06), TRIM, 0.006, "door casing")
box(((DX0 + DX1) / 2, WY - 0.02, DH + 0.08), (DX1 - DX0 + 0.2, 0.05, 0.10), TRIM, 0.006, "door head")
for x in (DX0, DX1):
    box((x, WY + T / 2, DH / 2), (0.02, T, DH), TRIM, 0, "jamb")
POST_X = DX0 - 0.05            # you stand against this post
box((1.2, 3.6, 1.5), (2.6, 0.1, 3.1), HALL_WALL, 0, "hall back wall")
for x in (-0.10, 2.50):
    box((x, 3.12, 1.5), (0.1, 0.94, 3.1), HALL_WALL, 0, "hall side wall")
box((1.2, 3.12, 2.65), (2.6, 0.94, 0.05), HALL_WALL, 0, "hall ceiling")
box((0.70, 3.54, 1.45), (0.42, 0.02, 0.32), TRIM, 0.004, "hall frame")
box((0.70, 3.53, 1.45), (0.36, 0.02, 0.26), PHOTO, 0, "hall photo")
box((1.35, 3.54, 1.75), (0.10, 0.05, 0.16), SCONCE, 0.01, "sconce")

door = bpy.data.objects.new("door hinge", None)
bpy.context.collection.objects.link(door)
door.location = (DX1 - 0.01, WY + 0.02, 0)
leaf_w, leaf_h, leaf_t = DX1 - DX0 - 0.01, DH - 0.01, 0.04
parts = [box((-leaf_w / 2, 0, leaf_h / 2), (leaf_w, leaf_t, leaf_h), DOOR, 0.004, "door leaf")]
for zc, ph in ((0.52, 0.72), (1.42, 0.80)):
    for side in (-1, 1):
        parts.append(box((-leaf_w / 2, side * (leaf_t / 2 + 0.006), zc), (leaf_w - 0.22, 0.012, ph), DOOR, 0.01, "door panel"))
for side in (-1, 1):   # lever handle on both faces
    parts.append(cyl((-leaf_w + 0.07, side * 0.035, 1.0), 0.022, 0.05, METAL, rot=(math.radians(90), 0, 0)))
    parts.append(cyl((-leaf_w + 0.12, side * 0.06, 1.0), 0.01, 0.12, METAL, rot=(0, math.radians(90), 0)))
for zc in (0.25, 1.85):
    parts.append(cyl((0.0, -0.022, zc), 0.009, 0.10, METAL))
for p in parts:
    p.parent = door
door.rotation_euler = (0, 0, math.radians(72))   # swung open into the bedroom

# -- bed, nightstand with the things people really keep there, rug, plant, a photo, a switch
BED_X = -1.45
box((BED_X, 1.35, 0.20), (1.05, 2.0, 0.26), WOOD, 0.02, "bed frame")
box((BED_X, 1.35, 0.40), (0.98, 1.92, 0.16), BED, 0.04, "mattress")
box((BED_X, 1.05, 0.51), (1.04, 1.30, 0.07), BLANKET, 0.035, "duvet")
box((BED_X, 0.42, 0.56), (1.06, 0.12, 0.07), BED, 0.03, "duvet fold")
box((BED_X, 2.10, 0.55), (0.66, 0.30, 0.13), BED, 0.06, "pillow")
box((BED_X, WY - 0.05, 0.70), (1.10, 0.08, 0.80), WOOD, 0.02, "headboard")
NX = -0.70
box((NX, 2.27, 0.29), (0.42, 0.38, 0.58), WOOD, 0.015, "nightstand")
box((NX, 2.075, 0.42), (0.36, 0.012, 0.16), WOOD, 0.006, "drawer")
ball((NX, 2.06, 0.42), 0.014, METAL)
cyl((NX - 0.08, 2.33, 0.61), 0.07, 0.04, CLOCK_FACE)                 # lamp base, stem and shade
cyl((NX - 0.08, 2.33, 0.75), 0.012, 0.26, METAL)
bpy.ops.mesh.primitive_cone_add(radius1=0.15, radius2=0.10, depth=0.20, location=(NX - 0.08, 2.33, 0.92), vertices=48)
obj_finish(bpy.context.object, LAMP)
book_y = 2.20
for k, (m, h, w) in enumerate(((BOOK1, 0.035, 0.22), (BOOK2, 0.03, 0.20))):
    box((NX + 0.09, book_y, 0.595 + k * 0.034 + h / 2), (w, 0.15, h), m, 0.004, "book")
clock = box((NX + 0.11, 2.16, 0.70), (0.14, 0.06, 0.08), CLOCK_FACE, 0.01, "alarm clock")
clock.rotation_euler = (0, 0, math.radians(18))
CLOCK = text("10:30", (NX + 0.10, 2.126, 0.70), 0.045, CLOCK_DIGITS)
CLOCK.rotation_euler = (math.radians(90), 0, math.radians(18))
box((NX - 0.02, 2.12, 0.59), (0.075, 0.15, 0.008), PHONE, 0.003, "phone")
box((NX - 0.02, 2.12, 0.5945), (0.065, 0.14, 0.002), PHONE_SCREEN, 0, "phone screen")
cyl((NX + 0.15, 2.36, 0.65), 0.032, 0.12, WATER_GLASS, verts=32)
box((0.25, 1.05, 0.006), (1.5, 1.0, 0.012), RUG, 0.004, "rug")
cyl((2.0, 2.1, 0.2), 0.16, 0.4, POT)
for dx, dy, h in ((0, 0, 0.55), (0.1, 0.05, 0.45), (-0.08, 0.06, 0.5), (0.03, -0.09, 0.42)):
    ball((2.0 + dx, 2.1 + dy, 0.4 + h * 0.6), 0.12, PLANT, scale=(0.8, 0.8, 1.4))
box((1.85, WY - 0.01, 1.55), (0.52, 0.03, 0.66), TRIM, 0.004, "frame")
box((1.85, WY - 0.03, 1.55), (0.44, 0.01, 0.58), POSTER, 0, "print")
box((1.45, WY - 0.01, 1.15), (0.08, 0.015, 0.12), TRIM, 0.003, "light switch")
box((-0.30, WY - 0.01, 0.30), (0.07, 0.012, 0.11), TRIM, 0.003, "outlet")
for dx in (-0.06, 0.06):   # slippers on the rug
    box((0.95 + dx, 0.55, 0.03), (0.09, 0.24, 0.05), BLANKET, 0.02, "slipper")


# -- lived in (owner, Dec 22: "lived-in sets"): what a real room collects. Kept clear of the doorframe post where the
# height marks go, of the door's swing and of where the person stands.
FAIRY = mat("fairy light", (1.0, 0.74, 0.42), emit=14.0)
WIRE = mat("wire", (0.05, 0.05, 0.05), rough=0.6)
for x0, x1 in ((-2.05, -1.30), (-1.30, -0.55)):          # two sagging swags along the top of the back wall
    for k in range(12):
        u = (k + 0.5) / 12
        ball((x0 + (x1 - x0) * u, WY - 0.025, 2.43 - 0.10 * math.sin(math.pi * u)), 0.011, FAIRY)
HOODIE = mat("hoodie", (0.10, 0.28, 0.21), rough=0.95)
box((BED_X + 0.18, 0.80, 0.585), (0.50, 0.36, 0.07), HOODIE, 0.03, "hoodie").rotation_euler = (0, 0, math.radians(14))
box((BED_X + 0.02, 0.62, 0.60), (0.12, 0.40, 0.05), HOODIE, 0.022, "hoodie sleeve").rotation_euler = (0, 0, math.radians(-25))
BAG = mat("backpack", (0.10, 0.12, 0.20), rough=0.8)
BAG_TRIM = mat("backpack trim", (0.95, 0.55, 0.15), rough=0.6)
box((-0.42, 2.22, 0.21), (0.30, 0.17, 0.42), BAG, 0.06, "backpack").rotation_euler = (math.radians(-6), 0, math.radians(-10))
box((-0.42, 2.12, 0.16), (0.22, 0.05, 0.16), BAG_TRIM, 0.03, "backpack pocket").rotation_euler = (math.radians(-6), 0, math.radians(-10))
PHOTO2 = mat("photo 2", (0.85, 0.55, 0.35), rough=0.5)
PHOTO3 = mat("photo 3", (0.30, 0.45, 0.30), rough=0.5)
for z, (w, h), m in ((1.36, (0.20, 0.26), PHOTO2), (1.70, (0.27, 0.20), PHOTO3)):
    box((-0.38, WY - 0.012, z), (w, 0.02, h), CLOCK_FACE, 0.003, "photo frame")
    box((-0.38, WY - 0.024, z), (w - 0.035, 0.005, h - 0.035), m, 0, "photo")
# a low dresser right of the door, with a stack of books, a mug and a speaker on top
DX = 1.55
box((DX, 2.27, 0.39), (0.54, 0.42, 0.78), WOOD, 0.012, "dresser")
for z in (0.20, 0.45, 0.68):
    box((DX, 2.055, z), (0.48, 0.012, 0.18), WOOD, 0.004, "dresser drawer")
    box((DX, 2.045, z), (0.10, 0.012, 0.015), METAL, 0.003, "drawer pull")
for k, (m, h, w, r) in enumerate(((BOOK1, 0.04, 0.24, 4), (BOOK2, 0.035, 0.22, -6), (POSTER, 0.03, 0.20, 9))):
    box((DX - 0.12, 2.30, 0.80 + k * 0.038 + h / 2), (w, 0.16, h), m, 0.004, "book").rotation_euler = (0, 0, math.radians(r))
MUG = mat("mug", (0.92, 0.35, 0.25), rough=0.4, coat=0.5)
cyl((DX + 0.10, 2.20, 0.83), 0.038, 0.10, MUG, verts=32)
box((DX + 0.17, 2.36, 0.86), (0.11, 0.09, 0.16), CLOCK_FACE, 0.02, "speaker")
SNEAKER = mat("sneaker", (0.94, 0.94, 0.92), rough=0.6)
SOLE = mat("sole", (0.30, 0.20, 0.15), rough=0.7)
for dx, r in ((0.0, 8), (0.13, -14)):
    box((0.55 + dx, 1.85, 0.045), (0.10, 0.27, 0.07), SNEAKER, 0.03, "sneaker").rotation_euler = (0, 0, math.radians(r))
    box((0.55 + dx, 1.85, 0.008), (0.105, 0.28, 0.016), SOLE, 0.006, "sneaker sole").rotation_euler = (0, 0, math.radians(r))
