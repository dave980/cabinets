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
| `check_gcode.py` (dave980/cnc-control-files, `tools/`) must print OK on every file | Applies to everything generated. |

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

Bits and tool numbers come from `docs/bit-catalogue.md` in dave980/cnc-control-files (the master list). The cabinet loadout:

| Pocket | Bit | Used for |
|---|---|---|
| T1 | SpeTool W04019 1/4" downcut | 7 mm confirmat holes (helix), 35 mm hinge cups (pocket), recesses |
| T2 | SpeTool W04018 1/8" downcut | 5 mm shelf pin and hinge plate holes (helix), 1/8" slide pilots (plunge) |
| T3 | Sharpro 1/16" downcut | not needed for cabinets |
| T4 | SpeTool W02003 1/4" compression | Part profiles (through cuts, clean on both faces) |
| T5 | Freud 20-104 90 deg V, 1/2" (arriving 2026-12-16) | Countersinks: a 5 mm plunge cuts the 10 mm confirmat countersink |
| T6 | Workkyma 90 deg V, 1/4" | Chamfers. Too small to plunge a 10 mm countersink |

No 5 mm drill is needed: the 1/8" bit helix-mills the 5 mm holes. Hole sizes need the same undersize allowance as MDF, measured in the plywood.

## Decisions (2026-12-13)

1. **Tools:** as in the table above.
2. **Countersinks:** cut on the CNC, on the flip run, with the 90 deg V-bit.
3. **Tool changes:** `M6` goes in the file, so one file per tile with the ATC swapping bits. This needs the ATC on the bed, which a full 1219 mm sheet can't share (the magazine is at about X -1211). So the exporter offers **both** modes, chosen per job:
   - **Ripped sheets, ATC on:** sheets ripped narrower (about 1150 mm, to be confirmed by measuring the magazine's inner edge) so the parts stay clear of the magazine; `M6` in the files.
   - **Full sheets, ATC off:** 1219 mm sheets, ATC removed, one file per bit, bits changed by hand and Z set with the touch plate.
   The machine reference currently says generated tile files leave `M6` out; that rule needs changing for the ripped-sheet mode.
4. **Plywood:** not bought yet. The scripts now ask for the thickness: 3/4, 5/8, or a measured value. Nominal sheets are thinner than named, so enter the measured value before exporting for the CNC.
5. **Drawer slides:** FCOUMY 20" soft-close 3-fold ball-bearing side-mount slides, black, 100 lb, 6 pairs (Amazon.ca, $11.67 a pair). Cheaper non-soft-close option: VEVOR 20" full extension, 10 pairs ($8.89 a pair; not soft-close despite the listing). Both 45 mm tall, 1/2" side clearance. Screw holes measured on the FCOUMY slides: carcass 35, 260, 440 mm; drawer 27, 230, 395 mm (the round holes) from the front.
6. **CAM:** VCarve. Export one DXF per sheet with a layer per operation, as above.

7. **Joinery:** confirmat 7 x 50 mm for both 5/8" and 3/4" plywood, plus a dado for the base bottom and rabbets for the upper top and bottom.

The exporter (`CabinetExport`, "Export for CNC" on the toolbar) is built: see the README. Still to do before cutting: VCarve toolpath templates for each layer, measuring the ATC magazine's inner edge for the rip width, and a dry run with `$C` and `check_gcode.py`.

## Cost savings (2026-12-14)

Tested by exporting the same cabinets with different thicknesses (full-width 1219 x 2440 sheets):

| Cabinets | All 3/4" | 1/4" back and drawer bottoms | 1/4" back and bottoms, 5/8" boxes and shelves |
|---|---|---|---|
| 24" base (6", door) + 30 x 30 upper | 3 sheets 3/4" | - | 2 sheets 3/4" + 1 of 5/8" + 1 of 1/4" (4 sheets) |
| 8 cabinets: bases 24, 18 (4 drawers), 30 (doors), 36; uppers 30, 24, 36, 15 | 11 sheets 3/4" | 9 sheets 3/4" + 3 of 1/4" | not run |

Prices seen 2026-12-14: 3/4" birch 4x8 $80 to $90 (RONA, Kent), 1/4" birch 4x8 $54.59 (RONA), 1/4" hardboard 4x4 $22.69 (RONA). Blum 71B3552 BLUMOTION hinges $31.49 a pair (RONA); generic Richelieu soft-close hinges $77.59 for 10 (RONA).

- Thinner backs and bottoms save about the same in plywood as the 1/4" stock costs: on the 8-cabinet run, $880 to $990 all 3/4" against about $885 with 1/4" birch, or about $855 with hardboard. They do save 2 heavy sheets, 12 to 18 confirmats per cabinet, weight, and cutting time.
- 5/8" boxes and shelves add a sheet type; on a small job it costs a whole extra sheet. Use it only on a big batch, or type 3/4 for the boxes.
- Export cabinets together: partial last sheets are where most plywood is wasted.
- The biggest single saving is hinges: generic soft-close at about $7.75 each against about $15.75 for Blum, so about $8 a hinge, $32 on a two-door cabinet.

