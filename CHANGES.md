# Annotation Toolkit — change list

Status: `[ ]` open · `[~]` in progress · `[x]` done

## Open (carried over from this conversation)

- [ ] **Live-check the latest addon build** (after restarting Blender):
  - F9 parameter edits rebuild from clicked points (no floor square / flat line)
  - Plot Outline beads follow moved spline points; beads cannot be grabbed apart
  - Road (click path): width 2.4, edge stripes flush (inset 0), smaller stripes/dashes
  - Road Strip button gone
- [ ] **Redraw old annotations** created before the fix (old bead parenting / old road sizes stay until redrawn)
- [ ] **Draw-on animation: beads pop as the stroke passes their vertex** (currently all beads pop at the end of the draw)

## New requests (listed by you)

1. _(waiting)_
2. _(waiting)_

- [x] **Trim/draw-on for lines AND roads on Animate** — boundary still draws via curve bevel; road now trims in along its path (asphalt, edge stripes and dashes cut together at the wipe front); Road tool has Animate trim + Duration
- [x] **Bead size parameter** — `Bead size` on the annotation root (live) + in the Plot Outline F9 panel

- [x] **Text colour parameter** — dedicated `Text color` on the annotation root (plus fixed live colour updates for FONT objects, which were skipped before)

- [x] **Option to remove beads** — `Beads` checkbox on the annotation (hides/shows the bead discs in viewport + render, reversible)

- [x] **Road (click path) preview no longer drifts from the cursor** — preview curve object was offset by its first point (points are world coords), shifting the white preview line away from the mouse; removed the offset

- [x] **Whole-pill / area-box scale parameter** — `Scale (whole group)` on the annotation root scales plate, border, text and rules together; pop/draw animations now keyframe `delta_scale`, so Animate/Clear no longer revert the size

- [x] **Dimension thin line + T end ticks** — Dimension (2 clicks) now draws the thin gold line along the measured span (broken behind the pill) with perpendicular T-bar end caps at both endpoints by default (`Thin line + T end ticks` stays toggleable in F9); line & ticks live-update with width/colour and animate with Draw on

- [x] **Round road end caps** — `Round end caps` option on Road (click path) adds semicircular asphalt caps at both ribbon ends (walk/path setting in F9; they carry trim attribute 0 / 0.998 so the start nose shows immediately and the end nose appears when the trim reaches the end)

- [x] **Dimension/pill editable text + auto-fit** — `Label text` changes wording live and auto-fits the pill at base font; **`Text scale` = text only**, **`Pill size` = pill plate+border only** (independent; line re-gaps but its width/ticks stay untouched)

- [x] **Plot outline trim/draw-on actually trims now** — boundary (and dimension lines/ticks) moved from POLY/cyclic splines to open straight-handle BEZIER splines (closed loop = open spline ending on its first point), because Blender ignores `bevel_factor_end` on POLY and cyclic curves

- [x] **Badge / pill presets spawn flat on XY (face up)** — no more billboarding to the view; dimension pills still align to their dimension line

- [x] **Smooth roads** — `Corner smooth` (0–1) rounds road corners with Catmull-Rom/cubic-Bezier sampling: set during drawing (F9, default 0.6, preview follows it) or live afterwards via the panel slider, which rebuilds asphalt/edge stripes/dashes/caps on the same materials (trim animation & colours preserved)

- [x] **Roads are now driven by a real editable Bezier path curve** — each road carries `<road>_path` (Bezier, viewport guide only, hidden in render); panel buttons **Edit path curve** (selects it + Edit Mode) and **Rebuild from path** (samples current points+handles into the ribbon/stripes/dashes/caps/trim); Corner smooth now regenerates handles from the curve's current points; old recipe-carrying roads migrate their path automatically

- [x] **Roads follow their Bezier path live + legacy roads become editable** — a 0.4 s watcher timer rebuilds any road whose path curve points/handles or path-object transform changed (so editing the curve and tabbing out updates the ribbon automatically; moving the path object moves the road); old roads with no stored recipe are reconstructed from their ribbon meshes (centre line, width, stripe widths/inset, dash width/length/gap, caps) and get a path curve on first Edit/Rebuild/smooth

- [x] **Multi-line pill / dimension text** — new `Edit text (Enter = new line)` operator puts the label text object in Edit-Mode text editing (Enter creates a new line, Tab finishes); pill plate/border auto-fit width = longest line, height = (1.9 + (lines-1)) × base size with fixed corner radius, text stays centred; direct text edits sync back to `Label text` via the watcher timer

- [x] **Plot outline transparent green fill** — `Fill` (F9 + panel checkbox), `Fill opacity` (0.30), `Fill color` (green); triangulated polygon child (`<outline>_fill`, emission+Transparent BLENDED, offset 0.0012 above the outline plane along the face normal) rebuilt from the boundary's live Bezier samples via mathutils.tessellate_polygon by the watcher when points/handles change; fades in during Draw-on and survives Clear (alpha reset)

- [x] **Renamed in UI to Tape** — sidebar category/tab `Tape`, panel label `Tape`, panel header `Tape: <name>`, `bl_info` name/location updated (internal id/operator ids stay `annotate_kit` / `annotate.*`)
- [x] **Navigate while drawing** — Plot Outline, Dimension and Road click modals pass MMB (orbit / Shift pan / Ctrl zoom), wheel zoom and trackpad events through to Blender

- [x] **Building Callout tool** (`annotate.callout`, panel button + F9) — click a building: anchor dot, vertical Bezier leader line up to an auto-fitting text box; `_fit_callout` recomputes box width (longest line), height (line count), text position and line length (0.55×size + box height) on label edit / text edit / Text scale; Draw-on trims the line upward then pops box+border+text at the end; MMB/wheel navigation works during placement

- [x] **Callout line length slider** — `ann_callout_line` (F9 `line_length`, panel **Line length (1 = auto)**): leader length = (0.55 × size + box height) × multiplier, so the box moves up/down and the line scales live while auto-fit growth with new lines stays proportional

- [x] **Callout: vertical line + camera-facing text** — root world-aligned, leader line is world-vertical (+Z) from the anchor, box/border/text are billboarded with the scene camera's quaternion (`_billboard_quat`, falls back to viewport view); watcher re-billboards when camera appears/moves/rotates; Callout line-length slider unchanged
- [x] **Roads flat on the floor** — ribbon normals use world +Z instead of the viewport view normal (build, preview, rebuild & legacy derive); old tilted roads flatten on next rebuild

## Done so far (this addon)

- [x] Plot Outline point tool (closed/open, beads, live preview)
- [x] Dimension 2-click tool with auto label + F9 options (label, scale/unit, offset, text size, show_line, flip)
- [x] Area Badge preset (`153 / sq. yd`)
- [x] Text Pill preset
- [x] Road (click path) with asphalt, flush edge stripes, dashed centre line
- [x] Live style editing: colours, line width, text scale, plate opacity
- [x] Animation modes None / Draw on / Pop / Fade, duration + delay, re-time on change
- [x] F9 redo rebuilds from stored points; vertex-parented beads; Road Strip removed; road defaults reduced
