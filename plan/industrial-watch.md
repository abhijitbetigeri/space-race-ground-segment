# Industrial watch

Work plan in priority order

1. Check the fuel optimizer against flight, trajectory and operating-rule tests. Read remaining tanker allowance and deficits from the expedition ledger.
2. Combine timestamped operating data, confirmed production and settlements, and reserve shortages in a private local dashboard.
3. Recompute incremental NEV rankings on every refresh. Save shadow decisions locally with blockers and downside cases. Preserve the no-spend instruction and all controller limits.
4. Exercise stale data, receipts, reserve and safety gates, then check the dashboard at phone and desktop sizes.

## Review before integration

This branch includes the company controller dependencies for offline flight tests. The controller can spend when launched. Use only the read-only monitor for observation. The captured company configuration uses a 14-tanker limit and a 31 t lunar payload. The historical replay at 121676 uses the previous 36 t payload and 12-tanker limit. Confirm the actual loaded mass, remaining allowance and latest transfer before acting. A load in progress needs a fresh receipt before interpreting any indicated shortfall.

## Operating the local monitor

Open [the local dashboard](../data/industry/index.html) after generation. The private output and decision journal are ignored by Git. From the project root, run one of these commands.

```sh
.venv/bin/python -m tools.industry_watch
.venv/bin/python -m tools.industry_watch --refresh --watch 120
```

The first command uses cached inputs. The second refreshes the public fleet, leaderboard and catalog, downloads an existing company backup via the authenticated HF CLI, and repeats after 120 seconds. Run only one writer. Use Ctrl-C to stop it. This is a session process with no installed service or automatic restart. The HTML reloads every two minutes while visible with no investment row expanded. Every successful calculation upserts one record per board tick in data/industry/decisions.db. Failed calculations leave the last snapshot intact. Check the timestamps before relying on it. Use --backup PATH for a fixed, closed SQLite backup. No orders, dispatches, budget changes or uploads are available.

## Fuel and evidence

The [fuel optimizer](lunar-fuel.md) supplies compartment limits, losses and delivery timing. The supplemental search evaluates seven flight durations over 150 departure ticks using the catalog and configured payload. Where both ledger deficits are positive, target less deficit plus two kilograms of rounding allowance per commodity estimates an optimistic combined ship and depot stock bound. Decay hydrogen through the latest source tick. Assume no intervening movements and the same flight model on the controller. Missing or one-sided deficits suppress the search. This is a sensitivity check. Confirm ship and depot quantities separately before using any result. A deficit can exceed tank capacity because it includes storage losses. Nominal dispatch dates are latest starts based on minimum trip counts, without loading margins or pad contention.

At standings tick 121712 the company ranked third. The fuel observation at 121676 had 12 of 12 tankers used. Of 1,050 candidates starting at 121715, two passed tank feasibility. The lower combined deficit at 121859 was 7.959 t LOX and 41.165 t LH2 under the stock assumption. Neither was covered. The source spread exceeded 32 ticks. Recalculate with fresh inventories. Never reset tanker counts or infer that a later flight is approved.

## Accounting

The board provides stock, risk and repair reserves. The company history supplies NEV, cash and gross income trends. The leaderboard supplies cumulative belt extraction only. Successful local fabrication receipts in completed mine orders count new mine units in the retained ledger. The setup registration contributes zero. Campaign mass and profit require an optional private data/industry/campaign.json with one campaign per file.

- Use a plan object containing lines from a matching plan/export-chain.json by_line_count entry, a records array in tick order, and a costs_complete boolean. For another campaign provide its actual line IDs, products and output_t limits.
- Follow [the settlement schema](../tools/export_settlement.py) for produced, returned, sold and expense records. Each extracted record needs receipt, confirmed, tick, product, tonnes and kind set to extracted. Receipt IDs must be unique across all types. Exact repeats count once.
- Only set costs_complete after recording all attributable costs including feedstock, freight, production, upkeep and losses. Realized cash profit requires full traced sale of planned output and an expense receipt. Pending includes missing evidence and incomplete lots. Actual lunar extraction does not arrive in the public feed. No extrapolation from stock changes.

## Shadow policy

[Capital comparison](../company/capital.py) chooses at most one opportunity by incremental modeled NEV per tick over its own duration. It reserves cash floor and promises. Source failures, board age over five minutes, tick spread above 32, missing ledger, controller hold and open or unresolved orders block eligibility. The base and downside must both be positive. Eligibility is a research signal only.

- Vesta uses the saved asteroid example with materials and zero appraisal. Re-run the industrial model when deposit, appraisal and transfer observations change. This scenario stays blocked.
- Exports use the best base line count per saved scenario and stress at the same line count, normalized by duration. Stress can change product and lot size. Net cash proxies NEV with no terminal asset credit. These remain blocked until revalidated. The installed-lines case excludes setup.
- Orbital cases reprice one dedicated heavy lift per station with the planner's $420k fallback rocket cost, port multipliers, fuel, upkeep, full yield and market dilution. The downside assumes a saturated compute link or 70% power yield. No salvage credit. Verify actual link headroom, launch costs, fleet share and operating rules before considering execution. Reserve gaps use 170 ticks at current settings and a 20 t avionics floor.

Run the regression checks with `.venv/bin/python -m pytest -q tests/test_industry_watch.py tests/test_fuel.py tests/test_export_chain.py`.
