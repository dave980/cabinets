# Cutting cabinets on the CNC – plan

Plan for items 4 and 5 on the list: lay each cabinet's parts out on plywood sheets, and machine the parts that need work on both faces. Nothing here has been built yet. It is written against `docs/machine-reference.md` in dave980/cnc-control-files (read 2026-12-13, commit 32a39e7), and everything that gets built will be checked against it again.

## What the machine reference sets

| Constraint | Effect on cabinet parts |
|---|---|
| Bed X 0 to −1220, fence at X0; sheets slide through in **Y only** | A 4×8 sheet sits 48" across X (1219 mm fits) and is tiled along Y. |
| Tiling: **pitch 813 mm, 3 tiles**, hole H + pin (insert R at X −25.8 or hole R2 at X −690) | Parts must sit **at least 10 mm clear of Y −813 and −1626** unless a plain straight cut crosses the seam. `tools/heightmap_tiles.py` already checks this. |
| 1/4" down-cut T1, cutting outside the line | **19.1 mm between parts** (1/4" of stock between toolpaths). |
| Uneven spoilboard (3.4 mm) | Through-cuts go through `tools/heightmap_tiles.py` as now. |
| VCarve Pro 13.004, **XY datum top-right**, Z0 on the material, post **Grbl ATC (mm)** | Export is laid out for that datum. Tile files leave out `M6`, so the right bit must already be in, or tool changes have to be planned around the ATC. |
| Holes cut about 0.22 mm undersize in MDF | Same allowance needed for plywood, to be measured. |
| `check_gcode.py` must print OK on every file | Applies to everything generated. |

## 4. Sheet layout (nesting)

**Proposal: an "Export for CNC" button on the Cabinets toolbar** that works on the open cabinet design:

1. Find every flat panel in the design: sides, bottom, rails, back, top, shelves, drawer parts, doors and fronts. Read its size and thickness, and the holes and pockets on each face.
2. Lay the parts out on 1220 × 2440 sheets, long side along Y:
   - 19.1 mm gaps;
   - parts kept clear of the tile seams;
   - grain direction kept where it matters (sides, doors and fronts long-grain vertical);
   - largest parts first.
3. Write **one DXF per sheet**, top-right datum, with one layer per operation:
   - `PROFILE` – part outlines, cut outside;
   - `DRILL_5` – 5 mm holes: shelf pins, hinge plates;
   - `BORE_7` – confirmat clearance holes;
   - `POCKET_35_12.5` – hinge cups, as 35 mm pockets 12.5 mm deep;
   - `CSK_90` – countersinks (only on the face being cut);
   - `POCKET_RECESS` – the recessed panel on CNC-style doors;
   - plus a label layer with the part names.
4. Write a **cut list** (CSV) and a sheet count, so you know how many sheets to buy.

In VCarve you would import the DXF, select a layer and apply a saved toolpath template, then split the result with `heightmap_tiles.py` as you do now.

**Plywood thickness:** the scripts use 0.645" (16.4 mm). Measure your sheets; the export should read the thickness from the design and warn if it differs from what you enter.

## 5. Parts that need both faces

### What falls where

| Part | Face A (outside or front) | Face B (inside or back) |
|---|---|---|
| Carcass sides | Confirmat countersinks | Shelf pin, hinge plate and slide holes |
| Cabinet floor | Countersinks for the floor-to-kick screws (top face) | Countersinks for the floor-to-back and floor-to-rail screws (underside) |
| Doors | Pull holes (through), CNC-style recess | Hinge cups |
| Drawer fronts | Pull holes (through), CNC-style recess | – |
| Upper back | Countersinks (wall side) | – |

### What the CNC can't do

**Edge holes:** confirmat pilots go into the *edge* of the mating panel, and a flatbed router can't drill into an edge. The usual approach, and the one recommended here:

- the CNC drills the 7 mm clearance hole, plus its countersink, through the face panel;
- at assembly you clamp the joint and drill the pilot **through that hole** with the Snappy 7×50 step drill (MS-7050).

The holes then line up automatically. The scripts would keep the pilots in the Fusion model, but leave them out of the export.

### Recommended way to do two faces: corner registration on the fixtures you already have

1. **Sheet run (face B up):** cut everything for face B, every through hole, and the part outlines. Most parts are done here.
2. **Flip run, for the few parts with face-A work:** flip each part over its long (Y) edge and set it against the fence (X0) and the end stop (rear edge at Y −14.48). That's the same top-right datum as the sheet jobs, so no new fixtures are needed. The export writes a small mirrored job for each such part, with X taken from the part's measured width.
   - This relies on the CNC cutting each part to an accurate width. A test cut will show the error, which goes in as a parameter.
3. **Countersinks** are the main face-A job. Two options to cut down on flipping:
   - **(a)** countersink by hand with a 90° countersink bit. That's quick, and it means only the doors and the floor ever need a second CNC run;
   - **(b)** cut them on the flip run with a 90° V-bit.

   Your choice.

**Alternative:** two 10 mm dowel holes through each part, on pins in the spoilboard, as you already do with hole H. This is more accurate, but leaves visible holes unless they're placed in hidden spots. Better kept for doors that are too small to sit against the stop.

## Tools for the ATC

| Pocket | Tool | Used for |
|---|---|---|
| T1 (existing) | 1/4" down-cut | Profiles, 7 mm confirmat holes (helix), 35 mm hinge cups (pocket), recesses |
| T2 | **5 mm brad-point drill** (or a 5 mm / 3/16" end mill) | Shelf pin and hinge plate holes. Can't be done with the 1/4" bit. |
| T3 | **90° V-bit** | Countersinks, if option (b) |
| T4 | **1/8" bit** | Drawer slide pilots (1/8") |

Alternatively, size the slide pilots to 5 mm for Euro screws, as many slides accept, and drop T4.

The tile files currently leave out `M6`, so the plan for tool changes needs settling before any multi-tool job is generated.

## Decisions needed from Dave

1. **ATC tools:** confirm the tool list above, or say what's in the pockets now.
2. **Countersinks:** by hand (a) or on the CNC with a flip (b)?
3. **Plywood:** actual thickness, and the sheet size (4×8 / 1220×2440?).
4. **Drawer slides:** which slide will you buy? (See the hardware list "Check" note: common 20" slides need ½" clearance and have their own hole pattern.)
5. **Output:** should the export target VCarve (DXF per sheet, as above), or should we look at Fusion's own CAM?

Once these are settled, the next step is the exporter. It would be checked against this reference, and nothing would be cut until a dry run with `$C` and `check_gcode.py` passes.
