# Malapert repair power audit

**Hold repair and relaunch.** The [saved audit](recovery-audit.json) covers 61,469 matched successful repairs through order tick 136063. The minimum inferred initial health was about 42% from rounded summary percentages. No receipt verifies that a wreck at exactly zero health can be repaired. Even a rounded prior value of 0% would require confirmation from an exact pre-repair measurement. The controller excludes wrecks, while the local action reference leaves zero-health eligibility unspecified.

The only rejected repair in that sample was the 15 kWh Malapert request at order 135849, receipt 135850. Available battery and site grid were both zero then. No later successful repair matched that assembly. At tick 136090 the factory battery still held zero, the site had one wreck and no active factory or packed kit, and the public feed showed no utility listings. The historical ledger contained no matched successful beam or subscription action. Current site grid energy and any private provider remain unknown.

## Options to investigate without orders

1. Watch for an exact pre-repair health record paired with a successful repair or an explicit simulation rule. Continue to check the same site for a charged factory battery, a live power source or an existing kit.
2. For a deficit of 15 kWh, 82% wireless efficiency implies 18.29 kWh sent, averaging 2.12 kW over 8.64 hours. This excludes overhead, startup and heating. A catalog beamer is rated 140 kW. A provider must still be available, reachable and able to deliver energy before the repair check. A utility listing does not prove any of these conditions. Earth power transmitters do not establish a service at Malapert.
3. If repair remains unverified, compare a charged daylight seed with [the factory survival and payload study](thermal-review.md). Do not trigger a repair, power subscription, salvage or lift from this result.

## Repeat

Run the [offline audit](../tools/recovery_audit.py) with the project environment. It reads the latest local company backup or the explicit frozen SQLite path. The cutoff advances automatically with the ledger. Feed and ledger timestamps more than 32 ticks behind the newest input appear in the stale list. This checks alignment only. Independently verify the newest data age. Output contains aggregates only.

```sh
python -m tools.recovery_audit --directory data/industry
python -m tools.recovery_audit --directory data/industry --ledger /path/to/frozen/company.db
python -m pytest -q tests/test_recovery_audit.py
```
