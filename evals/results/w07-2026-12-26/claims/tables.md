| Workers | Side | p50 ms | p95 ms | p99 ms | Lost UPDATEs for each claim | Runs/min, median (min-max) |
|---|---|---|---|---|---|---|
| 4 | before | 32.5 (32.4-32.6) | 55.6 (50.2-60.5) | 76.9 (72.0-90.7) | 0.71 | 3328.1 (2958.3-3352.1) |
| 4 | cas | 31.4 (30.7-32.0) | 49.0 (46.0-54.8) | 72.4 (70.6-72.9) | 0.54 | 3473.5 (3371.3-3515.9) |
| 4 | skip | 30.8 (30.2-31.8) | 37.0 (35.7-37.9) | 67.3 (65.6-72.2) | 0.0 | 3527.7 (3338.8-3571.1) |
| 16 | before | 46.4 (44.2-48.4) | 173.5 (168.4-175.8) | 227.3 (219.4-234.5) | 5.73 | 4757.8 (4713.8-4767.4) |
| 16 | cas | 45.9 (43.5-47.1) | 167.9 (165.4-173.8) | 214.8 (211.2-216.6) | 5.43 | 4998.5 (4875.6-5068.1) |
| 16 | skip | 30.8 (30.4-31.5) | 66.9 (65.3-68.6) | 95.9 (80.6-97.0) | 0.0 | 5528.9 (5421.2-5556.8) |
| 32 | before | 60.7 (53.4-66.9) | 272.8 (201.7-325.5) | 382.8 (303.3-411.9) | 11.12 | 3441.0 (2915.9-3639.0) |
| 32 | cas | 52.1 (50.1-53.2) | 202.5 (199.9-206.8) | 264.3 (246.8-286.8) | 10.85 | 4261.7 (4132.0-4339.1) |
| 32 | skip | 67.8 (65.6-68.9) | 132.0 (122.5-141.2) | 163.3 (141.8-171.2) | 0.0 | 4750.8 (4524.3-4915.0) |

{'side': 'idle-after', 'workers': 4, 'seconds': 30, 'commits_per_second_per_worker': 0.3, 'rollbacks_per_second_per_worker': 0.7}
{'side': 'idle-after', 'workers': 16, 'seconds': 30, 'commits_per_second_per_worker': 0.2, 'rollbacks_per_second_per_worker': 0.7}
{'side': 'idle-before', 'workers': 4, 'seconds': 30, 'commits_per_second_per_worker': 0.3, 'rollbacks_per_second_per_worker': 9.5}
{'side': 'idle-before', 'workers': 16, 'seconds': 30, 'commits_per_second_per_worker': 0.2, 'rollbacks_per_second_per_worker': 9.3}
flags: [] re-claims: 0 claims: 13500
