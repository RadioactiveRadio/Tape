# Tape — Blender add-on

Repo: <https://github.com/RadioactiveRadio/Tape> — personal tool, no releases, pull requests disabled.

Now branded **Tape** everywhere in the UI: sidebar tab **Tape**, panel title **Tape**, header `Tape: <object>`. (Installed as the Blender extension id `annotate_kit`, formerly *Annotation Toolkit*.) A small personal Blender add-on for drawing animated plot outlines, dimension labels, badges, pills and road strips.

Draw animated plot outlines, dimension labels, text badges, pills and road strips directly in the 3D Viewport.

Already installed and enabled in this Blender (`extensions/user_default/annotate_kit`, module `bl_ext.user_default.annotate_kit`).
To use elsewhere: **Edit ▸ Preferences ▸ Add-ons ▸ ⌄ ▸ Install from Disk…** and pick `annotate_kit-1.0.0.zip`.

## Where it lives

3D Viewport ▸ **N** sidebar ▸ **Tape** tab.

### Draw (point tools — mouse clicks in the viewport)

| Tool | How |
|---|---|
| **Plot Outline** | Click to add points. **Enter / Right-click** = finish, **Backspace** = remove last point, **C** = toggle closed / open, **Esc** = cancel. Clicking on existing geometry raycasts onto it; otherwise it drops on the plane at the 3D cursor height. Creates a curve with bevel width, optional vertex beads (ring + cream disc + gold core). Optional **Fill (transparent green)** (F9 `fill`/`fill_opacity`, default off; panel checkbox `Fill` + `Fill opacity` + `Fill color`) triangulates the interior with a translucent green emission polygon that follows the live curve — move Bezier points or drag handles in Edit Mode, Tab out, and the fill re-triangulates within ~0.4 s (it also follows handles, so bent edges fill to the curved outline). Fill fades in during Draw-on. |
| **Dimension (2 clicks)** | Click start, click end. Creates a rotated pill label along the line ("54.6 ft"), auto-oriented to read left→right on screen. Also draws the thin dimension line along the measured span (broken at the pill) with perpendicular **T end caps** at both endpoints — on by default. Redo panel (F9) / adjust last operation: `label`, `scale` (units per BU), `unit`, `offset`, `text_size`, `show_line` (the thin line + T ticks), `flip` (offset to the other side), colours, `animate`, `duration`. |
| **Building Callout** | Click a building to drop the point: anchor dot + leader line rising to an auto-fitting text box. F9: `label`, `size` (text size), `width`, `line_length` (leader length multiplier: 1 = auto-fit, higher lifts the box further above the point, lower brings it closer; live panel slider **Line length (1 = auto)**), colours, `Animate` (line trim + box pop), `duration`. Box width follows the longest line, height = (1.9 + 1.0 per extra line) × size; the leader line runs from the dot to the box's bottom centre, so it lengthens as new lines make the box taller; **Line length** scales that distance (line length = (0.55 × size + box height) × multiplier, default 1.0). **Label text** / **Edit text (Enter = new line)** retype it live (box+line refit; direct text edits sync via the watcher). Draw-on: line trims upward (Bezier `bevel_factor_end`), then box/border/text pop in at the end. Anchor dot follows Beads / Bead size and lies flat on the floor (XY) at the clicked point. The **leader line is world-vertical** (straight up +Z from the clicked point), while the **text box + border + text are billboarded to face the scene camera** (camera-local axes; falls back to the viewport view if the scene has no camera). If the camera is created/moved/rotated later, the watcher re-orients the box within ~0.4 s. Callout root stays world-aligned. |

### Presets (created at the 3D cursor, lying flat on the XY plane — face up)

- **Area Badge** — dark rounded plate, gold border, big number + unit + rules, like `153 / sq. yd`. Spawns at the 3D cursor lying flat on XY (not billboarded to the view).
- **Text Pill** — single-line pill (`29 ft`, notes…), spawns at the 3D cursor lying flat on XY. (Dimension pills still align to their dimension line.)
- **Road (click path)** — modal: click points along the centre line; Enter/RMB finishes, Backspace removes last, Esc cancels. Builds a road ribbon following the polyline: black asphalt, **flush** white edge stripes (inset 0), white dashed centre line. Defaults are compact: width 2.4, edge stripe 0.11, centre stripe 0.09, dash 0.55 / gap 0.5. Roads always lie **flat on the world floor (XY)** — the ribbon plane uses world +Z as its normal regardless of the view angle they're drawn from (the click-path preview follows the clicked floor points; older tilted roads flatten the next time their path is rebuilt/edited). Has **Animate trim** (default on) + Duration, **Round end caps** (semicircular asphalt noses at both ends; edge stripes stay straight) and **Corner smooth** (0 = sharp polyline, 1 = fully rounded Catmull-Rom / cubic-Bezier curve through every click point, default 0.6 — the click preview follows it live); all in F9.
  Every road also gets an **editable Bezier path curve** (`<road>_path`, a child of the road root — viewport guide only, hidden from renders, drawn in front). Panel buttons: **Edit path curve** selects it and enters Edit Mode — move control points (beads/stripes no, ribbon rebuilds), drag the handles to bend the road yourself, `V` for handle type, `X`/`Ctrl+RMB` add/remove points — then **Rebuild from path** rebuilds asphalt, edge stripes, centre dashes, end caps and the trim wipe from the curve as edited (materials reused, so colours and trim animation survive). **Corner smooth** regenerates the handles from the curve's *current* control points at 0–1 and rebuilds (manual point moves kept, manual handle tweaks replaced).
  After editing the path you don't even have to press the button: when you Tab back to Object mode the road rebuilds itself within ~0.4 s (a timer watches each path curve's points/handles and its object transform, so moving/rotating/scaling the path object moves the road with it); **Rebuild from path** forces it immediately.
  **Older roads upgrade themselves:** roads drawn before recipes/path curves existed have no stored click points, so on first use (Edit path curve / Rebuild / Corner smooth) the recipe — centre line + width from the asphalt strip, edge stripe width/inset from edgeL/edgeR, centre dash width/length/gap from the dash quads, round caps from cap meshes — is reconstructed from the existing ribbon meshes and a path curve is created. No redrawing needed.
- **Dimension** also places via F9 / redo.

## Editing on the fly (select an annotation)

With the annotation active, the panel shows its live properties — changing them updates the object immediately:

- **Line / accent colour** — boundary, borders, ticks, rules, unit text (`sq. yd`), bead cores, road paint.
- **Text colour** — all label text (badge numbers, dimension / pill labels). Separate from lines and beads.
- **Beads / asphalt colour** — the secondary colour: bead discs and road asphalt.
- **Line width** — curve bevel thickness (stroke width) for lines, borders, ticks, rules.
- **Text scale** — scales ONLY the text glyphs (base font × value). The pill does not change; pair it with **Pill size** if you grow the text.
- **Label text** (pill / dimension / callout) — edit the pill's wording any time (e.g. `30ft Road` instead of `30FT`); the plate + border auto-fit the new wording (sized at the base font so the two sliders stay independent), the text re-centres, and the dimension line re-gaps around the pill. Line width / ticks are untouched.
- **Multi-line text** (pill / dimension) — press **Edit text (Enter = new line)** in the panel to type into the text object in place: type normally, `Enter` starts a new line, `Tab` finishes. The pill refits automatically: width follows the longest line, height = 1.9 + 1.0 per extra line × text size (fixed corner radius), text stays centred, and the dimension line still runs through the middle. You can also Tab-edit the text object yourself; the change syncs back to `Label text` and refits within ~0.4 s. The single-line `Label text` field still works for quick edits (it replaces the body with one line).
- **Pill size** (pill / dimension) — scales ONLY the pill (plate + border); the text stays the same size. The dimension line re-gaps to match the larger pill but its width and end ticks are unchanged.
- **Corner smooth** (road) — live 0–1 slider: regenerates the road path curve's Bezier handles from its current control points (0 = sharp corners / zero-length handles, 1 = fully rounded Catmull-Rom-style handles) and rebuilds asphalt, edge stripes, dashes, round caps and the trim wipe along the smoothed path. Reuses the same materials, so trim animation and colours stay.
- **Fill** checkboxes (Plot Outline) — `Fill` toggles the transparent green interior (created on demand, hidden/shown without deleting), `Fill opacity` (default 0.30), `Fill color` (default green 0.13, 0.62, 0.34). The fill polygons are rebuilt by the watcher whenever the boundary's Bezier points/handles change (fill also follows the outline's object transform). When the fill's material has Draw-on fade keys, press Animate again after changing opacity to update the fade target.
- **Bead size** — scales the vertex beads of a Plot Outline (own multiplier, independent of line width; also in the Plot Outline F9 panel).
- **Beads** checkbox — show / hide the vertex beads of a Plot Outline (viewport + render, reversible; also the `beads` toggle in the Plot Outline F9 panel decides whether they're created at all).
- **Plate opacity** — transparency of dark plates (`0..1`).
- **Scale (whole group)** — resizes the entire annotation and all its elements together (plate, border, text, rules, lines, beads). Animations compose through `delta_scale`, so hitting Animate / Clear no longer resets your scale.

All annotations are ordinary Blender objects (root Empty + children): move / rotate / scale the root, keyframe, whatever.

- **Boundary point editing**: beads are vertex-parented to the curve control points and are not selectable, so in Edit Mode (`Tab`) moving a spline point moves line *and* bead together; moving the curve object moves the whole thing.
- **F9 / Adjust Last Operation** rebuilds from the points you actually clicked, so changing width / colour / text / closed / road width re-forms your drawn shape instead of dropping a default one at the cursor. (Only running a tool non-interactively from a script has no stored points and uses a default.)
- Already-placed annotations keep their old build; delete & redraw to pick up new linking/defaults.

## Animation

Panel ▸ **Animation**: `Mode` (`None`, `Draw on`, `Pop`, `Fade`), `Duration (s)`, `Delay (s)`.

- **Animate** — writes keyframes starting at the current frame + delay, using the current scene FPS.
  - `Draw on` (callout): leader line trims up via `bevel_factor_end` from the clicked point to the box, then the text box, border and text pop in at the end (table/box scale 0.001 → 1).
  - `Draw on`: plot outline + dimension lines draw on via `bevel_factor_end` (boundary & line curves are straight-handle **Bezier** splines — Blender ignores bevel factors on POLY and cyclic splines); **roads trim on** with a wipe along the path (per-vertex arc-length `trim` attribute vs the `AnnTrim` value node on its materials, 0→1 over duration); beads/pills pop at the end.
  - `Pop`: root scale overshoot (0.01 → 1.06 → 1).
  - `Fade`: material alpha (`AnnAlpha` value node) 0 → base over duration.
- **Clear** — removes keyframes and resets the rest state.
- Changing `Duration` / `Delay` while an animation is applied re-times it automatically from the stored start frame. To move the start, set the playhead and press **Animate** again.
- Pop/draw pop-ins animate the root's `delta_scale`, not `scale`, so a size set with **Scale** (or the S tool) is kept through Animate and Clear.

## Design defaults

Gold `#FFC96B` lines/borders, cream `#FFF6E4` text, near-black plates `#080B0F` at 78 % opacity, Poppins Sans if present in `~/.local/share/fonts/Poppins/` else Blender's built-in font. Emission materials so the overlay reads flat (unlit) in EEVEE; transparent mix so plates knock out the footage behind them.
