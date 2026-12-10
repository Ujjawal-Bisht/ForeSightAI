# Software validation pilot

## Held-out review sentiment

The benchmark sampled 60 Software reviews per rating-derived sentiment class from PostgreSQL. It split the 180 reviews into 144 training and 36 test reviews with seed 42. K-Means was fit only on training embeddings of normalized review text. Each test review received the majority rating-derived sentiment of its nearest training cluster.

The majority-class baseline scored 33.3%. The highest holdout accuracy was 50.0% at k=11. The sample is class-balanced by design, so the result does not estimate accuracy at the original review prevalence.

| k | Training silhouette | Held-out accuracy | Held-out macro F1 |
|---:|---:|---:|---:|
| 3 | 0.0428 | 41.7% | 0.4080 |
| 4 | 0.0473 | 33.3% | 0.2971 |
| 5 | 0.0475 | 41.7% | 0.3607 |
| 6 | 0.0380 | 36.1% | 0.3309 |
| 7 | 0.0356 | 44.4% | 0.3862 |
| 8 | 0.0322 | 38.9% | 0.3259 |
| 9 | 0.0355 | 36.1% | 0.3324 |
| 10 | 0.0295 | 36.1% | 0.3348 |
| 11 | 0.0292 | 50.0% | 0.4944 |
| 12 | 0.0326 | 41.7% | 0.4365 |
| 13 | 0.0343 | 41.7% | 0.4109 |
| 14 | 0.0368 | 41.7% | 0.4038 |
| 15 | 0.0298 | 44.4% | 0.4096 |

## Historical reactions

Gemini 3.5 Flash-Lite ran the authorized k=3 pilot on 3 cases, with 20 reviews dated through 2020-03-31. All matched reviews predate the earliest case. Only the proposed change and cohort-derived signals enter the simulation. The observed reaction, product metadata, and sources remain in the evaluation record.

| Case | Observed | Initial | Revised | Coverage |
|---|---|---|---|---|
| Unity Engine (2023-09-12) [Source 1](https://discussions.unity.com/t/unity-plan-pricing-and-packaging-updates/927079), [Source 2](https://unity.com/blog/unity-is-canceling-the-runtime-fee) | negative | negative | negative | moderate |
| Windows 11 (2024-05-20) [Source 1](https://apnews.com/article/6ba8df3f22e9fca599d20f2d5770cd95), [Source 2](https://blogs.windows.com/windowsexperience/2024/06/07/update-on-the-recall-preview-feature-for-copilot-pcs/) | negative | negative | negative | none |
| Windows 11 (2026-05-15) [Source 1](https://blogs.windows.com/windows-insider/2026/05/15/improving-windows-quality-making-taskbar-and-start-more-personal/), [Source 2](https://www.windowscentral.com/microsoft/windows-11/users-react-to-windows-11-bringing-back-the-taskbar-legacy-features) | positive | positive | positive | low |

Initial agreement was 100.0% and revised agreement was 100.0%. The observed labels describe documented reactions from specific groups. The sample has three cases, and the language model may already know their outcomes. Use these scores as exploratory comparisons.

## Backend handoff

The managed PostgreSQL tables store historical cases, per-result case snapshots, and per-simulation results. The existing Django simulation command runs the same change analysis, evidence matching, reaction rounds, and recommendation code for a new case.

Stage 6 begins with the Django API. Keep the HTTP layer thin and delegate to the simulation service. The live historical comparison covers k=3. A larger historical panel and an authorized wider sweep are still needed to select a persona count on predictive performance.
