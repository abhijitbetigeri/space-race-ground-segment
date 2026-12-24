# Orbital industrialization findings

*Recomputed 2026-12-23 with measured credit: 0.80 of list for a solar bank, 0.88 for a working station. The first version assumed 1.10 for both. The combined gain falls from $4.10M to $2.07M after upkeep.*

**Hold expansion and metal purchases.** The score of a Freeflyer solar bank is now measured. What a yard scores is not, so the expansion at Return needs a trial first. Neither case demonstrates recurring revenue or a way to close the multibillion-dollar gap alone.

[Optimizer](../tools/orbital_p0.py) · [Reduced replay input](orbital-p0-input.json) · [Full results and schedules](orbital-p0.json) · [Regression tests](../tests/test_orbital_p0.py)

## 1. Asset appraisal

The tick 135614 study uses the public catalog, public order book and complete free theater pages for both hubs, all at the same tick. The local controller settings reserve mission cargo. The replay retains reduced scenario budgets, caps reported available metals at 100 t per hub and omits fleet identities, full inventories and credentials. At tick 135672 the dashboard independently reproduced the same optimal counts.

The catalog charges zero local fabrication cash overhead. Inventory consumed still has value. The model sums frame and module fabrication requirements, prices them at catalog base prices times 85% inventory liquidation, and applies the model's orbital return discount to export commodities. The full-credit case values a bank at 0.80 of catalog basis and the other three designs at 0.88. The bank figure is measured. The 0.88 was measured on a static factory and is assumed to hold for yards, power and compute stations. The [audit](build-audit.md) explains the difference.

| One added unit | Catalog basis | Estimated inventory used | Full-credit NEV increase before upkeep | Increase per input tonne |
|---|---:|---:|---:|---:|
| Compute | $256,000 | $107,834 | $117,446 | $7,783 |
| Solar bank | $148,000 | $63,699 | $54,701 | $5,487 |
| Power transmitter station | $111,000 | $55,769 | $41,912 | $4,913 |
| Shipyard | $161,000 | $93,738 | $47,942 | $3,507 |

Compute and power both require refined rare material and zero-gravity semiconductors absent at the hubs. The expansion search therefore covers solar banks and yards only. Revisit this scope if specialized inputs appear. These rankings evaluate appraisal per tonne without assuming greater compute, power sales or productive utilization.

### Receipt evidence and limits

Historical Freeflyer receipts show a locally fabricated solar bank at tick 119964 with $148,000 estimated value. An expansion from 15 to 20 at order tick 121425 recorded $740,000 additional basis. Yard expansions at 120648 and 120680 recorded $161,000 per added unit. The current 20-unit bank carries $2.96M basis and the four-unit yard $644,000. These observations support the basis assumption. The readings saved by the experiments now establish the score of a new bank: 0.80 of list, before materials. The local standings history starts at 121835, after those builds.

The material charge looks too high. The factory built at tick 137001 took only $19,077 off the inventory value, while this model would charge about $73,700 for its 11 t of parts and 1.69 t of avionics. If that holds for banks and yards, the net gains above are understated. One reading is not enough to change the charge.

A rejected request at 120649 reported a 500-unit limit for the orbital bank. Refusals at 119973, 120678 and 120681 showed Freeflyer build limits of 3, 6 and 12 per tick. The model conservatively applies 500 to each orbital assembly and assumes three builds per active yard unit at both hubs. The 10,000-unit stationary industrial limit should not be used for this bank. Return capacity scaling needs independent verification.

## 2. In-place expansion

Only existing healthy, enabled, powered and fault-free assets participate. The study keeps 170 ticks of parts plus 40 ticks of trial coverage at 0.04 t per unit per tick, immediate repair stock, an avionics floor of at least 20 t, and configured cargo. Each new unit reserves a further 8.4 t of parts. New yard units increase capacity on the following tick. Cash upkeep is a separate conservative sensitivity of $260 per added unit per tick for 40 ticks. If that rate already includes consumables, the estimate may overstate costs.

| Hub | Full-credit build sequence | Material consumed | Full credit after upkeep | Half credit, same plan | Zero credit, same plan |
|---|---|---|---:|---:|---:|
| Freeflyer | 12 + 12 + 5 banks | 240.7 t parts, 48.43 t avionics | +$1,284,729 | −$432,071 | −$2,148,871 |
| Return | 3 + 12 + 6 yards | 231 t parts, 56.07 t avionics | +$788,382 | −$699,258 | −$2,186,898 |
| Combined | 50 added units | 471.7 t parts, 104.5 t avionics | **+$2,073,111** | **−$1,131,329** | **−$4,335,769** |

The combined pre-upkeep estimate is $2,593,111. These are one-time changes. Reoptimizing at half credit selects nothing at either hub. Break-even is 62.58% of the measured credit for banks and 73.50% of the assumed credit for yards. At one build per yard unit per tick, Freeflyer takes eight ticks and Return takes five. Energy, contact, deterioration, assembly quotas and actual build eligibility still need operational confirmation. The scenarios reserve stock without submitting orders.

## 3. Material arbitrage

Both yards reported parts starvation. The theater inventories held about 1,489 t of metals at Freeflyer and 3,037 t at Return, with no silicon listed. Freeflyer had 952 t offered at $300/t, or $287,028 including a modeled 0.5% buyer fee. Return had 20 t at $1,000/t and 10 t of structural parts offered at $2,750/t. All six orders were asks. There was no external buy-side depth at either hub.

| Recipe | Missing per batch after local stock and asks | Output |
|---|---|---|
| Parts | 0.3 t silicon | 1.25 t structural parts |
| Avionics | 0.8 t silicon, 0.35 t refined rare | 0.65 t avionics |
| Alloy nozzles | 0.15 t pgms, 0.2 t refined rare | 1.25 t structural parts, 0.18 t avionics |

The screen compares local opportunity cost with outside asks, charges fees on each traded side, walks price levels and requires full bid depth for all outputs. It ignores self-orders, expired orders and other nodes. It screens one batch per healthy yard unit up to 500, independently by recipe. No trade was fully covered. Inventory value changes are separate from cash margins. Quotes can move during production and the actual uniform clearing price can differ. Do not add independent recipe outcomes or count projected sales as receipts.

## Reproduction and next measurements

Run these from the repository root. The replay needs no network.

```sh
.venv/bin/python -m tools.orbital_p0 > /tmp/orbital-p0.json
diff -u plan/orbital-p0.json /tmp/orbital-p0.json
.venv/bin/python -m pytest -q tests/test_orbital_p0.py
```

The existing read-only watcher refreshes the **Orbital expansion** panel in data/industry/index.html. It reuses the two theater reads and adds the free public order book. The panel requires both hubs and catalog, book and theater ticks within two ticks. Independent ledger holds remain visible. Local observations and decisions stay in ignored data files.

For a later verified isolated build, run the CLI with `--appraisal /path/to/record.json`. Supply a unique receipt identifier in `receipt`, booleans `confirmed` and `isolated`, integer `units`, ordered ticks `start` and `end`, total NEV `before` and `after`, and comparable no-build NEV `control_before` and `control_after`. The tool subtracts the control change and divides by units. It relies on the agent to verify the receipt and control. Exclude unrelated flights, transfers, damage and repricing. Leave the measured result unknown if isolation is impossible.

The next research priority is measuring what a yard expansion scores, and the stock value it uses, and confirming protected silicon availability. Recheck costs, yard capacity, repairs, risk and authorization before any live test. No spending, resource consumption, market listing or controller deployment is authorized by this study.
