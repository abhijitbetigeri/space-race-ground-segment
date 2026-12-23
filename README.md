# Space Race ground segment

Ground-segment software for operating a company in the Space Race simulation through its REST and WebSocket API. It provides a local flight-dynamics twin for qualifying onboard flight software, a persistent stream ingestor, an idempotent command path, and a campaign state machine that sequences build, launch and deployment.

## Design constraints

The simulation server imposes four constraints that shape the design:

- **Ephemeral history.** The server retains a rolling 32-tick window of stream packets. Anything not persisted locally is lost.
- **No server-side solvers.** Launch azimuth and transfer times must be supplied by the caller.
- **Blank onboard computers.** Vehicles and stations execute caller-supplied programs in a restricted Python subset, with raw sensor inputs and bounded per-step budgets.
- **Asynchronous actions.** `POST /v1/company/actions` only enqueues. The outcome arrives later as an `action_receipt` packet on the stream. Qualification-stand runs are billed per completed run.

## Architecture

```
            WebSocket stream                      POST /v1/company/actions
server ───────────────────────▶ ingestor                  ▲
                                   │                      │
                                   ▼                      │
                              SQLite (WAL) ◀──── campaign runner ──▶ client
                                   ▲                      ▲
                                   │                      │
                              status endpoint        reinvest loop

flight_sw/*.py ──▶ lint ──▶ twin + dispersion sweep ──▶ qualification stand ──▶ upload and bind
```

All components share one SQLite database. Control decisions are made only from persisted receipts and telemetry, never from HTTP responses.

## Components

| Path | Purpose |
|---|---|
| `tools/twin.py` | 0.5 s polar RK4 ascent simulator and flight-script harness |
| `tools/sweep.py` | Dispersion sweep over atmosphere, thrust, wind, payload and mass uncertainty |
| `tools/lint_vm.py` | Static linter for the onboard Python subset |
| `flight_sw/ascent_v1.py` | Ascent guidance program |
| `flight_sw/site_fdir_v4.py` | Station fault detection, isolation and recovery program; earlier versions are kept beside it |
| `flight_sw/site_carrier_v1.py` | Controller for a fuelled upper stage waiting in a staging orbit |
| `ground_segment/ingestor.py` | Stream ingestor with cursor tracking and HTTP backfill |
| `ground_segment/db.py`, `schema.sql` | Storage schema and query helpers |
| `ground_segment/client.py` | API client with retry policy per endpoint |
| `ground_segment/campaign.py` | Launch campaign state machine and launch gate |
| `ground_segment/reinvest.py` | Reinvestment loop with stop rules |
| `ground_segment/geo_reinvest.py` | Two-leg mission loop for geostationary stations, with credit repayment when a new station cannot repay itself |
| `ground_segment/status.py` | Read-only `GET /status` endpoint |
| `ground_segment/dashboard.py` | Operations dashboard: one page and a JSON endpoint over the SQLite store |
| `company/service.py` | Main loop: look, reconcile open orders, upkeep, flight in progress, growth |
| `company/dispatcher.py`, `ledger.py` | Budget reservations, durable orders, receipts and recovery |
| `company/planners.py`, `designs.py` | Flight, maintenance and growth planners; station and rocket designs |
| `company/board.py`, `board.html` | Data and page for the operations dashboard |
| `company/expedition.py`, `astro.py` | Missions beyond low orbit: transfer windows, fuelling, landing, survey |
| `company/fuel.py`, `depot.py` | Upper-stage fuel forecast, tank and mixture limits, order of tanker flights |
| `company/mine.py`, `mining.py` | Growth planner for a self-expanding surface mine |
| `flight_sw/descent_v1.py`, `reentry_v1.py`, `miner_v1.py` | Powered landing, atmospheric return and mine site programs |
| `plan/`, `tools/` | Offline studies and the simulators behind them |
| `rules/` | Decision rules with machine-checked proofs |
| `replay/` | Recorded run evaluated against the rules |

## Company service

`python -m company.service` operates the whole company unattended. `--dry-run` looks, decides and prints without sending anything.

```
growth planner ─┐
flight planner ─┼─▶ dispatcher ──▶ order written to ledger ──▶ API ──▶ receipt ──▶ order settled
maintenance    ─┘       │
                        └── rules/ (cash floor, debt cap, launch gate, shelter, retirement)
```

- **One budget.** Planners only propose. A single dispatcher checks each proposal against cash minus the money already promised to open missions, so two planners cannot spend the same dollar.
- **Written before sent.** Every order is stored with its idempotency key before the request leaves. After a crash or a lost response it is matched against receipts, or resent under the same key.
- **Unresolved orders block spending.** While the outcome of an order is unknown, no new investment starts.
- **The world outranks the ledger.** Each step of a flight is chosen from what telemetry shows, so a restored, out-of-date ledger cannot repeat a launch.
- **Unknown is not zero.** Station health reads null out of ground contact and is skipped, not treated as a failure.
- **Upkeep.** Stations are repaired below 80% health, retired below 25%, and packed into kits when debris passes the shelter limit. A supply flight is sent before an orbit runs out of repair parts.
- **Missions.** Stations burn stored propellant to dodge debris, so none is stored: a fresh ship goes up first, each tanker brings a mixture that can be loaded at once, and the last one flies close to departure. A landing must pass the test stand with its exact payload before the ship leaves. Every mission has a spending cap and a tanker limit.
- **Growth.** Station flights, dishes and new ground stations are ranked by measured payback time. A new orbit starts with one trial flight.

The ledger is backed up to a private Hugging Face dataset when `OPS_REPO` and `HF_TOKEN` are set. A `control.json` there with `{"hold": true}` pauses new investment while upkeep continues. Run only one instance at a time.

The service publishes `status.json` about once a minute when `LIVE_REPO` is set. `company/board.html` is a static page that draws it: cash and income history, the flight in progress, every station's health, recent orders and standings. `company/board.py` copies named fields only, so credentials in the raw snapshot cannot reach the page.

Settings are in `company/config.json`; safety limits are in `rules/limits.json`.

## Operating rules

`rules/` holds the decision rules in Bend. The laws are stated in `LAWS.bend`, proved in `PROOF.bend`, and called from Python through `rules/bridge.py`. See `rules/README.md`.

`replay/` walks a recorded run decision by decision and reports what the rules would have said at each one (`python -m replay.run`). The result is in `replay/out/report.md`.

## Flight twin

State `(r, theta, v_r, v_t, m)` is integrated with classic RK4 at `dt = 0.5 s`, using the published equations:

- Elevation-shifted barometric atmosphere with a two-segment scale height and a top-of-atmosphere taper.
- Jet-stream and live wind-shear profile, applied to the air-relative tangential velocity.
- Mach-dependent drag (base, transonic and supersonic terms) with a fairing multiplier.
- Nozzle back-pressure loss as a function of expansion ratio, a 0.32 throttle floor, and per-engine shutdown.
- Failure limits: dynamic pressure, `Q·sin(aoa)`, axial load, early fairing jettison, unfaired heating.
- Orbit-insertion test: periapsis, eccentricity and apoapsis bounds, with cutoff either commanded or automatic after four settled steps.

Each step the harness builds the telemetry dictionary with the server's key names, calls `step(telem, mem)`, and applies the returned commands. Seeded dispersions cover atmosphere density (±1.5%), thrust (±1%) and wind (−1 to +1).

## Ascent guidance

`ascent_v1.py` flies an open-loop gravity turn below 55 km and a closed-loop pitch law above it. It derives apsides onboard by vis-viva from raw kinematics, throttles down near the dynamic-pressure limit, bounds angle of attack while dynamic pressure is significant, stages at a fixed propellant reserve, jettisons the fairing above the atmosphere, and commands cutoff once the orbit is valid. It runs at most 73 source lines per step with no loops.

## Station controller

`site_fdir_v2.py` evaluates reflexes in priority order every tick:

1. Radiation latch-up: power-cycle avionics and stop work.
2. Coolant: isolate onto whichever loop still holds pressure.
3. Debris: command conjunction evasion.
4. Flares and low battery: shed load.
5. Thermal envelope: heat below 248 K, derate above 325 K.
6. Cryogenic tanks: cool, then vent before the relief threshold.

All telemetry reads use defaults, so a missing key cannot raise a runtime fault and latch the actuators.

## Campaign state machine

```
PLANNED ──▶ BUILT ──▶ LAUNCHED ──▶ ARRIVED ──▶ DEPLOYED
   │          │           │
   ▼          ▼           ▼
SKIPPED     HELD        FAILED
```

- **Transitions** are driven by receipts and events read from the database.
- **Idempotency keys** are derived from `(campaign id, step)`, so a restarted runner resubmits the same batch and the server deduplicates it.
- **Launch gate.** A launch is submitted only if the flight script's SHA-256 matches the one that passed qualification, the pad weather is clear, and cash is above the configured floor.
- **Deployment batch** deploys the payload kit, binds the station controller, and scraps the spent upper stage.

The reinvestment loop starts a new campaign when cash exceeds a reserve plus one launch cost, and stops when measured payout per station falls below a threshold or the remaining ticks cannot repay a launch.

## Two-leg transfer to geostationary orbit

The upper stage reaches low orbit with about 20 t of propellant and a 7.8 t station kit; the Lambert transfer to `geo_ring` needs about 31 t. `geo_reinvest.py` closes the gap by staging propellant at `leo_equatorial`:

1. **Ascent.** Launch due east (azimuth 90°) from an equatorial pad, which leaves a 0.5° plane change to the staging shell.
2. **Top-up.** Either a ship-to-ship transfer from a tanker launched in the same tick, or a refuel from propellant an earlier tanker carried as cargo.
3. **Transfer.** `launch_transit` to `geo_ring` with a 5.27 h time of flight. Observed: Δv 3,867 m/s, 31 to 32 t of propellant.
4. **Deploy.** Deploy the kit, bind the station controller, and scrap the spent stage.

One tanker supports two carriers: its remaining tank propellant tops up the first, and its 13.5 t of cargo propellant stays at the node for the second. Each step is confirmed from stream receipts or events before the next is sent, and the loop stops at the first failed step.

When the measured payout no longer justifies another station, the loop uses idle cash to repay the credit line, since interest accrues every tick.

## Running

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
cp .env.example .env                               # set SPACERACE_API_URL and SPACERACE_API_TOKEN

.venv/bin/python -m ground_segment.ingestor &      # stream -> data/ground_segment.db
.venv/bin/python -m ground_segment.status &        # http://127.0.0.1:8080/status
.venv/bin/python -m ground_segment.dashboard &     # http://127.0.0.1:8081/
.venv/bin/python tools/lint_vm.py flight_sw/ascent_v1.py step
.venv/bin/python tools/sweep.py                    # exit code 0 only if every flight reaches orbit
.venv/bin/python -m ground_segment.campaign c1     # run one campaign
```

## Tests

```bash
.venv/bin/python -m pytest tests/test_ingestor.py -q     # 34 tests against a local mock server
.venv/bin/python -m unittest tests/test_twin.py          # 12 twin sanity tests
.venv/bin/python -m pytest tests/test_company.py -q      # 179 service tests: lost messages and crashes at every step
.venv/bin/python -m pytest tests/test_rules_bridge.py -q # 122 rule tests (needs the Bend compiler for the native engine)
.venv/bin/python -m pytest tests/test_replay_engine.py tests/test_replay_data.py -q
```

## Validation

Twin against one server qualification run, 12 t payload, nominal dispersions:

| Quantity | Server | Twin |
|---|---|---|
| Periapsis × apoapsis | 204.2 × 220.3 km | 210.8 × 220.5 km |
| Peak dynamic pressure | 28,036 Pa | 28,122 Pa |
| Stage separation | 178.0 s | 178.0 s |
| Fairing jettison | 213.5 s | 213.0 s |
| Cutoff | 547.5 s | 547.0 s |
| Upper-stage propellant remaining | 16.63 t | 16.78 t |

The dispersion sweep passes 342 of 342 flights, including payloads up to 13.5 t, stage dry mass ±15%, thrust ±3% and winds up to 41 m/s. Fourteen live ascents with payloads from 0 t to 13.5 t all reached orbit, and three transfers from low orbit to geostationary orbit completed.

## Operational notes

- **Verify before irreversible steps.** Do not put a scrap in the same batch as a transfer it depends on; a failed transfer does not stop the scrap.
- **Fuelled stages need their own controller.** `site_fdir_v2` commands more cryocooler power than a stage radiator can reject; use `site_carrier_v1` while a stage holds propellant.
- **Spent upper stages** remain live assemblies in orbit. Left alone they overheat, decay into wrecks and add debris to the orbital node. Scrap or vent them in the same batch as deployment.
- **Debris** damages every assembly at a node. At 20 to 60 t of debris, station health fell by about 0.5% per tick.
- **Robotic repair** restores 25% health per action and needs co-located structural parts, plus avionics when health is low, and a fabricator, shipyard core or mobile frame at the same node.
- **Payout falls as world supply grows.** Measure revenue per station before each new mission.
- **Flare load shedding** to 15% duty reduces revenue in proportion for the duration of the flare.
- **Blueprint limits.** A station with one solar power transmitter can be built on Earth; a second transmitter makes the blueprint shipyard-only.
- **Stream cursor.** Never request `after_seq` above `latest_seq`; the server renumbers the retained window.

## Limitations

- Ascent only: no booster recovery, reentry, powered descent or docking programs.
- No ephemeris propagator or transfer solver; the geostationary transfer uses a fixed time of flight and relies on the server accepting it.
- The twin models ascent flight only, not station thermal or power behaviour.
