# Cabinets

Garage cabinets, from design to G-code, three ways.

| Folder | What it is | Needs |
|---|---|---|
| `Fusion/` | The cabinet builders, the **CabinetTools** add-in (Build Cabinet, Export for CNC), the CNC export (VCarve DXFs or finished G-code) and `hardware_catalog.json` (parts and prices). This is the one copy of the cabinet code. | Fusion 360, and VCarve if you use the DXF route |
| `Standalone/` | The **Cabinet Builder** window for the laptop (`Cabinet Builder.bat`), with a stand-in for the Fusion API so it runs the same `Fusion/` code. `Standalone/server/` is the **web app** for the Unraid server; `Standalone/tests/` checks parts and G-code. | Python 3 only |
| `docs/` | Notes and plans. | |

Edit cabinet logic, prices or G-code rules in `Fusion/` only; the stand-alone window and the web app pick the change up from there.

Fusion scripts: each script is in its own folder under `Fusion/`, the way Fusion expects.

**Toolbar buttons (recommended):** install the `CabinetTools` add-in once. In Fusion press **Shift+S** (Scripts and Add-Ins), go to the **Add-Ins** tab, click **"+"**, and link the `Fusion/CabinetTools` folder in this repo. Tick **Run on Startup** and click **Run**. A **Cabinets** panel appears on the Design workspace's **Solid** tab with two buttons:

- **Build Cabinet** opens one dialog for every cabinet. Pick the type at the top: base cabinet, tool chest, sink base, upper, blind corner, L-shaped corner, diagonal corner, or doors / drawer fronts on their own. The list below shows only the settings that type uses, filled in with its standard sizes, and a red note at the bottom says what is wrong if **Build** is greyed out. Sizes are in inches; type `600 mm` to enter millimetres. The dialog remembers your last settings. **Job number or name** (optional) is put on the design and on the parts-list and cost files, and the CNC export uses it for its folder name. After the build, the summary starts with a **cost estimate**: each sheet thickness as a share of a sheet (part area plus 20% for kerfs and offcuts) and the whole sheets it nests on alone, the hardware, the cabinet cost with and without 13% HST, and the cost of building it alone with whole sheets and packs. The same figures are saved as a "- cost.csv" next to the parts list. Prices are estimates in CAD before tax, kept in `Fusion/hardware_catalog.json`: `price` on each item (for one pack), and `_sheets` for sheet goods. Edit them there. Code: `Fusion/CabinetTools/cabinet_front.py`; `build({...})` in it builds without the dialog.
- **Export for CNC** lays the open cabinet out on sheets for VCarve.

The dialog and the builders load straight from this repo, so a `git pull` updates them. After a change to `CabinetTools.py` itself, stop and run the add-in once (Shift+S, Add-Ins tab). Each builder script can still be run on its own from Scripts and Add-Ins; it then asks its questions one at a time. Keep `CabinetTools` inside `Fusion/`, next to the script folders.

**Or run a script directly:** **Shift+S → Scripts tab → "+" → Link an existing script**, choose the script's folder, then **Run**.

Each run makes a new design and doesn't touch open ones.

## Cabinet Builder without Fusion (Standalone)

Double-click **Standalone/Cabinet Builder.bat**. It opens a window with the same list as the Build Cabinet
dialog (cabinet type, job, sizes, options, materials). Press **Build** and you get, in about a second:

- the summary, cost estimate and parts list (the parts list CSV is saved as usual);
- a 3D view (drag to turn, wheel to zoom, untick "Show doors and drawer fronts" to look inside);
- an overlap check: any two parts that share wood are listed above the summary.

Every cabinet you build goes on the **Batch** tab. Select one or more and press **Export selected for CNC**:
the sheets, flip files, cut list and summary go to Documents/Cabinet CNC, exactly as Export for CNC writes
them from Fusion. Choose "Tool changer on the bed" (ripped sheet, M6) or "Full-width sheet".

It runs the same builder scripts as the Fusion add-in, against a small stand-in for the Fusion API
(`Standalone/fakeadsk`), so the two always make the same parts. `Standalone/flatten.py` turns each part into
the flat panel the CNC export lays out. Checked against Fusion's own export for every cabinet type
(`Standalone/tests`): same parts, sizes, holes, pockets and outlines. It needs Python 3 with tkinter (the
python.org or Microsoft Store Python, or the copy inside Fusion, which the .bat finds by itself).

From a command line: `python Standalone/cabinet_app.py base width=24 sections="6, 6, door" job=G-101`.

### G-code without VCarve

Export (from the window's Batch tab, or Export for CNC in Fusion) can also write finished tile files for the
router, made straight from the sheet layout by `Fusion/CabinetExport/cnc_gcode.py`. It follows the machine reference
and bit catalogue in dave980/cnc-control-files:

- Three tiles per sheet at 813 mm pitch, Y shifted per tile; hole H (10.45, sheet + 1.5 deep) at the end of
  tiles 1 and 2, for insert R (X -25.8) or hole R2 (X -690).
- Height-map depths from `Fusion/CabinetExport/data/spoilboard_heightmap.csv` (copy of the 2026-12-05 probe in
  dave980/morbic12_build): blind cuts follow the local sheet top, through cuts end 0.5 mm into the spoilboard,
  0.3 mm within 15 mm of insert R. Z0 = sheet top touched off at machine X -400 Y -575 on tile 1.
- Bits: T2 1/8 downcut for small holes (pecked, or helix for 5 mm), T5 Freud V for countersinks, T1 1/4 downcut
  for big holes, hinge cups, pockets and outlines (climb, 3 mm passes), T4 compression for melamine outlines.
  Holes programmed 0.2 mm big. Tabs 2 mm high on small parts.
- Tool changer mode: one file per tile with `M6 Tn`, first move XY after each change. Full-width mode: one file
  per bit per tile, no M6.
- Flip runs get their own file (Z0 on the part top, no height map). A face-down pocket that would run out at
  the fence or end stop is not written; it is listed as hand work.
- Every file is checked: the rules of `tools/check_gcode.py` in dave980/cnc-control-files, travel limits, the fence and the end stop.

`Standalone/tests/verify_gcode.py EXPORT_FOLDER` simulates every file on a 0.5 mm grid and checks it against
the DXF: every outline cut through (tabs aside), every hole, countersink and pocket cut to depth, nothing
deeper anywhere inside a part. All cabinet types pass, in both modes.

Before the first real sheet: dry-run each file with `$C`, then air-cut (Z0 set 25 mm above the sheet).
Measure the sheet and enter its real thickness.

## BaseCabinetBuilder

Builds a parametric base cabinet with any mix of drawers and door sections.

- **Sections**, top to bottom. A number is a drawer, `door` is a door section:
  - `5, 6, 8, 10`: four drawers, sized in proportion. Inches that add up to the drawer zone (28.71" on the standard cabinet) give exact sizes.
  - `6, door`: a 6" drawer opening over a door that fills the rest.
  - `4, 4, door`: two 4" drawers over a door.
  - `door`: an all-door cabinet.
  - `false 6, door`: a 6" fixed false front (no drawer box) over a door, as on a sink base.
  - With a plain `door` in the list, numbers are drawer openings in inches and the door section(s) share what's left. Without one, everything is a proportion (`door 20` gives a door section a share).
- **Width** in inches.
- **Top panel?** Yes or No.
- **Height**, with the standard filled in:
  - with a top: 36" from the floor to the top surface (counter height); the box is 36" less the top's thickness.
  - without a top: 34½" box height, which leaves room for a 1½" countertop.
- **Depth**, standard 24" filled in (25" with the 1" top overhang).
- **Hinge side** (only when the cabinet gets a single door): left or right, looking at the front. Hinges on the left means the door swings open to the left.
- **Back panel?** Yes or No. Without a back, the rear mount rails sit flush with the back edge, still hold the cabinet square and fasten it to the wall, and the drawers get the extra depth.
- **Carcass:** sides with kick notch, bottom, kick plate, back (`BasePlyThin`), top and bottom rear mount rails. With a **top panel**, the top is confirmat-screwed down into the sides and the top rear rail, there is no front rail or top rails, and the drawers use the height right up to the top. The top overhangs the box by **Top overhang** (default 1"; 0 = flush, for cabinets side by side or in a tight space). **Without a top** (for a separate countertop) the two top rails (3" wide, flat, flush with the front and the rear rail) hold the sides and take the countertop screws; there is no front rail, so the drawers go up to the underside of the top rails.
- **Drawers:** box sides, front, back, bottom set in a groove, full-overlay door.
- **Slide holes:** pilot holes in both carcass sides and both drawer sides, centred on each drawer box.
- **Door sections:**
  - **Doors:** one full-overlay door, or two once the cabinet is wider than 21" (`DOOR_SPLIT_WIDTH` at the top of the script; decided when the script runs). A single door hinges on the left (`HINGE_SIDE`).
  - **Blum-style hinges:** 35 mm cups, 12.5 mm deep, 22.5 mm from the door's hinge edge, 3½" from the top and bottom (a third hinge on doors over 40"). Mounting plate pilot holes in the carcass side, 37 mm back from the front, two per plate 32 mm apart, lined up with the cups. Plate holes are 5 mm for Euro screws; set `HingePlateHoleDia` to 1/8" for wood screws.
  - **Adjustable shelf:** a shelf on 5 mm pins, with two rows of pin holes (32 mm apart, 2" from the front and from the rear rail) in both sides. The shelf starts on the middle pins. Sections under 12" get no shelf.
- **Confirmat holes (7 × 50 mm):** a 7 mm clearance hole with a 10 mm, 90° countersink through the face panel, and a 5 mm pilot about 36 mm deep into the edge of the mating panel.
  - Through each side into the bottom, kick plate, back, both rear mount rails, and (no top panel) both top rails.
  - With a top panel: down through the top into the top edges of the sides and the top rear rail.
  - Down through the floor into the kick plate, and up from under the floor into the back and the bottom rear rail.
  - Screws sit `ConfirmatEdgeInset` (2") from the ends of a joint and no more than `ConfirmatMaxSpacing` (8") apart. Narrow parts get two screws, or one if under 3".
  - Sizes are parameters (`ConfirmatLength`, `ConfirmatShankHole`, `ConfirmatPilot`, `ConfirmatHeadDia`). The number of screws in a joint is set when the script runs.
  - If `BasePlyThin` is under ½", the back gets no confirmats.
- **Checks:** stops with a message if a drawer box would be too short for the slides, a door section is under 8", or the cabinet is too shallow or narrow.

Width, depth, height, ply thickness, slide, hinge and shelf-pin specs, gaps and section sizes (`SectionNOpening`, or `SectionNWeight` in proportion mode) can be changed afterwards in **Modify → Change Parameters**. To change the number or kind of sections, or switch between one and two doors, run it again.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0), Z = height (floor at Z=0). Doors sit in front of Y=0.

## Hardware lists

At the end of every run, all three scripts list the hardware that cabinet or set of fronts needs. The list shows in the message box and is saved as a CSV in **Documents\Cabinet Hardware Lists**, named after the cabinet and the date. It covers:

- **Base cabinet:** confirmat screws, drawer slides (pairs) and slide screws, hinges, mounting plates and their screws, shelf pins, pulls or knobs, screws up through the top rails, and wall screws into the studs.
- **Upper cabinet:** the same, without slides or top-rail screws.
- **Doors / drawer fronts:** pulls or knobs with machine screws sized to the front's thickness, plus hinges, plates and screws for doors.

The counts match what the script drilled. Wall screws are an estimate (one per stud per rail, assuming 16" stud spacing).

### Standard parts and order codes

Every line is matched to a standard part in **`Fusion/hardware_catalog.json`**, so the list and CSV show the **part code**, **where to buy it**, the **pack size** and **how many packs to order** for that cabinet. Current standard parts:

| Part | Code | Where |
|---|---|---|
| Hinge: CLIP top BLUMOTION 110°, full overlay, soft close, screw-on | Blum 71B3550 | Richelieu, Lee Valley |
| Mounting plate: CLIP 0 mm, 2-piece, Euro screw | Blum 175H9100 (wood-screw version 175H7100) | Richelieu |
| Euro screws 6.3 × 13 mm (100) | Lee Valley 01Z9003 / Blum 661.1300 | Lee Valley |
| Hinge cup screws 3.5 × 15 mm | Blum 609.1500 | Richelieu, Lee Valley |
| Confirmat 7 × 50 mm (50) | Rockler 61591 (or Würth, box of 100) | Rockler |
| Shelf pins 5 mm steel (50) | Lee Valley 00S1045 | Lee Valley |
| Drawer slides 20" full extension 100 lb (pair) | Richelieu TU99072G20 | RONA, Home Depot, Home Hardware |
| Wall screws #10 × 3" | GRK CAB or similar | Home Depot, RONA |

**Check the drawer slides before ordering.** Common 20" ball-bearing slides need ½" side clearance and have their own screw-hole positions. The scripts still use the 7/16" clearance and hole pattern from the original design. Set `DrawerSlideWidth` and the `DrawerSlide...Hole` parameters to match the slide you buy.

To change a part or supplier, edit `Fusion/hardware_catalog.json`. The scripts read it on every run.

## CornerCabinetBuilder

Asks for a style first: **blind**, **L** or **diagonal**, then base or upper.

**L-shaped** (`open_corner.py`): fills the corner along both walls (standard 36" x 36" x 24" base, 24" x 24" x 12" upper). One door on each face, hinged at the outer ends; open both to reach the corner. Inside: a fixed L-shaped shelf, or (base) a full-round lazy susan, sized to the biggest standard diameter that clears the door opening (24" in a 36" corner).

**Diagonal** (`open_corner.py`): 45 degree front with one door, walls the same length. The door hangs on a hinge panel inside the carcass, square to the door, so the usual 0 mm plates and cup hinges work. The end of the side on the hinge side shows beside the door at an angle (no bevels needed). Inside: a fixed shelf notched round the hinge panel, or (base) a full-round lazy susan (28" in a 36" corner).

Both styles: backs are full carcass thickness (they hold the corner square and are screwed to the studs), all joints are confirmat, base doors line up with the other base cabinets (kick, 2" rail under the counter), and the sizes are worked out when the script runs rather than kept as live parameters. The diagonal door, hinge panel, front rail and kick are turned 45 degrees in the model; the CNC export reads them flat. Corner bases use a lot of plywood: the bottom, top panel and counter top are each close to a 3-foot square, so a diagonal base takes about 4 sheets.

**Blind corner**: builds a blind corner cabinet, base or upper. The cabinet runs into the corner, and the cabinet on the other wall butts against its face and hides one end (the blind side). The open side gets one door; the blind side gets a fixed blind panel in line with the door. The shelf runs the full width, so the space behind the blind panel is still usable.

- Asks: base or upper, which side is blind, width (standard base 36"-45", upper 24"-36"), door width (base 15"-18", upper 12"-15"), then the same top/height/depth/back questions as the base or upper script.
- Fit a 2"-3" filler on the cabinet that meets the blind panel so the door and pulls clear it.
- It uses `BaseCabinetBuilder` / `UpperCabinetBuilder` for the building, so keep it in the repo next to them. Construction, holes and the hardware list match those cabinets.

## ToolChestBuilder

A base cabinet laid out like a mechanic's tool chest: all drawers, shallow on top and deep at the bottom, on the same kick plate as the other base cabinets, with a top to work on. It uses BaseCabinetBuilder for the building.

- Asks: width, slide type, drawer openings (prefilled, scaled to fill the drawer zone), top, height, depth, back, then the plywood thicknesses and the drawer bottom thickness (1/2" by default so a drawer of sockets doesn't sag).
- **Standard slides** (the same 100 lb, 1/2"-per-side slides): 7 drawers, openings 3, 3, 3, 4, 4, 5, 6 1/2".
- **Heavy-duty 200 lb slides** (3/4" per side, 53 mm tall, e.g. Lee Valley 02K3220, Knape & Vogt 8820): 6 drawers, openings 3 1/2, 3 1/2, 4, 4, 5 1/2, 8".
- Drawer boxes sit 1/2" below and above each opening (the other cabinets leave 1" above), and the bottom groove is 1/4" up from the box's lower edge instead of 1/2". Inside depth is the box height less 3/4" with 1/2" bottoms: standard 1 1/4", 1 1/4", 1 1/4", 2 1/4", 2 1/4", 3 1/4", 4 3/4"; heavy 1 3/4", 1 3/4", 2 1/4", 2 1/4", 3 3/4", 6 1/4".
- BaseCabinetBuilder takes the same settings at the top of the file: `SLIDES`, `BOX_TOP_CLEAR`, `BOX_BOTTOM_CLEAR`, `BOTTOM_UP`, `BOTTOM_PLY`.

## SinkCabinetBuilder

Builds a sink base: a fixed false front across the top, doors below, and no shelf. By default it also has no top (the countertop and sink go on top) and no back (open for the plumbing). The rear mount rails still hold it square and fasten it to the wall.

- Asks: width (standard 30", 33" or 36"; two doors over 21"), false front height (typically 6"-7"), top (usually No), height, depth, back (usually No).
- It uses `BaseCabinetBuilder` for the building; keep it in the repo next to it.

## UpperCabinetBuilder

Builds a parametric upper (wall) cabinet with the same construction as the base cabinets.

- **Width** and **height** in inches. Depth is preset to the standard 12". Standard heights are 30", 36" and 42". With the usual 18" gap over a 36" counter, the cabinet bottom sits 54" off the floor.
- **Carcass:** sides; top and bottom between the sides; a back between the sides, behind the top and bottom (`PlyThin`). Top and bottom hanging rails sit in front of the back; screw through them into the studs.
- **Doors:** one full-overlay door, or two once the cabinet is wider than 21". Blum-style 35 mm cups and mounting plate holes, as in the base cabinet. Doors over 40" get a third hinge.
- **Shelves:** adjustable on 5 mm pins, with two rows of pin holes in each side. One shelf, or two when the inside is 32" or taller.
- **Confirmat holes:** through the sides into the top, bottom, back and both rails, and through the back into the rear edges of the top and bottom. Countersinks on the back face against the wall.

Width, height, depth, ply thickness, rail width, hinge and shelf-pin specs are User Parameters. Re-run the script to change the number of doors or shelves.

Layout: X = width, Y = depth (front at Y=0, wall at +Y), Z = height (cabinet bottom at Z=0).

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
- **Drawer fronts:** through holes for a horizontal pull, centred. Default 3" (76.2 mm) centres, for the Ravinte 5" T-bar pulls.
- **Doors:** a vertical pull on the handle side, `PullFromTop` down from the top, plus 35 mm cup hinge bores in the back on the hinge side: 2 hinges, 3 over 40", 4 over 60".
- For a single knob hole, change the `PullCC` line in `DoorBuilder.py` from `'3 in'` to `'0 in'` before running.

Every piece is its own component for cut lists. Sizes (`FrontWidth`, `Front1Height`, `FrontThick`, `StileWidth`, `RailWidth`, `PullCC`, `HingeFromEnd`, ...) are User Parameters.

To match BaseCabinetBuilder: drawer front width = `BaseWidth`, height = `SectionNOpening - DoorGap`. For two-door sections, door width = `BaseWidth / 2 - DoorGap / 2`.

## CNC

The plan and the decisions behind it are in [`docs/cnc-plan.md`](docs/cnc-plan.md).

### Plywood thicknesses

Each script asks for three: the carcass, doors and fronts (3/4 or 5/8); drawer boxes and shelves (default 5/8); and the back and drawer bottoms (default 1/4, plywood or hardboard). Type the carcass thickness for all three to cut everything from one sheet type.

- **Back panel** ("Back panel" thickness, default 1/8 hardboard): a back under 1/2" slides down 1/4"-deep grooves in the sides into a groove in the bottom, just in front of the rear mount rails (base) or hanging rails (upper), which now sit flush with the back edge against the wall. No nails, screws or staples: the top, the flat top rails or the upper's top panel hold it in. A bead of glue in the grooves is optional and makes the box stiffer. The CNC cuts the grooves with the 1/8" bit (T2), and the export calls them GROOVE in the G-code. A back 1/2" or thicker is screwed with confirmats as before. The only fasteners in the box itself are now 7 x 50 confirmats.
- **Hinges:** `HINGES = 'generic'` (default) is the Chibery frameless soft-close 110 deg hinge (Amazon.ca, 20-pack): the CNC drills the 35 mm cups and 1/8" pilots for the plate screws, and the hinge and plate screws come in the box. `HINGES = 'blum'` drills the Blum 45/9.5 cup-screw holes and 5 mm plate holes for Euro screws instead.
- **Hardware screws:** 6.3 x 13 mm Euro (system) screws for the drawer slides' cabinet members, the hinge mounting plates, the hinge cups and the leg plates. The CNC drills 5 mm holes for all of them except the legs, including two per hinge cup on the Blum 45/9.5 pattern (9.5 mm in from the cup centre, 45 mm apart). Drawer fronts, false fronts, blind panels and countertops use #8 x 1-1/4" screws, and #10 x 3" cabinet screws go into the studs. The slides' drawer members go on with #8 x 1/2" pan-head screws in 1/8" holes (T2), because a Euro screw doesn't pass their holes (about 4.7 mm). The hardware list merges lines for the same item.
- Drawer bottoms float in a groove. The front and back ends sit in a rabbet (1/3 of the box plywood deep) across each end of the sides, glued, with 7 x 50 mm confirmats through the side's thinned end into the end grain of the front and back (2 or more per corner, the same screws as the carcass). The box sides get a flip run for the confirmat countersinks; the 5 mm pilots in the ends are drilled by hand through the side holes. Slide pilot holes go right through the box sides.
- The exporter puts each thickness on its own sheets. Mixing thicknesses only saves money when each thickness fills its sheets, so it pays on a batch of cabinets, not on one or two: see `docs/cnc-plan.md`.

### Melamine

Every cabinet script asks for the carcass material first: plywood or melamine. With melamine:

- the carcass, doors and drawer fronts are melamine; drawer boxes, bottoms, shelves and the back stay plywood (slide screws hold poorly in particleboard, and it sags under weight);
- the drawer slides go into the carcass with Euro screws (6.3 x 13 mm) in 5 mm holes, 12 mm deep;
- the hardware list adds iron-on edge banding by the foot (every edge of the fronts and doors, the front edges of the carcass, and the top);
- the CNC export puts melamine parts on their own sheets (`sheet_19.0mm_melamine_1.dxf`), even at the same thickness as plywood parts.

In a garage, seal the bottom edges of the sides and kick plate and keep the cabinet off a wet floor: particleboard swells for good once it soaks up water. DoorBuilder doesn't have the setting; slab fronts from the cabinet scripts do.

### Joinery

- The base bottom sits in a dado in each side, and the upper top and bottom sit in rabbets at the ends of the sides. Depth is a third of the plywood (`DadoDepth`), with 0.2 mm extra width (`DadoFit`). Set `DADO = False` at the top of a script to leave them out.
- Confirmat 7 x 50 mm screws hold every joint. The same screw suits 5/8" and 3/4" plywood (it is made for 16 to 19 mm panels). Where a joint is in a dado, the clearance hole and pilot follow the thinner face.

### Export for CNC (toolbar button)

Lays the panels of the open cabinet design out on plywood sheets and writes, into `Documents/Cabinet CNC/<design> <time>/`. With more than one cabinet design open, it asks whether to put them all on the same sheets (folder `Batch of <n> <time>`; part names start with a letter per cabinet, listed in the summary).

- `sheet_<thickness>_<n>.dxf`: one per sheet, VCarve datum top-right, mm. One layer per operation: `PROFILE_THRU`, `HOLE_D<dia>_THRU`, `HOLE_D<dia>_Z<depth>`, `POCKET_Z<depth>` (dados, rabbets, grooves), `CSK90_D<dia>_Z<depth>`. Reference layers (`SHEET_EDGE`, `TILE_SEAM`, `KEEP_CLEAR`, `INSERT_R`, `LABEL`) are not for cutting.
- `flip_<part>.dxf`: the second run for each part with work on the face-down side (mostly confirmat countersinks). The part is turned over on its long edge and set against the fence and the end stop.
- `cutlist.csv` and `summary.txt`: where every part went, sheets to buy, flip runs, and edge holes to drill by hand at assembly.

It asks whether the tool changer stays on the bed (sheet ripped to about 1150 mm, M6 allowed) or comes off (full 1219 mm sheet, one file per bit). The layout keeps 19.1 mm between parts, keeps every hole, pocket and corner 10 mm clear of the tile seams at Y -813 and -1626 (a long straight dado or rabbet may cross a seam, like a plain edge, as long as its ends are clear), keeps hole H clear, keeps cuts away from insert R, and keeps grain-direction parts (sides, doors, fronts, backs) long way along the sheet. Rules and numbers come from `docs/machine-reference.md` and `docs/bit-catalogue.md` in dave980/cnc-control-files.

Edge holes (confirmat pilots into panel edges) can't be drilled on a flatbed: clamp the joint and drill through the face hole with the 7 x 50 step drill.

### Standard sides (32 mm system)

Base cabinets are built to one standard so every side of one height and depth is the same part, whatever the width,
drawers or doors: **23-1/2" deep** (four sides fit a full-width sheet), **top rails** instead of a top panel, and
`SYSTEM32 = True`. Each side gets four columns of 5 mm holes, 12 mm deep (37, 261, 357 and 442 mm from the front), on a
32 mm grid from the bottom up. The slides' carcass screws, the hinge mounting plates (Euro screws) and the shelf pins
all go in those holes, so the builder puts each drawer slide on the row nearest the middle of its box (moving or
shortening the box a little within its clearances) and each hinge plate between two rows. Left sides are all
identical, and so are right sides. Tool chests keep their own slide holes (`SYSTEM32 = False`: many shallow drawers).
The slides sit 2 mm back from the front edge. FCOUMY slides (`standard`) use 37, 261 and 442; VEVOR 4605S2.500
(`vevor`) use 37, 261 and 357. The drawer-half holes in the box sides differ, so pick the slide before building; `vevor` is the
default and the stocked slide (2027-01-01).
Check before the first run that a 6.3 mm Euro screw passes through the larger holes in the slides' cabinet half and
through the hinge plates.

**Standard sheet** (web app, Batch tab; `cabinet_app.standard_sheet(width)`; `CabinetExport.standard_sheet`): one
full-width sheet with 2 left and 2 right standard sides and 2 bottoms for a cabinet up to 24" wide (94 % of the sheet
for 24"). The sides' back edges are the sheet's two long factory edges: they are not cut (the outline and any groove
that runs out there stop 0.5 mm short of the fence, and at the far edge at the end of X travel). Hole H after tile 1
goes through one bottom at X -300 for pin P1, after tile 2 through the other at X -914 for pin P2 (both Y -287, in the
second spoilboard; see cnc-control-files `docs/second-spoilboard.md`). Wider cabinets: sides only, hole H in the gap.
The face-down countersinks are two standard flip files, one per hand, each run twice. Full-width mode: tool changer off.
Holes and countersinks may now sit 1.5 mm off a tile seam (drilled whole, in one tile); other details keep 10 mm.

### Stock and costing (web app, Stock tab)

The stock list is `docs/hardware-inventory.md` in dave980/cnc-control-files, edited by the app through GitHub like
the sheet goods list. It holds the full sheets and the hardware on hand, their prices (pack and pack price, so the app
works out the cost of one item), reorder points, the costing settings (scrap allowance, HST) and a log of every change.

- **Costing:** every cabinet the web app builds is priced from this list (refreshed at most once a minute; the
  summary says "prices from the stock inventory"). Sheet goods are the area the parts use plus the **scrap
  allowance** (default 20 %), at the sheet price. The Fusion add-in still uses `hardware_catalog.json`.
- **Stock tab:** Received (adds to on hand, optionally with the new price), Count (sets on hand), Price, Reorder
  at, and a To buy list of everything at or below its reorder point.
- **Files tab, Stock check:** what an export needs against what is on hand, what is short, the job cost (whole
  sheets plus hardware), and the real scrap of that layout: parts, offcuts kept and scrap as a share of the sheets,
  next to the allowance, so the allowance can be set from real jobs. **Mark as built** takes the hardware and the
  full sheets off the stock (it asks how many full sheets were used, in case some parts came from offcuts) and logs
  it; an export can only be marked once.
- **Shop, machine and labour** (Costing table, all editable on the Stock tab): shop supplies (default 3 % of the
  materials; glue and other small supplies are not priced or counted one by one), and labour at the labour rate
  (default $20/h): 25 % of it while the machine cuts on its own, the full rate for job setup, loading sheets and flipped
  parts, tool changes, pauses and assembly. Machine time is estimated from G-code written for the cabinet on its own
  sheets (`Fusion/CabinetExport/nc_time.py`: feeds, rapids and acceleration from the machine reference), times a
  factor to set from the Job Timer's real times; electricity is machine power x hours x the price per kWh, plus a
  wear rate per hour. Assembly is per cabinet, per drawer, per door and per edge hole drilled by hand.
  CABINET COST = materials with HST + machine + labour; the cost CSV has every line.

### Assembly instructions (every export)

Each export writes `<cabinet> - assembly.pdf` for every cabinet in it (`Standalone/assembly.py`, plain Python,
no libraries). Page 1: the finished cabinet, its size and the hardware list; then the parts list; then the steps,
four to a page: before you start, bottom into the sides, kick plate or legs, rails, back, top, shelves, drawer
boxes, slides, drawer fronts, doors, install. Each step's drawing shows the parts already in place in tan and the
parts that go on in that step in orange. In the web app, the export's card on the Files tab has an
**Assembly PDF** button. (Exports made from Fusion's Export for CNC don't include it yet.)

### Offcut line (every sheet)

Each sheet that leaves at least 150 mm free past its parts gets a straight cut across the sheet just past
the last part (1/4" of stock from the nearest part toolpath), so the rest comes away as one clean offcut to
keep. The layout already packs the parts toward the rear end so that offcut is as long as it can be.
On the tile where the line falls, the ripped-sheet (M6) file:

1. scribes the line 2 mm deep with T1,
2. drills 4 screw holes, 2 each side of the line near each edge: 1/4" through with a 10 mm counterbore
   5 mm deep, each at least 9.8 mm of stock from the nearest cut,
3. stops the spindle, lifts, and pauses (`M0`): put in the 4 screws (clamps stay front and back), cycle start,
4. cuts the parts,
5. cuts the line through last (T1, or T4 on melamine).

With one file per bit (ATC removed), steps 1 and 2 are a file of their own (`..._tileN_0_offcut_screws_T1.nc`,
run first on that tile) and step 5 is `..._tileN_9_offcut_cut_T1.nc`, run last. On a full 1219 mm sheet the
far end of the line stops about 2 mm short of the edge (the X travel ends at 1220); snap or saw it.
The DXFs show the line (`OFFCUT_LINE`) and the holes (`SCREW_HOLE_6.35_CB10X5`) for the VCarve route.
Each export lists the offcuts in `summary.txt` and `offcuts.csv`; add them to the sheet goods inventory once cut (`docs/sheet-goods-inventory.md` in dave980/cnc-control-files, or the Sheet goods tab of the web app), and check that list before laying out any new CNC job.

## Web app on the Unraid server (phone, tablet or any computer)

`Standalone/server/` runs the stand-alone builder as a web page: build any cabinet, turn it in 3D,
see the cost and parts list, keep a batch, export DXF, cut lists and G-code, download a zip, and
send the G-code straight to the router's SD card (folder `/cabinets`). It needs nothing but Python.

* Image: `ghcr.io/dave980/cabinet-builder:latest`, built by GitHub Actions on every push to main.
* Unraid: template `Standalone/server/unraid-template.xml`. Port 8077, exports in
  `/mnt/user/cnc/Cabinet CNC`, app data in `/mnt/user/appdata/cabinet-builder`, router `FLUIDNC=192.168.0.23`.
  To install it: copy the template to `/boot/config/plugins/dockerMan/templates-user/my-cabinet-builder.xml`
  on the server, then Docker tab, Add Container, pick **cabinet-builder** from the Template list, fill in
  the GitHub token and Apply.
* Other Docker hosts: `Standalone/server/docker-compose.yml` has the same settings
  (`docker compose -f Standalone/server/docker-compose.yml up -d`; put the token in a `.env` file beside it).
* Image build: `.github/workflows/cabinet-builder-image.yml` builds `Standalone/server/Dockerfile` from the
  repo root and pushes it to GitHub's container registry (ghcr.io).
* Open `http://192.168.0.194:8077` at home, or the server's Tailscale address away from home.
  Keep it off the open internet: it has no login.
* On an iPhone: Safari, Share, Add to Home Screen.
* **Sheet goods** tab: the sheet goods inventory (`docs/sheet-goods-inventory.md` in dave980/cnc-control-files,
  the master list). Add a piece, mark a planned offcut in stock, mark a piece used (it moves to the Used
  table with the date), or remove a mistake. Each change is a commit to that file. On the Files tab, an
  export that makes offcuts has **Add offcuts to sheet goods**, which lists them as planned.
  Saving needs a GitHub token in the container's `GITHUB_TOKEN` variable: on github.com, Settings,
  Developer settings, Fine-grained tokens, Generate new token, only the cnc-control-files repository,
  permission Contents: Read and write. The same token lets the Bits tab save and the Job Timer add bit
  hours. Without it both tabs are read-only and hours are not recorded.
* **Bits** tab: **where the bits are**, as tiles: the 6 ATC pockets, the 4 collet racks (Rack 1 top to
  Rack 4 bottom, slots 1 to 6 from the left, e.g. Rack 2-4) and the bits loose in the bit tray (25 columns
  T1 to T25 left to right in blocks of 5, rows R1 back to R5 front, e.g. Tray T5 R2). All 125 tray
  places are shown, as 5 blocks of 5 columns with R1 (back) at the top; tap an empty one to fill it. Only
  tray places that hold a bit are kept in the file. Search
  highlights where a bit is; tap a slot to set its bit, collet and notes, or empty it.
  **Move to:** on a slot that holds a bit, type where it goes (`T5 R2`, `Rack 2-3` or `ATC 4`) and press
  Move, or press **Pick the slot on the diagram** and tap an empty slot (tray, rack or tool changer). Its hours, collet and start date go with it and the old place is emptied; the new place must be
  empty. Saving a bit with "Moved from another place" ticked does the same from the other end, but with
  several of the same bit it empties the first one it finds, so use Move to for those. This is the **Storage** table in
  `docs/bit-catalogue.md` (dave980/cnc-control-files); each change is a commit there. Below it, the whole
  bit catalogue, read-only.
  **Add a new bit:** a form for a bit model you don't have yet: part number (a bare SpeTool code like
  W04024 gets "SpeTool" in front), type, sizes, lengths, angle, coating, max RPM (tick if it's an estimate),
  use, collet, notes and product link. It adds a row to `docs/bit-specs.csv` in cnc-control-files and, if
  you give a place (Rack 1-4, T5 R2 or ATC 4), puts the bit there too. Opening a slot shows the bit's specs
  in one line. To change specs already there, edit `docs/bit-specs.csv` on GitHub (or ask Claude).
  **Wear colours:** each bit's tile shows its hours against its expected life, the **Life (h)** column of
  `docs/bit-specs.csv`, and is green under 75 %, yellow from 75 to 100 % and red past it. A bit with no
  life value gets no colour. Change a model's life in the specs file as you learn how long it lasts.
  **Hand-load tool number:** a bit kept in a rack or the tray can carry a number from T7 up (e.g. T10 for
  the surfacing cutter), set in its slot. It moves with the bit; one number belongs to one bit at a time.
  **Hours:** tracked by bit, never by tool number. Each bit's spindle-on hours stay with it. The Job Timer panel on the router's WebUI sends each
  job's spindle time per tool number to `/api/bithours`; the app adds it to the bit that had that number: the bit
  in that ATC pocket for T1 to T6, or the bit carrying a hand-load number, wherever it is kept. A bit put
  away in a rack keeps its hours. **Worn out** or **Broken** moves the bit to Retired bits with its hours and the reason, then asks
  whether a new one goes in the same collet (starting at 0 h) or the slot is left empty. If no spare of that
  bit is left in the racks or tray, the app offers to add a backup to the To order list in the bit catalogue.
* To update: push to main, wait for the image to build, then Unraid Docker tab, Check for Updates.
* Run it without Docker: `python Standalone/server/app_server.py` (set `DATA_DIR`, `EXPORT_DIR`, `FLUIDNC`).
