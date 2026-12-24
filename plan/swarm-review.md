# Swarm handoff

As of tick 140309 (2026-12-24 02:25 UTC); standings from tick 140054. Check the dashboard before using any figure.

**Where we are.** Third with $2.61B, almost all of it cash, and about $105k per tick. Second place has $8.45B and has been level for 900 ticks. The leader has $47.24B and falls slowly. The only plan that changes rank is a mine that builds its own machines.

**What happened.** `moon-mine-4` landed at tick 140128 for $2.26M booked. The factory grew to 43 machines, lost none in its first two nights and raised our value away from Earth by $9.4M. Its regolith was gone by tick 140305 after roughly 2,000 t (estimate), so the site stops growing near this size.

**What it changes.** Every lunar payoff in these studies that assumes a large deposit is void until a deposit's size is known before launch. The crossing times in the [pace study](rival-growth.md) hold only for a site with about 3 Mt.

## Measured by the first mine

| Question | Answer |
|---|---|
| Is the old stock and the hull usable? | Yes. Machines were built from both |
| Do builds stop at three a tick? | No. Six were built in one tick |
| Does a night kill it? | No. Two nights, up to 10 units in one assembly, no losses |
| How much ore is there? | About 2,000 t of regolith. Rare earths lasted longer |

Still open: what sets the size of a lunar deposit, and the exact credit per machine on the surface.

## Workstreams

| Owner | Files | Open question |
|---|---|---|
| Lunar mine | [Survival](thermal-review.md) · [Wreck and stock](recovery-audit.md) | How large can an assembly be before a night kills it? It is held at 50 units |
| Construction | [Build evidence](build-audit.md) | In orbit the limit was 12, and 13 with one more fabricator. On the surface six units in one tick; no refusal seen yet |
| Asteroids | [Capacity](capacity-review.md) · [Trajectories](belt-review.md) | No flight gains anything by tick 141120. Worth a new search only over a longer horizon |
| Rivals | [What they do](competitor-review.md) · [Pace and crossing](rival-growth.md) | Does second place start a third wave? Watch its belt tonnage |
| First place | [Density study](https://github.com/abhijitbetigeri/space-race-ground-segment/blob/industry/first-place-research/plan/first-place-research.md) | Needs far more units per assembly than we allow |

## Next proposal, not approved

A mine on a body with a published reserve above 1 Mt. Before any launch: the reserve, the flight against our tank, a qualified landing there and constant or known light. A second lunar site waits until the size of its deposit can be estimated.

## Rules for reports

State the tick, what was measured and what was simulated, the cost, the worst loss and one next test. Report failed and stale checks. Keep credentials, orders and raw inventories local. Spending needs a person's approval for that exact purpose.

## Run

```sh
python -m tools.swarm_review --directory data/industry
python -m pytest -q tests/test_{swarm_review,capacity_review,build_audit,recovery_audit,industry,rival_growth}.py
```

One local watcher refreshes the dashboard and runs the three offline checks every 120 s. Start it only if none is running:

```sh
.venv/bin/python -m tools.industry_watch --refresh --watch 120 --stream --rescan --swarm
```
