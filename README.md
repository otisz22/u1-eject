# U1 Eject

**Let a Snapmaker U1 clear its own plate, so the next print can start by itself.**
A printed sweeper, a G-code post-processor and a guarded print loop. No extra hardware except a box in front of the open door.

![Sweeper and test parts on the plate](docs/plate_layout.png)

> **Status, 21 December 2026: not yet run on the machine.** The sweeper is designed, the test plate is sliced and every move in the eject block has been checked in software. The first supervised run is planned for 22 December. Until results are posted here, treat this as an untested prototype and do not leave it unattended.

## The idea

PLA usually lets go of a textured PEI plate once the plate is cool. If the printer waits for that and then pushes everything off the front edge, the plate is free for the next job.

Pushing parts off with the toolhead is a known method on other printers (see Prior art). Two things are different here:

1. **The nozzle does not push the parts.** Every plate carries its own printed sweeper behind the parts. The nozzle only touches the sweeper's 2 mm tall rear rail, and the 5 mm tall blade runs about 5 cm in front of the nozzle. The housing of the U1's carriage reaches further forward, about 6.6 cm, so parts taller than about 8 mm should be met by the housing first and lower ones by the blade (see [carriage geometry](docs/carriage_geometry.md)).
2. **The sweeper is walked, not shoved.** Each 8 mm step has three pushes: one on the rear rail, in line with the friction centre of the sweeper and the parts it has collected so far (worked out from the G-code), then one at each end pocket to the same Y. The end pushes keep it square and stop it drifting sideways.

### Why three pushes

A bar pushed at one fixed point turns as soon as the load is off-centre. The first design here pushed two end pockets in turn, and a friction model (`sim/`) showed its flaw before it was printed: it see-saws around a heavy part in the middle. Largest turn of the sweeper in the model:

| Load | Two pockets in turn (first design) | Push at load centre + trims (current) |
|---|---|---|
| Test plate, 5 g of parts | 3.2° | 1.0° |
| Test plate, 10x the resistance | 40° | 6° |
| 400 random plates, 5-200 g, median | 11.5° | 2.1° |

The first two rows replay the moves of the generated G-code in the model; the third row comes from `sim/sweep_sim.py`.

The current design cleared 371 of the 400 random plates in the model, with the part weights known to ±20 %. Its weak spot is a single part that sticks far harder than the others. This is a comparison of designs, not a proof: real adhesion is not modelled.

## What happens at the end of a print

`u1_eject.py post` inserts a block right before the stock `PRINT_END`:

1. Retract, heaters off, both fans on, wait until the bed is at 35 °C and the nozzle at 50 °C.
2. Lower the X/Y motor current to 0.5 A. The U1's own homing uses 0.65 A (read from the printer's configuration), so a jammed part should make the motors skip rather than strain the toolhead.
3. Walk the sweeper to the front edge in 31 steps. The blade ends about 5 cm beyond the nozzle, past the edge of the plate.
4. Restore the current and re-home X/Y, so lost steps cannot carry over to the tool dock. The motor positions are reported before the push and after re-homing.

The script also moves the printer's start line from the front edge to the back of the blade, so it should leave with the sweeper instead of piling up print after print.

## Shelved option: a blade that stays on the carriage

![Slide-on blade on a simplified carriage housing](docs/carriage_blade.png)

`models/U1_carriage_blade.stl` is a U-shaped blade that slides onto the lower front of the carriage housing, without glue or screws. **It has not been printed, and it is not part of the current plan**, because it adds little:

- It is hardly wider than the housing itself (60 mm instead of 55 mm; the printed sweeper is 230 mm), and it does not add pushing force, which is set by the motor current.
- Parts taller than about 10 mm can probably be pushed off by the bare housing, with nothing added.
- Parts lower than about 4 mm may pass under it, just as they pass under the housing.
- That leaves parts of roughly 4 to 10 mm. The housing curves inwards at the bottom and would press those down rather than forward; the blade gives them an upright face.

These limits are estimates from the [published dimensions](docs/carriage_geometry.md), not test results. The design stays here in case tests show that this gap matters.

If you try it anyway: it makes the carriage 2.8 mm longer at the front and 2.2 mm wider on each side, and the room to the door and frame has not been checked. The U1 homes by running into its end stops, so if the blade touches something first, the zero position is wrong. With the power off, move the carriage by hand to the front with the door closed, and to both sides, before the printer is allowed to move. `u1_eject.py` does not support it.

## Safety checks in the script

It refuses to write a file if the sweeper is not exactly where it is expected, if a part lies outside the swept area, or if the file already has an eject block. It then follows its own moves and stops if any of them leaves the plate, goes below the push height, or moves sideways too close to the rail.

`u1_loop.py` starts another cycle only if the last print reached `complete` **and** the eject block reported that it finished **and** the motor positions before and after the push agree within 1 mm; a larger shift means the push was blocked. It can take several files in turn. On a pause, error or timeout it stops and leaves the printer alone. It cannot see whether the plate is really empty; that check is left to the printer's own clean-bed detection at the start of each print.

## Numbers so far

| | Value | Source |
|---|---|---|
| Bed cooling 65 → 40 °C, no fan | 11 min 4 s | measured on one U1, `data/2026-12-21_bed_cooldown_no_fan.csv` |
| Bed cooling 65 → 35 °C, no fan | 15 min 6 s | same log |
| Bed cooling 65 → 30 °C, no fan | 22 min 29 s | same log |
| Sweeper filament per plate | 8.1 g | sliced file, Snapmaker Orca 2.4.1 |
| Test plate | 28 min, 13.4 g | sliced file |
| Sweep | about 4.5 min | calculated from the moves |
| Room for parts | 220 x 190 mm | geometry |
| Nozzle to front of the carriage housing | 66 mm | published models, `docs/carriage_geometry.md` |

Times count from the end of the print (20:10:31). The log itself starts 3 min 40 s later, at 53 °C.

## Open questions for the first runs

- Do the parts release at 35 °C, and how much faster is cooling with the fans?
- Does the housing clear the sweeper? By the [published dimensions](docs/carriage_geometry.md) there is only about 0.7 mm to spare.
- Can the bare carriage housing clear parts taller than about 10 mm, with no sweeper at all?
- What happens to tall parts that the carriage housing pushes directly? The friction model does not include this.
- Do parts and sweeper clear the front edge and land in the box?
- Does the printer's own print monitoring interrupt the sweep?
- Does the printer's clean-bed check stop the next print if a part is left behind?
- How many cycles in a row end cleanly?

## Usage

```bash
# 1. The sweeper model (a ready STL is in models/). Print it at its original plate position.
python3 u1_eject.py sweeper -o sweeper.stl

# 2. Slice sweeper + parts in Snapmaker Orca: prime tower, brim and skirt off, objects labelled.
#    Keep the parts inside X 25-245, Y 3-193.

# 3. Add the eject block to the sliced file.
python3 u1_eject.py post plate.gcode -o plate_eject.gcode

# 4. After supervised single runs have worked: repeat it.
python3 u1_loop.py --file plate_eject.gcode --cycles 3 --out runs --printer http://PRINTER_IP:7125
```

Python 3, standard library only (except `sim/`).

| File | What it is |
|---|---|
| `u1_eject.py` | Sweeper generator and G-code post-processor |
| `u1_loop.py` | Repeats a print through Moonraker while every cycle ends cleanly |
| `models/U1_eject_sweeper.stl` | The sweeper |
| `models/U1_eject_test_parts.stl`, `models/make_test_parts.py` | Five test shapes: cube, tall cylinder, flat disc, small block, long thin bar |
| `models/U1_carriage_blade.stl` | Slide-on blade for the carriage; shelved design, not printed |
| `docs/carriage_geometry.md` | Dimensions of the U1 carriage housing, with sources |
| `sim/` | Friction model used to compare sweeper designs (numpy, C compiler) |
| `data/` | Measurements |

## Limitations

- Designed for one machine: a Snapmaker U1 with the textured PEI plate, PLA, and G-code from Snapmaker Orca 2.4.1.
- The front door must be open and the space in front of the bed clear. A part that falls inside the machine could block the bed.
- Parts that stay stuck when cold will not be forced off.
- Each plate spends 8 g of filament on the sweeper, so it only pays off for repeated or overnight jobs.

## Safety

This G-code moves a real machine with parts loose on the plate. Stay at the printer for the first runs, keep a hand on Stop, start with an empty bed, and use it at your own risk.

## Prior art

Clearing a cooled plate with the toolhead is established on other printers, for example 3DQue AutoFarm and FarmLoop, and SimplyPrint describes a G-code push-off for the U1's type of bed. This project adds a printed sweeper that is pushed at the load centre and trimmed square at every step, and safety checks written for the U1.

Related project by the same author: [u1-towerless](https://github.com/otisz22/u1-towerless), measurements of the prime tower's cost on the U1.

## License

MIT, see `LICENSE`.
