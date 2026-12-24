# Asteroid construction evidence

**No asteroid build or score has been measured. In orbit the score of a new unit is now settled.** Through order tick 139844 the ledger holds 15 matched local fabrication outcomes, all at LEO Freeflyer: eight succeeded, seven were refused. The build at tick 137001 has readings at 137000 and 137001, so its question of adjacent scores is answered: yes.

| Observation | Inference |
|---|---|
| Ten units accepted together at tick 120853 | Freeflyer took at least ten units in one tick. |
| Refusals quoted limits of 3, 6 and 12, then 13 at tick 137009 | 13 came after one `mn_seed_v3` (one fabricator) was added to four shipyard units. One build per fabricator fits, and so does 1.5 rounded down. Nothing is known about a surface. |
| One `mn_seed_v3`, tick 137001 | Scored $110,881, 0.880 of its $126,000 list price. It used up $19,077 of stock, so the net gain was $91,804. |
| Solar banks, 1 unit at tick 121408 and 5 at 121426 | Scored 0.801 and 0.800 of $148,000 list price. |

## Why 0.88 and 0.80

The catalog's `salvage_value_factor` is 0.8. `physics.md` section 6 multiplies active off-Earth infrastructure by 1.10 and lists active fleets separately, without that factor.

- **Factory: 1.10 x 0.8 = 0.88.** 0.88 x $126,000 = $110,880. The step was $110,881, all of it in `infrastructure_value`.
- **Solar bank: 0.8 alone.** 0.8 x $148,000 = $118,400. The steps were $118,606 and $118,459 per unit, and `infrastructure_value` did not move. They sit in the rest of `physical_off_earth_assets_value`, the line that also holds ships. The nearest readings around the ten units at tick 120853 give $118,398 each by hand; the audit reports none there because a ship arrived in between.
- The earlier figures 0.793 and 0.798 came from the same readings without removing the normal loss of about $97 a tick, so wear over the window was counted against the new units.
- Ruled out: insurance (none on these units), another event at the build tick (each step appears in one line only), the health of the older units (five new units in a worn stack still scored 0.800).

Why the game counts a bank as fleet is inferred, not published. The bank has an orbital frame, only arrays and a radiator, and the 500-unit limit that `actions.md` gives to spacecraft. The frame alone does not decide it: compute and power stations share that frame and are too valuable to fit in the fleet line. A factory on a static frame is stationary industry, limit 10,000. An asteroid seed is of that kind, so 0.88 is the figure to use for it. **Whether a unit on a surface scores the same has never been measured.**

The [audit](../tools/build_audit.py) matches actions to replies by batch position and counts local physical builds and expansions by receipt tick. The [saved output](build-audit.json) retains aggregate site evidence and omits private identifiers. A zero count means no corresponding confirmed evidence in the supplied ledger. An unmatched entry requires review. Packed builds and unrecognized formats cannot validate deployment.

## Repeat the audit

Run in the repository environment. The default scans the most recently modified cached company ledger. Pass a frozen database for a reproducible cutoff. Both commands emit JSON to stdout only.

```sh
python -m tools.build_audit
python -m tools.build_audit --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_build_audit.py
```

`score` in the output comes from the readings the experiments saved around a build. It removes the normal drift of each line and needs most readings on both sides to agree; otherwise it stays empty. `measured_net_per_unit` still needs an outside control. To give one, supply an optional JSON array via `--controls`. Each record requires `site`, receipt `tick`, `isolated` set to true, `control_before` and `control_after`. Independently verify that the equal-duration comparison represents a comparable idle interval and exclude transfers, trades, other score events or order gaps before marking isolation. The audit requires a unique control, one matched build at that tick and positive NEV readings at ticks T−1 and T. It subtracts the control change before dividing by accepted units. This measures incremental net score per unit, including materials consumed. Concurrent site successes inform throughput only.

No approval, spending or order creation occurs. Re-evaluate the construction scenarios only after matching actual asteroid receipts. Compare reliable sustained rates with modeled rates before extrapolating a single peak.
