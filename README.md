# U1 Nonstop

**Print. Clear. Repeat.** Your Snapmaker U1 clears its own plate and starts the next print by itself.

A printed sweeper, a G-code post-processor and a guarded print loop. No extra hardware except a box in front of the open door.

> **U1 Nonstop is an entry in the Snapmaker U1 Innovation Fund.** Community voting is open until 3 January 2027. If you would use it, your vote helps: https://app.easypromosapp.com/gallery/3055899/426629/810629275?lc=eng (you pick 10 projects in total; this one is #45389).

| Print done | 14 minutes later |
|---|---|
| ![Nine parts and the sweeper on the plate](docs/photos/v8_cycle1_before.jpg) | ![The same plate, empty](docs/photos/v8_cycle1_after.jpg) |

*Both pictures come from the printer's own camera, 23 December, first cycle of v8. Nobody was at the machine.*

**Video:** [one night, six plates in a row (68 s)](docs/u1_nonstop_night.mp4), also [on YouTube](https://youtu.be/pJ7-VSq9Ils). In the night of 23 to 24 December the U1 ran six plates in just under 11 hours; five were empty after the first clearing run, one after the second. The video is made only from pictures of the printer's own camera.

![One clearing run: 14 parts are pushed off, the plate photo shows an empty plate](docs/photos/night_clearing_run.gif)

> **Status, 23 December 2026.** Prototype, tested on one U1. On 22 December sweeper v4 cleared the plate in 5 of 6 runs, and four times the next print started with nobody at the machine. The two parts that stayed were only 2 mm thick, so the current version (v8) accepts no part lower than **4 mm**. Its first two unattended cycles were clean: 18 parts and both sweepers left the plate, no push lost any motion, both plate photos matched the empty plate, and the next print started by itself each time. The longer series that followed is in the test logs of [23 December](docs/test_2026-12-23.md) and [24 December](docs/test_2026-12-24.md). See [Limitations](#limitations).
>
> **Status, 24 December 2026.** In the night of 23 to 24 December the loop ran six plates in a row in just under 11 hours, with nobody at the machine. By the evening of 24 December it was twelve plates in 22.5 hours: eight were empty after the first clearing run and three after a second run that the loop started by itself. Once the loop paused and went on after a look through the camera from a distance. No print was started on a plate that was not empty ([test log](docs/test_2026-12-24.md)). A [chute for the front edge](chute/README.md) is designed and not printed yet.
>
> The project was called *U1 Eject* until 23 December; the scripts and console messages still use that name.

## The idea

PLA lets go of a textured PEI plate once the plate is cold. If the printer waits for that and then pushes everything off the front edge, the plate is free for the next job.

Pushing parts off with the toolhead is a known method on other printers (see Prior art). What is different here:

1. **The nozzle does not push the print.** Every plate carries its own printed sweeper behind the parts: a 214 mm wide blade with wings at both ends. One sweep takes everything on the plate at once.
2. **The carriage housing guides the sweeper.** The head comes down between four guide posts, so the 55 mm wide housing keeps the sweeper square. Its sloping lower front edge pushes two printed stops behind the blade.
3. **Low force.** While pushing, the X/Y motor current is 0.5 A instead of 1.2 A. The U1's own homing runs into its end stops at 0.65 A, so a part that is stuck makes the motors skip instead of loading the toolhead.
4. **Nothing is started blind.** The motor positions are reported before and after every push, the plate is photographed, and the printer's own clean-bed check stays on as the last gate.

## How we got here

Printing one plate after the other without anyone at the machine sounds simple, and it did not work the first time. The current version is the eighth. Behind it are **thirteen complete print-and-eject cycles** on the machine, about 17 hours of them, plus the runs that the printer or the loop stopped on the way. Most of what is in the scripts today is there because something went wrong first:

| Version | What the machine taught us |
|---|---|
| v1, v2 | Designed on paper and in a friction model; replaced before they reached the printer |
| v3 | Released at 35 °C: the parts still held on, and the push stalled after losing 72 mm. The plate now cools to 25 °C. |
| v4 | Cleared 5 plates of 6, and prints followed each other unattended for the first time. Two parts, 2 mm thick, stayed at the ends of the blade. |
| v5 | A stiffer blade and 22 extra clearing lanes. The same two thin parts stayed again, so stiffness alone was not the answer. |
| v6 | Stopped by a pause of the printer during its only run; no result |
| v7 | A comb-shaped blade on one half, tried against 11 thin chips: 4 stayed. No better, dropped. |
| v8 | The blade of v5 and a rule instead of more force: no part lower than 4 mm. Cycles 1 and 2: everything left the plate. The evening after them brought three new problems, see the [test log](docs/test_2026-12-23.md). |

Of 55 parts 4 mm or taller, 54 left the plate with the first push. One stayed on the front edge; the camera check caught it, the printer cleared the plate again and went on by itself. Of 28 thin parts between 1 and 2.4 mm, 8 stayed. Between 2.4 and 4 mm nothing has been tested yet.

## What happens at the end of a print

`u1_eject.py post` inserts a block right before the stock `PRINT_END`:

1. Retract, heaters off, both fans on, wait until the bed is at 25 °C and the nozzle at 50 °C.
2. Lower the head between the guide posts and push the sweeper to the front in one straight move of 263 mm. The parts fall off the front edge; three short pushes on a rear post send the sweeper after them.
3. Five lanes with the carriage housing, 3 mm above the plate, across the whole width: they take anything tall that stayed behind.
4. After every push and every lane: full motor current, re-home X/Y, report the motor positions. Lost motion shows which move was blocked, and lost steps cannot carry over to the tool dock.
5. The bed moves 19 mm below the nozzle and waits eight minutes, long enough for the camera to renew its picture. In this position the printer's camera sees the whole plate.

The script also moves the printer's start line from the front edge to the front of the blade, so it leaves with the sweeper instead of piling up print after print.

`u1_loop4.py` runs on a computer in the same network. It starts the next file only if the print reached `complete`, the eject block reported `done`, and the photo of the plate matches a reference photo of the empty plate. Without a photo it stops. It only ever sends "start this file": all motion comes from the G-code file on the printer.

## Test results, 22 December 2026

One Snapmaker U1, textured PEI plate, PLA, bed 65 °C, four colours on every plate, prime tower off, door open, a box in front of the bed. Nobody was at the printer after 09:00. Six different plates of 6 to 15 parts each (`series/`).

| Run | Sweeper | Plate | Print + eject | Bed 60 → 25 °C | Result |
|---|---|---|---|---|---|
| 1 | v3 | test plate | 46 min | (released at 35 °C) | Push stalled: 72 mm of the 263 mm were lost. The loop stopped. |
| 2 | v4 | test plate | 46 min | 25 °C reached | Plate cleared |
| 3 | v4 | E, letters | 60 min | 9.7 min | Plate cleared, next print started by itself |
| 4 | v4 | A, small parts | 90 min | 9.7 min | Plate cleared, next print started by itself |
| 5 | v4 | B, flat and thin parts | 81 min | 9.4 min | **Two of nine parts stayed**: a 60 mm disc and a 40 mm snowflake, both 2 mm thick. The printer's clean-bed check paused the next print. |
| 6 | v4 | D, containers | 81 min | 9.0 min | Plate cleared, next print started by itself |
| 7 | v4 | F, functional parts | 97 min | 9.7 min | Plate cleared, next print started by itself |
| 8 | v4 | C, tall thin parts | stopped at 28 % | - | The printer's own print monitoring paused the print ("noodle"). Cause not found. No push. |

Between runs 5 and 6, and after run 8, the plate was cleared from a distance with the head; see [docs/test_2026-12-22.md](docs/test_2026-12-22.md) for the full log, the photos and what each step measured.

### What went wrong, and what changed

| Finding | Evidence | Change |
|---|---|---|
| Parts do not release at 35 °C | Run 1 stalled; all pushes at 25 °C went through | Release at 25 °C. With both fans the bed needs 9 to 10 minutes from 60 °C. |
| Flat parts at the ends of the blade can be left behind | Run 5: both leftovers were 2 mm thick and stood in the rear row, near the blade ends. Most likely the long, thin blade bends and rides over them (not observed directly). | v5: blade 3.6 mm thick instead of 2.4, a second brace to each blade end, and the low nozzle lanes |
| The printer's clean-bed check has a blind spot | In its own camera position the right middle of the plate is hidden. It did catch both leftovers of run 5. | v5: photo with the bed 19 mm below the nozzle, where the whole plate is in view, compared with a photo of the empty plate |
| The pushes ran into the front end stop | Five of six pushes lost 1.6 mm in Y (one 0.8 mm). They ended at Y 1.5; single moves ending at Y 4 lose nothing. | v5: all pushes end at Y 4 |
| The carriage housing clears a plate even without a sweeper | After run 8 a half-printed plate, strings and a jammed sweeper were cleared by five housing lanes at 0.5 A, with 0.00 mm lost on every lane | v5: the housing lanes are part of every cycle |
| The network cannot be trusted with motion | 37 % of the status requests to the printer failed that day; a request that was repeated after a timeout made one clearing script run five times (four of them over the already empty plate) | Motion only from a G-code file that is started once; the computer only reads and starts |
| A part can land where the head cannot reach it | One 2 mm part ended up beside the plate, at the front left corner | Open. It has to be taken out by hand. |

## Numbers

| | Value | Source |
|---|---|---|
| Plates cleared completely by sweeper v4 | 5 of 6 | runs 2 to 7 above |
| Bed cooling 60 → 25 °C, both fans on | 9.0 to 9.7 min | five runs, room about 20 °C |
| Bed cooling 65 → 30 °C, no fan | 22 min 29 s | `data/2026-12-21_bed_cooldown_no_fan.csv` |
| Sweeper filament per plate | 8.2 g | sliced files, Snapmaker Orca 2.4.1 |
| Sweeper push | 263 mm in 11 s | G-code |
| Eject block of v8 after cooling | about 11 min, 8 of them for the photo | cycle of 23 December, console times |
| Room for parts | 214 x 186 mm | geometry |
| X/Y motor current: stock / homing / pushing / low lanes | 1.2 / 0.65 / 0.5 / 0.30 A | printer configuration, G-code |
| Nozzle to front of the carriage housing | 66 mm | published models, `docs/carriage_geometry.md` |

## Usage

```bash
# 1. The sweeper model (a ready STL is in models/). Print it at its original plate position.
python3 u1_eject.py sweeper -o sweeper.stl

# 2. Slice sweeper + parts in Snapmaker Orca: prime tower, brim and skirt off, objects labelled.
#    Keep the parts inside X 28-242, Y 3-189.

# 3. Add the eject block to the sliced file. It refuses to write a file it cannot vouch for.
python3 u1_eject.py post plate.gcode -o plate_eject.gcode

# 4. Upload the file. Take the reference picture of the EMPTY plate: gcode/U1_photo_ref.gcode moves to the
#    photo position, then save the camera picture. gcode/U1_park.gcode puts the bed where a finished print leaves it.
python3 upload.py http://PRINTER_IP:7125 plate_eject.gcode gcode/U1_photo_ref.gcode gcode/U1_park.gcode
python3 run_once.py http://PRINTER_IP:7125 U1_photo_ref.gcode empty_plate.jpg
python3 run_once.py http://PRINTER_IP:7125 U1_park.gcode

# 5. After supervised single runs have worked: let it repeat.
python3 u1_loop4.py --file plate_eject.gcode --ref empty_plate.jpg --hours 24 --out runs --printer http://PRINTER_IP:7125
```

Python 3. The scripts for the printer use the standard library only; `plate_check.py` needs Pillow and numpy, `sim/` needs numpy and a C compiler.

| File | What it is |
|---|---|
| `u1_eject.py` | Sweeper generator and G-code post-processor, v8 |
| `u1_loop4.py`, `plate_check.py` | Print loop for v8 files, and its comparison of the plate photo with the reference |
| `u1_loop5.py`, `clear_job.py` | Print loop in use since the evening of 23 December. Like loop 4; in addition, when the plate photo shows that something is left, it writes a clearing job, runs it and looks again, up to four times in a row. Needs `upload.py` and `plate_check.py` beside it |
| `tangle.py`, `calib.py`, `cam_u1.json` | Check of the layer pictures for tangled filament, with a model of the chamber camera. Experimental, see the test log of 23 December. Needs OpenCV; `calib.py` needs SciPy |
| `add_photos.py` | Adds photo commands to an ejecting file, so that the printer's own camera records the clearing. It proves that the motion stays the same |
| `daemon.py` | Starts a command detached from the shell, with its output in a file |
| `chute/` | Chute for the front edge of the plate: parametric model, STL files and checks. Designed, not printed yet |
| `upload.py`, `run_once.py` | Upload with read-back check; start a file exactly once and watch it |
| `gcode/` | Three small jobs: move to the photo position; park the bed; home, take two pictures at the photo position and park |
| `models/U1_eject_sweeper_v8.stl` | The sweeper, v8 (same shape as v5) |
| `v5/`, `v6/`, `v7/` | The later versions as they were tested, including the comb blade of v7 |
| `v4/` | Sweeper, post-processor and loop exactly as used in runs 2 to 8 |
| `series/` | The six test plates: part models, plate layouts and the slicing script (paths and profiles of the test machine) |
| `docs/test_2026-12-22.md`, `docs/test_2026-12-23.md`, `docs/test_2026-12-24.md`, `docs/photos/` | Test logs with camera frames |
| `docs/carriage_geometry.md` | Dimensions of the U1 carriage housing, with sources |
| `docs/make_layout.py` | Draws the plate picture above from the sweeper STL and a sliced file |
| `models/U1_carriage_blade.stl` | A slide-on blade for the carriage; shelved, never printed |
| `sim/` | Friction model that was used to compare the early sweeper designs |
| `data/` | Measurements |

## Safety checks in the scripts

`u1_eject.py post` refuses to write a file if the sweeper is not exactly where it is expected, if a part lies outside the swept area, or if the file already has an eject block. It then follows its own moves and stops if any of them leaves the plate, comes down anywhere but at the fixed landing points, pushes at the wrong height, or is not followed by re-homing.

`u1_loop4.py` stops and leaves the printer alone on a pause, an error, a timeout, a photo that does not match, or missing data. It never sends a move.

## Limitations

- Designed for and tested on one machine: a Snapmaker U1 with the textured PEI plate, PLA, and G-code from Snapmaker Orca 2.4.1. Three days of testing.
- No part lower than 4 mm: the post-processor refuses such a plate. Between 2.4 and 4 mm nothing has been tested.
- Version 8 is new. The number of cycles behind it is in the test log.
- The front door must be open and the space in front of the bed clear. A part can still land beside the plate, where the head cannot reach it.
- Parts between 4 and about 6 mm tall are too low for the housing lanes; the sweeper is the only stage that moves them.
- Parts that stay stuck when cold are not forced off; the loop stops.
- Each plate spends 8 g of filament on the sweeper, and cooling plus clearing takes about 20 minutes per plate, so it only pays off for repeated or overnight jobs.
- The photo check compares with a reference picture; a change of light in the room can stop the loop without need.

## Safety

This G-code moves a real machine with parts loose on the plate. Stay at the printer for the first runs, keep a hand on Stop, start with an empty bed, and use it at your own risk. The checks described here are meant to stop the loop when something is wrong; they do not make unattended printing safe. Have someone qualified look at the setup before you leave it alone.

## A chute for the front edge

Designed on 24 December, **not printed and not tried yet**. Until now the parts drop over the bare front edge of the plate into a box. The chute stands on the table in front of the open door, takes everything from the edge and slides it into the box. Its lip sits 3 mm in front of the steel sheet and 4 mm below the plate surface, so the bed moves past it freely. It is made of 22 printed pieces and a setting gauge: no supports, no glue, nothing fixed to the printer.

![The chute in front of the printer](chute/pictures/chute_assembly.jpg)

The model, the STL files, the checks that were run on them and the list of what is still unknown are in [chute/](chute/README.md).

## What comes next

The printed sweeper has a price: it takes the back of the plate and 8 g of filament on every print. The next project is a version without it: **a blade that snaps onto one of the four toolheads** and does the clearing itself.

- **More room.** Parts now have to stay in front of the sweeper, on 214 x 186 mm of the 270 x 270 mm plate. Without it, a large share of the strip at the back can be used for printing.
- **Less waste.** No sweeper to print, so no extra filament and print time per plate.
- **Open questions.** Whether that toolhead can still print with the blade on, whether the blade fits the tool dock and leaves the cooling free, and how many lanes a narrower blade needs. A first [slide-on blade for the carriage](docs/carriage_geometry.md) was drawn and shelved; the new one starts from what it taught us.

This is a plan. Nothing of it has been printed or tested yet.

## Prior art

Clearing a cooled plate with the toolhead is established, for example 3DQue AutoFarm and FarmLoop. The U1 is not new ground either: SimplyPrint lists [FarmLoop for the Snapmaker U1](https://simplyprint.io/features/autoprint/farmloop) and describes a G-code push-off for the U1's type of bed. This project does not claim to be the first; it adds a printed sweeper that is guided by the U1's own carriage housing, follow-up lanes, and checks written for the U1.

Related project by the same author: [u1-towerless](https://github.com/otisz22/u1-towerless), measurements of the prime tower's cost on the U1.

## License

MIT, see `LICENSE`.
