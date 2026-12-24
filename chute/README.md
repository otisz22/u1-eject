# Chute for U1 Nonstop

**Status, 24 December 2026: designed and checked by calculation. Not printed and not tried on the printer yet.**

Until now the parts drop over the bare front edge of the plate into a box. The front edge is where things went wrong in the tests: a letter T stayed lying on it, and once the sweeper hung on it. This chute takes everything from the edge and slides it into the box.

![The chute in front of the printer](pictures/chute_assembly.jpg)

It stands on the table in front of the open door. Nothing is fixed to the printer, nothing is glued, no bought parts: 22 printed pieces and a setting gauge, none of them needs supports.

![Side view with the main dimensions](pictures/chute_dimensions.png)

## How it works

- The upper lip sits 3 mm in front of the steel sheet and 4 mm below the plate surface. The bed can move up and down past it freely. The lip follows the outline of the sheet: it has a cut-out for the label tab.
- The first 85 mm fall at 55 degrees, then the chute bends (radius 150 mm) to 35 degrees. The sliding surface is 240 mm long and 262 mm wide, with 16 mm side walls. The two halves are printed standing on their side wall, so the layer lines run in the sliding direction.
- Near the plate nothing is higher than 1.5 mm below the plate surface, for 75 mm in front of printer Y = 0. The carriage housing reaches 66 mm out and is 3.2 mm above the plate there.
- The chute ends 178 mm in front of printer Y = 0 and 170 mm below the plate. A box up to 240 mm wide, 185 mm deep and about 130 mm high stands inside the frame.

![The lip at the plate, with the setting gauge](pictures/chute_lip.jpg)

## Parts

![All parts as they lie on the bed](pictures/chute_parts.jpg)

| File in `stl/` | Pieces | Size on the bed, mm | Notes |
|---|---|---|---|
| `U1_chute_half_left.stl`, `U1_chute_half_right.stl` | 1 + 1 | 179 x 178 x 133 | Standing on the side wall, as in the file |
| `U1_chute_arm_x2.stl` | 2 | 224 x 239 x 5 | Flat. Carries the chute |
| `U1_chute_leg_x2.stl` | 2 | 208 x 199 x 5 | Flat. Two columns of square holes for the height |
| `U1_chute_joist_x2.stl` | 2 | 274 x 25 x 5 | Flat, diagonally on the bed. Cross beam under the chute |
| `U1_chute_bar_front_x1.stl` | 1 | 296 x 26 x 5 | Flat, diagonally on the bed |
| `U1_chute_bar_rear_x1.stl` | 1 | 296 x 26 x 13 | Flat, diagonally. Two threaded bosses |
| `U1_chute_screw_x2.stl` | 2 | 28 x 28 x 63 | Standing on its pad. Round thread, pitch 6 mm |
| `U1_chute_locknut_x2.stl` | 2 | 25 x 22 x 6 | |
| `U1_chute_wedge_x4.stl` | 4 | 26 x 6 x 8 | Hold the bars in the legs |
| `U1_chute_pin_x6.stl` | 4, and 2 spare | 12 x 16 x 6 | Snap pins, 6 mm square |
| `U1_chute_gauge_x1.stl` | 1 | 50 x 11 x 12 | Setting gauge for the gap and the lip height |

Solid volume 471 cm3, so at most 0.58 kg of PLA. The files are not sliced yet; there is no print time. Every part fits a 250 x 250 mm bed (the long ones diagonally). On the U1 the sweeper of U1 Nonstop is not printed with them. A dark filament is best: the chute is in the picture of the printer's camera.

## Putting it together

1. Push the tenons of the two bars through the slots of the legs and press a wedge into each tenon from the outside. The bar with the bosses is the rear one (towards the printer), bosses pointing to the front.
2. Turn the two screws through the rear bar from the printer side, pads towards the printer, and put a lock nut on each from the front.
3. Hold each arm against the inside of its leg and push two pins through from the outside: one in each column of holes.
4. Drop the two cross beams into the notches of the arms.
5. Lower the chute halves onto the frame, at right angles to the steep part. The pair of ribs under each half goes astride the upper cross beam.

## Setting it

1. Bring the bed to the height it has in the eject position (nozzle 0.6 mm above the plate).
2. Height: the lip must be 4 to 6.5 mm below the plate surface. Moving both pins of an arm to other holes changes the height in steps of 2.5 mm, over 70 mm in all. Take the highest setting at which the gauge, lying on the plate, still passes over the lip.
3. Gap: push the stand towards the printer and turn the two screws until both pads touch the front of the printer and the finger of the gauge just fits between the sheet and the lip, on the left and on the right. Tighten the lock nuts.
4. Move the bed down and up once and watch the gap.
5. Take a new reference picture of the empty plate, because the chute is in the picture now. Watch the first cycle.

## What was checked

`verify.py` runs 51 checks on the model; all pass (`checks.txt`):

- every part is a closed solid, fits the bed and has no face that overhangs more than 45 degrees;
- no part reaches behind the front edge of the sheet or of its tab, at any height, and nothing is in the reach of the carriage housing;
- no two parts overlap, at the nominal height and at both ends of the adjustment;
- the cross beams can be dropped into the arms and the chute halves can be lowered onto the frame without touching anything on the way;
- once in place, a chute half cannot move 0.8 mm down the slope, up the slope, outwards or inwards without running into a stop;
- for each of the 29 height settings exactly one pair of holes lines up in each column;
- the stand does not tip: with the pads on the printer it takes 289 g on the lip to tip it, standing free 132 g.

## What is not known

These could not be measured from the pictures of the printer's camera or found in published data. The adjustments are there to cover them.

| Quantity | Assumed | Covered |
|---|---|---|
| Plate surface above the table in the eject position | 352 mm (estimate 340 to 365) | 317 to 387 mm |
| Front of the printer in front of printer Y = 0 | 98.5 mm (estimate 91 to 108) | 85 to 122 mm |
| Front edge of the steel sheet | 5 mm in front of Y = 0 (read 4.2 to 5.6 on four pictures) | by the screws |
| Front edge of the label tab, X 64 to 220 | 14 mm in front of Y = 0 (read 13.2 to 14.5) | by the screws |

Not checked at all:

- whether anything under the sheet (heater, bed frame) sticks out further to the front than the sheet itself;
- the free width and height of the front opening where the chute passes (the chute with its cross beam is 274 mm wide);
- whether parts slide at 35 degrees on a printed surface. PLA on PLA usually does, but no part has been on this chute yet.

## Files

| File | What it is |
|---|---|
| `build.py` | The parametric model. Writes the STL files in print orientation and the assembly for the checks. Needs `numpy`, `shapely`, `trimesh`, `manifold3d`, `triangle` |
| `verify.py` | The checks listed above |
| `render.py`, `rast.c`, `drawing.py` | The pictures on this page (`gcc -O3 -o rast rast.c` first) |
| `checks.txt` | Output of `verify.py` for the files in `stl/` |

```
python3 build.py out
python3 verify.py out
```
