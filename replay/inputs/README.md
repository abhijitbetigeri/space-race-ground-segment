# Replay inputs

Hand-compiled records that exist nowhere else. Everything else for the replay comes from the recorded stream.

- `observations.csv`: debris and collision risk per orbit, sampled from the public catalog during the match.
- `market.csv`: energy and compute price and supply, sampled from the public macro endpoint.
- `decisions.csv`: what the operator did and what it cost, taken from action receipts.

Other sources
- `data/ground_segment.db`: the stream as recorded locally, ticks ~3,200 to 4,823 (one telemetry pulse per tick).
- Hugging Face dataset `abhijitbetigeri/space-race-ground-segment-live`: `data.json` was committed every 30 s from tick ~4,853 on; each commit holds tick, cash, score, station health and a revenue series. Its git history is the timeline for the second half.
- Same dataset, `records/world.jsonl`: debris, prices and standings sampled every 30 s from tick ~8,350 to the end of the match.
