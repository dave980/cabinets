# Cabinets

Fusion scripts for garage cabinets.

## BaseCabinetBuilder.py

Builds a parametric base cabinet with any number of drawers at any heights.

### Run it
1. In Fusion: **Utilities → Scripts and Add-Ins → "+"** and point it at the folder holding `BaseCabinetBuilder.py`, then **Run**.
2. Enter the drawer list, top to bottom, e.g. `5, 6, 8, 10`. The numbers are proportions of the drawer zone; inches that add up to the zone height (29.355" on a 36" cabinet) give exact sizes.
3. Enter width, depth, height in inches, e.g. `24, 24, 36` (height = floor to underside of top).

A new design is created. Everything is driven by User Parameters, so width, depth, height, ply thickness, slide specs, gaps and each `DrawerNWeight` can be changed afterwards in **Modify → Change Parameters**. To change the number of drawers, run the script again.

### What it builds
- Carcass: sides with kick notch, bottom, kick plate, back (`BasePlyThin`), top and bottom rear mount rails, front rail, top rails, top with overhang.
- Drawers: box sides, front, back, bottom set in a groove, full-overlay door.
- Slide pilot holes in both carcass sides and both drawer sides, centred on each drawer box.
- Stops with a message if a drawer box would be too short for the slides or the cabinet is too shallow or narrow.

Layout: X = width (left side at X=0), Y = depth (carcass front at Y=0), Z = height (floor at Z=0). Doors sit in front of Y=0.
