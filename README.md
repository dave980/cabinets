# Cabinets

Fusion scripts for garage cabinets. Each script is in its own folder, the way Fusion expects.

**To install either one:** in Fusion go to **Utilities → Scripts and Add-Ins → "+" → Link an existing script**, choose the script's folder (`BaseCabinetBuilder` or `DoorBuilder`), then **Run**. Each run makes a new design and doesn't touch open ones.

## BaseCabinetBuilder

Builds a parametric base cabinet with any number of drawers at any heights.

- **Drawer list:** top to bottom, e.g. `5, 6, 8, 10`. The numbers are proportions of the drawer zone. Inches that add up to the zone height (29.355" on a 36" cabinet) give exact sizes.
- **Size:** width, depth, height in inches, e.g. `24, 24, 36` (height = floor to underside of top).
- **Carcass:** sides with kick notch, bottom, kick plate, back (`BasePlyThin`), top and bottom rear mount rails, front rail, top rails, top with overhang.
- **Drawers:** box sides, front, back, bottom set in a groove, full-overlay door.
- **Slide holes:** pilot holes in both carcass sides and both drawer sides, centred on each drawer box.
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
