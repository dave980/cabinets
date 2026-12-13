# Cabinets

Fusion scripts for garage cabinets. Each script is in its own folder, the way Fusion expects.

**To install either one:** in Fusion go to **Utilities → Scripts and Add-Ins → "+" → Link an existing script**, choose the script's folder (`BaseCabinetBuilder` or `DoorBuilder`), then **Run**. Each run makes a new design and doesn't touch open ones.

## BaseCabinetBuilder

Builds a parametric base cabinet with any number of drawers at any heights.

- **Drawer list:** top to bottom, e.g. `5, 6, 8, 10`. The numbers are proportions of the drawer zone. Inches that add up to the zone height (28.71" on the standard cabinet) give exact sizes.
- **Width** in inches. Depth and height are preset to the standard base cabinet: 24" deep (25" with the 1" top overhang) and 36" from the floor to the top surface. Change `BaseDepth` or `CabinetHeight` in Change Parameters if needed.
- **Carcass:** sides with kick notch, bottom, kick plate, back (`BasePlyThin`), top and bottom rear mount rails, front rail, top rails, top with overhang.
- **Drawers:** box sides, front, back, bottom set in a groove, full-overlay door.
- **Slide holes:** pilot holes in both carcass sides and both drawer sides, centred on each drawer box.
- **Confirmat holes (7 × 50 mm):** a 7 mm clearance hole with a 10 mm, 90° countersink through the face panel, and a 5 mm pilot about 36 mm deep into the edge of the mating panel.
  - Through each side into the bottom, kick plate, back, both rear mount rails, the front rail and both top rails.
  - Down through the floor into the kick plate, and up from under the floor into the back and the bottom rear rail.
  - Screws sit `ConfirmatEdgeInset` (2") from the ends of a joint and no more than `ConfirmatMaxSpacing` (8") apart. Narrow parts get two screws, or one if under 3".
  - Sizes are parameters (`ConfirmatLength`, `ConfirmatShankHole`, `ConfirmatPilot`, `ConfirmatHeadDia`). The number of screws in a joint is set when the script runs.
  - If `BasePlyThin` is under ½", the back gets no confirmats.
  - The top isn't drilled. Fasten it from below through the top rails.
- **Checks:** stops with a message if a drawer box would be too short for the slides, or the cabinet too shallow or narrow.

Width, depth, height, ply thickness, slide specs, gaps and each `DrawerNWeight` can be changed afterwards in **Modify → Change Parameters**. To change the number of drawers, run it again.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0), Z = height (floor at Z=0). Doors sit in front of Y=0.

## DoorBuilder

Builds drawer fronts or cabinet doors, laid flat face-up the way they sit on the CNC (X = width, Y = height, Z = thickness).

- **Drawer or door.**
- **Style:**
  - `slab` — one flat panel.
  - `shaker` — 5-piece: two stiles, two rails with stub tenons, ¼" panel floating in a groove. A front too small for the frame is built as a slab and the script tells you.
  - `cnc` — one-piece shaker look: slab with a pocketed recess on the face. The recess corners come out at your bit radius when cut.
- **Width** and one or more **heights** — several heights build several fronts side by side, e.g. all the drawer fronts for one cabinet.
- **Hinge side** (doors only).

Holes:
- **Drawer fronts:** through holes for a horizontal pull, centred. Default 96 mm centres.
- **Doors:** a vertical pull on the handle side, `PullFromTop` down from the top, plus 35 mm cup hinge bores in the back on the hinge side: 2 hinges, 3 over 40", 4 over 60".
- For a single knob hole, change the `PullCC` line in `DoorBuilder.py` from `'96 mm'` to `'0 in'` before running.

Every piece is its own component for cut lists. Sizes (`FrontWidth`, `Front1Height`, `FrontThick`, `StileWidth`, `RailWidth`, `PullCC`, `HingeFromEnd`, ...) are User Parameters.

To match BaseCabinetBuilder: drawer front width = `BaseWidth`, height = `DrawerNOpening - DoorGap`.
