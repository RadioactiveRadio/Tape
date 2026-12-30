bl_info = {
    "name": "Tape",
    "author": "radio",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > Tape",
    "description": "Tape — draw animated plot boundaries, dimensions with labels, text badges, pills and road strips.",
    "category": "3D View",
}

import json
import math
import os

import bpy
from mathutils import Matrix, Quaternion, Vector
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d

# ----------------------------------------------------------------------------
# Palette defaults
# ----------------------------------------------------------------------------
DEF_GOLD = (1.0, 0.788, 0.42, 1.0)     # #FFC96B
DEF_CREAM = (1.0, 0.965, 0.894, 1.0)   # #FFF6E4
DEF_PLATE = (0.031, 0.043, 0.059)      # #080B0F
DEF_WHITE = (0.94, 0.94, 0.94, 1.0)
DEF_ASPHALT = (0.045, 0.045, 0.05, 1.0)
DEF_FILL_GREEN = (0.13, 0.62, 0.34)       # transparent green plot fill

FONT_CANDIDATES = [
    "/home/radio/.local/share/fonts/Poppins/Poppins_SemiBold.20.ttf",
    "/home/radio/.local/share/fonts/Poppins/Poppins_SemiBold.ttf",
]


# ----------------------------------------------------------------------------
# Helpers - materials
# ----------------------------------------------------------------------------
def _rgba(c):
    return (float(c[0]), float(c[1]), float(c[2]), 1.0)


def make_emission_material(name, color=(1, 1, 1), alpha=1.0, trim=False):
    """Emission Shader mixed with Transparent by a Value node named 'AnnAlpha'.
    trim=True adds a wipe along the mesh's 'trim' float attribute (Fraction 0..1
    arc length) driven by the Value node 'AnnTrim' (0 = hidden, 1 = full)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (220, 0)
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (0, -120)
    emis = nt.nodes.new("ShaderNodeEmission")
    emis.name = "AnnEmission"
    emis.location = (0, 80)
    emis.inputs["Color"].default_value = (*color[:3], 1.0)
    emis.inputs["Strength"].default_value = 1.0
    val = nt.nodes.new("ShaderNodeValue")
    val.name = "AnnAlpha"
    val.outputs[0].default_value = float(alpha)
    val.location = (-180, -60)
    if trim:
        trimv = nt.nodes.new("ShaderNodeValue")
        trimv.name = "AnnTrim"
        trimv.label = "Trim progress"
        trimv.outputs[0].default_value = 1.0
        trimv.location = (-420, -140)
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.name = "AnnTrimAttr"
        attr.attribute_type = "GEOMETRY"
        attr.attribute_name = "trim"
        attr.location = (-420, -320)
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.location = (-220, -180)
        nt.links.new(trimv.outputs[0], gt.inputs[0])
        nt.links.new(attr.outputs["Fac"], gt.inputs[1])
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.location = (40, -140)
        nt.links.new(val.outputs[0], mul.inputs[0])
        nt.links.new(gt.outputs[0], mul.inputs[1])
        nt.links.new(mul.outputs[0], mix.inputs[0])
    else:
        nt.links.new(val.outputs[0], mix.inputs[0])
    nt.links.new(transp.outputs[0], mix.inputs[1])
    nt.links.new(emis.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED" if alpha < 1.0 else "DITHERED"
        except Exception:
            pass
    return mat


def set_material_color(mat, color):
    if mat and mat.use_nodes:
        em = mat.node_tree.nodes.get("AnnEmission")
        if em:
            em.inputs["Color"].default_value = (*color[:3], 1.0)


def set_material_alpha(mat, alpha):
    if mat and mat.use_nodes:
        v = mat.node_tree.nodes.get("AnnAlpha")
        if v:
            v.outputs[0].default_value = float(alpha)


# ----------------------------------------------------------------------------
# Helpers - geometry
# ----------------------------------------------------------------------------
def _mesh_obj(name, verts, faces, mat, collection, trim_fracs=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    if trim_fracs is not None:
        att = me.attributes.new(name="trim", type="FLOAT", domain="POINT")
        att.data.foreach_set("value", [float(v) for v in trim_fracs])
    ob = bpy.data.objects.new(name, me)
    collection.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


def _disc_mesh(name, radius, segs=24):
    verts = [(0.0, 0.0, 0.0)]
    for i in range(segs):
        a = 2 * math.pi * i / segs
        verts.append((math.cos(a) * radius, math.sin(a) * radius, 0.0))
    faces = [(0, 1 + i, 1 + (i + 1) % segs) for i in range(segs)]
    return verts, faces


def rounded_rect_verts(w, h, r, segs=8):
    r = max(1e-5, min(r, w / 2 - 1e-5, h / 2 - 1e-5))
    pts = []
    cx, cy = w / 2 - r, h / 2 - r
    for (sx, sy, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(segs + 1):
            a = math.radians(a0 + 90.0 * i / segs)
            pts.append((sx * cx + math.cos(a) * r, sy * cy + math.sin(a) * r, 0.0))
    return pts


def _curve_obj(name, points, closed, bevel_depth, mat, collection, cyclic=False):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.fill_mode = "FULL"
    cu.bevel_depth = max(1e-5, bevel_depth)
    cu.bevel_resolution = 2
    cu.resolution_u = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for i, p in enumerate(points):
        sp.points[i].co = (p[0], p[1], p[2], 1.0)
    sp.use_cyclic_u = cyclic or closed
    ob = bpy.data.objects.new(name, cu)
    collection.objects.link(ob)
    if mat is not None:
        cu.materials.append(mat)
    return ob


def _bezier_curve_obj(name, pts, closed, bevel_depth, mat, col):
    """Straight-segment Bezier path (FREE handles along each edge).
    Closed loops are built as an open spline ending on its first point: Blender only
    trims bevel_factor_end on non-cyclic splines, so this is what makes the plot
    outline's draw-on / trim animation actually work."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.fill_mode = "FULL"
    cu.bevel_depth = max(1e-5, bevel_depth)
    cu.bevel_resolution = 2
    cu.resolution_u = 6
    cu.use_fill_caps = True
    n = len(pts)
    seq = [tuple(p) for p in pts]
    if closed:
        seq = seq + [tuple(pts[0])]
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(seq) - 1)
    for i, p in enumerate(seq):
        P = Vector(p)
        bp = sp.bezier_points[i]
        bp.co = P
        if closed:
            prev = Vector(pts[(i - 1) % n])
            nxt = Vector(pts[(i + 1) % n])
        else:
            prev = Vector(seq[i - 1]) if i > 0 else P
            nxt = Vector(seq[i + 1]) if i < len(seq) - 1 else P
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
        bp.handle_left = P + (prev - P) / 3.0
        bp.handle_right = P + (nxt - P) / 3.0
    sp.use_cyclic_u = False
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)
    if mat is not None:
        cu.materials.append(mat)
    return ob


def _curve_multi(name, segments, bevel_depth, mat, collection):
    """Curve with several open straight-segment BEZIER splines (one object); bezier so
    bevel_factor_end trim animation works."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.fill_mode = "FULL"
    cu.bevel_depth = max(1e-5, bevel_depth)
    cu.bevel_resolution = 2
    cu.resolution_u = 6
    cu.use_fill_caps = True
    for pts in segments:
        if len(pts) < 2:
            continue
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            P = Vector(p)
            bp = sp.bezier_points[i]
            bp.co = P
            prev = Vector(pts[i - 1]) if i > 0 else P
            nxt = Vector(pts[i + 1]) if i < len(pts) - 1 else P
            bp.handle_left_type = "FREE"
            bp.handle_right_type = "FREE"
            bp.handle_left = P + (prev - P) / 3.0
            bp.handle_right = P + (nxt - P) / 3.0
        sp.use_cyclic_u = False
    ob = bpy.data.objects.new(name, cu)
    collection.objects.link(ob)
    if mat is not None:
        cu.materials.append(mat)
    return ob


def _pts_to_json(points):
    out = []
    for p in points:
        v = Vector(p)
        out.append([round(v.x, 6), round(v.y, 6), round(v.z, 6)])
    return json.dumps(out)


def _pts_from_json(text):
    if not text:
        return None
    try:
        arr = json.loads(text)
        return [tuple(float(c) for c in p[:3]) for p in arr if len(p) >= 3]
    except Exception:
        return None


def _reset_curve_splines(cu, segments):
    while len(cu.splines):
        cu.splines.remove(cu.splines[0])
    for pts in segments:
        if len(pts) < 2:
            continue
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            sp.points[i].co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
        sp.use_cyclic_u = False


def _pill_base_ts(root, text):
    try:
        return float(text.get("ann_text_base", text.data.size))
    except Exception:
        return float(text.data.size)


def _fit_pill_to_label(root):
    """Size the pill plate + border to the current label text at its BASE font size
    (independent of Text scale and Pill size), recentre the text, re-gap the dim line."""
    if root is None or root.get("ann_kind") not in ("pill", "dimension"):
        return
    text = None
    for o in _iter_objs(root):
        if o.type == "FONT" and o.get("ann_role") == "text":
            text = o
            break
    if text is None:
        return
    try:
        base_ts = _pill_base_ts(root, text)
        body = str(text.data.body or "")
        kind = root.get("ann_kind", "")
        stored = "ann_L" in root
        L = float(root.get("ann_L", 0.0))
        cy = float(root.get("ann_cy", 0.0))
        cx = L * 0.5 if kind == "dimension" else 0.0
        if not stored:
            plate0 = None
            for o in _iter_objs(root):
                if o.get("ann_role") == "plate":
                    plate0 = o
                    break
            if plate0 is not None:
                cx = float(plate0.location.x)
                cy = float(plate0.location.y)
            else:
                cx = float(text.location.x)
                cy = float(text.location.y) + base_ts * 0.02
        if base_ts <= 1e-5:
            return
        lines = [l for l in str(body).split("\n")]
        if not lines:
            lines = [""]
        nlines = max(1, len(lines))
        longest = max([len(l) for l in lines] + [1])
        tw = max(0.62 * base_ts * longest, 1.2 * base_ts)
        pw = tw + 2 * 0.72 * base_ts
        ph = (1.9 + (nlines - 1) * 1.0) * base_ts
        rad = min(ph / 2.0, 0.95 * base_ts)
        root["ann_pw"] = float(pw)
        root["ann_ph"] = float(ph)
        root["ann_ts"] = float(base_ts)
        for o in _iter_objs(root):
            role = o.get("ann_role")
            if o.type == "MESH" and role == "plate":
                try:
                    me = o.data
                    verts = rounded_rect_verts(pw, ph, rad)
                    me.clear_geometry()
                    me.from_pydata(verts, [], [list(range(len(verts)))])
                    me.update()
                except Exception:
                    pass
            elif o.type == "CURVE" and role == "border":
                try:
                    bverts = rounded_rect_verts(pw, ph, rad)
                    bverts.append(bverts[0])
                    _reset_spline_pts(o.data, bverts)
                except Exception:
                    pass
            elif o.type == "FONT" and role == "text":
                try:
                    o.location = (cx, cy - base_ts * 0.02, 0.004)
                except Exception:
                    pass
    except Exception:
        return
    _regap_dim_line(root)


def _reset_bezier_line(cu, a, b):
    """Make `cu` a single 2-point straight BEZIER spline from a to b (trim-able bevel_factor)."""
    while len(cu.splines):
        cu.splines.remove(cu.splines[0])
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(1)
    A_ = Vector(a)
    B_ = Vector(b)
    p0 = sp.bezier_points[0]
    p1 = sp.bezier_points[1]
    p0.co = A_
    p1.co = B_
    for bp in (p0, p1):
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
    p0.handle_left = A_
    p0.handle_right = A_ + (B_ - A_) / 3.0
    p1.handle_right = B_
    p1.handle_left = B_ - (B_ - A_) / 3.0
    sp.use_cyclic_u = False


def _billboard_quat(context):
    """Rotation that makes a local XY plane face the scene camera (local +Z points at the
    camera, local +Y is the camera's up). Camera local axes are X right / Y up / Z backward."""
    try:
        cam = context.scene.camera
        if cam is not None:
            return cam.matrix_world.to_quaternion().copy()
    except Exception:
        pass
    try:
        q, _ = _view_quat(context)
        return q.copy()
    except Exception:
        return Quaternion()


def _fit_callout(root):
    """Auto-layout a Building Callout: the text box fits the current label (width = longest
    line, height = line count); the leader line runs from the clicked point up to the box's
    bottom centre (so it lengthens as the box grows with new lines); anchor dot stays at origin."""
    if root is None or root.get("ann_kind") != "callout":
        return
    text = None
    for o in _iter_objs(root):
        if o.type == "FONT" and o.get("ann_role") == "text":
            text = o
            break
    if text is None:
        return
    try:
        ts = float(text.data.size)
        body = str(text.data.body or "")
    except Exception:
        return
    if ts <= 1e-5:
        return
    lines = body.split("\n")
    nlines = max(1, len(lines))
    longest = max([len(l) for l in lines] + [1])
    tw = max(0.62 * ts * longest, 1.2 * ts)
    pw = tw + 2 * 0.72 * ts
    ph = (1.9 + (nlines - 1) * 1.0) * ts
    rad = min(ph / 2.0, 0.95 * ts)
    gap = 0.55 * ts
    try:
        lmul = max(0.05, float(root.ann_callout_line))
    except Exception:
        lmul = 1.0
    # root stays world-aligned: the leader is world-vertical (straight up);
    # the text box is billboarded to face the scene camera (falls back to viewport view).
    try:
        root.rotation_mode = "QUATERNION"
        root.rotation_quaternion = Quaternion()
    except Exception:
        pass
    line_len = (gap + ph) * lmul
    q = _billboard_quat(bpy.context)
    try:
        root["ann_callout_qsig"] = [round(q.w, 4), round(q.x, 4), round(q.y, 4), round(q.z, 4)]
    except Exception:
        pass
    top = Vector((0.0, 0.0, line_len))
    p_plate = top + (q @ Vector((0.0, ph * 0.5, -0.001)))
    p_border = top + (q @ Vector((0.0, ph * 0.5, 0.0)))
    p_text = top + (q @ Vector((0.0, ph * 0.5 - ts * 0.02, 0.002)))
    for o in _iter_objs(root):
        role = o.get("ann_role")
        if o.type == "MESH" and role == "plate":
            try:
                me = o.data
                verts = rounded_rect_verts(pw, ph, rad)
                me.clear_geometry()
                me.from_pydata(verts, [], [list(range(len(verts)))])
                me.update()
                o.rotation_mode = "QUATERNION"
                o.rotation_quaternion = q
                o.location = p_plate
            except Exception:
                pass
        elif o.type == "CURVE" and role == "border":
            try:
                bverts = rounded_rect_verts(pw, ph, rad)
                bverts.append(bverts[0])
                _reset_spline_pts(o.data, bverts)
                o.rotation_mode = "QUATERNION"
                o.rotation_quaternion = q
                o.location = p_border
            except Exception:
                pass
        elif o.type == "FONT" and role == "text":
            try:
                o.rotation_mode = "QUATERNION"
                o.rotation_quaternion = q
                o.location = p_text
            except Exception:
                pass
        elif o.type == "CURVE" and role == "line":
            try:
                _reset_bezier_line(o.data, (0.0, 0.0, 0.0), (0.0, 0.0, line_len))
            except Exception:
                pass


def _regap_dim_line(root):
    """Break the thin dimension line around pill width * Pill size (line width/ticks untouched)."""
    if root is None or root.get("ann_kind") != "dimension" or "ann_L" not in root:
        return
    try:
        L = float(root.get("ann_L", 0.0))
        cy = float(root.get("ann_cy", 0.0))
        pw = float(root.get("ann_pw", 0.0))
        base_ts = float(root.get("ann_ts", 0.0))
        try:
            ps = float(root.ann_pill_scale)
        except Exception:
            ps = 1.0
        if pw <= 0.0:
            return
        gap = pw * ps * 0.5 + 0.10 * base_ts
        segs = []
        if L * 0.5 - gap > 1e-4:
            segs.append([(0.0, cy, 0.0), (L * 0.5 - gap, cy, 0.0)])
        if L - (L * 0.5 + gap) > 1e-4:
            segs.append([(L * 0.5 + gap, cy, 0.0), (L, cy, 0.0)])
        for o in _iter_objs(root):
            if o.type == "CURVE" and o.get("ann_role") == "line":
                _reset_curve_splines(o.data, segs)
    except Exception:
        pass


def _reset_spline_pts(cu, pts):
    """Replace the points of a curve's first (only) spline. Works on Blender 4.x/5.x
    where spline.points has no .clear()."""
    if len(cu.splines):
        cu.splines.remove(cu.splines[0])
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (float(p[0]), float(p[1]), float(p[2]), 1.0)
    return sp


def _rounded_rect_curve_points(w, h, r, segs=8):
    return rounded_rect_verts(w, h, r, segs)


def _make_text(name, text, size, mat, collection, align_x="CENTER", align_y="CENTER", font=None):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = text
    cu.size = size
    cu.align_x = align_x
    cu.align_y = align_y
    if font is not None:
        cu.font = font
    ob = bpy.data.objects.new(name, cu)
    collection.objects.link(ob)
    if mat is not None:
        cu.materials.append(mat)
    return ob


def _load_font(name, path_candidates):
    for p in path_candidates:
        if p and os.path.exists(p):
            try:
                return bpy.data.fonts.load(p, check_existing=True)
            except Exception:
                pass
    return None


def _collection(context):
    col = None
    try:
        col = context.collection
    except Exception:
        col = None
    if col is None or col.name == "Scene Collection":
        try:
            col = context.scene.collection
        except Exception:
            col = None
    if col is None:
        for sc in bpy.data.scenes:
            col = sc.collection
            break
    return col


def _view_quat(context):
    rv3d = None
    try:
        rv3d = context.region_data
    except Exception:
        pass
    if rv3d is None:
        try:
            area = context.area
            if area and area.type == "VIEW_3D":
                rv3d = area.spaces.active.region_3d
        except Exception:
            rv3d = None
    if rv3d is not None:
        return rv3d.view_rotation.copy(), rv3d
    return Quaternion(), None


def _ray_point(context, event):
    try:
        region = context.region
        rv3d = context.region_data
        coord = (event.mouse_region_x, event.mouse_region_y)
        origin = region_2d_to_origin_3d(region, rv3d, coord)
        direction = region_2d_to_vector_3d(region, rv3d, coord)
    except Exception:
        origin = context.scene.cursor.location.copy()
        direction = Vector((0, 0, -1))
    deps = context.evaluated_depsgraph_get()
    hit, loc, *_ = context.scene.ray_cast(deps, origin, direction)
    if hit:
        return loc
    z0 = context.scene.cursor.location.z
    if abs(direction.z) < 1e-6:
        return origin + direction * 5.0
    t = (z0 - origin.z) / direction.z
    return origin + direction * t


# ----------------------------------------------------------------------------
# Root property defaults + shared style application
# ----------------------------------------------------------------------------
def init_root(root, kind, color=DEF_GOLD, accent=DEF_CREAM, width=0.04, anim="DRAW",
              duration=1.0, delay=0.0, alpha=0.78, text_scale=1.0, anim_start=0, bead_size=1.0,
              text_color=DEF_CREAM):
    root["ann_kind"] = kind
    root["ann_base_width"] = float(width)
    root["ann_base_text_scale"] = 1.0
    root["ann_anim_applied"] = ""
    root["_ann_anim_start"] = int(anim_start)
    # real RNA props (only exist while addon is enabled)
    try:
        root.ann_kind = kind
        root.ann_color = (color[0], color[1], color[2])
        root.ann_accent = (accent[0], accent[1], accent[2])
        root.ann_width = float(width)
        root.ann_text_scale = 1.0
        root.ann_alpha = float(alpha)
        root.ann_anim_mode = anim
        root.ann_anim_duration = float(duration)
        root.ann_anim_delay = float(delay)
        root.ann_bead_size = float(bead_size)
        root.ann_text_color = (text_color[0], text_color[1], text_color[2])
        root.ann_beads = True
        root.ann_scale = 1.0
        root.scale = (1.0, 1.0, 1.0)
        root.ann_label = ""
        root.ann_pill_scale = 1.0
        root.ann_road_smooth = 0.0
        root.ann_fill = False
        root.ann_fill_opacity = 0.30
        root.ann_callout_line = 1.0
        root.ann_fill_color = (DEF_FILL_GREEN[0], DEF_FILL_GREEN[1], DEF_FILL_GREEN[2])
    except Exception:
        pass


def _iter_objs(root):
    yield root
    for c in root.children_recursive:
        yield c


def _fill_child(root):
    try:
        for c in root.children:
            if c.get("ann_role") == "fill" and c.type == "MESH":
                return c
    except Exception:
        pass
    return None


def _fill_curve_sig(root):
    try:
        sp = root.data.splines[0]
        return tuple(round(v, 4) for bp in sp.bezier_points for v in (
            bp.co.x, bp.co.y, bp.co.z,
            bp.handle_left.x, bp.handle_left.y, bp.handle_left.z,
            bp.handle_right.x, bp.handle_right.y, bp.handle_right.z))
    except Exception:
        return None


_fill_sig = {}


def _sample_boundary_loop(root, segs=12):
    """Dense polyline along the boundary curve's current Bezier points + handles (closed loop)."""
    out = []
    try:
        sp = root.data.splines[0]
        bps = sp.bezier_points
        n = len(bps)
    except Exception:
        return out
    if n < 2:
        return out
    for i in range(n - 1):
        P0 = bps[i].co
        H0 = bps[i].handle_right
        P3 = bps[i + 1].co
        H1 = bps[i + 1].handle_left
        for k in range(segs):
            t = k / segs
            u = 1.0 - t
            out.append((P0 * (u * u * u) + H0 * (3 * u * u * t) + H1 * (3 * u * t * t) + P3 * (t * t * t)).copy())
    try:
        last = bps[-1].co.copy()
        if not out or (last - out[0]).length > 1e-5:
            out.append(last)
    except Exception:
        pass
    cleaned = []
    for p in out:
        if not cleaned or (p - cleaned[-1]).length > 1e-5:
            cleaned.append(p)
    if len(cleaned) > 1 and (cleaned[0] - cleaned[-1]).length < 1e-5:
        cleaned.pop()
    return cleaned


def _update_fill_geometry(root):
    """Rebuild the fill polygon mesh from the boundary's current Bezier points + handles
    (triangulated with mathutils tessellate_polygon), offset a hair along the face normal."""
    ob = _fill_child(root)
    if ob is None or ob.type != "MESH":
        return False
    pts = _sample_boundary_loop(root)
    if len(pts) < 3:
        return False
    nx = ny = nz = 0.0
    m = len(pts)
    for i in range(m):
        a = pts[i]
        b = pts[(i + 1) % m]
        nx += (a.y - b.y) * (a.z + b.z)
        ny += (a.z - b.z) * (a.x + b.x)
        nz += (a.x - b.x) * (a.y + b.y)
    nrm = Vector((nx, ny, nz))
    if nrm.length < 1e-9:
        nrm = Vector((0.0, 0.0, 1.0))
    nrm.normalize()
    if nrm.z < 0:
        nrm = -nrm
    off = nrm * 0.0012
    verts = [(p.x + off.x, p.y + off.y, p.z + off.z) for p in pts]
    tris = []
    try:
        from mathutils.geometry import tessellate_polygon
        tris = [tuple(int(k) for k in t) for t in tessellate_polygon([pts])]
    except Exception:
        tris = []
    if not tris:
        tris = [tuple(range(len(verts)))]
    me = ob.data
    try:
        me.clear_geometry()
        me.from_pydata(verts, [], tris)
        me.update()
    except Exception:
        return False
    try:
        _fill_sig[root.name] = _fill_curve_sig(root)
    except Exception:
        pass
    return True


def _ensure_fill_child(root):
    """Create (or return) the transparent-green fill polygon child of a plot outline.
    The mesh is rebuilt from the boundary curve's live Bezier points + handles, so it
    follows whenever points or handles are moved (see the watcher tick)."""
    if root is None or root.get("ann_kind") != "boundary":
        return None
    ch = _fill_child(root)
    if ch is not None:
        return ch
    col = None
    try:
        if len(root.users_collection):
            col = root.users_collection[0]
    except Exception:
        col = None
    if col is None:
        return None
    name = root.name + "_fill"
    try:
        fcol = tuple(root.ann_fill_color)[:3]
    except Exception:
        fcol = DEF_FILL_GREEN
    try:
        fop = float(root.ann_fill_opacity)
    except Exception:
        fop = 0.30
    mat = make_emission_material(name, fcol, fop)
    me = bpy.data.meshes.new(name + "_mesh")
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    ob["ann_role"] = "fill"
    ob.parent = root
    ob.matrix_parent_inverse = Matrix.Identity(4)
    ob.location = (0.0, 0.0, 0.0)
    try:
        ob.hide_select = True
    except Exception:
        pass
    _update_fill_geometry(root)
    return ob


def apply_style(root):
    """Live-update colours / widths / alpha from root RNA properties."""
    if root is None:
        return
    try:
        color = tuple(root.ann_color)[:3]
        accent = tuple(root.ann_accent)[:3]
        width = float(root.ann_width)
        alpha = float(root.ann_alpha)
        text_scale = float(root.ann_text_scale)
        text_color = tuple(root.ann_text_color)[:3]
        try:
            fill_color = tuple(root.ann_fill_color)[:3]
            fill_opacity = float(root.ann_fill_opacity)
        except Exception:
            fill_color = DEF_FILL_GREEN
            fill_opacity = 0.30
    except Exception:
        return
    kind = root.get("ann_kind", "")
    for o in _iter_objs(root):
        role = o.get("ann_role", "")
        if o.type == "CURVE":
            if role == "line" and o.data is not None:
                o.data.bevel_depth = max(0.0002, width * 0.5 * float(o.get("ann_width_mul", 1.0)))
            if role == "border" and o.data is not None:
                o.data.bevel_depth = max(0.0002, width * 0.5 * 0.72)
            if role == "tick" and o.data is not None:
                o.data.bevel_depth = max(0.0002, width * 0.45)
        if o.type in ("CURVE", "MESH", "FONT") and o.data is not None:
            for mat in o.data.materials:
                if mat is None:
                    continue
                if role == "line":
                    set_material_color(mat, color)
                elif role == "border":
                    set_material_color(mat, color)
                elif role == "tick":
                    set_material_color(mat, color)
                elif role == "rule":
                    set_material_color(mat, color)
                elif role == "text":
                    set_material_color(mat, text_color)
                elif role == "unit":
                    set_material_color(mat, color)
                elif role == "plate":
                    set_material_color(mat, DEF_PLATE)
                    set_material_alpha(mat, alpha)
                elif role == "paint":
                    set_material_color(mat, color)
                elif role == "asphalt":
                    set_material_color(mat, accent)
                elif role == "fill":
                    set_material_color(mat, fill_color)
                    set_material_alpha(mat, fill_opacity)
                elif role == "bead":
                    set_material_color(mat, accent)
                elif role == "bead_core":
                    set_material_color(mat, color)
                elif role == "bead_ring":
                    set_material_color(mat, DEF_PLATE)
        if o.type == "FONT":
            base = float(o.get("ann_text_base", o.data.size))
            o["ann_text_base"] = base
            try:
                o.data.size = max(0.001, base * text_scale)
            except Exception:
                pass
        if role == "fill":
            try:
                show = bool(root.ann_fill) if kind == "boundary" else False
            except Exception:
                show = False
            try:
                o.hide_viewport = not show
                o.hide_render = not show
                o.hide_set(not show)
            except Exception:
                pass
        if role in ("bead_ring", "bead", "bead_core"):
            try:
                bs = float(root.ann_bead_size)
            except Exception:
                bs = 1.0
            o.delta_scale = (bs, bs, bs)
            try:
                show = bool(root.ann_beads)
            except Exception:
                show = True
            try:
                o.hide_viewport = not show
                o.hide_render = not show
                o.hide_set(not show)
            except Exception:
                pass
        if kind in ("pill", "dimension") and role in ("plate", "border"):
            try:
                ps = float(root.ann_pill_scale)
            except Exception:
                ps = 1.0
            o.delta_scale = (ps, ps, ps)
    if kind == "dimension":
        _regap_dim_line(root)
    if kind == "boundary":
        try:
            fill_on = bool(root.ann_fill)
        except Exception:
            fill_on = False
        if fill_on:
            try:
                had = _fill_child(root) is not None
                ch = _ensure_fill_child(root)
                if ch is not None and not had:
                    apply_style(root)
            except Exception:
                pass
    if kind == "callout":
        try:
            _fit_callout(root)
        except Exception:
            pass
    _ = kind


# ----------------------------------------------------------------------------
# Builders
# ----------------------------------------------------------------------------
def build_boundary(context, points, closed=True, width=0.04, color=DEF_GOLD, accent=DEF_CREAM,
                   name="PlotOutline", beads=True, anim="DRAW", duration=1.0, bead_size=1.0,
                   fill=False, fill_opacity=0.30, fill_color=DEF_FILL_GREEN):
    col = _collection(context)
    rv3d_q, _ = _view_quat(context)
    z = float(points[0][2]) if len(points[0]) > 3 else points[0][2]

    def P(p):
        return (float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else z)

    wpts = [P(p) for p in points]
    m_line = make_emission_material(name + "_line", color)
    ob = _bezier_curve_obj(name, wpts, closed, width * 0.5, m_line, col)
    ob["ann_role"] = "line"
    root = ob
    init_root(root, "boundary", color=color, accent=accent, width=width, anim=anim, duration=duration,
              bead_size=bead_size)
    try:
        root.ann_fill_color = (float(fill_color[0]), float(fill_color[1]), float(fill_color[2]))
        root.ann_fill_opacity = float(fill_opacity)
        root.ann_fill = bool(fill)
    except Exception:
        pass

    if beads and closed:
        # Beads are vertex-parented to the curve's control points (parent_vertices = point index),
        # so editing the curve (Tab > move point) moves the line AND its beads together.
        m_ring = make_emission_material(name + "_ring", (0.02, 0.02, 0.02))
        m_bead = make_emission_material(name + "_bead", accent)
        m_core = make_emission_material(name + "_core", color)
        view_n = rv3d_q @ Vector((0, 0, 1))
        view_mat = rv3d_q.to_matrix().to_4x4()
        for i, p in enumerate(wpts):
            for tag, rad, mat, role, zoff in (
                ("ring", width * 1.9, m_ring, "bead_ring", 0.002),
                ("bead", width * 1.2, m_bead, "bead", 0.003),
                ("core", width * 0.5, m_core, "bead_core", 0.004),
            ):
                verts, faces = _disc_mesh(f"{name}_b{i}_{tag}", rad)
                bo = _mesh_obj(f"{name}_b{i}_{tag}", verts, faces, mat, col)
                bo["ann_role"] = role
                bo.parent = root
                bo.parent_type = "VERTEX"
                bo.parent_vertices = (i, 0, 0)
                bo.matrix_parent_inverse = Matrix.Identity(4)
                bo.matrix_basis = Matrix.Translation(view_n * zoff) @ view_mat
                bo.hide_select = True
    apply_style(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    return root


def build_pill(context, text="29 ft", location=None, size=0.5, pad_x=0.28, pad_y=0.14,
               width=0.04, color=DEF_GOLD, accent=DEF_CREAM, alpha=0.78, name="Pill",
               anim="POP", duration=0.8, quat=None, font=None):
    col = _collection(context)
    # preset pills spawn flat on the XY plane (face up); only dimensions orient their pill
    q = Quaternion() if quat is None else quat
    if location is None:
        location = context.scene.cursor.location.copy()
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.1
    root.location = location
    root.rotation_mode = "QUATERNION"
    root.rotation_quaternion = q
    init_root(root, "pill", color=color, accent=accent, width=width, anim=anim, duration=duration, alpha=alpha)

    m_plate = make_emission_material(name + "_plate", DEF_PLATE, alpha)
    m_border = make_emission_material(name + "_border", color)
    m_text = make_emission_material(name + "_text", accent)

    wtxt = max(size * 0.62 * len(text), size * 0.9)
    pw = wtxt + 2 * pad_x * size * 2
    ph = size * 1.9
    verts = rounded_rect_verts(pw, ph, ph / 2)
    plate = _mesh_obj(name + "_plate", verts, [list(range(len(verts)))], m_plate, col)
    plate["ann_role"] = "plate"
    plate.parent = root
    plate.matrix_parent_inverse = Matrix.Identity(4)
    plate.location = (0, 0, -0.002)

    bverts = [(x, y, 0.0) for (x, y, _) in rounded_rect_verts(pw, ph, ph / 2)]
    bverts.append(bverts[0])
    border = _curve_obj(name + "_border", bverts, True, width * 0.5 * 0.72, m_border, col, cyclic=False)
    border["ann_role"] = "border"
    border.parent = root
    border.matrix_parent_inverse = Matrix.Identity(4)
    border.location = (0, 0, 0.0)

    root["ann_pw"] = float(pw)
    root["ann_ph"] = float(ph)
    root["ann_ts"] = float(size)
    tx = _make_text(name + "_text", text, size, m_text, col, font=font)
    tx["ann_role"] = "text"
    tx.parent = root
    tx.matrix_parent_inverse = Matrix.Identity(4)
    tx.location = (0, 0, 0.004)
    tx["ann_text_base"] = size
    try:
        root.ann_label = str(text)
    except Exception:
        pass
    apply_style(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    return root


def build_dimension(context, p1, p2, label=None, scale=1.0, unit="ft", offset=0.0,
                    text_size=0.5, width=0.04, color=DEF_GOLD, accent=DEF_CREAM,
                    alpha=0.78, show_line=True, anim="DRAW", duration=0.8, name="Dimension",
                    font=None, quat=None, flip=False):
    col = _collection(context)
    q, _ = _view_quat(context)
    p1 = Vector(p1)
    p2 = Vector(p2)
    L = (p2 - p1).length
    if L < 1e-6:
        return None
    d = (p2 - p1).normalized()
    normal = (q @ Vector((0, 0, 1)))
    if quat is not None:
        normal = quat @ Vector((0, 0, 1))
    up_screen = q @ Vector((0, 1, 0))
    right_screen = q @ Vector((1, 0, 0))
    # keep reading direction left-to-right on screen (or bottom-to-top when vertical)
    if d.dot(right_screen) < -1e-3 or (abs(d.dot(right_screen)) <= 1e-3 and d.dot(up_screen) < 0):
        p1, p2 = p2, p1
        d = -d
    perp = normal.cross(d)
    if perp.length < 1e-6:
        perp = Vector((0, 1, 0))
    perp.normalize()
    if flip:
        perp = -perp
    else:
        # default: offset to the screen-up side of the line
        if perp.dot(up_screen) < 0:
            perp = -perp
    x = d
    y = perp
    z = x.cross(y)
    if z.dot(normal) < 0:
        z = -z
        y = -y
    basis = Matrix((
        (x.x, y.x, z.x, 0),
        (x.y, y.y, z.y, 0),
        (x.z, y.z, z.z, 0),
        (0, 0, 0, 1),
    ))
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.1
    root.location = p1
    root.rotation_mode = "QUATERNION"
    root.rotation_quaternion = basis.to_quaternion()
    init_root(root, "dimension", color=color, accent=accent, width=width, anim=anim, duration=duration, alpha=alpha)

    if label is None or label == "":
        label = f"{L * scale:.1f} {unit}".strip()
    ts = text_size
    if ts <= 0:
        ts = max(0.05, min(0.5, L * 0.085))
    pad_x = ts * 0.72
    pad_y = ts * 0.32
    tw = ts * 0.62 * len(label)
    pw = tw + 2 * pad_x
    ph = ts * 1.9
    cy = offset

    m_plate = make_emission_material(name + "_plate", DEF_PLATE, alpha)
    m_border = make_emission_material(name + "_border", color)
    m_text = make_emission_material(name + "_text", accent)

    verts = rounded_rect_verts(pw, ph, ph / 2)
    plate = _mesh_obj(name + "_plate", verts, [list(range(len(verts)))], m_plate, col)
    plate["ann_role"] = "plate"
    plate.parent = root
    plate.matrix_parent_inverse = Matrix.Identity(4)
    plate.location = (L / 2, cy, -0.002)

    bverts = rounded_rect_verts(pw, ph, ph / 2)
    bverts.append(bverts[0])
    border = _curve_obj(name + "_border", bverts, True, width * 0.5 * 0.72, m_border, col, cyclic=False)
    border["ann_role"] = "border"
    border.parent = root
    border.matrix_parent_inverse = Matrix.Identity(4)
    border.location = (L / 2, cy, 0.0)

    tx = _make_text(name + "_text", label, ts, m_text, col, font=font)
    tx["ann_role"] = "text"
    tx.parent = root
    tx.matrix_parent_inverse = Matrix.Identity(4)
    tx.location = (L / 2, cy - ts * 0.02, 0.004)
    tx["ann_text_base"] = ts

    if show_line:
        m_line = make_emission_material(name + "_line", color)
        gap = pw * 0.5 + 0.10 * ts
        segs = []
        if L * 0.5 - gap > 1e-4:
            segs.append([(0.0, cy, 0.0), (L * 0.5 - gap, cy, 0.0)])
        if L - (L * 0.5 + gap) > 1e-4:
            segs.append([(L * 0.5 + gap, cy, 0.0), (L, cy, 0.0)])
        if segs:
            line = _curve_multi(name + "_dimline", segs, width * 0.5, m_line, col)
            line["ann_role"] = "line"
            line.parent = root
            line.matrix_parent_inverse = Matrix.Identity(4)
            line.location = (0, 0, -0.004)
        # T-shaped end ticks: short bars perpendicular to the dimension line at x=0 and x=L
        th = max(0.14, ph * 0.36)
        ticks = _curve_multi(name + "_ticks",
                             [[(0.0, cy - th, 0.0), (0.0, cy + th, 0.0)],
                              [(L, cy - th, 0.0), (L, cy + th, 0.0)]],
                             width * 0.45, m_line, col)
        ticks["ann_role"] = "tick"
        ticks.parent = root
        ticks.matrix_parent_inverse = Matrix.Identity(4)
        ticks.location = (0, 0, -0.003)
        apply_style(root)
    else:
        apply_style(root)
    root["ann_L"] = float(L)
    root["ann_cy"] = float(cy)
    root["ann_pw"] = float(pw)
    root["ann_ph"] = float(ph)
    root["ann_ts"] = float(ts)
    try:
        root.ann_label = str(label)
    except Exception:
        pass
    apply_style(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    return root


def build_badge(context, value="153", unit="sq. yd", location=None, size=1.0, width=0.04,
                color=DEF_GOLD, accent=DEF_CREAM, alpha=0.78, name="AreaBadge",
                anim="POP", duration=0.9, quat=None, font=None, font_bold=None):
    col = _collection(context)
    # presets spawn flat on the XY plane (face up), not billboarded to the view
    q = Quaternion() if quat is None else quat
    if location is None:
        location = context.scene.cursor.location.copy()
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.1
    root.location = location
    root.rotation_mode = "QUATERNION"
    root.rotation_quaternion = q
    init_root(root, "badge", color=color, accent=accent, width=width, anim=anim, duration=duration, alpha=alpha)

    m_plate = make_emission_material(name + "_plate", DEF_PLATE, alpha)
    m_border = make_emission_material(name + "_border", color)
    m_num = make_emission_material(name + "_num", accent)
    m_unit = make_emission_material(name + "_unit", color)
    m_rule = make_emission_material(name + "_rule", color)

    num_size = 0.92 * size
    unit_size = 0.27 * size
    pw = max(3.2 * num_size * max(1.0, len(str(value)) / 3.0), 1.4)
    pw = max(pw, 2.4 * unit_size * max(4, len(unit)) * 0.42 + 0.9)
    ph = num_size * 0.98 + unit_size * 1.7 + 0.36
    rad = 0.22 * size
    verts = rounded_rect_verts(pw, ph, rad)
    plate = _mesh_obj(name + "_plate", verts, [list(range(len(verts)))], m_plate, col)
    plate["ann_role"] = "plate"
    plate.parent = root
    plate.matrix_parent_inverse = Matrix.Identity(4)
    plate.location = (0, 0, -0.002)

    bverts = rounded_rect_verts(pw, ph, rad)
    bverts.append(bverts[0])
    border = _curve_obj(name + "_border", bverts, False, width * 0.5 * 0.72, m_border, col, cyclic=False)
    border["ann_role"] = "border"
    border.parent = root
    border.matrix_parent_inverse = Matrix.Identity(4)
    border.location = (0, 0, 0.0)

    tx = _make_text(name + "_value", str(value), num_size, m_num, col, font=font_bold or font)
    tx["ann_role"] = "text"
    tx.parent = root
    tx.matrix_parent_inverse = Matrix.Identity(4)
    tx.location = (0, unit_size * 1.05, 0.004)
    tx["ann_text_base"] = num_size

    tu = _make_text(name + "_unit", unit, unit_size, m_unit, col, font=font)
    tu["ann_role"] = "unit"
    tu.parent = root
    tu.matrix_parent_inverse = Matrix.Identity(4)
    tu.location = (0, -ph * 0.30, 0.004)
    tu["ann_text_base"] = unit_size

    # accent rules either side of the unit
    rw = 0.22 * size
    gap = 0.1 * size + unit_size * 0.6 * len(unit) * 0.55
    for side in (-1, 1):
        x0 = side * gap
        x1 = side * (gap + rw)
        rule = _curve_obj(f"{name}_rule{side}", [(x0, -ph * 0.30, 0), (x1, -ph * 0.30, 0)], False,
                          width * 0.45, m_rule, col)
        rule["ann_role"] = "rule"
        rule.parent = root
        rule.matrix_parent_inverse = Matrix.Identity(4)
        rule.location = (0, 0, 0.003)
    apply_style(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    return root


def build_callout(context, point, label="Building", size=0.42, width=0.05, color=DEF_GOLD,
                  text_color=DEF_CREAM, name="Callout", anim="DRAW", duration=1.0, line_length=1.0):
    """Building Callout: anchor dot at the clicked point, leader line going up to an
    auto-fitting text box (box + line reshape with text length / new lines)."""
    col = _collection(context)
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.15
    root.location = (float(point[0]), float(point[1]), float(point[2]) if len(point) > 2 else 0.0)
    root.rotation_mode = "QUATERNION"
    root.rotation_quaternion = Quaternion()
    init_root(root, "callout", color=color, accent=color, width=width, anim=anim,
              duration=duration, alpha=0.78, text_color=text_color)

    m_plate = make_emission_material(name + "_plate", DEF_PLATE, 0.78)
    m_border = make_emission_material(name + "_border", color)
    m_line = make_emission_material(name + "_line", color)
    m_text = make_emission_material(name + "_text", text_color)
    m_ring = make_emission_material(name + "_ring", (0.02, 0.02, 0.02))
    m_dot = make_emission_material(name + "_dot", color)

    plate = _mesh_obj(name + "_plate",
                      [(0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.1, 0.1, 0.0), (0.0, 0.1, 0.0)],
                      [(0, 1, 2, 3)], m_plate, col)
    plate["ann_role"] = "plate"
    plate.parent = root
    plate.matrix_parent_inverse = Matrix.Identity(4)

    border = _curve_obj(name + "_border", [(0, 0, 0), (0.1, 0, 0), (0.1, 0.1, 0)], False,
                        width * 0.5 * 0.72, m_border, col, cyclic=False)
    border["ann_role"] = "border"
    border.parent = root
    border.matrix_parent_inverse = Matrix.Identity(4)

    # Bezier line so bevel_factor_end trimming works (Draw-on = trim up)
    line = _bezier_curve_obj(name + "_line", [(0.0, 0.0, 0.0), (0.0, 1.0, 0.0)], False,
                             width * 0.5, m_line, col)
    line["ann_role"] = "line"
    line.parent = root
    line.matrix_parent_inverse = Matrix.Identity(4)

    tx = _make_text(name + "_text", label, size, m_text, col)
    tx["ann_role"] = "text"
    tx["ann_text_base"] = size
    tx.parent = root
    tx.matrix_parent_inverse = Matrix.Identity(4)

    # anchor dot at the clicked point: dark ring + gold disc + dark core (scaled by Bead size)
    for tag, rad, mat, role, zoff in (
        ("ring", size * 0.26, m_ring, "bead_ring", 0.0012),
        ("dot", size * 0.17, m_dot, "bead", 0.0016),
        ("core", size * 0.07, m_ring, "bead_core", 0.002),
    ):
        verts, faces = _disc_mesh(f"{name}_{tag}", rad)
        bo = _mesh_obj(f"{name}_{tag}", verts, faces, mat, col)
        bo["ann_role"] = role
        bo.parent = root
        bo.matrix_parent_inverse = Matrix.Identity(4)
        bo.location = (0.0, 0.0, zoff)
        try:
            bo.hide_select = True
        except Exception:
            pass

    try:
        root.ann_callout_line = float(max(0.05, line_length))
    except Exception:
        pass
    try:
        root.ann_label = str(label)
    except Exception:
        pass
    apply_style(root)
    _fit_callout(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    return root


def build_road(context, length=12.0, width=5.0, edge_stripe=0.16, edge_inset=0.2,
               center_stripe=0.15, dash_len=0.9, gap_len=0.75, dashes=True,
               location=None, quat=None, name="Road", color=DEF_WHITE, accent=DEF_ASPHALT):
    col = _collection(context)
    q, _ = _view_quat(context)
    if quat is not None:
        q = quat
    if location is None:
        location = context.scene.cursor.location.copy()
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.2
    root.location = location
    root.rotation_mode = "QUATERNION"
    root.rotation_quaternion = q
    init_root(root, "road", color=color, accent=accent, width=0.04, anim="NONE", duration=0.5, alpha=1.0)

    m_asph = make_emission_material(name + "_asphalt", accent[:3], 1.0)
    m_paint = make_emission_material(name + "_paint", color[:3], 1.0)

    L, W = float(length), float(width)
    a = _mesh_obj(name + "_asphalt", [(-L / 2, -W / 2, 0), (L / 2, -W / 2, 0), (L / 2, W / 2, 0), (-L / 2, W / 2, 0)],
                  [(0, 1, 2, 3)], m_asph, col)
    a["ann_role"] = "asphalt"
    a.parent = root
    a.matrix_parent_inverse = Matrix.Identity(4)

    # edge stripes
    for side in (-1, 1):
        yc = side * (W / 2 - edge_inset - edge_stripe / 2)
        es = _mesh_obj(f"{name}_edge{side}",
                       [(-L / 2, yc - edge_stripe / 2, 0), (L / 2, yc - edge_stripe / 2, 0),
                        (L / 2, yc + edge_stripe / 2, 0), (-L / 2, yc + edge_stripe / 2, 0)],
                       [(0, 1, 2, 3)], m_paint, col)
        es["ann_role"] = "paint"
        es.parent = root
        es.matrix_parent_inverse = Matrix.Identity(4)
        es.location = (0, 0, 0.002)

    if dashes:
        x = -L / 2 + gap_len
        i = 0
        while x + dash_len < L / 2:
            dsh = _mesh_obj(f"{name}_dash{i}",
                            [(x, -center_stripe / 2, 0), (x + dash_len, -center_stripe / 2, 0),
                             (x + dash_len, center_stripe / 2, 0), (x, center_stripe / 2, 0)],
                            [(0, 1, 2, 3)], m_paint, col)
            dsh["ann_role"] = "paint"
            dsh.parent = root
            dsh.matrix_parent_inverse = Matrix.Identity(4)
            dsh.location = (0, 0, 0.002)
            x += dash_len + gap_len
            i += 1
    apply_style(root)
    return root


# ----------------------------------------------------------------------------
# Road along a drawn path
# ----------------------------------------------------------------------------
def _path_samples(points, normals, samples_per_seg=12):
    """Arc-length parametrised centre line: list of (pos, normal, cum_len)."""
    out = []
    cum = 0.0
    n = len(points)
    for i in range(n - 1):
        a, b = points[i], points[i + 1]
        na, nb = normals[i], normals[i + 1]
        seg = (b - a).length
        if seg < 1e-9:
            continue
        steps = max(1, samples_per_seg)
        for k in range(steps + (1 if i == n - 2 else 0)):
            t = k / steps
            p = a.lerp(b, t)
            nr = (na * (1 - t) + nb * t)
            nr = nr.normalized() if nr.length > 1e-9 else na
            out.append((p, nr, cum + seg * t))
        cum += seg
    return out, cum


def _sample_at(samples, s):
    """(pos, normal) at arc length s (clamped)."""
    if not samples:
        return None, None
    if s <= samples[0][2]:
        return samples[0][0], samples[0][1]
    for i in range(len(samples) - 1):
        a, b = samples[i], samples[i + 1]
        if a[2] <= s <= b[2]:
            span = max(1e-9, b[2] - a[2])
            t = (s - a[2]) / span
            return a[0].lerp(b[0], t), (a[1] * (1 - t) + b[1] * t).normalized()
    return samples[-1][0], samples[-1][1]


def _half_disc_cap(name, center, tangent, normal, radius, mat, collection, sign, frac, segs=14):
    """Semicircular end cap (triangle fan) for a road ribbon end; `trim` attr = frac."""
    pts = [center.copy()]
    for i in range(segs + 1):
        th = math.pi * i / segs
        pts.append(center + normal * (radius * math.cos(th)) + tangent * (sign * radius * math.sin(th)))
    verts = [(p.x, p.y, p.z) for p in pts]
    faces = [(0, i, i + 1) for i in range(1, segs + 1)]
    ob = _mesh_obj(name, verts, faces, mat, collection, trim_fracs=[frac] * len(verts))
    ob["ann_role"] = "asphalt"
    return ob


def _smooth_road_points(P, smooth, width):
    """Catmull-Rom (cubic Bezier) smoothing helper (used for the click-path preview)."""
    if smooth <= 1e-4 or len(P) < 3:
        return list(P)
    out = []
    n = len(P)
    step_len = max(0.06, float(width) * 0.06)
    for i in range(n - 1):
        p0, p1 = P[i], P[i + 1]
        prev = P[i - 1] if i > 0 else p0
        nxt = P[i + 2] if i + 2 < n else p1
        c1 = p0 + (p1 - prev) * (smooth / 6.0)
        c2 = p1 - (nxt - p0) * (smooth / 6.0)
        chord = (p1 - p0).length
        steps = max(3, min(64, int(math.ceil(chord / step_len))))
        for k in range(steps):
            t = k / steps
            u = 1.0 - t
            out.append(p0 * (u * u * u) + c1 * (3 * u * u * t) + c2 * (3 * u * t * t) + p1 * (t * t * t))
    out.append(P[-1].copy())
    return out


def _road_point_handles(P, smooth):
    """Per-point (handle_left, handle_right) for a Catmull-Rom-like Bezier path at smoothness s."""
    n = len(P)
    out = []
    for i in range(n):
        prev = P[i - 1] if i > 0 else P[i]
        nxt = P[i + 1] if i + 1 < n else P[i]
        d = (nxt - prev) * (smooth / 6.0)
        out.append((P[i] - d, P[i] + d))
    return out


def _make_road_path_curve(name, parent, P, smooth, col):
    """Editable Bezier path for a road. Its points + handles ARE the road's centre line:
    move points / drag handles in Edit Mode, then 'Rebuild from path' (or touch Corner smooth)."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.fill_mode = "FULL"
    cu.resolution_u = 12
    cu.bevel_depth = 0.012
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(P) - 1)
    handles = _road_point_handles(P, smooth)
    for i, p in enumerate(P):
        bp = sp.bezier_points[i]
        bp.co = p
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
        bp.handle_left, bp.handle_right = handles[i]
    sp.use_cyclic_u = False
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = Matrix.Identity(4)
    ob["ann_role"] = "path"
    ob.hide_render = True
    try:
        ob.show_in_front = True
    except Exception:
        pass
    return ob


def _path_child(root):
    try:
        for c in root.children:
            if c.get("ann_role") == "path" and c.type == "CURVE":
                return c
    except Exception:
        pass
    return None


def _derive_recipe_from_meshes(root):
    """Legacy roads (made before recipes were stored, or before the path curve existed) have no
    ann_road_* props. Reconstruct the road recipe from the existing ribbon meshes: centre line &
    width from the asphalt strip, stripe widths/insets from edgeL/edgeR, dash width/length/gap
    from the dash quads, round caps from cap meshes. Stores the recipe props on root."""
    asp = None
    caps = False
    for c in root.children:
        if c.type == "MESH" and c.get("ann_role") == "asphalt":
            if "_cap_" in c.name:
                caps = True
            elif asp is None:
                asp = c
    if asp is None or asp.data is None:
        return False
    vs = [Vector(v.co) for v in asp.data.vertices]
    if len(vs) < 4 or len(vs) % 2 != 0:
        return False
    n = len(vs) // 2
    P = []
    normals = []
    width_acc = 0.0
    for i in range(n):
        a, b = vs[2 * i], vs[2 * i + 1]
        P.append((a + b) * 0.5)
        d = a - b
        width_acc += d.length
        normals.append(d.normalized() if d.length > 1e-9 else Vector((0, 1, 0)))
    width = width_acc / max(1, n)
    t0 = P[1] - P[0] if len(P) > 1 else Vector((1, 0, 0))
    if t0.length < 1e-9:
        t0 = Vector((1, 0, 0))
    vn = t0.normalized().cross(normals[0])
    if vn.length < 1e-9:
        vn = Vector((0, 0, 1))
    vn.normalize()
    half = width * 0.5
    edge_stripe, edge_inset = 0.11, 0.0
    center_stripe, dash_len, gap_len = 0.09, 0.55, 0.5
    el = er = None
    dash_objs = []
    for c in root.children:
        if c.type == "MESH" and c.get("ann_role") == "paint" and c.data is not None and len(c.data.vertices) >= 4:
            nm = c.name
            if "edgeL" in nm:
                el = c
            elif "edgeR" in nm:
                er = c
            elif "_dash" in nm:
                dash_objs.append(c)
    try:
        if el is not None:
            a = Vector(el.data.vertices[0].co)
            b = Vector(el.data.vertices[1].co)
            sw = (a - b).length
            if sw > 1e-5:
                off = ((a + b) * 0.5 - P[0]).length
                edge_stripe = sw
                edge_inset = max(0.0, min(half, half - off - sw * 0.5))
    except Exception:
        pass
    dashes = bool(dash_objs)
    if dashes:
        def seg_t(pt):
            best = 1e18
            bt = 0.0
            acc = 0.0
            for i in range(len(P) - 1):
                seg = P[i + 1] - P[i]
                L = seg.length
                if L < 1e-9:
                    continue
                u = max(0.0, min(1.0, (pt - P[i]).dot(seg) / (L * L)))
                d2 = ((P[i] + seg * u) - pt).length_squared
                if d2 < best:
                    best = d2
                    bt = acc + u * L
                acc += L
            return bt

        info = []
        for c in dash_objs:
            vv = [Vector(v.co) for v in c.data.vertices]
            if len(vv) < 4:
                continue
            m1 = (vv[0] + vv[1]) * 0.5
            m2 = (vv[2] + vv[3]) * 0.5
            w = (vv[0] - vv[1]).length
            info.append((seg_t(m1), seg_t(m2), w))
        info = [x for x in info if x[1] >= x[0]]
        if info:
            info.sort(key=lambda x: x[0])
            center_stripe = sum(x[2] for x in info) / len(info)
            dash_len = sum(abs(x[1] - x[0]) for x in info) / len(info)
            if len(info) > 1:
                gaps = [info[k + 1][0] - info[k][1] for k in range(len(info) - 1) if info[k + 1][0] - info[k][1] > 0.01]
                if gaps:
                    gap_len = sum(gaps) / len(gaps)
    root["ann_road_pts"] = [v for p in P for v in (float(p.x), float(p.y), float(p.z))]
    root["ann_road_vn"] = [float(vn.x), float(vn.y), float(vn.z)]
    root["ann_road_width"] = float(width)
    root["ann_road_edge_stripe"] = float(max(0.01, edge_stripe))
    root["ann_road_edge_inset"] = float(edge_inset)
    root["ann_road_center_stripe"] = float(max(0.01, center_stripe))
    root["ann_road_dash_len"] = float(max(0.05, dash_len))
    root["ann_road_gap_len"] = float(max(0.05, gap_len))
    root["ann_road_dashes"] = bool(dashes)
    root["ann_road_round_caps"] = bool(caps)
    return True


def _road_spec_from_root(root):
    pts = root.get("ann_road_pts", None)
    if pts is None:
        try:
            ok = _derive_recipe_from_meshes(root)
        except Exception:
            ok = False
        if ok:
            pts = root.get("ann_road_pts", None)
    if pts is None:
        return None
    pts = list(pts)
    if len(pts) < 6 or (len(pts) % 3) != 0:
        return None
    P = [Vector((float(pts[i]), float(pts[i + 1]), float(pts[i + 2]))) for i in range(0, len(pts), 3)]
    # ribbons always use the world up axis as their plane normal -> flat on the floor
    view_n = Vector((0.0, 0.0, 1.0))
    return (P, view_n,
            float(root.get("ann_road_width", 2.4)),
            float(root.get("ann_road_edge_stripe", 0.11)),
            float(root.get("ann_road_edge_inset", 0.0)),
            float(root.get("ann_road_center_stripe", 0.09)),
            float(root.get("ann_road_dash_len", 0.55)),
            float(root.get("ann_road_gap_len", 0.5)),
            bool(root.get("ann_road_dashes", True)),
            bool(root.get("ann_road_round_caps", False)))


def _ensure_road_path(root, col=None):
    """Return the road's editable path curve, creating it from the stored click points if absent."""
    path = _path_child(root)
    if path is not None:
        return path
    spec = _road_spec_from_root(root)
    if spec is None:
        return None
    if col is None:
        try:
            col = _collection(bpy.context)
        except Exception:
            return None
    try:
        smooth = float(root.ann_road_smooth)
    except Exception:
        smooth = 0.0
    return _make_road_path_curve(root.name + "_path", root, spec[0], smooth, col)


def _apply_road_smooth(root):
    """Corner smooth slider: regenerate the path curve's bezier handles for its CURRENT
    control points (manual point moves are kept; manual handle tweaks are replaced), rebuild ribbon."""
    path = _ensure_road_path(root)
    if path is None:
        return
    try:
        sp = path.data.splines[0]
        pts = [bp.co.copy() for bp in sp.bezier_points]
    except Exception:
        return
    if len(pts) < 2:
        return
    try:
        smooth = float(root.ann_road_smooth)
    except Exception:
        smooth = 0.0
    handles = _road_point_handles(pts, smooth)
    for bp, (hl, hr) in zip(sp.bezier_points, handles):
        bp.handle_left_type = "FREE"
        bp.handle_right_type = "FREE"
        bp.handle_left = hl
        bp.handle_right = hr
    _rebuild_road(root)


def _sample_path_from_curve(path_obj, width):
    """Sample the path curve's Bezier segments into a dense polyline (uses current points & handles)."""
    out = []
    try:
        sp = path_obj.data.splines[0]
    except Exception:
        return out
    bps = sp.bezier_points
    n = len(bps)
    if n < 2:
        return out
    try:
        M = path_obj.matrix_local.copy()
    except Exception:
        M = Matrix.Identity(4)
    step_len = max(0.06, float(width) * 0.06)
    for i in range(n - 1):
        P0 = M @ bps[i].co
        H0 = M @ bps[i].handle_right
        P3 = M @ bps[i + 1].co
        H1 = M @ bps[i + 1].handle_left
        l = max((P3 - P0).length, ((H0 - P0).length + (H1 - H0).length + (P3 - H1).length) * 0.6)
        steps = max(3, min(64, int(math.ceil(l / step_len))))
        for k in range(steps):
            t = k / steps
            u = 1.0 - t
            out.append(P0 * (u * u * u) + H0 * (3 * u * u * t) + H1 * (3 * u * t * t) + P3 * (t * t * t))
    out.append(M @ bps[-1].co)
    return out


def _path_frames(P, view_n):
    tangents = []
    for i in range(len(P)):
        if i == 0:
            t = P[1] - P[0]
        elif i == len(P) - 1:
            t = P[-1] - P[-2]
        else:
            t = (P[i + 1] - P[i]).normalized() + (P[i] - P[i - 1]).normalized()
        if t.length < 1e-9:
            t = Vector((1, 0, 0))
        tangents.append(t.normalized())
    normals = []
    for t in tangents:
        nr = view_n.cross(t)
        if nr.length < 1e-9:
            nr = Vector((0, 1, 0))
        nr.normalize()
        normals.append(nr)
    return tangents, normals


def _build_road_children(root, col, name, P, view_n, width, edge_stripe, edge_inset,
                         center_stripe, dash_len, gap_len, dashes, round_caps, m_asph, m_paint):
    """Build ribbon / stripes / dashes / caps along the already-sampled centre polyline P."""
    tangents, normals = _path_frames(P, view_n)
    half = width / 2.0
    cum = [0.0]
    for i in range(len(P) - 1):
        cum.append(cum[-1] + (P[i + 1] - P[i]).length)
    inv_total = 1.0 / max(1e-9, cum[-1])
    fracs = [c * inv_total for c in cum]

    def ribbon(name_, offs_a, offs_b, mat, zoff):
        verts = []
        faces = []
        tf = []
        n = len(P)
        for i in range(n):
            va = P[i] + normals[i] * offs_a
            vb = P[i] + normals[i] * offs_b
            verts.append((va.x, va.y, va.z + zoff))
            verts.append((vb.x, vb.y, vb.z + zoff))
            tf.extend((fracs[i], fracs[i]))
        for i in range(n - 1):
            a0, b0 = 2 * i, 2 * i + 1
            a1, b1 = 2 * (i + 1), 2 * (i + 1) + 1
            faces.append((a0, b0, b1, a1))
        ob = _mesh_obj(name_, verts, faces, mat, col, trim_fracs=tf)
        ob["ann_role"] = "paint" if mat is m_paint else "asphalt"
        ob.parent = root
        ob.matrix_parent_inverse = Matrix.Identity(4)
        return ob

    ribbon(name + "_asphalt", half, -half, m_asph, 0.0)
    if edge_stripe > 0:
        for sgn, tag in ((1, "L"), (-1, "R")):
            a = sgn * (half - edge_inset)
            b = sgn * (half - edge_inset - edge_stripe)
            ribbon(f"{name}_edge{tag}", a, b, m_paint, 0.003)

    if dashes and center_stripe > 0:
        samples, total = _path_samples(P, normals)
        s = gap_len * 0.5
        i = 0
        while s < total - 0.05:
            s2 = min(total, s + dash_len)
            p1, n1 = _sample_at(samples, s)
            p2, n2 = _sample_at(samples, s2)
            if p1 is not None and p2 is not None and (p2 - p1).length > 1e-4:
                a1 = p1 + n1 * (center_stripe / 2)
                b1 = p1 - n1 * (center_stripe / 2)
                a2 = p2 + n2 * (center_stripe / 2)
                b2 = p2 - n2 * (center_stripe / 2)
                verts = [(a1.x, a1.y, a1.z + 0.003), (b1.x, b1.y, b1.z + 0.003),
                         (b2.x, b2.y, b2.z + 0.003), (a2.x, a2.y, a2.z + 0.003)]
                f1, f2 = s * inv_total, s2 * inv_total
                dsh = _mesh_obj(f"{name}_dash{i}", verts, [(0, 1, 2, 3)], m_paint, col,
                                trim_fracs=[f1, f1, f2, f2])
                dsh["ann_role"] = "paint"
                dsh.parent = root
                dsh.matrix_parent_inverse = Matrix.Identity(4)
            s += dash_len + gap_len
            i += 1
    if round_caps and half > 1e-5:
        for tag, idx, sign, frac in (("start", 0, -1, 0.0), ("end", len(P) - 1, 1, 0.998)):
            cap = _half_disc_cap(f"{name}_cap_{tag}", P[idx], tangents[idx], normals[idx], half,
                                 m_asph, col, sign, frac)
            cap.parent = root
            cap.matrix_parent_inverse = Matrix.Identity(4)


def _rebuild_road(root):
    """Rebuild the road ribbon / edge stripes / dashes / caps from its editable Bezier path
    curve (current points + handles). Materials are reused so colours & the trim animation stay."""
    spec = _road_spec_from_root(root)
    if spec is None:
        return
    (_P0, view_n, width, edge_stripe, edge_inset, center_stripe, dash_len, gap_len,
     dashes, round_caps) = spec
    path = _ensure_road_path(root)
    if path is None:
        return
    m_asph = m_paint = None
    col_saved = None
    for o in _iter_objs(root):
        role = o.get("ann_role")
        if o.type == "MESH" and o.data is not None and o.data.materials:
            if role == "asphalt" and m_asph is None:
                m_asph = o.data.materials[0]
                try:
                    if col_saved is None and len(o.users_collection):
                        col_saved = o.users_collection[0]
                except Exception:
                    pass
            elif role == "paint" and m_paint is None:
                m_paint = o.data.materials[0]
    if m_asph is None or m_paint is None:
        return
    P = _sample_path_from_curve(path, width)
    if len(P) < 2:
        return
    for o in [c for c in root.children if c.get("ann_role") in ("asphalt", "paint")]:
        md = o.data if o.type == "MESH" else None
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except Exception:
            pass
        try:
            if md is not None and md.users == 0:
                bpy.data.meshes.remove(md)
        except Exception:
            pass
    col = col_saved
    if col is None:
        try:
            col = _collection(bpy.context)
        except Exception:
            col = None
    if col is None:
        return
    _build_road_children(root, col, root.name, P, view_n, width, edge_stripe, edge_inset,
                         center_stripe, dash_len, gap_len, dashes, round_caps, m_asph, m_paint)
    apply_style(root)
    try:
        _road_sig[root.name] = _road_sig_now(root)
    except Exception:
        pass


def build_road_path(context, points, width=2.4, edge_stripe=0.11, edge_inset=0.0,
                    center_stripe=0.09, dash_len=0.55, gap_len=0.5, dashes=True,
                    color=DEF_WHITE, accent=DEF_ASPHALT, name="RoadPath",
                    anim="DRAW", duration=0.8, round_caps=False, smooth=0.6):
    col = _collection(context)
    # roads lie flat on the world floor (XY plane) regardless of the view angle they're drawn from
    view_n = Vector((0.0, 0.0, 1.0))
    P = [Vector((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else float(points[0][2]))) for p in points]
    if len(P) < 2:
        return None

    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.empty_display_size = 0.2
    root.location = (0, 0, 0)
    init_root(root, "road", color=color, accent=accent, width=0.04, anim=anim,
              duration=duration, alpha=1.0)
    # recipe props (widths etc.) + the edit-able Bezier path curve holds the centre line
    root["ann_road_pts"] = [v for p in P for v in (float(p.x), float(p.y), float(p.z))]
    root["ann_road_vn"] = [float(view_n.x), float(view_n.y), float(view_n.z)]
    root["ann_road_width"] = float(width)
    root["ann_road_edge_stripe"] = float(edge_stripe)
    root["ann_road_edge_inset"] = float(edge_inset)
    root["ann_road_center_stripe"] = float(center_stripe)
    root["ann_road_dash_len"] = float(dash_len)
    root["ann_road_gap_len"] = float(gap_len)
    root["ann_road_dashes"] = bool(dashes)
    root["ann_road_round_caps"] = bool(round_caps)

    smooth = float(max(0.0, min(1.0, smooth)))
    # setting the prop fires _cb_road_smooth -> _apply_road_smooth -> _ensure_road_path
    # (creates the path curve with the right handles; geometry rebuild is a no-op until mats exist)
    try:
        root.ann_road_smooth = smooth
    except Exception:
        pass
    path = _path_child(root)
    if path is None:
        path = _make_road_path_curve(name + "_path", root, P, smooth, col)
    P_dense = _sample_path_from_curve(path, width)

    m_asph = make_emission_material(name + "_asphalt", accent[:3], 1.0, trim=True)
    m_paint = make_emission_material(name + "_paint", color[:3], 1.0, trim=True)
    _build_road_children(root, col, name, P_dense, view_n, float(width), float(edge_stripe),
                         float(edge_inset), float(center_stripe), float(dash_len), float(gap_len),
                         bool(dashes), bool(round_caps), m_asph, m_paint)
    apply_style(root)
    if anim and anim != "NONE":
        apply_animation(root, anim, 0, duration)
    try:
        _road_sig[root.name] = _road_sig_now(root)
    except Exception:
        pass
    return root

# ----------------------------------------------------------------------------
# Animation
# ----------------------------------------------------------------------------
_road_sig = {}


def _road_sig_now(root):
    path = _path_child(root)
    if path is None:
        return None
    try:
        sp = path.data.splines[0]
        try:
            M = path.matrix_local
            msig = tuple(round(M[r][c], 4) for r in range(4) for c in range(4))
        except Exception:
            msig = ()
        return msig + tuple(
            round(c, 4)
            for bp in sp.bezier_points
            for c in (bp.co.x, bp.co.y, bp.co.z,
                      bp.handle_left.x, bp.handle_left.y, bp.handle_left.z,
                      bp.handle_right.x, bp.handle_right.y, bp.handle_right.z)
        )
    except Exception:
        return None


def _road_watch_tick():
    """Timer: in Object mode, if a road's path curve points/handles (or its object transform)
    changed — user edited the curve in Edit Mode and tabbed out — rebuild that road."""
    try:
        if bpy.context.mode == "OBJECT":
            todo = []
            for o in list(bpy.data.objects):
                try:
                    if o.get("ann_kind") != "road":
                        continue
                    path = _path_child(o)
                    if path is None:
                        continue
                    sig = _road_sig_now(o)
                    if sig is None:
                        continue
                    prev = _road_sig.get(o.name)
                    if prev is None:
                        _road_sig[o.name] = sig
                    elif prev != sig:
                        _road_sig[o.name] = sig
                        todo.append(o)
                except Exception:
                    pass
            for o in todo:
                try:
                    _rebuild_road(o)
                except Exception:
                    pass
            # plot outline fills: follow Bezier point/handle edits of the boundary
            for o in list(bpy.data.objects):
                try:
                    if o.get("ann_kind") != "boundary":
                        continue
                    if _fill_child(o) is None:
                        continue
                    sig = _fill_curve_sig(o)
                    if sig is not None and _fill_sig.get(o.name) != sig:
                        _update_fill_geometry(o)
                except Exception:
                    pass
            # callouts: keep the text box facing the scene camera (camera created/moved/rotated)
            for o in list(bpy.data.objects):
                try:
                    if o.get("ann_kind") != "callout":
                        continue
                    q = _billboard_quat(bpy.context)
                    cur = [round(q.w, 4), round(q.x, 4), round(q.y, 4), round(q.z, 4)]
                    if list(o.get("ann_callout_qsig", [])) != cur:
                        _fit_callout(o)
                except Exception:
                    pass
            # pill / dimension: text edited directly in Edit Mode (Tab on the text object) -> sync + refit
            for o in list(bpy.data.objects):
                try:
                    if o.get("ann_kind") not in ("pill", "dimension", "callout"):
                        continue
                    cur = str(o.ann_label)
                    body = None
                    for c in _iter_objs(o):
                        if c.type == "FONT" and c.get("ann_role") == "text":
                            body = str(c.data.body)
                            break
                    if body is not None and body != cur:
                        o.ann_label = body
                except Exception:
                    pass
    except Exception:
        pass
    return 0.4


def _fps(scene):
    return scene.render.fps / max(1e-6, scene.render.fps_base)


def clear_animation(root, reset=True):
    for o in _iter_objs(root):
        try:
            if o.animation_data is not None:
                o.animation_data_clear()
        except Exception:
            pass
        if o.type == "CURVE" and o.data is not None:
            try:
                if o.data.animation_data is not None:
                    o.data.animation_data_clear()
            except Exception:
                pass
        if o.type in ("CURVE", "MESH", "FONT") and o.data is not None:
            for mat in o.data.materials:
                if mat and mat.use_nodes and mat.node_tree:
                    if mat.node_tree.animation_data is not None:
                        mat.node_tree.animation_data_clear()
    if reset:
        base_alpha = None
        try:
            base_alpha = float(root.ann_alpha)
        except Exception:
            pass
        for o in _iter_objs(root):
            role = o.get("ann_role", "")
            if o is not root:
                try:
                    o.scale = (1.0, 1.0, 1.0)
                except Exception:
                    pass
            else:
                # animation composes through delta_scale so the user size (root.scale) survives
                try:
                    o.delta_scale = (1.0, 1.0, 1.0)
                except Exception:
                    pass
            if o.type == "CURVE" and o.data is not None and role in ("line", "tick"):
                try:
                    o.data.bevel_factor_end = 1.0
                    o.data.bevel_factor_start = 0.0
                except Exception:
                    pass
            if base_alpha is not None and o.type in ("CURVE", "MESH", "FONT") and o.data is not None:
                for mat in o.data.materials:
                    if mat is not None and role in ("plate",):
                        set_material_alpha(mat, base_alpha)
                    if mat is not None and role == "fill":
                        try:
                            fop = float(root.ann_fill_opacity)
                        except Exception:
                            fop = 0.30
                        set_material_alpha(mat, fop)
                    if mat is not None and mat.use_nodes and mat.node_tree is not None:
                        tv = mat.node_tree.nodes.get("AnnTrim")
                        if tv is not None:
                            tv.outputs[0].default_value = 1.0
    if root is not None:
        root["ann_anim_applied"] = ""


def apply_animation(root, mode=None, start_frame=None, duration=None, delay=None):
    if root is None:
        return
    scene = bpy.context.scene
    fps = _fps(scene)
    if mode is None:
        try:
            mode = root.ann_anim_mode
        except Exception:
            mode = root.get("ann_kind") and "DRAW"
    if duration is None:
        try:
            duration = float(root.ann_anim_duration)
        except Exception:
            duration = 1.0
    if delay is None:
        try:
            delay = float(root.ann_anim_delay)
        except Exception:
            delay = 0.0
    if start_frame is None:
        try:
            start_frame = int(root["_ann_anim_start"])
        except Exception:
            start_frame = int(scene.frame_current)
    start = int(start_frame + round(delay * fps))
    dur = max(1, int(round(duration * fps)))
    end = start + dur

    clear_animation(root, reset=True)
    root["_ann_anim_start"] = int(start_frame)
    root["ann_anim_applied"] = str(mode)
    if mode in (None, "", "NONE"):
        return

    if mode == "POP":
        def key_scale(v, f):
            root.delta_scale = (v, v, v)
            root.keyframe_insert("delta_scale", frame=f)
        key_scale(0.01, start)
        key_scale(1.06, start + int(dur * 0.7))
        key_scale(1.0, end)
        return

    if mode == "FADE":
        base_alpha = 1.0
        try:
            base_alpha = float(root.ann_alpha)
        except Exception:
            pass
        mats = set()
        for o in _iter_objs(root):
            if o.type in ("CURVE", "MESH", "FONT") and o.data is not None:
                for mat in o.data.materials:
                    if mat and mat.use_nodes and mat.node_tree:
                        mats.add(mat)
        for mat in mats:
            nt = mat.node_tree
            val = nt.nodes.get("AnnAlpha")
            if val is None:
                continue
            base = val.outputs[0].default_value
            if mat.name.endswith("_plate") or "plate" in mat.name:
                base = base_alpha
            val.outputs[0].default_value = 0.0
            nt.keyframe_insert('nodes["AnnAlpha"].outputs[0].default_value', frame=start)
            val.outputs[0].default_value = base
            nt.keyframe_insert('nodes["AnnAlpha"].outputs[0].default_value', frame=end)
        return

    if mode == "DRAW":
        has_line = False
        has_trim = False
        seen_mats = set()
        for o in _iter_objs(root):
            role = o.get("ann_role", "")
            if o.type == "CURVE" and o.data is not None and role in ("line", "tick"):
                has_line = True
                o.data.bevel_factor_start = 0.0
                o.data.bevel_factor_end = 0.0
                o.data.keyframe_insert("bevel_factor_end", frame=start)
                o.data.bevel_factor_end = 1.0
                o.data.keyframe_insert("bevel_factor_end", frame=end)
            if o.type in ("CURVE", "MESH", "FONT") and o.data is not None:
                for mat in o.data.materials:
                    if mat is None or not mat.use_nodes or mat.node_tree is None or mat.name in seen_mats:
                        continue
                    seen_mats.add(mat.name)
                    tv = mat.node_tree.nodes.get("AnnTrim")
                    if tv is None:
                        continue
                    has_trim = True
                    nt = mat.node_tree
                    path = 'nodes["AnnTrim"].outputs[0].default_value'
                    tv.outputs[0].default_value = 0.0
                    nt.keyframe_insert(path, frame=start)
                    tv.outputs[0].default_value = 1.0
                    nt.keyframe_insert(path, frame=end)
            if o is not root and role in ("plate", "border", "text", "unit", "rule", "bead", "bead_core", "bead_ring"):
                # pop in near the end of the draw
                t_pop = end
                o.scale = (0.001, 0.001, 0.001)
                o.keyframe_insert("scale", frame=start)
                o.keyframe_insert("scale", frame=max(start, t_pop - 1))
                o.scale = (1.0, 1.0, 1.0)
                o.keyframe_insert("scale", frame=t_pop + 2)
        # fill: fade from transparent to its opacity across the draw duration
        for o in _iter_objs(root):
            if o.get("ann_role") == "fill" and o.type == "MESH" and o.data is not None:
                done = False
                for mat in o.data.materials:
                    if mat is None or not mat.use_nodes or mat.node_tree is None:
                        continue
                    nt = mat.node_tree
                    tv = nt.nodes.get("AnnAlpha")
                    if tv is None:
                        continue
                    try:
                        tgt = float(root.ann_fill_opacity)
                    except Exception:
                        tgt = 0.30
                    tv.outputs[0].default_value = 0.0
                    nt.keyframe_insert('nodes["AnnAlpha"].outputs[0].default_value', frame=start)
                    tv.outputs[0].default_value = tgt
                    nt.keyframe_insert('nodes["AnnAlpha"].outputs[0].default_value', frame=end)
                    done = True
                    break
                if done:
                    break
        # for objects without a line or trim material (pill/badge), fall back to popping the root
        if not has_line and not has_trim:
            def key_scale(v, f):
                root.delta_scale = (v, v, v)
                root.keyframe_insert("delta_scale", frame=f)
            key_scale(0.01, start)
            key_scale(1.0, end)
        return


# ----------------------------------------------------------------------------
# Operators - modal drawing
# ----------------------------------------------------------------------------
class ANNOTATE_OT_boundary(bpy.types.Operator):
    bl_idname = "annotate.boundary"
    bl_label = "Plot Outline (click points)"
    bl_description = "Click to place points; Enter / right-click to finish, Backspace removes last, C toggles closed, Esc cancels"
    bl_options = {"REGISTER", "UNDO"}

    closed: bpy.props.BoolProperty(name="Closed", default=True)
    width: bpy.props.FloatProperty(name="Line width", default=0.04, min=0.0005, soft_max=1.0)
    color: bpy.props.FloatVectorProperty(name="Color", subtype="COLOR", size=3, default=DEF_GOLD[:3])
    accent: bpy.props.FloatVectorProperty(name="Text/bead color", subtype="COLOR", size=3, default=DEF_CREAM[:3])
    beads: bpy.props.BoolProperty(name="Vertex beads", default=True)
    bead_size: bpy.props.FloatProperty(name="Bead size", default=1.0, min=0.1, soft_max=6.0)
    fill: bpy.props.BoolProperty(name="Fill (transparent green)", default=False)
    fill_opacity: bpy.props.FloatProperty(name="Fill opacity", default=0.30, min=0.0, max=1.0)
    animate: bpy.props.BoolProperty(name="Animate draw-on", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=1.0, min=0.05)
    pts_json: bpy.props.StringProperty(options={"HIDDEN"}, default="")

    def _finish(self, context):
        pts = self._pts
        self.pts_json = _pts_to_json(pts)
        tmp = getattr(self, "_tmp", None)
        if tmp is not None:
            try:
                bpy.data.objects.remove(tmp, do_unlink=True)
            except Exception:
                pass
        if len(pts) < 2:
            self.report({"WARNING"}, "Need at least 2 points")
            return {"CANCELLED"}
        build_boundary(
            context, pts, closed=self.closed, width=self.width,
            color=(self.color[0], self.color[1], self.color[2], 1.0),
            accent=(self.accent[0], self.accent[1], self.accent[2], 1.0),
            beads=self.beads, anim=("DRAW" if self.animate else "NONE"), duration=self.duration,
            name="PlotOutline", bead_size=self.bead_size,
            fill=self.fill, fill_opacity=self.fill_opacity,
        )
        return {"FINISHED"}

    def _preview(self, context):
        tmp = getattr(self, "_tmp", None)
        if tmp is None or len(self._pts) < 1:
            return
        pts = list(self._pts)
        if self._hover is not None:
            pts.append(self._hover)
        sp = _reset_spline_pts(tmp.data, pts)
        sp.use_cyclic_u = bool(self.closed and self._hover is None)

    def invoke(self, context, event):
        self._pts = []
        self._hover = None
        self._tmp = None
        col = _collection(context)
        mat = make_emission_material("_annot_preview", self.color[:3], 0.9)
        cu = bpy.data.curves.new("_annot_preview", "CURVE")
        cu.dimensions = "3D"
        cu.fill_mode = "FULL"
        cu.bevel_depth = max(1e-5, self.width * 0.5)
        cu.bevel_resolution = 1
        sp = cu.splines.new("POLY")
        sp.points.add(0)
        tmp = bpy.data.objects.new("_annot_preview", cu)
        col.objects.link(tmp)
        tmp["_annot_tmp"] = True
        self._tmp = tmp
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set(
            "Click: add point | Enter/RMB: finish | Backspace: remove last | C: closed/open | MMB/wheel: navigate view | Esc: cancel")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        # let Blender navigate the view: MMB orbit / Shift-MMB pan / Ctrl-MMB zoom + wheel zoom
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}
        if event.type in {"ESC"}:
            tmp = getattr(self, "_tmp", None)
            if tmp is not None:
                try:
                    bpy.data.objects.remove(tmp, do_unlink=True)
                except Exception:
                    pass
            context.workspace.status_text_set(None)
            return {"CANCELLED"}
        if event.type == "C":
            self.closed = not self.closed
            context.workspace.status_text_set(
                f"closed={self.closed} | Click: add point | Enter/RMB: finish | Backspace: remove last | C: closed/open | Esc: cancel")
            self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type == "BACK_SPACE":
            if self._pts:
                self._pts.pop()
            self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            self._pts.append(_ray_point(context, event))
            self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type in {"MOUSEMOVE"}:
            if self._pts:
                self._hover = _ray_point(context, event)
                self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type in {"RET", "ENTER", "NUMPAD_ENTER", "RIGHTMOUSE"} and event.value == "PRESS":
            context.workspace.status_text_set(None)
            return self._finish(context)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        # Rebuild from the points that were clicked (this is what F9 "adjust last operation" hits);
        # only fall back to a default square when run non-interactively from a script/menu.
        pts = _pts_from_json(self.pts_json)
        if not pts or len(pts) < 2:
            c = context.scene.cursor.location
            s = 1.0
            pts = [(c.x - s, c.y - s, c.z), (c.x + s, c.y - s, c.z), (c.x + s, c.y + s, c.z), (c.x - s, c.y + s, c.z)]
        return self._finish_from(context, pts)

    def _finish_from(self, context, pts):
        build_boundary(context, pts, closed=self.closed, width=self.width,
                       color=(self.color[0], self.color[1], self.color[2], 1.0),
                       accent=(self.accent[0], self.accent[1], self.accent[2], 1.0),
                       beads=self.beads, anim=("DRAW" if self.animate else "NONE"), duration=self.duration,
                       name="PlotOutline", bead_size=self.bead_size,
                       fill=self.fill, fill_opacity=self.fill_opacity)
        return {"FINISHED"}


class ANNOTATE_OT_dimension(bpy.types.Operator):
    bl_idname = "annotate.dimension"
    bl_label = "Dimension (2 clicks)"
    bl_description = "Click two points along an edge to place a dimension label; Esc cancels"
    bl_options = {"REGISTER", "UNDO"}

    label: bpy.props.StringProperty(name="Label (blank = auto)", default="")
    scale: bpy.props.FloatProperty(name="Units per BU", default=1.0)
    unit: bpy.props.StringProperty(name="Unit", default="ft")
    offset: bpy.props.FloatProperty(name="Offset", default=0.0)
    text_size: bpy.props.FloatProperty(name="Text size (0 = auto)", default=0.0)
    width: bpy.props.FloatProperty(name="Line/border width", default=0.04, min=0.0005)
    color: bpy.props.FloatVectorProperty(name="Color", subtype="COLOR", size=3, default=DEF_GOLD[:3])
    accent: bpy.props.FloatVectorProperty(name="Text color", subtype="COLOR", size=3, default=DEF_CREAM[:3])
    show_line: bpy.props.BoolProperty(name="Thin line + T end ticks", default=True)
    animate: bpy.props.BoolProperty(name="Animate", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=0.8, min=0.05)
    flip: bpy.props.BoolProperty(name="Flip offset side", default=False)
    pts_json: bpy.props.StringProperty(options={"HIDDEN"}, default="")

    def _mk(self, context, pts):
        return build_dimension(
            context, pts[0], pts[1], label=self.label, scale=self.scale, unit=self.unit,
            offset=self.offset, text_size=self.text_size, width=self.width,
            color=(self.color[0], self.color[1], self.color[2], 1.0),
            accent=(self.accent[0], self.accent[1], self.accent[2], 1.0),
            show_line=self.show_line, anim=("DRAW" if self.animate else "NONE"),
            duration=self.duration, flip=self.flip, name="Dimension",
        )

    def _cleanup(self, context):
        tmp = getattr(self, "_tmp", None)
        if tmp is not None:
            try:
                bpy.data.objects.remove(tmp, do_unlink=True)
            except Exception:
                pass
        context.workspace.status_text_set(None)

    def _update(self, context, p):
        tmp = getattr(self, "_tmp", None)
        if tmp is None:
            return
        a = self._p0
        b = p if p is not None else a
        _reset_spline_pts(tmp.data, [a, b])

    def invoke(self, context, event):
        self._p0 = None
        self._tmp = None
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set("Click start point, then end point (Esc cancels)")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        # let Blender navigate the view: MMB orbit / Shift-MMB pan / Ctrl-MMB zoom + wheel zoom
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}
        if event.type == "ESC":
            self._cleanup(context)
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            p = _ray_point(context, event)
            if self._p0 is None:
                self._p0 = p
                col = _collection(context)
                mat = make_emission_material("_annot_dim_preview", self.color[:3], 0.9)
                tmp = _curve_obj("_annot_dim_preview", [p, p], False, self.width * 0.5, mat, col)
                self._tmp = tmp
                self._update(context, None)
            else:
                self._cleanup(context)
                self.pts_json = _pts_to_json([self._p0, p])
                self._mk(context, (self._p0, p))
                return {"FINISHED"}
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE" and self._p0 is not None:
            self._update(context, _ray_point(context, event))
        return {"RUNNING_MODAL"}

    def execute(self, context):
        pts = _pts_from_json(self.pts_json)
        if pts and len(pts) >= 2:
            self._mk(context, (tuple(pts[0]), tuple(pts[1])))
            return {"FINISHED"}
        c = context.scene.cursor.location
        self._mk(context, (c.copy(), c + Vector((2.0, 0, 0))))
        return {"FINISHED"}


# ----------------------------------------------------------------------------
# Operators - presets
# ----------------------------------------------------------------------------
class ANNOTATE_OT_badge(bpy.types.Operator):
    bl_idname = "annotate.badge"
    bl_label = "Area Badge"
    bl_description = "Add a badge like '153 / sq. yd' at the 3D cursor, lying flat on the XY plane (face up)"
    bl_options = {"REGISTER", "UNDO"}

    value: bpy.props.StringProperty(name="Value", default="153")
    unit: bpy.props.StringProperty(name="Unit", default="sq. yd")
    size: bpy.props.FloatProperty(name="Size", default=1.0, min=0.05)
    width: bpy.props.FloatProperty(name="Border width", default=0.04, min=0.0005)
    animate: bpy.props.BoolProperty(name="Animate (pop)", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=0.9, min=0.05)

    def execute(self, context):
        f_semi = _load_font("Poppins SemiBold", FONT_CANDIDATES)
        f_bold = _load_font("Poppins Bold", [p.replace("SemiBold", "Bold") for p in FONT_CANDIDATES])
        build_badge(context, value=self.value, unit=self.unit, size=self.size, width=self.width,
                    anim=("POP" if self.animate else "NONE"), duration=self.duration,
                    font=f_semi, font_bold=f_bold, name="AreaBadge")
        return {"FINISHED"}


class ANNOTATE_OT_pill(bpy.types.Operator):
    bl_idname = "annotate.pill"
    bl_label = "Text Pill"
    bl_description = "Add a rounded text pill at the 3D cursor, lying flat on the XY plane (face up)"
    bl_options = {"REGISTER", "UNDO"}

    text: bpy.props.StringProperty(name="Text", default="Note")
    size: bpy.props.FloatProperty(name="Size", default=0.5, min=0.02)
    width: bpy.props.FloatProperty(name="Border width", default=0.04, min=0.0005)
    animate: bpy.props.BoolProperty(name="Animate (pop)", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=0.8, min=0.05)

    def execute(self, context):
        f_semi = _load_font("Poppins SemiBold", FONT_CANDIDATES)
        build_pill(context, text=self.text, size=self.size, width=self.width,
                   anim=("POP" if self.animate else "NONE"), duration=self.duration,
                   font=f_semi, name="Pill")
        return {"FINISHED"}


class ANNOTATE_OT_road_draw(bpy.types.Operator):
    bl_idname = "annotate.road_draw"
    bl_label = "Road (click path)"
    bl_description = "Click points along the road centre line to draw a road that follows the path; Enter/RMB finishes, Backspace removes last, Esc cancels"
    bl_options = {"REGISTER", "UNDO"}

    width: bpy.props.FloatProperty(name="Road width", default=2.4, min=0.2, soft_max=30.0)
    edge_stripe: bpy.props.FloatProperty(name="Edge stripe width", default=0.11, min=0.01)
    edge_inset: bpy.props.FloatProperty(name="Edge inset", default=0.0, min=0.0)
    center_stripe: bpy.props.FloatProperty(name="Centre stripe width", default=0.09, min=0.01)
    dash_len: bpy.props.FloatProperty(name="Dash length", default=0.55, min=0.05)
    gap_len: bpy.props.FloatProperty(name="Gap length", default=0.5, min=0.05)
    dashes: bpy.props.BoolProperty(name="Dashed centre line", default=True)
    round_caps: bpy.props.BoolProperty(name="Round end caps", default=False)
    smooth: bpy.props.FloatProperty(name="Corner smooth (0 sharp - 1 bezier)", default=0.6, min=0.0, max=1.0)
    animate: bpy.props.BoolProperty(name="Animate trim", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=0.8, min=0.05)
    pts_json: bpy.props.StringProperty(options={"HIDDEN"}, default="")

    def _cleanup(self, context):
        tmp = getattr(self, "_tmp", None)
        if tmp is not None:
            try:
                bpy.data.objects.remove(tmp, do_unlink=True)
            except Exception:
                pass
        context.workspace.status_text_set(None)

    def _preview(self, context):
        tmp = getattr(self, "_tmp", None)
        if tmp is None or not self._pts:
            return
        pts = list(self._pts)
        if self._hover is not None:
            pts.append(self._hover)
        if len(pts) >= 2:
            try:
                Pv = [Vector((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0)) for p in pts]
                Pv = _smooth_road_points(Pv, float(self.smooth), float(self.width))
                _reset_spline_pts(tmp.data, [(v.x, v.y, v.z) for v in Pv])
            except Exception:
                _reset_spline_pts(tmp.data, pts)

    def _finish(self, context):
        pts = list(self._pts)
        self._cleanup(context)
        if len(pts) < 2:
            self.report({"WARNING"}, "Need at least 2 points for a road")
            return {"CANCELLED"}
        self.pts_json = _pts_to_json(pts)
        build_road_path(context, pts, width=self.width, edge_stripe=self.edge_stripe,
                        edge_inset=self.edge_inset, center_stripe=self.center_stripe,
                        dash_len=self.dash_len, gap_len=self.gap_len, dashes=self.dashes,
                        anim=("DRAW" if self.animate else "NONE"), duration=self.duration,
                        round_caps=self.round_caps, smooth=self.smooth)
        return {"FINISHED"}

    def invoke(self, context, event):
        self._pts = []
        self._hover = None
        col = _collection(context)
        mat = make_emission_material("_annot_road_preview", DEF_WHITE[:3], 0.85)
        tmp = _curve_obj("_annot_road_preview", [(0, 0, 0), (0, 0, 0)], False,
                         max(0.008, self.width * 0.045), mat, col)
        tmp["_annot_tmp"] = True
        self._tmp = tmp
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set(
            "Click: add path point | Enter/RMB: finish road | Backspace: remove last | MMB/wheel: navigate view | Esc: cancel")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        # let Blender navigate the view: MMB orbit / Shift-MMB pan / Ctrl-MMB zoom + wheel zoom
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}
        if event.type == "ESC":
            self._cleanup(context)
            return {"CANCELLED"}
        if event.type == "BACK_SPACE":
            if self._pts:
                self._pts.pop()
            self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            # preview spline points are world coords; keep the temp curve object at the
            # origin (setting its location shifted the preview away from the cursor)
            self._pts.append(_ray_point(context, event))
            self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE":
            if self._pts:
                self._hover = _ray_point(context, event)
                self._preview(context)
            return {"RUNNING_MODAL"}
        if event.type in {"RET", "ENTER", "NUMPAD_ENTER", "RIGHTMOUSE"} and event.value == "PRESS":
            return self._finish(context)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        pts = _pts_from_json(self.pts_json)
        if not pts or len(pts) < 2:
            c = context.scene.cursor.location
            pts = [c.copy(), c + Vector((4.0, 0, 0))]
        build_road_path(context, pts, width=self.width, edge_stripe=self.edge_stripe,
                        edge_inset=self.edge_inset, center_stripe=self.center_stripe,
                        dash_len=self.dash_len, gap_len=self.gap_len, dashes=self.dashes,
                        anim=("DRAW" if self.animate else "NONE"), duration=self.duration,
                        round_caps=self.round_caps, smooth=self.smooth)
        return {"FINISHED"}


def _active_goal_roots(context, kind=None):
    out = [o for o in context.selected_objects if "ann_kind" in o]
    if not out and context.active_object is not None:
        o = context.active_object
        while o is not None:
            if "ann_kind" in o:
                out = [o]
                break
            o = o.parent
    if kind:
        out = [r for r in out if r.get("ann_kind") == kind]
    return out


class ANNOTATE_OT_callout(bpy.types.Operator):
    bl_idname = "annotate.callout"
    bl_label = "Building Callout"
    bl_description = "Click a building to drop a point: a leader line rises to an auto-fitting text box (box + line follow text length and new lines; use Edit text for Enter = new line). Animate: line trims up, box pops"
    bl_options = {"REGISTER", "UNDO"}

    label: bpy.props.StringProperty(name="Text", default="Building")
    size: bpy.props.FloatProperty(name="Text size", default=0.42, min=0.05, soft_max=4.0)
    width: bpy.props.FloatProperty(name="Line width", default=0.05, min=0.0005, soft_max=1.0)
    color: bpy.props.FloatVectorProperty(name="Line / border color", subtype="COLOR", size=3, default=DEF_GOLD[:3])
    text_color: bpy.props.FloatVectorProperty(name="Text color", subtype="COLOR", size=3, default=DEF_CREAM[:3])
    line_length: bpy.props.FloatProperty(name="Line length", default=1.0, min=0.05, soft_max=6.0,
                                         description="Leader line length multiplier (1 = auto-fit to the box; higher lifts the box further above the point)")
    animate: bpy.props.BoolProperty(name="Animate (line trim + box pop)", default=True)
    duration: bpy.props.FloatProperty(name="Animation duration (s)", default=1.0, min=0.05)
    loc_json: bpy.props.StringProperty(options={"HIDDEN"}, default="")

    def _make(self, context, p):
        self.loc_json = _pts_to_json([p])
        build_callout(context, p, label=self.label, size=self.size, width=self.width,
                      color=(self.color[0], self.color[1], self.color[2], 1.0),
                      text_color=(self.text_color[0], self.text_color[1], self.text_color[2], 1.0),
                      anim=("DRAW" if self.animate else "NONE"), duration=self.duration,
                      line_length=self.line_length)
        return {"FINISHED"}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        context.workspace.status_text_set(
            "Click a building to place the callout point | MMB/wheel: navigate view | Esc: cancel")
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        # let Blender navigate the view: MMB orbit / Shift-MMB pan / Ctrl-MMB zoom + wheel zoom
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}:
            return {"PASS_THROUGH"}
        if event.type == "ESC":
            context.workspace.status_text_set(None)
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            context.workspace.status_text_set(None)
            return self._make(context, _ray_point(context, event))
        return {"RUNNING_MODAL"}

    def execute(self, context):
        pts = _pts_from_json(self.loc_json)
        p = pts[0] if pts else context.scene.cursor.location.copy()
        return self._make(context, p)


class ANNOTATE_OT_edit_road_path(bpy.types.Operator):
    bl_idname = "annotate.edit_road_path"
    bl_label = "Edit Road Path"
    bl_description = "Select this road's Bezier path curve and enter Edit Mode: move points, drag handles (V = handle type), then press 'Rebuild from path'"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        roots = _active_goal_roots(context, "road")
        if not roots:
            self.report({"WARNING"}, "Select a road first")
            return {"CANCELLED"}
        root = roots[0]
        path = _path_child(root) or _ensure_road_path(root)
        if path is None:
            self.report({"WARNING"}, "This old road has no stored click path - redraw it")
            return {"CANCELLED"}
        try:
            if context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        try:
            for o in list(context.selected_objects):
                o.select_set(False)
        except Exception:
            pass
        try:
            path.hide_set(False)
            path.hide_viewport = False
        except Exception:
            pass
        try:
            path.select_set(True)
            context.view_layer.objects.active = path
        except Exception:
            pass
        try:
            bpy.ops.object.mode_set(mode="EDIT")
        except Exception:
            pass
        self.report({"INFO"}, "Edit the path curve, then press 'Rebuild from path'")
        return {"FINISHED"}


class ANNOTATE_OT_edit_label(bpy.types.Operator):
    bl_idname = "annotate.edit_label"
    bl_label = "Edit Label Text"
    bl_description = "Edit the pill/dimension text in place: type normally, Enter starts a new line, Tab finishes — the pill auto-fits and the dimension line re-gaps"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        roots = [r for r in _active_goal_roots(context) if r.get("ann_kind") in ("pill", "dimension", "callout")]
        if not roots:
            self.report({"WARNING"}, "Select a pill or dimension first")
            return {"CANCELLED"}
        tx = None
        for o in _iter_objs(roots[0]):
            if o.type == "FONT" and o.get("ann_role") == "text":
                tx = o
                break
        if tx is None:
            self.report({"WARNING"}, "No text object found on this annotation")
            return {"CANCELLED"}
        try:
            if context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        try:
            for o in list(context.selected_objects):
                o.select_set(False)
            tx.hide_set(False)
            try:
                tx.hide_viewport = False
            except Exception:
                pass
            tx.select_set(True)
            context.view_layer.objects.active = tx
            bpy.ops.object.mode_set(mode="EDIT")
        except Exception as e:
            self.report({"WARNING"}, f"Could not enter text edit mode: {e}")
            return {"CANCELLED"}
        try:
            context.workspace.status_text_set("Type text  |  Enter: new line  |  Tab: finish (pill auto-fits)")
        except Exception:
            pass
        return {"FINISHED"}


class ANNOTATE_OT_rebuild_road(bpy.types.Operator):
    bl_idname = "annotate.rebuild_road"
    bl_label = "Rebuild Road From Path"
    bl_description = "Rebuild this road's asphalt, edge stripes, dashes, caps and trim wipe from its edited Bezier path curve"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        roots = _active_goal_roots(context, "road")
        if not roots:
            self.report({"WARNING"}, "Select a road first")
            return {"CANCELLED"}
        try:
            if context.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        n = 0
        for r in roots:
            try:
                _rebuild_road(r)
                n += 1
            except Exception as e:
                self.report({"WARNING"}, f"Rebuild failed: {e}")
        self.report({"INFO"}, f"Rebuilt {n} road(s) from path")
        return {"FINISHED"}


class ANNOTATE_OT_animate(bpy.types.Operator):
    bl_idname = "annotate.animate"
    bl_label = "Apply Animation"
    bl_description = "Keyframe the active annotation using its Animation settings (starts at the current frame + delay)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        roots = [o for o in context.selected_objects if "ann_kind" in o] or ([context.active_object] if context.active_object and "ann_kind" in context.active_object else [])
        if not roots:
            self.report({"WARNING"}, "Select an annotation object first")
            return {"CANCELLED"}
        for r in roots:
            try:
                r["_ann_anim_start"] = int(context.scene.frame_current)
            except Exception:
                pass
            apply_animation(r, mode=r.ann_anim_mode, start_frame=context.scene.frame_current,
                            duration=float(r.ann_anim_duration), delay=float(r.ann_anim_delay))
        return {"FINISHED"}


class ANNOTATE_OT_clear_animation(bpy.types.Operator):
    bl_idname = "annotate.clear_animation"
    bl_label = "Clear Animation"
    bl_description = "Remove keyframes from the active annotation and reset it to its rest state"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        roots = [o for o in context.selected_objects if "ann_kind" in o]
        if not roots and context.active_object and "ann_kind" in context.active_object:
            roots = [context.active_object]
        for r in roots:
            clear_animation(r, reset=True)
        return {"FINISHED"}


# ----------------------------------------------------------------------------
# Property update callbacks
# ----------------------------------------------------------------------------
def _cb_style(self, context):
    if "ann_kind" in self:
        apply_style(self)


def _cb_scale(self, context):
    if "ann_kind" in self:
        try:
            sv = max(0.005, float(self.ann_scale))
            self.scale = (sv, sv, sv)
        except Exception:
            pass


def _cb_road_smooth(self, context):
    if self.get("ann_kind") == "road":
        try:
            _apply_road_smooth(self)
        except Exception:
            pass


def _cb_label(self, context):
    if "ann_kind" in self:
        try:
            for o in _iter_objs(self):
                if o.type == "FONT" and o.get("ann_role") == "text":
                    o.data.body = str(self.ann_label)
        except Exception:
            pass
        _fit_pill_to_label(self)
        _fit_callout(self)
        apply_style(self)


def _cb_reanimate(self, context):
    if "ann_kind" in self and self.get("ann_anim_applied") not in ("", None):
        try:
            apply_animation(self, mode=self.ann_anim_mode, start_frame=int(self.get("_ann_anim_start", 0)),
                            duration=float(self.ann_anim_duration), delay=float(self.ann_anim_delay))
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Panel
# ----------------------------------------------------------------------------
class ANNOTATE_PT_main(bpy.types.Panel):
    bl_label = "Tape"
    bl_idname = "ANNOTATE_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Tape"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.label(text="Draw (click points):")
        col.operator("annotate.boundary", icon="GREASEPENCIL", text="Plot Outline")
        col.operator("annotate.dimension", icon="ARROW_LEFTRIGHT", text="Dimension (2 clicks)")
        col.operator("annotate.callout", icon="PINNED", text="Building Callout")
        box = layout.box()
        box.label(text="Presets (at 3D cursor, flat on XY):")
        row = box.row(align=True)
        row.operator("annotate.badge", icon="FONT_DATA", text="Area Badge")
        row.operator("annotate.pill", icon="OUTLINER_OB_FONT", text="Text Pill")
        box.operator("annotate.road_draw", icon="CURVE_PATH", text="Road (click path)")

        ob = context.active_object
        if ob is None:
            return
        root = ob if "ann_kind" in ob else None
        if root is None:
            # allow selecting any child of an annotation
            p = ob.parent
            while p is not None:
                if "ann_kind" in p:
                    root = p
                    break
                p = p.parent
        if root is None:
            return
        box = layout.box()
        box.label(text=f"Tape: {root.name} ({root.get('ann_kind', '')})")
        c = box.column(align=True)
        c.prop(root, "ann_color", text="Line / accent color")
        c.prop(root, "ann_text_color", text="Text color")
        c.prop(root, "ann_accent", text="Beads / asphalt color")
        c.prop(root, "ann_width", text="Line width")
        c.prop(root, "ann_scale", text="Scale (whole group)")
        if root.get("ann_kind") in ("pill", "dimension", "callout"):
            c.prop(root, "ann_label", text="Label text")
            c.operator("annotate.edit_label", icon="FONT_DATA", text="Edit text (Enter = new line)")
            if root.get("ann_kind") in ("pill", "dimension"):
                c.prop(root, "ann_pill_scale", text="Pill size")
            if root.get("ann_kind") == "callout":
                c.prop(root, "ann_callout_line", text="Line length (1 = auto)")
        if root.get("ann_kind") == "boundary":
            rr = c.row(align=True)
            rr.prop(root, "ann_fill", text="Fill")
            rr.prop(root, "ann_fill_opacity", text="Opacity")
            try:
                fill_on = bool(root.ann_fill)
            except Exception:
                fill_on = False
            if fill_on:
                c.prop(root, "ann_fill_color", text="Fill color")
        if root.get("ann_kind") == "road":
            c.prop(root, "ann_road_smooth", text="Corner smooth (0 sharp - 1 bezier)")
            rr = c.row(align=True)
            rr.operator("annotate.edit_road_path", icon="EDIT", text="Edit path curve")
            rr.operator("annotate.rebuild_road", icon="FILE_REFRESH", text="Rebuild from path")
        c.prop(root, "ann_text_scale", text="Text scale")
        c.prop(root, "ann_alpha", text="Plate opacity")
        row = c.row(align=True)
        row.prop(root, "ann_beads", text="Beads")
        row.prop(root, "ann_bead_size", text="Size")
        box.separator()
        box.label(text="Animation:")
        c = box.column(align=True)
        c.prop(root, "ann_anim_mode", text="Mode")
        c.prop(root, "ann_anim_duration", text="Duration (s)")
        c.prop(root, "ann_anim_delay", text="Delay (s)")
        r = box.row(align=True)
        r.operator("annotate.animate", icon="PLAY", text="Animate")
        r.operator("annotate.clear_animation", icon="CANCEL", text="Clear")


# ----------------------------------------------------------------------------
# RNA properties on Object
# ----------------------------------------------------------------------------
_CLASSES = (
    ANNOTATE_OT_boundary,
    ANNOTATE_OT_dimension,
    ANNOTATE_OT_badge,
    ANNOTATE_OT_pill,
    ANNOTATE_OT_road_draw,
    ANNOTATE_OT_callout,
    ANNOTATE_OT_edit_road_path,
    ANNOTATE_OT_edit_label,
    ANNOTATE_OT_rebuild_road,
    ANNOTATE_OT_animate,
    ANNOTATE_OT_clear_animation,
    ANNOTATE_PT_main,
)

_PROPS = [
    "ann_kind",
    "ann_color", "ann_accent", "ann_width", "ann_text_scale", "ann_alpha", "ann_bead_size",
    "ann_text_color", "ann_beads", "ann_scale", "ann_label", "ann_pill_scale", "ann_road_smooth",
    "ann_fill", "ann_fill_opacity", "ann_fill_color", "ann_callout_line",
    "ann_anim_mode", "ann_anim_duration", "ann_anim_delay",
]


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)

    bpy.types.Object.ann_kind = bpy.props.StringProperty(name="Annotation kind", default="")
    bpy.types.Object.ann_color = bpy.props.FloatVectorProperty(
        name="Line color", subtype="COLOR", size=3, default=DEF_GOLD[:3], update=_cb_style)
    bpy.types.Object.ann_accent = bpy.props.FloatVectorProperty(
        name="Text color", subtype="COLOR", size=3, default=DEF_CREAM[:3], update=_cb_style)
    bpy.types.Object.ann_width = bpy.props.FloatProperty(
        name="Line width", default=0.04, min=0.0002, soft_max=1.0, update=_cb_style)
    bpy.types.Object.ann_text_scale = bpy.props.FloatProperty(
        name="Text scale", default=1.0, min=0.1, soft_max=4.0, update=_cb_style)
    bpy.types.Object.ann_alpha = bpy.props.FloatProperty(
        name="Plate opacity", default=0.78, min=0.0, max=1.0, update=_cb_style)
    bpy.types.Object.ann_bead_size = bpy.props.FloatProperty(
        name="Bead size", default=1.0, min=0.05, soft_max=6.0, update=_cb_style)
    bpy.types.Object.ann_text_color = bpy.props.FloatVectorProperty(
        name="Text color", subtype="COLOR", size=3, default=DEF_CREAM[:3], update=_cb_style)
    bpy.types.Object.ann_beads = bpy.props.BoolProperty(
        name="Show beads", default=True, update=_cb_style)
    bpy.types.Object.ann_scale = bpy.props.FloatProperty(
        name="Scale", default=1.0, min=0.01, soft_max=10.0, update=_cb_scale)
    bpy.types.Object.ann_label = bpy.props.StringProperty(
        name="Label text", default="", update=_cb_label)
    bpy.types.Object.ann_pill_scale = bpy.props.FloatProperty(
        name="Pill size", default=1.0, min=0.05, soft_max=8.0, update=_cb_style)
    bpy.types.Object.ann_road_smooth = bpy.props.FloatProperty(
        name="Corner smooth", default=0.0, min=0.0, max=1.0, update=_cb_road_smooth)
    bpy.types.Object.ann_callout_line = bpy.props.FloatProperty(
        name="Line length", default=1.0, min=0.05, soft_max=6.0, update=_cb_style)
    bpy.types.Object.ann_fill = bpy.props.BoolProperty(
        name="Fill", default=False, update=_cb_style)
    bpy.types.Object.ann_fill_opacity = bpy.props.FloatProperty(
        name="Fill opacity", default=0.30, min=0.0, max=1.0, update=_cb_style)
    bpy.types.Object.ann_fill_color = bpy.props.FloatVectorProperty(
        name="Fill color", subtype="COLOR", size=3,
        default=(DEF_FILL_GREEN[0], DEF_FILL_GREEN[1], DEF_FILL_GREEN[2]), update=_cb_style)
    bpy.types.Object.ann_anim_mode = bpy.props.EnumProperty(
        name="Animation",
        items=[
            ("NONE", "None", "Static, not animated"),
            ("DRAW", "Draw on", "Lines draw on, labels pop in at the end"),
            ("POP", "Pop", "Scale pop-in"),
            ("FADE", "Fade", "Fade in from transparent"),
        ],
        default="DRAW", update=_cb_reanimate)
    bpy.types.Object.ann_anim_duration = bpy.props.FloatProperty(
        name="Duration (s)", default=1.0, min=0.05, soft_max=10.0, update=_cb_reanimate)
    bpy.types.Object.ann_anim_delay = bpy.props.FloatProperty(
        name="Delay (s)", default=0.0, min=0.0, soft_max=10.0, update=_cb_reanimate)
    try:
        if not bpy.app.timers.is_registered(_road_watch_tick):
            bpy.app.timers.register(_road_watch_tick, first_interval=1.0, persistent=True)
    except Exception:
        pass


def unregister():
    try:
        if bpy.app.timers.is_registered(_road_watch_tick):
            bpy.app.timers.unregister(_road_watch_tick)
    except Exception:
        pass
    for name in _PROPS:
        try:
            delattr(bpy.types.Object, name)
        except Exception:
            pass
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass


if __name__ == "__main__":
    register()
