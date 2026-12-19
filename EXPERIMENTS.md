# MTTR experiment results

Generated UTC: 2026-12-19T09:18:42.356069+00:00
Trials per condition: 3

Workload: the in-process simulator's `database_failure` fault. The healer-on condition enables automatic approval and remediation. The healer-off condition uses manual recovery after 5s. Simulation step delay: 0.1s.

Command: `python scripts/measure_mttr.py --trials 3 --manual-recovery-seconds 5 --tick-seconds 0.1 --timeout-seconds 15`.

MTTR is elapsed wall-clock time from `detected_at_utc` to `recovered_at_utc`; action start is recorded separately. These results are simulated and are not Docker or production measurements.

| Condition | Trial | Detection UTC | Action start UTC | Recovery UTC | MTTR (s) |
|---|---:|---|---|---|---:|
| healer_on | 1 | 2026-12-19T09:18:18.404209+00:00 | 2026-12-19T09:18:18.408710+00:00 | 2026-12-19T09:18:18.929267+00:00 | 0.525 |
| healer_off | 1 | 2026-12-19T09:18:20.399667+00:00 | - | 2026-12-19T09:18:25.468310+00:00 | 5.069 |
| healer_on | 2 | 2026-12-19T09:18:26.881518+00:00 | 2026-12-19T09:18:26.885042+00:00 | 2026-12-19T09:18:27.403342+00:00 | 0.522 |
| healer_off | 2 | 2026-12-19T09:18:28.823565+00:00 | - | 2026-12-19T09:18:33.877963+00:00 | 5.054 |
| healer_on | 3 | 2026-12-19T09:18:35.362846+00:00 | 2026-12-19T09:18:35.365831+00:00 | 2026-12-19T09:18:35.874005+00:00 | 0.511 |
| healer_off | 3 | 2026-12-19T09:18:37.282606+00:00 | - | 2026-12-19T09:18:42.352472+00:00 | 5.070 |

## Mean MTTR

- `healer_on`: 0.519s (3/3 recovered)
- `healer_off`: 5.064s (3/3 recovered)
