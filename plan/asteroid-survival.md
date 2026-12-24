# What would stop the first mine on a small body

Everything here is simulated with `tools/asteroid_survival.py` unless marked measured. Body: ast_c_0167, sunlight 0.80, surroundings 256 K.
Settings: one shared charge and 1.5 times the reported draw (both measured on the Moon), three builds a tick, dark surroundings of 95 K.

## Failures

| Condition | What happens | Change |
|---|---|---|
| Landing in a night the catalogue does not show | The kit is unpacked with an empty battery and is a wreck 11 ticks later. After 14 or more dark ticks it is lost, after 10 the mine stalls, 5 do no harm | Keep the kit packed until the landed ship reports sunlight |
| The hull gives 92% or less of the 22.2 t of parts and 33.3 t of metals measured on the Moon | One or two units for ever: the drill (17.8 t) and the smelter (15.3 t) cannot both be paid for | 4 t of silicon in place of 3 t: grows down to 80% |
| The kit is still packed 90 ticks after the landing | The hull is taken apart while the site stores only 32 t; 43% of it fits. Read from the code, not run | Do not take the hull apart while the kit is packed |
| The site itself announces days shorter than 10 ticks | The kit is never unpacked; days under 18 ticks allow no building | None proposed: the limits are approved numbers |
| A telemetry field is null, the change of light excepted | The controller rests for ever, two units, nothing lost | None proposed: absent fields have defaults, and a null has not been seen |
| `bus_temp_k` absent | One machine is lost | None: the contract lists the field |
| Sunlight of 0.3 or less | One unit for ever: the charge gate refuses the second | None: the orbit gives 0.55 to 0.98 in the first 2,000 ticks |

The margin of the start is 1.6 t of parts: 22.2 t from the hull and 12.5 t from 3 t of silicon, against 33.1 t for the drill and the smelter.
Three repairs of the first factory (1.1 t each) use it up.

## What holds

* Constant sun: 451 units after 400 ticks at 0.80, 430 at 0.55, 280 at 0.40.
* A night of 28 ticks that starts 5, 20 or 40 ticks after the landing: nothing lost, shown by the catalogue or not, told to the machines or not.
* No contact for 20 to 100 ticks: nothing lost, up to 1.5 units fewer at tick 400 for each tick of silence. No solar conjunction in the first 500 ticks.
* Heat: refineries reach 360 K and factories 350 K under full load; 7% of all unit-ticks are above 345 K, and the throttle costs 0.6% of the work.
  With 1.5 times the heat as well, the hottest reaches 388 K, under the 395 K at which damage begins.

## Rules made for nights, in constant light

With the change of light null or absent, the rest before dusk never starts. Without the charge share, the charge gate of the controller and
that of the planner, the mine has the same number of units at every tick compared up to 240, with three builds a tick or one per fabricator.

## Units per assembly

The heat model scales with the units, so bus temperatures by day are the same for 1 and 1,000 units: it sets no limit in constant light.
At three builds a tick, limits of 50, 200 and 10,000 give 2,803, 2,844 and 2,857 units after 2,000 ticks, in 66, 25 and 13 assemblies.
The regolith (362,000 t) is used up near tick 2,000, before the number of assemblies matters.
