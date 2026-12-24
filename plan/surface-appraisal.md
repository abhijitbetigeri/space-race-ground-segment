# Surface appraisal and build throughput, measured

Measured at tick 143679 and on the records of ticks 119956 to 141453. Read-only: nothing was ordered. Tool: `tools/surface_appraisal.py`.

## Appraisal

**A machine on the surface scores 0.88 x list price x health, the same as a machine in orbit.** A new one scores 0.88 of list.

The company telemetry gives list cost (`cost_basis`) and health of every assembly beside the score's own total, `infrastructure_value`. Six snapshots, ticks 140322 to 140384, held $9.74M of list cost at `malapert_ridge` (44 machines, one a wreck). Two separate shares, orbit and surface, were fitted: 0.88000 and 0.88000. The residual is below one cent on $30M in each of the six. At tick 143679, with the site worn and a second one wrecked, the rule leaves exactly $100,800, which is 0.80 x the one $126,000 kit in storage.

| Class | Share of list | Rests on |
|---|---:|---|
| Working machine, orbit or surface | 0.88 x health | 7 snapshots |
| Solar bank, survey craft, launcher in orbit (`fleet_value`) | 0.80 x health | 7 snapshots, residual $0 |
| Kit in storage | 0.80 | 1 kit, tick 143679 |
| Wreck, health 5% or less | 0 | $2.70M of wrecks, tick 143679 |

- The earlier 0.793 and 0.798 were readings of solar banks, which are in the 0.80 class. A factory kit in orbit is in the 0.88 class: the kit built at tick 137001 raised infrastructure by $110,882 net of the drift, 0.880 of $126,000.
- The documents say 1.10 for working machines and 0.05 for wrecks. Neither fits.
- Health counts in full. `Mine.infra()` in `tools/mine.py` leaves it out. All surface machines together scored 0.86 of list at tick 140322 and 0.43 at tick 143679.

### Less the material used

Stock is scored too, so a machine adds less than 0.88 net.

- **Orbital hubs: 0.22 x base price**, not the 0.85 of `HUB`. Oxygen and structural parts fit it across the six snapshots to $0.10. The kit of tick 137001 took $19,077 of stock with it: net gain 0.73 of list.
- **Surface: only an average is known.** All stock at `malapert_ridge` scored 0.081 of its base price, close to `GROUND` = 0.08. This takes 0.22 for metals at the hubs too, which no snapshot tests alone. Stock at both sites together scored 0.076 at tick 143679. The share of parts and avionics alone cannot be separated from ore and refined metal: no snapshot pair shows them change alone.
- If that average held for parts and avionics, a machine's materials would score 0.05 to 0.06 of its list price, and the net gain would be about 0.83. At the hub rate of 0.22 it would be about 0.73 to 0.75. This line is arithmetic, not a measurement.

## Throughput

**The surface cap was never reached or stated, so its value on a surface is not measured.** No mine order was refused for throughput up to tick 141453, nor in the service log from tick 141800. The ticks between are not covered.

| Receipt tick, site | Accepted in one tick | Factory machines before it | Fabricator modules before it |
|---|---:|---:|---:|
| 140132, 140134, 140136 `malapert_ridge` | 1 | 1 | 1 |
| 140208 `malapert_ridge` | 4 | 3 | 7 |
| 140234 `malapert_ridge` | 4 | 7 | 23 |
| 140287 `malapert_ridge` | 6 | 9 | 31 |
| 140711 `shackleton_rim` | 2 | 2 | 5 |

- A flat 3 a tick is ruled out on the surface: 4, 4 and 6 were accepted.
- One per factory *machine* is ruled out by tick 140208, unless the wrecked factory at the site counts. The fourth unit there was itself a factory, handled last.
- One per fabricator *module* is allowed by every receipt.

Stated caps exist only in orbit: 3, 6 and 12 with one, two and four yards (ticks 119974, 120680, 120682), and 13 after a one-fabricator kit was added (tick 137009). Two rules fit all four: a fabricator counts 1 and a shipyard core 2, or 1.5 per module rounded down. On a surface without a shipyard core they mean 1.0 or 1.5 per module. "One plus the modules" does not fit.

### Why output fell short

Not the cap. `malapert_ridge` built 42 machines in 178 ticks. One per module would have allowed 3,154. Only the first three builds used the whole allowance, and they came 2 ticks apart, the pace of the orders. The record of [the architecture study](industrial-architecture-results.md) puts the end of growth on regolith: the frozen simulator expected 85,786 machines and 43 stood, and a deposit of 2,000 to 2,100 t reproduces the run. That deposit was fitted, not observed.

## What was confounded

- **History rows.** They hold total value only. Between ticks 140779 and 140791 it fell $2.28M when 12 machines with $2.37M of list cost froze. 0.88 of that is $2.08M at full health. The health before the loss was not recorded, and a rocket was bought, fuelled and launched in the same rows. The sign and size agree; it is no separate measurement.
- **Growth itself.** The first snapshot with a breakdown is tick 140322, after the last build. The share is measured on the standing machines, not on the build ticks.

## For the simulator

| Constant | Now | Measured |
|---|---:|---|
| `INFRA`, mine machines | 0.79 | 0.88, multiplied by health |
| `INFRA`, `solar_bank_v1` | 0.79 | 0.80, multiplied by health |
| `HUB`, as score of stock | 0.85 | 0.22 |
| `GROUND` | 0.08 | 0.08 on average, mix not separated |
| One unit per fabricator module | 1 | Not contradicted, 1.5 not excluded |
| Flat 3 a tick | 3 | Wrong |

`mn_bank_v3` has never been built. Which class it falls in is unknown.

## Reproduce

```
.venv/bin/python -m tools.surface_appraisal --since 140000 --ledger company.db telemetry-*.json
```

Snapshots are full replies of `/v1/company/telemetry`. They hold credentials: keep them out of the repository.
