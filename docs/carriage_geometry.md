# U1 carriage geometry, as needed for pushing parts

The white housing in front of the toolhead stays on the gantry; the toolheads dock behind it. It is therefore the first thing that meets the parts when the head moves towards the door.

No official drawing was found, so these numbers were read from published models and checked against each other. **Nothing here was measured on a printer with calipers by us.** Treat them as good to about ±1 mm and check your own machine.

| | Value | Source |
|---|---|---|
| Housing width at the bottom | 55.2 mm | A |
| Nozzle to the front face of the housing | 66.2 mm | A, centre of the round cut-out around the nozzle |
| Same distance, independent check | 67.1 mm | C, from the 72.5 mm clearance radius and half the width |
| Housing edges left / right of the nozzle, seen from the front | 30.9 / 24.3 mm | A |
| Toolhead body edges left / right of the nozzle | 30.7 / 23.3 mm | B |
| Toolhead underside above the nozzle tip | 13.1 mm | B |
| Housing underside above the nozzle tip | about 2.6 mm (2.1 to 3.1) | estimate: A + B + the gap seen in one camera picture |
| Lower front edge of the housing | curved, about 26 mm deep and 28 mm high | A |
| Lower edge of the part-cooling fan opening above the housing underside | about 45 mm | A + D |

Height of the curved underside above the lowest plane, by distance behind the front face:

| Behind the front face | 0.6 mm | 1.7 mm | 3.5 mm | 5.3 mm | 7.7 mm | 9.6 mm | 12.0 mm | 15.1 mm | 19.3 mm | 22.4 mm |
|---|---|---|---|---|---|---|---|---|---|---|
| Height | 24 mm | 20 mm | 16 mm | 13 mm | 10 mm | 8 mm | 6 mm | 4 mm | 2 mm | 1 mm |

## Sources

- **A** Air duct model by DAO ZHANG, measured with calipers by its author: https://makerworld.com/en/models/2632656-u1-air-duct (CC BY-NC-SA)
- **B** 3D scan of the toolhead by NM: https://makerworld.com/en/models/2413050-3d-scanned-snapmaker-u1-toolhead
- **C** `extruder_clearance_radius` in the U1 profile of OrcaSlicer (`fdm_U1.json`)
- **D** Front cover model by Altermann: https://makerworld.com/en/models/3563273-snapmaker-u1

Only dimensions were taken from these models. None of their files are included here.

## What it means for the sweep

- With the nozzle on the sweeper's rail, the front of the housing is about 14 mm ahead of the sweeper's blade.
- At that point the housing is about 8 mm above the plate, so parts taller than that are met by the housing before the blade. Lower parts are left to the blade.
- The 5 mm tall blade has about 0.7 mm of room under the housing and the 2 mm tall arms and rail also about 0.7 mm. That is tight: watch the first descent.
- The friction model in `sim/` does not include pushes by the housing.
