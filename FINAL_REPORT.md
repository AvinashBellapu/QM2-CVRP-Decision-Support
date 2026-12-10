# CVRP Decision-Support App — Final Report

## Benchmark

These are observed runs of the app's engine using seed 42 and a 30-second optimization budget. Returned routes were checked with the independent validator. The supplied project requirements contain no numeric best-known costs; instance-specific published values are prohibited, so best-known costs and gaps are unavailable.

| Instance | Distance | Best-known | Gap | Vehicles | Elapsed | Feasible |
|---|---:|---:|---:|---:|---:|---|
| Instance 1 | 68,187 | Unavailable | Unavailable | 29 | 30.002 s | Yes |
| Instance 2 | 21,266 | Unavailable | Unavailable | 19 | 30.002 s | Yes |
| Instance 3 | 68,046 | Unavailable | Unavailable | 63 | 30.003 s | Yes |

## What was run

- `python3 -m unittest discover -s tests -v`: 5 tests passed. This includes the existing engine tests, invalid CSV error handling, and a no-change scenario comparison against the same baseline Clarke–Wright result.
- `python3 -m py_compile app.py`: passed.
- Full 30-second ILS runs on all three supplied instances; each final route set passed `validate_solution`.
- Timed the pure Clarke–Wright savings/replay helper on the three input sizes: Instance 1, 0.064 s; Instance 2, 0.070 s; Instance 3, 0.075 s. Replay final states were feasible. This checks the measured helper, not end-to-end browser interaction latency.
- Confirmed the UI dependencies are unavailable in this environment (`streamlit`, `pandas`, and `plotly` imports failed). Therefore the Streamlit app, visual interactions, scenario controls, sensitivity charts, and goal-seek flow were not run in a browser here.

## Features and limitations

- The How it works tab shows the savings equation, top savings candidates, and an accepted-merge replay slider; it also defines the displayed metrics.
- Scenario, sensitivity, and goal-seek runs are button-gated. Sensitivity uses eight one-factor ±10%/±20% cases with a 0.2-second search per case. Goal seek scans increasing integer capacity candidates for up to 2.5 seconds.
- Goal-seek impossibility is claimed only when the target violates the demand/capacity vehicle lower bound or the geometric MST distance lower bound. Otherwise it reports that search did not find a qualifying candidate.
- The convergence chart shows best-so-far points returned by the engine after search completes; it does not update live during the synchronous solve.
- The app hasn't been browser-tested in this environment because its UI dependencies are not installed. The 3-second interaction target is verified only for the savings/replay helper timings above, not for all Streamlit reruns.
- Benchmark search returned one best-so-far point per run in the observed runs. No numerical reference objective was available, and no route optimality claim is made.
