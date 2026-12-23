# Asteroid industry simulator implementation plan

Saved 2026-12-22 before implementation. The deliverable is a local decision tool. No credentials, service changes, orders, network calls, stand runs or spending.

1. Inspect the in-progress mine model, transfer planner and operating rules. Keep existing work intact. Reuse their catalog, physics and policy decisions in a separate offline entry point.
2. Calculate one additional unit's bill of materials, trace intermediate production back to ore with coproduct credits, and report scarce inputs, energy, mass and replacement value. Distinguish resource consumption from cash and appraisal.
3. Connect a dated transfer to site production. Count waiting, transit, delivery capacity and cash commitments. Check reservation, launch and trial rules. Treat missing information as an explicit assumption or blocker.
4. Simulate startup, repairs, local expansion and limits through a configurable horizon. Report first copy, fleet size, inventories, costs, break-even and sensitivity to local appraisal. Keep travel and industrial assumptions visible.
5. Exercise feasible and blocked scenarios with offline regression tests. Save reproducible instructions and a worked example. Verify that modeled costs never reach a dispatcher.

Acceptance requires an auditable cost breakdown, an infeasible route that cannot grow, a successful local copy consuming material, and results that can be reproduced from disk. Predictions are scenarios, never permission to launch.
