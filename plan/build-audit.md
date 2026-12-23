# Asteroid construction evidence

**No direct asteroid throughput or appraisal measurement is available.** Through order tick 136063, the cached company ledger contains 13 matched local fabrication outcomes, all at LEO Freeflyer. Seven succeeded and six were rejected. No successful build had both immediately preceding and receipt-tick positive NEV samples. Keep the asteroid construction and appraisal assumptions unverified.

| Observation | Inference |
|---|---|
| Successful ten-unit expansion at receipt tick 120853 | Freeflyer accepted at least ten units together at that time. |
| Throughput rejections quoted 3, 6 and 12 builds per tick | These are observed local limits at different times. They cannot establish simultaneous construction at independent asteroid sites. |
| Five copies at tick 121426 recorded $740,000 basis | The recorded basis is $148,000 per bank. Net score change after consuming inventory remains unknown. |

The [audit](../tools/build_audit.py) matches actions to replies by batch position and counts local physical builds and expansions by receipt tick. The [saved output](build-audit.json) retains aggregate site evidence and omits private identifiers. A zero count means no corresponding confirmed evidence in the supplied ledger. An unmatched entry requires review. Packed builds and unrecognized formats cannot validate deployment.

## Repeat the audit

Run in the repository environment. The default scans the most recently modified cached company ledger. Pass a frozen database for a reproducible cutoff. Both commands emit JSON to stdout only.

```sh
python -m tools.build_audit
python -m tools.build_audit --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_build_audit.py
```

For attribution, supply an optional JSON array via `--controls`. Each record requires `site`, receipt `tick`, `isolated` set to true, `control_before` and `control_after`. Independently verify that the equal-duration comparison represents a comparable idle interval and exclude transfers, trades, other score events or order gaps before marking isolation. The audit requires a unique control, one matched build at that tick and positive NEV readings at ticks T−1 and T. It subtracts the control change before dividing by accepted units. This measures incremental net score per unit, including materials consumed. Concurrent site successes inform throughput only.

No approval, spending or order creation occurs. Re-evaluate the construction scenarios only after matching actual asteroid receipts. Compare reliable sustained rates with modeled rates before extrapolating a single peak.
