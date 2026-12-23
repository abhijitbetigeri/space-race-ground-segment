# Malapert recovery and factory power reserve

**Changed conclusion. A silicon-only resupply no longer saves a tanker.** At the 4.6 km/s planning limit all four payloads need four tankers, so the full three-bank load costs only $5,358 more than the silicon-only one (previously $775,175 more and a fifth tanker). The former 4.15 km/s limit allowed no flight: the cheapest costs 4.57 km/s.

**The night here is still too warm.** This screen assumes a 195 K sink. The surroundings of a dark site are 95 K (read off the autonomy stand and consistent with the lost factory's last readings). The leak alone then takes about 3.7 kW at 238 K with the loops stowed. At 3.7 kW three banks still pass the nominal night but miss the reserve of the stress case, with 49 kWh left. Four banks pass both. The tables below keep the 195 K assumption.

**Hold the repair and replacement launch.** The company ledger shows a robotic repair request at order tick 135849 rejected at receipt tick 135850. The assembly required 15 kWh and both the battery and site grid supplied zero. This is historical evidence of a power check. The assembly's exact health at that attempt is unknown.

Through order tick 135930, the audit matched 61,406 successful robotic repairs with parseable summaries across the company. The lowest inferred pre-repair health was about 42%, subtracting the reported increase from the rounded final percentage. No positive example establishes zero-health eligibility. The mine planner excludes wrecks from normal repair. The action reference gives no explicit rule for repairing wrecks. Neither fact establishes what the server would do after the power check.

1. Confirm recovery eligibility from an existing receipt or explicit rule before consuming any resources. Verify accessible repair energy at the same node and tick. Keep repair energy separate from startup and survival reserves.
2. If no rescue path is verified, price a factory kit with dedicated battery capacity. Recheck payload, staging and landing costs for the extra mass. Verify actual local light and predicted duration before unpacking.
3. Require a full-cycle thermal replay against measured heater demand, bus temperatures, cold cell behavior and available energy before proposing a trial. A charged battery cannot guarantee warm cells.

## Two-cycle energy screen

The [screen](../tools/thermal_review.py) uses the saved Malapert ridge curve, two arrays, two fabricators, one radiator and one to seven battery banks on a 12-slot static frame. It starts empty, repeats the 82-tick cycle twice, charges at 92% efficiency and serves the 3.5 kW idle load first. Discretionary work may consume only curtailed solar energy. Any shortfall fails. The second cycle also requires at least 10% of usable capacity or 15 kWh, whichever is higher, throughout. This reserve is an analysis choice.

The nominal night lasts 28 ticks. The stress case removes four daylight ticks, reduces flux by 25% and allows 80% usable battery capacity. The screen tests starting at phases 0 through 30 after modeled sunrise, leaving at least 20 light ticks in stress. These relative phases cannot schedule a real deployment.

| Dark heating | Minimum banks passing nominal | Minimum banks passing stress |
|---|---:|---:|
| 0 kW, electrical baseline only | 2 | 2 |
| 3 kW, steady loss estimate | 3 | 3 |
| 20 kW, sustained fault command | None | None |

One original 850 kWh bank leaves only 3.28 kWh after a nominal night even with heating disabled. The three-bank option weighs 19.7 t, adds 4 t to the original and retains 242.88 kWh under stress at 3 kW heating. It passes all 31 screened stress starts. Seven banks with the 20 kW command can finish the nominal night with 264.88 kWh, below the required reserve.

The 3 kW estimate rounds up the published radiator and insulation losses at a 238 K target, assumed 195 K sink and the heaviest tested frame mass as insulation proxy. It credits no waste heat. The 20 kW command at the observed fault does not establish delivered power or continuous demand. The model omits transient heat capacity, power limits and detailed temperature-dependent battery derating. The results bound energy requirements only.

## Replay

Run from the project root in the project environment. The default replay uses the saved receipt aggregate. Supply a frozen ledger copy to audit locally. No orders or private assembly IDs appear in the [saved results](thermal-results.json).

```sh
python -m tools.thermal_review
python -m tools.thermal_review --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_thermal_review.py
```

## Temperature and startup sensitivity

The transient model solves the radiator and insulation heat balance in eight substeps per tick. It uses a fixed cold sink of 195 K, starts at 250 K with an empty battery and tests heat capacities of 0.1, 0.2 and 0.3 kWh per tonne per kelvin. An ideal thermostat targets 242 K with up to 20 kW. Cold cells restrict accessible charge below 238 K. The scenario uses the stressed light and storage curve, with no heat credited from machinery or daylight. It requires a powered bus throughout, at least 238 K and a 10% second-cycle reserve.

Starting at modeled sunrise, three banks were the smallest tested design that passed at all three assumed heat capacities. They retained 240.52 kWh and required about 3.01 kW peak heating. Deploying the same empty factory in darkness at phase 54 reached the 218 K damage threshold in 3–9 ticks. One bank failed even with a sunrise start. These assumed heat capacities and ideal heater controls have no flight calibration. Validate measured temperatures and thermal inertia before judging actual survivability.

## Replacement payload sensitivity

The 4.6 km/s planning limit and the current departure fuel model give the following comparisons. Prices use [the saved market snapshot](solar-input.json) at tick 135721. Each estimate includes the kit basis, a dedicated lift, whole 54 t tankers from an empty depot and mixture cost. These are comparisons only. They exclude cargo value, actual launch windows, boil-off while waiting, residual carrier propellant, failures and local operations.

| Scenario | Payload | Propellant | Tankers | Cost proxy |
|---|---:|---:|---:|---:|
| Original one-bank kit and cargo | 26.2 t | 197.050 t | 4 | $4,034,246 |
| Three banks and full cargo | 30.2 t | 210.761 t | 4 | $4,069,104 |
| Three banks and 3 t silicon only | 22.7 t | 185.053 t | 4 | $4,063,746 |
| Three banks without cargo | 19.7 t | 174.770 t | 4 | $4,061,603 |

The silicon-only option saves a modeled $5,358 against the full three-bank load, so there is no reason to leave cargo behind for the fuel. Confirm which supplies remain accessible on the ground, protect repair stock and test whether a new starter can build an extractor and refinery from that stock. No replacement has been approved. Refresh pricing and verify a specific flight and tanker schedule before proposing one.
