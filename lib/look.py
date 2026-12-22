"""The Now You Notice look, shared by every video: a colour grade that pops on a phone, and a camera that never
stands still.

grade(tree, image) adds warm highlights, slightly cool shadows, more saturation and contrast after the glow.
camera_life(cam, target, t, t0, t1, index) adds a slow move to whatever framing the shot chose: the camera starts a
little wider and lands exactly on the shot's own framing (so nothing placed near the frame edge is ever cut off),
while drifting a few degrees around the subject, alternating left and right from shot to shot.
"""
import math

from mathutils import Matrix, Vector


def _rgba(node, name, value, nth=0):
    hits = [i for i in node.inputs if i.name == name and i.type == "RGBA"]
    if len(hits) > nth:
        hits[nth].default_value = value


def grade(tree, image):
    """image: the output socket to grade. Returns the graded socket."""
    cb = tree.nodes.new("CompositorNodeColorBalance")
    try:
        cb.inputs["Type"].default_value = "Lift/Gamma/Gain"
    except Exception:
        pass
    _rgba(cb, "Lift", (0.975, 0.99, 1.035, 1))      # shadows a touch cool
    _rgba(cb, "Gamma", (1.0, 0.995, 0.99, 1))
    _rgba(cb, "Gain", (1.05, 1.01, 0.95, 1))        # highlights warm
    tree.links.new(image, cb.inputs["Image"])
    hs = tree.nodes.new("CompositorNodeHueSat")
    hs.inputs["Saturation"].default_value = 1.16
    tree.links.new(cb.outputs["Image"], hs.inputs["Image"])
    bc = tree.nodes.new("CompositorNodeBrightContrast")
    bc.inputs["Contrast"].default_value = 7.0
    tree.links.new(hs.outputs["Image"], bc.inputs["Image"])
    return bc.outputs["Image"]


def camera_life(cam, target, t, t0, t1, index, wider=0.08, swing=3.5):
    if target is None or t1 <= t0:
        return
    p = min(max((t - t0) / (t1 - t0), 0.0), 1.0)
    p = p * p * (3 - 2 * p) * 0.6 + p * 0.4          # keeps moving all the way, eases a little at both ends
    tgt = Vector(target)
    d = cam.location - tgt
    ang = math.radians(swing) * (1 if index % 2 else -1) * (1 - p)
    d = Matrix.Rotation(ang, 3, "Z") @ d
    k = 1 + wider * (1 - p)
    cam.location = tgt + d * k
    rot = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.rotation_euler = rot
    if cam.data.dof.use_dof:
        cam.data.dof.focus_distance *= k
