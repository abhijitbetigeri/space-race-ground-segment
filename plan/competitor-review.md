# Second-place growth review

At tick 136003 ExploreAGISwarm ranked third, $2.707B behind swarmy with 5,117 ticks remaining. **Prioritize experiments that verify retained off-Earth asset value and replication throughput.** Even matching swarmy's growth would leave the entire gap. A successful plan needs an average advantage of about $529K per tick through epoch end.

| Metric per tick | Us, recent 232 | Swarmy, recent 232 | Swarmy, preceding 248 |
|---|---:|---:|---:|
| NEV growth | $92,239 | $1,468,909 | $589,243 |
| Physical off-Earth asset change | $3,555 | $1,235,781 | $357,143 |
| NEV growth less physical change | $88,684 | $233,128 | $232,100 |
| Infrastructure revenue | $100,509 | $233,138 | $232,109 |
| Belt tonnes extracted | 0 | 1,359 | 685 |

Swarmy's physical asset increase equaled 84.1% of its recent NEV growth. The increase in this component between periods was about $879K per tick, nearly the entire acceleration. Infrastructure revenue stayed close to $233K per tick while belt throughput nearly doubled. These observations support investigating mining and asset growth together. Standings cannot identify facilities, locate deposits, verify a recipe or distinguish purchases, production and repricing. The residual includes every other NEV change. Infrastructure revenue is shown separately and must never be added again to that residual. Avoid inferring a value per mined tonne.

## Pace sensitivity

| Swarmy pace assumption | Required total NEV growth per tick | Increment over our matching-window pace |
|---|---:|---:|
| Recent 232 ticks | $1,997,904 | $1,905,665 |
| Preceding 248 ticks | $1,118,237 | $1,040,883 |
| Last 981 ticks | $1,223,126 | $1,135,938 |

These are tie thresholds with constant rival pace and immediate deployment. Delay increases the required gain per productive tick. Compare scenarios after mission costs, lost inventory value, wear and an appraisal haircut. Measure one isolated expansion before scaling. Recheck the rival's physical component after another independent window to see if the gain reverses.

## Evidence quality and replay

The recent window has ten sampled intervals, each at most 27 ticks long. All ten show positive rival NEV growth. Median interval pace was $1.225M per tick, below the full-window rate. Treat extrapolation as uncertain. Samples come from the monitor's standings database, matched by current company identity across rank changes within one epoch. The prior and recent windows share only a boundary. The baseline overlaps both. Sparse flags indicate fewer than six intervals, fewer than 180 ticks or a gap over 60 ticks. These flags assess observation density only. Missing metrics and declining cumulative counters suppress the affected rate.

[Reduced input](competitor-input.json) · [Results](competitor-results.json) · [Code](../tools/competitor_review.py) · [Tests](../tests/test_competitor_review.py)

Input sample rows contain tick, our vector and the rival vector in the declared metrics order. Run from the project root. Capture requires the local monitor to have recorded the same tick as ranks.json.

```sh
python -m tools.competitor_review
python -m pytest -q tests/test_competitor_review.py
python -m tools.competitor_review --capture data/industry > /tmp/competitor-input.json
python -m tools.competitor_review --input /tmp/competitor-input.json
```
