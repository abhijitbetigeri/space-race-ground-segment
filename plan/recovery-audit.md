# Malapert repair power audit

**Leave the wreck alone. The site does not need it.** The [saved audit](recovery-audit.json) covers 62,528 matched successful repairs through order tick 139937. The lowest inferred health before a repair was about 42%, from rounded summary percentages, so nothing shows that a wreck at zero health can be repaired. The action reference does not say either.

| Question | Answer | Source |
|---|---|---|
| State of the factory | wreck, zero health, zero charge | site reading, tick 139979; the planner has logged it as a wreck since 135851 |
| Does it charge itself by day? | No. Its battery reads 0.0 kWh at sunlight 0.97 | site reading, tick 139979, and catalogue, tick 139978 |
| Does the stock beside it decay? | No. 33.4 t metals, 25.2 t parts, 4.8 t avionics unchanged from tick 135861 to 139979 | inventory of the site |
| Does it block orders to the site? | No. The planner saw a full link on 356 of 360 ticks with the wreck there | notes, ticks 135851-136210 |
| Does it disturb a new factory? | No, simulated: it is never repaired, bound or expanded, and its label is not reused | full service against the test world, landings 0 to 60 ticks after sunrise |
| Can it be repaired at zero health? | Unknown | |
| Is the stock usable? | Unknown until something is built from it | |

The only rejected repair is still the 15 kWh request at order 135849, receipt 135850, when battery and site grid were both zero. No later repair matched that assembly, and no beam or subscription action was ever recorded. The public feed shows no utility listings.

A working factory beside the wreck is the first chance to learn more: one repair order would show whether zero health is eligible and whether a neighbour's battery counts as site grid. It takes about 1.2 t of parts if it succeeds. Send it only once the new mine has parts to spare; a refusal costs nothing.

## Options to investigate without orders

1. Watch for an exact pre-repair health record paired with a successful repair or an explicit simulation rule. Continue to check the same site for a charged factory battery, a live power source or an existing kit.
2. For a deficit of 15 kWh, 82% wireless efficiency implies 18.29 kWh sent, averaging 2.12 kW over 8.64 hours. This excludes overhead, startup and heating. A catalog beamer is rated 140 kW. A provider must still be available, reachable and able to deliver energy before the repair check. A utility listing does not prove any of these conditions. Earth power transmitters do not establish a service at Malapert.
3. A new seed unpacked in daylight does not depend on any of this: see [the factory survival and payload study](thermal-review.md). Do not trigger a repair, power subscription, salvage or lift from this result.

## Repeat

Run the [offline audit](../tools/recovery_audit.py) with the project environment. It reads the latest local company backup or the explicit frozen SQLite path. The cutoff advances automatically with the ledger. Feed and ledger timestamps more than 32 ticks behind the newest input appear in the stale list. This checks alignment only. Independently verify the newest data age. Output contains aggregates only.

```sh
python -m tools.recovery_audit --directory data/industry
python -m tools.recovery_audit --directory data/industry --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_recovery_audit.py
```
