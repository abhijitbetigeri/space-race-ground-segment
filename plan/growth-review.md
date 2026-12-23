# Second-place operating review

## Controller boundary

The review branch enables one-use approval by default in Company._grow. A new pad, expansion, tanker or export proposal must pass the existing cash check and a scope and price check before qualification or commitment. Routine repair supply marked by the planner is exempt for silicon, structural parts and avionics. Existing commitments, maintenance and separate planner activity continue independently. No approval is included. The fake world exercises unrestricted operation separately.

The ledger records the proposal digest and estimate under approval_required. After explicit authorization only, the operator can set growth_approval with scope equal to the digest, max_usd equal to the approved commitment ceiling and expires equal to the last valid tick. The digest includes cargo, destination and hardware. It excludes display text, estimated cost and payback. The ledger consumes the digest and expiry before qualification, including on failure. The ceiling limits the proposed commitment. Actual receipts can differ. This is not an account-wide payment limit. A deployment would replace the independent controller and needs reconciliation against its latest code and ledger first.

## Mission evidence

At tick 126284 the planner reported deficits of 73.612 t oxygen and 29.105 t hydrogen. Three prepositioning flights and two later tankers consumed the original five slots. Counting only the latter understated usage. Two nominal loads fit by mass, but current depot margins require three before dry goods. Local limits can differ from deployed settings. Inspect fuel mix, fault clearance, inventory, receipts and window feasibility before any further commitment. No verified landing, measured grades or surface output was available at this observation.

## Replication and production

[36 offline cases](podium-manifest.json) compare expansion against a fixed starter with 3 t structural parts, 3 t silicon, 4.5 t avionics and a small factory. Reproduce with tools.podium_trials.manifest_trials using the cargo dictionary from the file. The dashboard rounds down to a simulated horizon after allowing 200 ticks for setup. This buffer is a modeling assumption. Recalculate for actual delays.

At 4,500 operating ticks, assumed 2% grade, 75% recovery and 500,000 t shared reserves, material credit adds $508M, $266M or $136M before mission costs for one build opportunity every one, two or four ticks. The fastest case exhausts modeled reserves. Its zero-credit gain is only $68M. At 0.4% grade the fastest case adds $271M with material credit. These are alternatives and cannot be summed. Use measured grade and appraisal when available. Preserve the existing orbital supply mix while neither yard demonstrates savings under stress.
