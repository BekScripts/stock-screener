---
type: reference
title: Completed experiments
---

# Completed experiments

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

Measured runs, kept because they are the evidence behind decisions above.

### R1.7 prospective H2 shadow runner activated and armed — 2026-09-25

- `prospective activate` then `prospective arm`, each verifying the R1.6
  candidate `a7ace1d1…`, protocol `60c17136…`, prospective contract `bcade412…`
  and completion marker `ba028a9f…` by digest before changing any state.
- **Ordering used (R1.6 §78 two-stage):** implementation → targeted tests →
  `make check` → **one tracked-code commit** → post-commit gate → clean tree →
  activation bound to that exact commit → arming → control mirror → no tracked
  file changed afterwards, and the commit was not amended.
- **`NYSE_SESSION_CALENDAR_V1` validated against the record**: replayed over the
  frozen benchmark sessions it reproduces **1,531** sessions from 2020-07-27 to
  2026-08-28 with 0 additions and 0 drops. `bind_runner` refuses on any
  disagreement. Good Friday is computed, Juneteenth applies from 2022, and a
  Saturday New Year's Day is correctly not observed.
- **No order capability.** `order_capability_reachable` parses each module and
  inspects imported names, attribute accesses and call targets; it returns empty
  for the runner and detects a real `submit_order` / `TradingClient` path in a
  fixture. No `force` parameter exists; no broker credential is read.
- **Activation**: one immutable record, instant from the runtime clock, bound to
  a full commit. A supplied timestamp, a non-commit reference and a dirty tree
  are each refused. A restart re-reads the stored record rather than minting a
  new one — idempotency keys on the binding (commit, candidate, protocol,
  contract, semantic fingerprint), not on the clock. `observations_at_activation:
  0`.
- **Arming and derivation**: the first eligible decision is the first quarter-end
  strictly after activation for which the runner was armed by the close of the
  preceding session. Derived at arming, `derived_automatically: true`,
  `manually_supplied: false`, and recorded with its preceding session, required
  cutoff and comparison result. Arming exactly at the cutoff passes; one minute
  later skips the quarter to the next.
- **Semantic fingerprint** over 13 modules spanning the universe, features,
  score inputs, ranking, selection, target count, identity, execution reference
  and accounting. A moved fingerprint halts confirmatory capture as
  `SEMANTIC_RESEARCH_CHANGE`; a missing module is an error rather than a skip.
- **Packet discipline implemented and tested**: decision packets reject every
  outcome field at construction; execution packets link by digest and never
  modify a decision; corrections change neither and a material one yields
  `PROSPECTIVE_TEST_INVALIDATED_BY_DEFECT`; `finalise` accepts an identical retry
  and raises `PacketConflictError` on different bytes under the same key.
- **Paired construction**: `paired_targets` takes one ranked cross-section and
  returns both target sets, so separate fetching is impossible.
  `ordinary_target_count(746) == 74` and `(1010) == 101`, matching R1.2 exactly;
  with no incumbents the two sets are equal, which is the initial-formation
  invariant.
- **Status is sealed**: criteria `SEALED_UNTIL_WINDOW_COMPLETE`, P1–P4 each
  `NOT_YET_EVALUATED`, verdict `PENDING`, performance
  `NOT_EVALUATED_FOR_RESEARCH_DECISION`, no turnover reading exposed, and the
  command fetches nothing to display.
- **Recovery proven**: after a simulated restart the runner recovers activation,
  arming, the derived first decision, the observation count, the transition count
  and protocol health from durable state alone, creating no duplicate records —
  the ledger shows exactly one `PROTOCOL_ACTIVATED` and one `RUNNER_ARMED`.
- **State separation**: runtime state lives under `.evidence/prospective/h2_v1/`
  and is mirrored to `control/PROSPECTIVE_SHADOW_STREAM_V1/`, never under
  `research/r1_*`. The frozen R1.6 record re-hashes unchanged after activation.
- **0 observations, 0 transitions, 0 decision packets, 0 broker connections, 0
  orders.** This is the successful end state.

### R1.6 H2 candidate frozen and prospective protocol defined — 2026-09-25

- `backtest freeze-h2-candidate --runs 2 --mirror` with `--expect-contract-sha`
  `f7efb001…` and `--expect-database-sha` `20a77d24…`. **8 binding checks**: the
  contract, the H2 record `56f2e51f…`, the R1.5 specification `6d266448…`, its
  evaluation `4d006e50…` and completion marker `9fb0f28b…`, plus R1.5's outcome
  being SUPPORTED, exploratory, and claiming no confirmation.
- **0 observations, 0 decision packets, 0 data requests, 0 broker connections,
  0 orders.** `capability_reachable` scans the package for `simulate`,
  `PriceBook`, `performance`, `httpx`, `requests`, `alpaca`, `broker`,
  `create_engine` and the rest, and returned empty.
- **Candidate `H2_MEMBERSHIP_STABILITY_CANDIDATE_V1`** carrying all four state
  words: `FROZEN_CANDIDATE`, `PROSPECTIVE_CONFIRMATION_PENDING`,
  `NOT_PRODUCTION`, `NO_LIVE_CAPITAL`. Bound to the H2 record, the R1.5
  specification, evaluation and marker, `BACKTEST_DATA_CONTRACT_V1`,
  `COMPOUNDER_V1_2`, `CLOSE_SIGNAL_NEXT_SESSION_OPEN`, `TERMINAL_LEG_POLICY_V1`
  and `SIMPLE_10BPS_PER_SIDE_V1`.
- **Frozen on the mechanism, explicitly not on performance.** The record states
  the reason (C1–C4 met under a rule fixed before execution) and the
  non-reason (+1.35 pp over 17 rebalances on one path, Sharpe marginally lower,
  noise) in the same block, with `performance_entered_the_verdict: false`.
- **Historical development CLOSED**: parameter search `CLOSED`; additional
  retention widths, frequencies, weighting rules and holding-period rules all
  `PROHIBITED`; `historical_clean_holdout` `NONE`. Twelve prohibited
  modifications enumerated under this candidate id.
- **Protocol `H2_PROSPECTIVE_SHADOW_PROTOCOL_V1`**, frozen and inactive. A
  mechanism confirmation study, not an alpha one. Window: 5 decisions, 4
  transitions, with `stop_early_on_success`, `extend_on_unfavourable_result`,
  `choose_best_four_afterwards`, `drop_an_unfavourable_transition` and
  `replace_an_outage_transition_retrospectively` all false.
- **P1 and P2 are paired and directional** against the comparator run on the
  same prospective cross-sections; `historical_magnitude_required: false` on
  both, and the historical figures are carried under
  `historical_values_are_references_only` with
  `any_of_these_is_a_prospective_threshold: false`. The 28.23% reduction and the
  legacy 1.95× are references, never thresholds. P3 preserves exposure; **P4
  makes protocol integrity a pass condition** by counting retrospective packet
  replacement as a violation. Aggregate `P1 AND P2 AND P3 AND P4`, no weighting,
  no majority, no partial label.
- **No early verdict is representable**: `interpret_prospective` returns
  `PENDING` with every criterion `PENDING` until four transitions are in, and
  `evaluate_prospective` takes no performance argument.
- **First eligible decision is a rule**: `NOT_YET_ASSIGNED`, `hardcoded_date:
  null`, derived at activation from the benchmark calendar and the requirement
  that the runner be armed by the preceding session's close. A missed quarter is
  skipped; a reconstruction carries `RETROSPECTIVE` and
  `NOT_PROSPECTIVE_CONFIRMATION` and never enters the criteria.
- **`PROSPECTIVE_SHADOW_CONTRACT_V1`** bridges the frozen semantics to a live
  stream explicitly — decision-time availability at 16:00 America/New_York with
  the direction-of-error asymmetry named, identity key, feature timestamps,
  designated price source, `UNPRICED` with no substitution, corporate actions,
  terminal treatment, `POST_DECISION_CORRECTION` never rewriting a frozen
  packet, and storage in `PROSPECTIVE_SHADOW_STREAM_V1` which must not write
  into `PIT_RESEARCH_DATASET_V2`.
- **Three schemas written before any decision exists.** The decision packet is
  `additionalProperties: false` with no outcome field — a packet carrying a
  forward return fails its own schema — and immutability is by key and digest.
  The ledger classifies each decision's code change and caps completed
  transitions at 4. The evaluation schema pins
  `performance_entered_verdict: false` as a constant.
- **Promotion ladder frozen**: `FROZEN_H2_CANDIDATE` (current) →
  `PROSPECTIVE_SHADOW` (R1.7) → `BROKER_PAPER`, `SUPERVISED_SMALL_LIVE`,
  `CONSTRAINED_AUTONOMOUS`, the last three `NOT AUTHORISED`. Shadow, paper and
  live are distinguished in the record so none is mistaken for another.
- **Determinism**: 8 semantic fingerprints identical across two runs; 10 files
  mirrored to `control/PIT_RESEARCH_DATASET_V2/research/r1-6/` and each read
  back and verified. Digests: `h2_candidate_freeze.json` `a7ace1d1…`,
  `h2_prospective_protocol_v1.json` `60c17136…`, `r1_6_complete.json`
  `ba028a9f…`.

### R1.5 preregistered H2 experiment executed — 2026-09-25

- `backtest run-h2 --runs 2 --mirror` with all four `--expect-*` digests:
  database `20a77d24…`, contract `f7efb001…`, H2 record `56f2e51f…`, R1.5 spec
  `6d266448…`. **38 binding checks** — the whole R1.0/R1.2 record re-derived,
  R1.3 unchanged, then `verify_h2` on the preregistration itself. The
  comparator's stored turnover was matched to 1e-12 so the experiment could not
  be measured against a rebuilt variant.
- **One variant, one run.** `r1_5_execution_state.json` was written before the
  run began; a second invocation is refused by digest and timestamp. The
  preregistered `r1_5_experiment_spec.json` still hashes to `6d266448…` — it was
  not rewritten to carry a result.
- **Order enforced structurally.** Bind → decisions → memberships frozen to disk
  → simulate → accounting → turnover → **mechanism verdict written** →
  performance. `evaluate` has no parameter a return could arrive in, and a test
  asserts its signature.
- **Shared with the comparator by construction**: the calendar, the executable
  cross-sections, the scores and the target counts are R1.2's own. The first
  selection reproduced R1.2's 74 names exactly, and all 17 target counts matched
  its selection ledger.
- **C1 MET** — annual turnover **1.6177403954997098×** against a threshold of
  2.253982668222645×, a 28.2% reduction. **C2 MET** — entry/exit churn turnover
  **1.411598539883737×** against 2.11411510465003×. **C3 MET** — target counts
  identical at all 17 decisions, 0 intentional cash quarters, no
  hysteresis-caused exposure reduction. **C4 MET** — 0 accounting, 0 identity, 0
  leakage, 0 same-close violations. **Aggregate `C1 AND C2 AND C3 AND C4` →
  SUPPORTED.**
- **Decomposition reconciles exactly**: entry 0.796895, exit 0.614704, resizing
  0.206142; unexplained turnover **0.0**, shares summing to 1.0 within 1e-12.
  Per-rebalance turnover mean 0.404435, median 0.397570, max 0.500000.
- **Attribution of the 0.636242× reduction**: entry −0.344063, exit −0.363271,
  resizing **+0.071092**. Resizing rose — holding names longer leaves more weight
  drift to correct — and the sign is reported rather than suppressed; residual
  0.0.
- **Membership moved as the hypothesis said it should**: retention 45.77% →
  **64.40%** (+18.63 pp), holding duration mean 1.73 → **2.48** quarters (median
  2, p90 5, max 17), re-entry 35.35% → **23.57%** of episodes (109 identities,
  128 events). 543 entrants, 442 exits (82 forced by the contract, 360 out of
  band, 0 over capacity), 240 band retentions. Mean Jaccard against the ordinary
  set **0.707**.
- **Displacement measured, not assumed**: 240 pairs, mean rank difference 48.05
  positions (median 46), mean score difference 3.2174 points.
  `pairing_used_forward_labels: false`.
- **Performance, computed afterwards and deciding nothing**: gross +127.90%
  (CAGR 22.52%, vol 23.59%, Sharpe 0.9793, Sortino 0.9454, max drawdown
  −23.64%, Calmar 0.9527) against the comparator's +126.55% / 22.34% / 0.9810 /
  −24.16%, and SPY's +67.63%. Benchmark-relative **+60.3 pp**; net at 10 bps
  +125.07% with a 2.83 pp drag; break-even **222.57 bps per side** (comparator
  156.9). Profit $127,135.34, reconciliation residual −1.7e−10.
- **Signal diagnostics, descriptive only**: selected-set forward return 2.45% vs
  a 1.60% cross-section mean at 20 sessions (+0.85 pp), 5.78% vs 2.88% at 60
  (+2.91 pp), 13.05% vs 6.21% at 120 (+6.84 pp). Average selected score 66.53;
  selected rank percentile mean 0.0596, median 0.0492, p90 0.1334, max 0.1989 —
  inside two selection widths by construction.
- **Legacy blocks, `DESCRIPTIVE_ONLY_FOR_H2`**: `LEGACY_DEV_BLOCK` +28.39% vs
  +19.16% (+9.2 pp); `LEGACY_VAL_BLOCK` +0.89% vs +8.27% (**−7.4 pp**);
  `LEGACY_HOLDOUT_BLOCK` +75.94% vs +29.94% (+46.0 pp), additionally
  `CONTAMINATED_FOR_H2_CONFIRMATION`.
- **Determinism**: 13 semantic fingerprints identical across two runs; 9 files
  mirrored to `control/PIT_RESEARCH_DATASET_V2/research/r1-5/` and each read back
  and verified. Run manifest schema-valid, `production_status: NOT_PRODUCTION`.
  Digests: `r1_5_complete.json` `9fb0f28b…`, `r1_5_h2_evaluation.json`
  `4d006e50…`, `r1_5_summary.json` `0a169a93…`.
- **Confirms nothing.** Every artifact carries `EXPLORATORY_HISTORICAL_TEST` and
  `independent_confirmation: NOT_PROVIDED_BY_R1_5`; 0 clean-holdout evaluations,
  0 historical confirmation claims, 0 alternative widths, 0 alternative
  frequencies, 0 sweeps.

### R1.4 H2 membership-stability hypothesis preregistered — 2026-09-25

- `backtest preregister-h2 --runs 2 --mirror` with `--expect-contract-sha`
  `f7efb001…` and `--expect-database-sha` `20a77d24…`. **14 binding checks**
  passed, including a re-read of every R1.3 measurement H2 rests on: quarterly
  annual turnover 2.253982668222645×, membership floor 2.1242318895×, quarterly
  retention 45.7707%, monthly three-month survival 45.9757%, ranking-churn share
  93.7946%, resizing share 5.9780%, 0 implementation and 0 accounting defects.
  Drift in any of them refuses the phase.
- **0 strategies simulated, 0 return calculations, 0 turnover calculations.**
  `simulation_reachable` scans the package's imports for `simulate`,
  `PriceBook`, `Rebalance`, `performance`, `benchmark_path`, `run_experiment`,
  `run_r1_0` and `load_labels`, and returned empty. `research_ledger.jsonl`
  records `HYPOTHESIS_PREREGISTRATION`, 0 variants tried, 0 sweeps, 0 holdout
  evaluations, `turnover_calculated: false`.
- **One hypothesis, one rule.** `H2_MEMBERSHIP_STABILITY` /
  `ONE_DECILE_HYSTERESIS_V1`: entry at the ordinary top-decile target count,
  retention while rank position is inside twice that count, target size taken
  from R1.2 and never recomputed, equal weight, next-session open, calendar
  quarter ends. The first rebalance has no incumbents and is therefore exactly
  R1.2's selection. Forced exits — ineligibility, missing score, failed
  tradability, missing execution eligibility, terminal state — override the band.
- **Both numbers are structural, not selected.** The band is two selection
  widths expressed in names, which equals the top 20% by construction while
  inheriting the entry rule's rounding rather than adding a second one. No
  alternative width was evaluated, and `PROHIBITED_VARIATIONS` names twelve
  variations a later phase may not make while calling itself H2.
- **Four frozen criteria** measured against the comparator
  `COMPOUNDER_QUARTERLY_TOP_DECILE_V1`: C1 annual turnover < 2.253982668222645×;
  C2 annualised entry/exit churn turnover < 2.11411510465003× (absolute, not a
  share); C3 same target-count rule, 0 intentional cash quarters, no
  hysteresis-caused exposure loss; C4 zero accounting, identity, leakage and
  same-close violations. **Aggregate rule `C1 AND C2 AND C3 AND C4`, stated
  before execution** — the one deliberate difference from H1, which stated none.
- **1.95× is not an H2 criterion.** Carried as
  `LEGACY_H1_TURNOVER_REFERENCE`, a continuity reading only, on R1.3's finding
  that it is an empirical anchor times an undeclared one half. Not moved. The
  binder refuses a specification that promotes it or changes its value.
- **Contamination recorded, not worked around.** The frozen dataset is
  `HYPOTHESIS_GENERATION_DATA_FOR_H2`; all three blocks were exposed; a later
  historical run must be classified `EXPLORATORY_HISTORICAL_TEST` and may not be
  called independent, clean-holdout, out-of-sample or prospective confirmation;
  `clean_h2_holdout_remains` false; `holdout_reset` false;
  `CONFIRMATION_REQUIRED_AFTER_EXPLORATORY_TEST` true; prospective duration
  `null`, because no research policy defines one.
- **The record carries the evidence against itself**: only 34.2% of membership
  changes move a name under ten rank-percentile points while 37.6% move it over
  twenty, so a band may catch less churn than its motivation suggests; 13.0% of
  exits and 24.4% of entries are availability changes no retention band can
  prevent; and retaining a name the ordinary rule would sell means not holding a
  higher-ranked one, at an unmeasured cost.
- **`verify_h2` is the gate R1.5 must pass**, written now rather than later. It
  refuses a moved record or specification, a specification bound to a different
  record, one already executed or permitting more than one run, more than one
  value in any of eight singular fields, any sweep or optimisation, a stored or
  executor rule that drifted, changed criteria or aggregate rule, a promoted or
  moved 1.95×, a wrong comparator, and any claim of a clean holdout or a
  relabelled subperiod. No `--force`.
- **Determinism**: 7 semantic fingerprints identical across two runs; 5 files
  mirrored to `control/PIT_RESEARCH_DATASET_V2/research/r1-4/` and each read back
  and verified. Digests: `h2_membership_stability.json` `56f2e51f…`,
  `r1_5_experiment_spec.json` `6d266448…`, `r1_4_complete.json` `66629f3f…`.
- **No H2 performance is recorded anywhere, because none exists.**

### R1.3 failed turnover premise explained — 2026-09-25

- `backtest review-turnover --runs 2 --mirror` with `--expect-contract-sha`
  `f7efb001…` and `--expect-database-sha` `20a77d24…`. **27 binding checks**
  passed: the contract, every R1.0 ledger fingerprint, all 14 R1.2 artifact
  fingerprints, the H1 record `a64268ef…`, the R1.2 specification `1b30916d…`,
  and R1.2's interpretation being `PARTIALLY_SUPPORTED_BY_R1_2` with C3 the only
  unmet criterion. Both databases byte-identical before and after.
- **0 strategies simulated.** `simulation_reachable` scans the forensic
  package's own imports and returned empty; a non-empty result ends the command.
  `research_ledger.jsonl` records `FORENSIC_ANALYSIS`, 0 variants tried, 0
  sweeps, 0 new frequency or selection variants, 0 new holdout evaluations.
- **Turnover reproduced from the ledgers alone**, bit for bit: quarterly
  2.253982668222645× against the stored 2.253982668222645×, discrepancy exactly
  0.0. The monthly C3 anchor reproduced at 3.895762988882577× against
  3.8957629888825784×, differing in the last representable place. Pre-trade NAV
  was recovered as `market_value / actual_weight`, which under the gross cost
  model equals the pre-trade figure.
- **Decomposition closes exactly**: entrants 50.5046%, exits 43.2901%, resizing
  5.9780%, terminal 0.2274% — shares summing to 1.0 within 1e-12, ranking churn
  93.7946%, residual 0.0 on 2,471,817.294027481 of rebalance notional and 0.0 on
  5,632.624902353189 of terminal notional. 0 accounting violations, 0 unpriced
  selections, 0 quarters in cash.
- **Frequency decomposition.** Monthly matched 49 rebalances at 0.31368215
  per-event (3.7642× nominal); quarterly 17 at 0.56349567 (2.2540×). Ratio
  **1.7964**; the counterfactual holding per-event turnover at the monthly level
  gives **1.2547×**, so **39.8%** of the frequency benefit was given back.
  Required reduction to reach 1.95×: 0.303983× absolute, 13.49% relative.
- **Lower bound — the decisive measurement.** Removing every resizing trade
  while holding the executed selections fixed leaves **2.1242×**, above the
  ceiling by 0.1742×. `could_same_selections_satisfy_threshold: false`, so C3
  was unreachable by frequency and weighting mechanics alone →
  **`H1_MECHANISTICALLY_FALSIFIED`**, mechanism
  `M2_REBALANCE_FREQUENCY_REDUCTION_OFFSET_BY_MEMBERSHIP_DRIFT`.
- **Retention.** Quarter-to-quarter 45.77% (median 46.48%, min 38.55%, max
  58.90%) against the monthly survival curve's 71.46% / 56.41% / **45.98%** at
  one, two and three months — the same quantity over the same elapsed time,
  agreeing to 0.2 pp, and already recorded in H1's premise B. Interpolated
  membership half-life **2.61 months**, slower than the 2.06 a geometric decay
  from the first step would give, so a persistent core sits inside a churning
  fringe.
- **Membership change by cause.** Exits (677): ranking 87.00%, tradability
  6.20%, score readiness 3.40%, not in universe 3.10%, feature freshness 0.30%.
  Entries (704): ranking 75.57%, tradability 16.19%, score readiness 4.12%, not
  in universe 3.98%, feature freshness 0.14%.
- **Churn is not boundary noise.** Rank moves: under 5 points 14.38%, 5–10
  19.84%, 10–20 28.20%, over 20 **37.58%**; median move 0.1488, mean 0.2076.
  Entrants' prior band: top 5% 5.87%, 5–10% 4.17%, 10–15% 23.03%, 15–20% 17.31%,
  beyond 20% **49.61%**. Exits' current band: beyond 20% **57.50%**.
- **Rank and score persistence**, measured on R1.0's monthly cross-sections.
  All-scored Spearman 0.9066 / 0.8129 / 0.7323 at one, two and three months
  (≈1,397 identities per pair); executable-only 0.9089280237618296 / 0.8182 /
  0.7366 (≈719 per pair), the first of which reproduces R1.1's recorded
  month-to-month correlation exactly. Mean absolute score change 2.73 / 4.55 /
  5.90 points on the executable population, p90 6.72 / 10.73 / 13.10.
- **Holding duration**, 778 episodes over 503 identities: mean 1.7314 quarters,
  median 1, p75 2, p90 4, maximum 14; 504 single-quarter episodes. Re-entry: 202
  identities, 275 events, 35.35% of all episodes, median 2 quarters outside.
- **Turnover spread, not concentrated.** Largest rebalance 10.03% of traded
  notional (2026-04-01), top 3 26.89%, top 5 41.89% against an even share of
  5.88%. By block: DEV 2.1769×, VAL 2.2601×, HOLDOUT 2.3724×. By year: 2022
  1.8809× (partial), 2023 2.3545×, 2024 2.2140×, 2025 2.4540×, 2026 2.2924×
  (partial). Dispersion-versus-turnover Spearman −0.4363 across 17 observations.
- **Threshold provenance.** C3's 1.95× is a product of two parts of different
  kinds: an empirical anchor (3.90×, R1.0's full-window monthly turnover, but
  measured after R1.0 had read its holdout, so not pre-holdout) times an
  arbitrary round reduction factor (one half, with no derivation anywhere in the
  record — no cost model connects it to premise D's 77.9 bps). Classified
  `OTHER`, and not altered.
- **Two reporting notes, recorded not fixed.** R1.2's comparator field
  `rebalances_in_window` reads 50 where 49 is correct, because it counts distinct
  month labels and a terminal settlement carries an empty label; it feeds no
  criterion and no turnover figure (`COSMETIC_METADATA`). And the frozen record
  annualises turnover two ways — nominal frequency for the quarterly figure and
  C3's anchor, elapsed years for the matched comparator — which is why that
  comparator reads 3.7949× where nominal gives 3.7642× for the same window. C3's
  verdict is invariant, and the convention used understates quarterly turnover
  (17 rebalances over 4.056 years is 4.19 a year, not 4.00).
- **Determinism**: 11 semantic fingerprints identical across two runs; 11 files
  mirrored to `control/PIT_RESEARCH_DATASET_V2/research/r1-3/` and each read
  back and verified. Digests: `r1_3_complete.json` `89e085c1…`,
  `r1_3_summary.json` `467ab0c4…`, `r1_3_h1_forensic_evaluation.json`
  `77c8c993…`, `r1_3_turnover_lower_bound.json` `9dac937d…`.
- **Holdout untouched.** Still `CONTAMINATED_FOR_H1_CONFIRMATION`, not upgraded,
  0 new holdout strategy evaluations. No aggregate rule invented: R1.2's
  four-of-five remains `PARTIALLY_SUPPORTED_BY_R1_2`. Next: **R1.4 — define the
  next preregistered hypothesis**, dimension
  `MEMBERSHIP_STABILITY_OF_THE_SELECTED_SET`, numeric rule **none chosen**.

### R1.2 preregistered quarterly experiment executed — 2026-09-24

- `backtest run-quarterly --database stage9k.db --runs 2 --mirror` with all
  eight `--expect-*` digests: database `20a77d24…`, contract `f7efb001…`,
  experiment spec `1b30916d…`, hypothesis `a64268ef…`, R1.1 marker `fb1dc4df…`,
  R1.0 marker `544555c6…`, split `b58283be…`, preregistration `8a19f0fd…`. All
  13 frozen rules matched the executor; 18 R1.0 fingerprints re-derived
  underneath. Two runs, **15 fingerprints identical**, 9 files mirrored under
  `control/PIT_RESEARCH_DATASET_V2/research/r1-2/`, both databases unchanged,
  run manifest schema-valid, zero accounting violations, profit reconciled to
  −7.3e−11.
- 17 quarter ends 2022-03-31 … 2026-03-31 (8 development, 4 validation, 5
  observed-holdout); valuation window 2022-04-01 … 2026-04-30, 1,023 sessions;
  56,562 universe rows sliced from R1.0, 13,533 executable (23.9%), 1,347
  positions selected over 17 rebalances across 503 identities, 22 of them
  historical. No quarter held cash; no selected name went unpriced.
- **Quarterly gross:** +126.5% total, CAGR 22.3%, volatility 23.3%, Sharpe
  0.98, Sortino 0.95, max drawdown −24.2%, Calmar 0.93, average holdings 78.2,
  cash utilisation 99.9%, annual turnover 2.254×. Under
  `SIMPLE_10BPS_PER_SIDE_V1`: +122.7%, a cost drag of 3.9 pp.
- **SPY over the same sessions:** +67.6%, CAGR 13.6%, Sharpe 0.83, max drawdown
  −21.3%. Benchmark-relative +58.9 pp.
- **Matched monthly comparator** (R1.0's frozen ledger sliced to those
  sessions, 50 rebalances): +103.5%, CAGR 19.1%, Sharpe 0.88, max drawdown
  −25.9%, annual turnover 3.795×, net-10bps +97.5%. **Quarterly minus monthly:**
  total +23.1 pp, CAGR +3.2 pp, Sharpe +0.10, max drawdown +1.7 pp (shallower),
  turnover −1.54×, cost drag −2.1 pp, holdings +1.1.
- **Blocks** (quarterly / SPY / relative): development +28.9% / +19.2% / +9.8 pp
  over 8 rebalances; validation +1.0% / +8.3% / **−7.3 pp** over 4;
  observed-holdout +74.1% / +29.9% / +44.1 pp over 5 — the last labelled
  `CONTAMINATED_FOR_H1_CONFIRMATION`.
- **Years** (quarterly / SPY): 2022 partial −9.3% / −14.5%; 2023 +22.9% /
  +26.2%; 2024 +26.3% / +24.9%; 2025 +40.6% / +17.7%; 2026 partial +14.5% /
  +5.7%.
- **Quarter-end signal** (D10−D1 / D10−cross-section mean / rank IC / decile
  association): 20 sessions −0.10 pp / +0.45 pp / +0.020 / +0.27; **60 sessions
  (primary) +2.02 pp (t 1.28) / +2.55 pp / +0.036 / +0.479**; 120 sessions
  +6.43 pp (t 3.72) / +6.14 pp / +0.067 / +0.721. The profile is `U_SHAPED` at
  every horizon, and the 120-session window overlaps adjacent quarters.
- **Turnover decomposition:** 93.8% ranking churn (entrants 50.5%, exits
  43.3%), resizing 6.0%, terminal 0.2%. Quarter-to-quarter retention 45.8%;
  mean holding duration 1.73 quarters, maximum 14.
- **Concentration:** largest contributor 4.9%, top 5 21.2%, top 10 34.3%, top 25
  61.3%, top 50 90.4%. Per-side cost break-even **156.9 bps** against the
  monthly 77.9 bps.
- **Path:** worst relative drawdown −13.9% on 2023-11-09; 706 sessions below a
  prior relative peak; 315 of 771 rolling twelve-month windows behind SPY.
- **H1 criteria:** C1 met (+0.0202 > 0); C2 met (+0.479 > 0); **C3 not met
  (2.254× against the ≤1.95× threshold)**; C4 met (2 of 3 blocks positive, at
  the threshold); C5 met (21.2% < 50%). Outcome
  `PARTIALLY_SUPPORTED_BY_R1_2`. The specification states no aggregate rule and
  none was invented.
- Current-classification limitation on the quarterly sample: 99.0% of
  executable observations, 98.4% of selections, 98.3% of portfolio weight.
  Three terminal legs settled, none unknown.

### R1.1 Compounder baseline signal interpreted, one experiment specified — 2026-09-24

- `backtest review-signal --database stage9k.db --runs 2 --mirror` with all
  five `--expect-*` digests: the database re-hashed to `20a77d24…`, the
  contract to `f7efb001…`, the R1.0 completion marker to `544555c6…`, the split
  to `b58283be…` and the preregistration to `8a19f0fd…`; **18 R1.0 fingerprints
  re-derived and matched** before any statistic was computed. Two runs, 13
  fingerprints identical, 13 files mirrored under
  `control/PIT_RESEARCH_DATASET_V2/research/r1-1/`, both databases unchanged.
  No strategy executed.
- Recomputing R1.0's own diagnostics reproduced them exactly — overall mean
  monthly rank IC +0.02515 against R1.0's recorded +0.0251 — which is the
  cross-check that the review reads the same record.
- **Signal by split** (D10−D1 / D10−cross-section mean / rank IC): development
  +0.87 / +0.61 / +0.026 pp; validation +1.56 / +1.06 / +0.042; **R1.0 holdout
  +0.06 / +0.55 / +0.011**. The holdout's decile profile is `U_SHAPED` — D1
  +1.65%, a trough of +0.28% at D6, D10 +1.72% — which is why the long-short
  contrast collapses there while the long-only measure does not.
- **By year** (D10−D1 / rank IC / positive-IC months): 2022 +1.27 pp / +0.006 /
  7 of 12; 2023 +0.66 / +0.046 / 7 of 12; 2024 +1.62 / +0.042 / 10 of 12; 2025
  +0.38 / +0.015 / 7 of 12; **2026 (3 months) −1.47 pp / −0.006 / 1 of 3**.
- **By horizon**, both measures and the IC rise monotonically: rank IC +0.017
  (1 session), +0.023 (5), +0.025 (20), +0.037 (60), +0.063 (120); D10−D1
  +0.11, +0.08, +0.84, +2.65, +5.75 pp. The 60- and 120-session windows overlap
  about two and five later monthly decisions and are flagged as non-independent
  wherever they are quoted.
- **Robustness.** Leave-one-month-out: both headline means stay positive in all
  51 removals (D10−D1 ranges +0.71 to +1.02 pp; IC +0.021 to +0.030).
  Leave-one-year-out: positive in all 5 removals (+0.60 to +0.98 pp).
- **Persistence.** Month-to-month rank correlation 0.909; top-decile retention
  71.5% at one month and 46.0% at three.
- **Concentration.** Profit $120,671.94, attributed identity by identity with a
  reconciliation residual of −2.8e−10. Largest contributor 5.6%; top 5 20.4%;
  top 10 30.8%; top 25 56.5%; top 50 86.4% (of 578 identities, 307 winners).
  Best month 18.4% of profit, best three 44.1%, best five 66.5%.
- **Turnover** is 88.7% ranking churn — 47.0% entrants, 41.7% exits, 11.1%
  resizing, 0.1% terminal — which is the fact that makes a lower-frequency
  experiment worth running.
- **Cost.** Realised traded notional over NAV sums to 33.16 (7.85× a year). The
  analytic model reproduces the one level R1.0 ran to within 0.3 pp on a +110%
  return, and gives a per-side break-even against SPY of **77.9 bps**. Spread,
  impact, capacity and latency are not in that number.
- **Path.** The strategy never closed below its starting relative level, but
  spent 736 sessions below a prior relative peak; worst relative drawdown
  −13.5% on 2025-03-10; 310 of 813 rolling twelve-month windows behind SPY.
- **Population.** 164,193 universe observations → 39,001 executable (23.8%).
  By class: COMPANY 24.5% reach executable, HISTORICAL **5.9%** — the attrition
  is at score-readiness (25.8% vs 46.4%) and tradability, not at universe
  construction. Historical identities are 12 of 578 contributors and 0.07% of
  profit.
- **Limitations quantified.** The undated-classification exposure covers 99.0%
  of executable observations, 98.3% of top-decile selections and 98.2% of
  portfolio weight-months. The score floor holds 23 observations across 10
  identities and 14 months (MARA 7, WULF 3, RXRX 3, SOFI 3, LCID 2, and five
  once each), all `SCORED` — a scale floor, not a parser defect.
- **Verdict.** `STRONG_ENOUGH_FOR_HYPOTHESIS_TEST` on all eight rubric
  conditions; `H1_MEDIUM_HORIZON_SELECTION` accepted with all five premises
  `SUPPORTED`; `COMPOUNDER_QUARTERLY_TOP_DECILE_V1` specified
  (`1b30916d7b131ce8…`) and **not executed**.

### R1.0 backtest harness built and first frozen baselines executed — 2026-09-23

- `backtest run-baselines --database stage9k.db --verify-fingerprints
  --runs 2 --workers 8 --mirror` with all eleven `--expect-*` digests: the
  research database re-hashed to `20a77d24…` before and after, the contract
  file to `f7efb001…`, `pit_coverage_v2.jsonl` to `1fc94fc1…` and
  `pit_month_outcomes.jsonl` to `a955a2b7…`; all fourteen dataset projections
  recomputed and matched (`historical_universe 19b86e63…`,
  `price_history 0205e3b6…`, `historical_prices c53a806e…`,
  `signal_observations 79730d0d…`, `forward_return_labels a997311a…`, and the
  other nine); `load_contract` accepted the bindings.
- 51 decision dates derived from readiness (2022-01-31 … 2026-03-31);
  valuation window 2022-02-01 … 2026-04-30, 1,065 sessions. The holdout ends
  at 2026-03 because point-in-time features exist for both identity classes
  only through that month; the boundary was set before any performance.
- Funnel over 250,537 frozen universe rows: 164,193 admitted (157,526 COMPANY,
  6,667 HISTORICAL) → 163,850 feature-ready → 74,829 scored → 74,193 rankable
  → 39,003 tradable → **39,001 executable** (38,609 COMPANY, 392 HISTORICAL).
  Every exclusion carries a reason and is counted.
- Gross, whole window: `BASELINE_PASSIVE_V1` +68.2% (CAGR 13.10%, vol 17.5%,
  Sharpe 0.79, Sortino 0.78, max DD −22.1%, Calmar 0.59);
  `BASELINE_UNIVERSE_EQUAL_WEIGHT_V1` +43.5% (CAGR 8.94%, Sharpe 0.52, max DD
  −24.0%, 766.1 average holdings, annual turnover 1.38×, benchmark-relative
  −24.65 pp); `COMPOUNDER_TOP_DECILE_V1` +117.7% (CAGR 20.24%, Sharpe 0.92,
  max DD −25.8%, Calmar 0.78, 76.1 average holdings, annual turnover 3.90×,
  benchmark-relative +49.58 pp). Under `SIMPLE_10BPS_PER_SIDE_V1`: +42.0% and
  +110.9%.
- By split, gross: development +5.2% / +21.3% (equal-weight / top-decile)
  against SPY +10.0%; validation +15.5% / +33.9% against +26.2%; holdout
  +18.2% / +34.1% against +21.1%.
- `COMPOUNDER_DECILES_V1`: 39,001 observations, 51 cross-sections, all cut. At
  20 sessions, D1 … D10 means +0.56, +0.60, +0.26, +0.39, +0.28, +0.38, +0.37,
  +0.91, +1.12, +1.31 percentage points, with mean score rising 25.4 → 67.1.
  `D10 − D1` pooled +0.75 pp; averaged over months +0.84 pp, standard error
  0.51 pp, t = 1.66, bootstrap CI [−0.15, +1.79] pp, positive in 58.8% of
  months. Mean monthly rank IC +0.025 (median +0.028, std 0.102, t = 1.76, CI
  [−0.003, +0.053], positive in 62.7% of months); by split +0.026 development,
  +0.042 validation, **+0.011 holdout**.
- Accounting: zero violations, zero cash violations, zero empty
  cross-sections, zero selected securities without an execution price, 2
  observations excluded at `NO_EXECUTION_PRICE`. 33 terminal legs resolved by
  identity — 30 settled at a stated consideration, 3 unknown; valuing every
  unknown leg at nothing costs the equal-weight path 0.19 pp and the
  top-decile path nothing. 121 buy orders on the equal-weight baseline were
  clamped by the cash guard (unsaleable carried positions plus floating-point
  residue), leaving 10 selections unfilled out of 39,001.
- Determinism: two independent executions, 37 semantic fingerprints identical,
  including trades, holdings, NAV, metrics, diagnostics and both audits.
- Audits: the hash-seeded spot audit re-derived 24 decisions across three
  sampled months (2023-11, 2024-12, 2025-05) with zero failures, reproducing
  each score to the digit; the bias audit shows historical identities at 4.1%
  of the universe and 1.0% of the executable set, with realised holdings at
  1.1% (equal-weight) and 1.7% (top-decile) — under-represented, reported, not
  corrected for.
- Outputs under `.evidence/research/r1_0/`; 19 compact files mirrored as
  snapshots under `control/PIT_RESEARCH_DATASET_V2/research/r1-0/` and read
  back. Both databases byte-identical before and after; no migration; no SEC
  request; no evidence write.

### B2.18 research dataset frozen and backtest contract written — 2026-09-19

- `evidence freeze-backtest-contract --database stage9k.db
  --expect-database-sha 20a77d24… --expect-universe-sha b8eaed3e…
  --expect-manifest-sha a5653f1c… --expect-index-sha e6ce97d6…
  --expect-pit-marker-sha e5f3bbbd… --expect-audit-marker-sha ae49ae16…
  --expect-package-sha 79f644f1… --expect-plan-sha 0efa7d03…
  --also-verify compounder_radar.db=02a6660b… --fingerprint-runs 2`, 20:05–20:19
  UTC: seven bound files re-hashed before and after; the universe re-proven
  read-only; the dataset fingerprinted twice with identical results; the
  contract built twice with identical content; the written contract loaded
  under its own bindings and refused under altered ones; 8 files mirrored
  under `backtest-contract/` (16 objects) and read back; 0 SEC requests, 0
  evidence reads or writes; both databases unchanged.
- Dataset fingerprints (`backtest_dataset_manifest.json`): historical_universe
  268,780 `19b86e63…` · universe_membership 20,412 `2e0e81a7…` ·
  security_identifiers 3,482 `1e1d21a8…` · fundamental_observations 5,782,076
  `4c564ec5…` · filing_acceptance 5,889,860 `bd5cafe4…` ·
  historical_observations 321,534 `862ef3ce…` · price_history 6,817,179
  `0205e3b6…` · historical_prices 1,466,908 `c53a806e…` · benchmark_prices
  1,531 `f900e279…` · corporate_actions 82,321 `cc041593…` · delistings 5,796
  `4709b426…` · feature_observations 5,789,830 `0531abf4…` ·
  signal_observations 6,153,527 `79730d0d…` · forward_return_labels
  31,324,895 `a997311a…`; PIT evidence state carried as the B2.16 package
  fingerprints (month outcomes 242,269 `a955a2b7…`).
- Contract files: data contract `f7efb001…`, dataset manifest `85de2089…`,
  readiness matrix `f47adaf8…`, time semantics `dedc8a2e…`, feature/label
  separation `526d320e…`, run-manifest schema `15ab5429…`, readiness summary
  `47b5dc2b…`, completion marker `14a45f77…`.
- Readiness: READY_WITH_DOCUMENTED_LIMITATIONS. READY: sec_pit_evidence,
  market_signals, forward_returns. READY_WITH_DOCUMENTED_LIMITATION:
  historical_universe (MEMBER always INFERRED), fundamental_features
  (historical securities select by `filed_date <= as_of`; research applies
  `filed_date < as_of`), compounder_score (exchange/sector/statement profile
  from the current row), price_history (single venue, adjusted, from 2020-02
  for companies), corporate_actions (spinoffs unsupported),
  liquidity (one-directional floors), delisting_treatment (INTERRUPTED
  carries no number; 291 of 3,150 terminal values). BLOCKED: sector_industry
  (current labels only, 623/5,769; minimum fix: a dated sector source or
  research declares sector NOT USED). PARTIAL: transaction_costs (no spread,
  no consolidated ADV). NOT_REQUIRED_FOR_FIRST_BASELINE: portfolio_constraints.
- Audits recorded in the contract: label layer imported by none of the ten
  feature/scoring modules (static test); latest-value queries in historical
  paths are RECORD_EXTENT (`MAX(price_history.date)` to adjudicate delistings
  and bound membership) or bounded by `as_of`; current metadata reaches only
  eligibility (`CURRENT_APPLIED_BACKWARD`); 69 contaminated live rows
  reported, never merged. Universe: 5,287 LIVE and 1,237 DELISTED identities
  with open months; 655,095 of 31,324,895 label rows and 119,516 of 5,789,830
  feature rows belong to historical securities — the dataset is not today's
  roster applied backward, and the delisted names' lower coverage (2,569 of
  3,150 with bars; 402 with a CIK) is stated, not removed. Same-day filings:
  a 15:55 ET acceptance is admitted at the close, a 17:30 one at the next
  session, and an OPEN decision admits neither (canary).
- Recovery from the bucket alone: which contract applies, which dataset is
  frozen, which generation it derives from, what is allowed at decision
  time, what is forbidden, which hashes define the dataset, which
  limitations exist, and the evidence lineage — all read back and equal:
  `BACKTEST_CONTRACT_RECOVERY_SUFFICIENT = YES`. Credential scan over 24
  files: 0.
- `tests/integration/test_backtest_contract.py` (26): deterministic build
  naming every file; fail-closed load on every binding and on a tampered
  file; the readiness matrix naming a fix for every blocker; the run-manifest
  schema requiring the bindings and the selection population; canonical
  fingerprints covering every layer; the mirror; and the canaries — future
  filing (instant-level, same-day, OPEN vs CLOSE, next session), restatement,
  future price (label moves, feature does not), forward label (static import
  guard over ten modules), ticker reuse (two occupants of BBBY), CIK/class
  (SAFE_COMMON_CLASS credits the common line only), delisted security (months
  kept without a companies row), missingness.

### B2.17 residual PIT audit — 2026-09-19

- `evidence audit-pit --expect-index-sha e6ce97d6… --expect-manifest-sha
  a5653f1c… --expect-pit-marker-sha e5f3bbbd… --expect-package-sha
  79f644f1… --expect-plan-sha 0efa7d03… --expect-universe-sha b8eaed3e…
  --runs 2`, 18:37 UTC: both databases unchanged before and after; the
  B2.16 package re-proven from its fingerprints (242,269 rows, 0
  duplicates, 155,620 + 86,649, 0 regressed, 0 future-invalid); two runs,
  every fingerprint identical; 0 SEC requests, 0 evidence reads or writes;
  8 small files mirrored under `pit-audit/` (16 objects), read back equal;
  the residual rows and the forensic plan not mirrored.
- Planning realization (exact cells): solvable→resolved 155,040 ·
  solvable→unresolved 9,532 · unsolvable→resolved 580 · unsolvable→unresolved
  77,117 = 242,269; realization 94.21%, surprise 0.75%; expected 155,114.479
  vs actual 155,620 (+505.5, +0.33%). Transition matrix G1/G2/G3/G4/G5 →
  RESOLVED/G1/G2/G3/G4/G5 recorded in `pit_residual_summary.json`.
- Residual 86,649 — final classes G1 8,487 · G2 27,668 · G3 11,991 · G4
  35,501 · G5 3,002; audit classes R2 27,668 · R3 30,860 · R4 4,505 · R5
  6,998 · R6 1,793 · R7 6,338 · R9 8,487 (R1/R8/R10/R11 0); sufficiency
  SEC_MORE_MAY_HELP 8,487 · SEC_MORE_UNLIKELY_TO_HELP 4,505 ·
  IDENTITY_DATA_REQUIRED 41,004 · NON_SEC_EVIDENCE_REQUIRED 30,860 ·
  STRUCTURALLY_UNRESOLVABLE 1,793 · UNKNOWN 0. NO_CIK: 1,046 unresolved
  identities hold 27,668 residual months; the 135 declined current-map
  matches: 7 identities, 252 months open before and after (upper bound
  only). 18,953 residual months have a held qualifying filing in reach;
  4,505 of those filings carry no common-stock cover. The 60
  `HELD_COVER_NAMES_SYMBOL_BUT_DID_NOT_JOIN` months were checked by hand:
  the cover rows joined `AMBIGUOUS` at their own date (2025–26 new
  listings), the month-end join `EXACT` — conservative occupancy, not a
  defect.
- A3 utility: 61,628 documents, 5,528,340,425 bytes; 58,540 with
  common-stock cover, 58,050 participating, 1,815 no cover rows, 490 cover
  without benefit, 3,578 zero utility; 2,525 months per 1,000 documents,
  30,225 per GB; 8-K 2.81 months per document and 78,851 per GB against
  10-K 2.43 / 1,139 and 20-F 2.01 / 579. Prefix union: 10% 19,236 (3,121
  per 1,000) · 25% 45,233 · 50% 89,136 · 75% 132,949 · 90% 149,533 · 100%
  155,620; deciles 1–7 2,800–3,100 per 1,000 documents, decile 8 2,550,
  decile 9 1,558, decile 10 988 (6,087 months for 1.21 GB, 5,406 per GB).
- Residual opportunity: 207,938 unheld in-window candidates, 12,320 reach
  8,487 residual months (28,256 edges, 0 future-invalid); forensic plan
  3,640 targets (8-K 2,772 · 10-Q 609 · 10-K 256 · 20-F 3), 2,046,364,597
  estimated bytes, 2.33 months per target, 2,332 per 1,000 documents,
  4,453 per estimated GB, availability UNKNOWN_UNTIL_EXECUTION; 78,162
  months (90.2%) would remain. By year (resolution): 2022 58.8% · 2023
  64.3% · 2024 67.4% · 2025 68.3% · 2026 59.0%. LIVE 71.4% resolved (60,439
  residual), DELISTED 14.7% (26,210 residual); foreign 20-F/40-F filers
  0.35% (25,689 residual, 29.6% of the residual). Concentration: top 10
  identities 0.63%, top 50 3.2%, top 100 6.3%, top 500 31.0%. Recovery
  from the bucket alone (final manifest, post-A3 metadata, PIT package,
  PlanningInputs, A3 record, audit marker/decision/opportunity):
  `PIT_AUDIT_RECOVERY_SUFFICIENT = YES`. Credential scan over 30 files: 0.
- `tests/integration/test_pit_final.py` +8 (14): reproduction and
  reconciliation, the planning matrix summing to every open month, one
  class per residual month from the assembly's reasons (R4, R6, R9 on the
  hand-built world), the opportunity measured by the unchanged planner and
  never authorized, the prefix-union curve and participation utility, two
  audits fingerprinting identically, the package marking the forensic plan
  and mirroring only small files, outcomes refused when they do not
  reproduce their fingerprint.

### B2.16 post-A3 index and final PIT materialization — 2026-09-19

- `evidence build-post-a3-index --expect-manifest-sha a5653f1c…
  --expect-trusted 99774 --expect-baseline-index-sha 3deb46b7…
  --expect-baseline-manifest-sha 13722e02… --expect-baseline-trusted 38146
  --expect-baseline-filings 32413 --expect-baseline-submissions 5733
  --expect-plan-sha 0efa7d03… --expect-plan-rows 61628
  --expect-a3-marker-sha af88cc24… --expect-database-sha … (both)
  --batch-size 250 --prefetch 8`, 14:39–15:39 UTC, one invocation, 0
  resumes: final manifest equal to its newest mirrored snapshot; A3 marker
  local == mirrored; B2.12 index re-proven (digest, metadata, marker,
  integrity ok, five fingerprints); delta 61,628 = 94,041 − 32,413, 0
  missing / 0 extra / 0 duplicate, 45 co-registrant rows; baseline copied
  and re-proven; 61,628 GETs, 5,528,340,425 bytes, 0 mismatches, 0 missing,
  0 storage failures, 0 retries; parsed 61,628, failed 0; forms = the
  plan; the 37.1 GB baseline not read. Rows added: filings +61,628,
  securities +81,478, catalogue +0, catalogue_stats +0. Baseline
  invariance: all five subset fingerprints unchanged. Whole-index
  fingerprints: filings 94,041 `0aebbf30…`, securities 124,479
  `ee19167a…`, cover `b84800d4…`, catalogue `98f66a22…`, catalogue_stats
  `a809c94c…`. Index `e6ce97d6…` (344,674,304 bytes); marker `d91ff18d…`;
  6 control objects mirrored; B2: 61,646 GETs (61,628 evidence), 6 control
  PUT/HEAD/LIST, 0 evidence PUT/DELETE, 0 SEC; both databases unchanged.
- `evidence materialize-pit --expect-index-sha e6ce97d6…
  --expect-manifest-sha a5653f1c… --expect-package-sha 79f644f1…
  --expect-plan-sha 0efa7d03… --expect-universe-sha b8eaed3e… --runs 2`,
  15:40 UTC: pre-A3 coverage `1fc94fc1…` (268,780 months) proven against
  the package manifest; two assemblies (~12 s each) with identical
  fingerprints — month outcomes 242,269 rows `a955a2b7…`, gap transitions
  `7b073478…`, identity summary 6,524 rows `c8b79f26…`, target realization
  61,628 rows `eda53706…`, summary `0a0c55cd…`.
- Outcome: 242,269 open → 155,620 resolved (64.23%), 86,649 still open, 0
  regressed; predicted solvable 164,572 → 155,040 / 9,532; predicted
  unsolvable 77,697 → 580 / 77,117; expected 155,114.479 vs actual 155,620
  (+505.5, ×1.0033; actual / predicted-solvable 0.9456). Transitions:
  G1→RESOLVED 155,040, G1→G1 8,439, G1→G4 1,093, G2→RESOLVED 535, G2→G2
  27,668, G3→RESOLVED 33, G3→G1 48, G3→G4 13, G3→G3 11,991, G4→RESOLVED
  12, G4→G4 34,395, G5→G5 3,002. The 580 predicted-unsolvable resolutions
  follow from the unchanged rule (symbol-joined observations cover an
  identity whose gap class came from its resolved issuer). By year
  (resolved / still open): 2022 32,275 / 22,626 · 2023 34,974 / 19,377 ·
  2024 36,949 / 17,878 · 2025 38,936 / 18,074 · 2026 12,486 / 8,694.
  Identities: 6,524 with open months, 4,028 improved (1,255 fully, 2,773
  partially), 2,496 unchanged; `NO_CIK` 1,048 identities keep 27,668 open
  months. Realized edges 155,620 checked, 0 future-invalid, 0 identity
  violations, 0 identity-state transitions. Targets: 59,813 emitted cover
  rows, 58,540 common-stock cover, 58,030 the source of ≥1 resolved month,
  1,815 no cover rows, 490 cover without benefit; months-as-source sum
  155,620 vs 164,572 predicted potential. Consumers `coverage`, `join`,
  `sample`, `reachability`, `expand` run against the new index. Recovery
  from the bucket alone: final manifest snapshot, baseline marker, B2.12
  metadata/marker, A3 authorization and marker, post-A3 metadata,
  fingerprints and marker, PIT summary, fingerprints and marker, corrected
  package — all read back and equal: `POST_A3_DERIVED_RECOVERY_SUFFICIENT
  = YES`. Credential scan over 32 files: 0. No A4.
- `tests/integration/test_post_a3_index.py` (14) and
  `tests/integration/test_pit_final.py` (6): the baseline re-proven and
  refused on a wrong digest, another manifest or moved rows; the delta
  equal to the plan with missing and extra identities named and refused;
  only the delta read and the baseline file untouched; co-registrant rows
  kept apart; mismatching bytes yielding no rows; resume skipping committed
  artifacts and fingerprinting like one pass; a resume bound to other
  inputs refused; a completed index not rebuilt without `--fresh`; the
  baseline invariance; the measured outcome on a hand-checkable world
  (transitions reconcile, source and participation, re-measured classes,
  determinism, a mismatched universe refused, the package round trip and
  mirror, pre-coverage loaded only when it hashes as recorded).

### B2.15 A3 expansion — 2026-09-19

- `evidence expand-a3 --live --plan …/a3_r1 --expect-plan-sha 0efa7d03…
  --expect-plan-rows 61628 --expect-package-sha 79f644f1…
  --expect-record-sha 2efb042f… --expect-baseline-marker-sha 6c25b3c3…
  --expect-baseline-manifest-sha 13722e02… --expect-baseline-trusted 38146
  --expect-database-sha … (both) --batch-size 1000 --workers 4
  --max-requests 2500 --max-bytes 4294967296`; the first invocation at
  07:59 UTC started from the baseline manifest exactly (`13722e02…`,
  38,146 rows); baseline marker re-proven locally and as mirrored; package
  manifest and authorization record read back from the mirror; 61,628
  targets resolved from the V2 index, 0 unresolved; 62 batches frozen (set
  `2590ff77…`; 61 × 1,000 + 628) and mirrored before the first request.
- Two invocations. Run 1 (07:59–09:57) completed batches 000–027 and
  stopped as verdict B on a `ReadTimeoutError` in the HEAD verifying one
  PUT (`filings/0000101829/000010182924000022/rtx-20240717.htm`), 365
  targets of batch 028 already settled. Fix under §50: bounded retry on the
  bucket side of a target — the next attempt asks whether the object is
  there and is the SEC body (adopt), re-PUTs if absent, stops as D on other
  bytes; two regression tests; `make check` 3,824 passed; plan and database
  digests re-proven before resuming. Run 2 (10:04–13:32): batch 028 resumed
  with 365 cache hits (one HEAD each, 0 SEC requests), the interrupted
  object adopted after the SEC body matched it byte for byte (no re-PUT),
  634 new; batches 029–061 clean; `EXPANSION_HARVEST_COMPLETE` 12:25.
- Accounting: 61,628 planned / 61,628 trusted / 0 failed / 0 pending;
  61,627 new downloads + 1 adopted; 365 cache hits on resume; 0 `FAILED`
  rows in the manifest; 0 rows outside the plan; 45 co-registrant copies
  distinct. Forms planned = trusted: 8-K 59,937 · 10-Q 1,176 · 10-K 380 ·
  20-F 96 · 20-F/A 19 · 40-F 18 · 40-F/A 2. SEC: 61,264 filing GETs, 1
  retry, 0 × 401/403/429, 0 ticker-map, 0 submissions, 0 search. Bytes:
  planned estimate 6,599,925,841, actual 5,528,340,425 (the estimate is a
  per-form catalogue mean). B2 evidence, both runs: PUT 61,628 · HEAD
  123,622 · GET 123,256 (one read-back per PUT + 61,628 terminal) · LIST
  24 · DELETE 0; control PUT 336 / GET 819 / HEAD 336 / LIST 9.
- Milestones 009, 019, 029, 039, 049, 059: objects = trusted (48,146 …
  98,146), 0 orphans, 0 missing, both databases unchanged, manifest
  snapshot mirrored each time. Batches 180–344 s (median 234 s), 4 h 09 m
  of batch time; 5 h 27 m wall including the stop and the terminal pass.
- Terminal: 61,628 A3 artifacts downloaded and hashed — 0 digest
  mismatches, 0 size mismatches, 0 read failures, 5,528,340,425 bytes; the
  baseline's 37.1 GB not downloaded again. Full namespace LIST: 99,774
  objects = 99,774 trusted records, 0 orphan objects, 0 orphan records, 0
  missing, 0 path violations, 0 zero-byte, 0 duplicate URLs; no HEAD per
  object. Final manifest `a5653f1c…` (99,774 records, 42,669,775,288
  logical bytes) snapshotted as `A3_EXPANSION_COMPLETE` with parent
  `13722e02…`; marker `a3_expansion_complete.json` `af88cc24…` mirrored and
  read back; 322 objects under `a3-expansion-r1/`, 0 conflicts.
- Recovery from the bucket alone: baseline, corrected inputs, authoritative
  plan, superseded plan distinguishable (`a3e7df19…` sidecar
  `NOT_AUTHORIZED_FOR_EXPANSION`, `0efa7d03…` record
  `AUTHORIZED_FOR_EXPANSION`), batch plans, completed state, final
  manifest, marker, evidence inventory — `A3_EXPANSION_RECOVERY_SUFFICIENT
  = YES`. Credential scan over 198 files (execution directory, descriptors,
  ledger, manifest, docs, logs): 0. Databases `02a6660b…` / `20a77d24…`
  unchanged before, at every milestone, after, and before the commit.
- `tests/integration/test_a3_expansion.py` (26): authorized-plan
  acceptance; refusals for a superseded directory, a missing record, a
  record without `AUTHORIZED_FOR_EXPANSION`, a plan-digest mismatch, a
  record naming another plan, a record-digest mismatch, moved plan bytes;
  deterministic batch partitioning and never-regenerated membership;
  end-to-end COMPLETE with marker, snapshot and recovery; co-registrant
  identity; no manifest row before the remote body verified; an unrecorded
  object adopted only as the SEC bytes, other bytes stopping as D; a
  transport fault after the PUT recovered by reading back, a persistent one
  stopping as B without a row; verdict C on a persistent 404 naming the
  target; a transient failure retried in-batch; a refusal stopping before
  the next request; resume skipping completed batches and not re-fetching
  trusted targets; a checkpoint bound to other inputs refused; the command
  refusing without `--live` or the digests, executing to COMPLETE, and
  refusing a superseded directory.

### B2.14R2 authoritative Plan A3 — 2026-09-18

- `evidence regenerate-a3 --package …/a3_inputs_r1 --expect-package-sha
  79f644f1… --database stage9k.db --expect-universe-count 8919
  --expect-universe-sha b8eaed3e… --expect-database-sha … (both)
  --expect-manifest-sha 13722e02… --expect-index-sha 3deb46b7… --output
  …/a3_r1 --expect-forensic-rows 61628 --expect-forensic-sha 0efa7d03…
  --authorize --supersedes-package-sha 83680ead… --supersedes-plan-sha
  a3e7df19… --forensic-commit 2a7d3b84… --correction-commit daa1d36a…
  --mirror`, 01:21 UTC 2026-09-19: both database digests unchanged before
  and after; universe re-proven read-only; package re-hashed component by
  component; 0 SEC requests, 0 evidence reads or writes, 0 deletes; planner
  ~7 s for two runs. (A first invocation was refused by the universe
  binding because a shell substitution passed an 8-character digest;
  nothing was written.)
- Frozen systems verified before the run: `plan.py` d6562cab…,
  `reachability.py` cd82fca6…, `join.py` 1a3e00d2…, `coverage.py`
  a0b5816f…, `sample.py` 12abc44e… (all last changed 13d586b), `expand.py`
  fb6a975e… (1b56b86); `WINDOW_START` 2022-01-01, `WINDOW_END` 2026-07-31,
  `CARRY_FORWARD_DAYS` 90, `PLAN_VERSION` v1; `stash@{0}` untouched.
- Plan `0efa7d038e063099dff86ff6e74ea9a2aab61feed62c45f29829511eba9b9507`:
  **61,628 targets**, 4,167 CIKs, 61,583 accessions, 6,599,925,841 bytes
  (6.147 GiB); 8-K 59,937, 10-Q 1,176, 10-K 380, 20-F 96, 20-F/A 19, 40-F
  18, 40-F/A 2; solvable 164,572 reached 164,572, unreached 0; expected
  155,114.479 months, floor 77,697, expected remaining 87,154.5 of 242,269;
  target months 2022-01-31 … 2026-07-31; filing dates 2022-01-03 …
  2026-07-21; validation seven zeros; run 2 identical. Fingerprints:
  unordered `42d92d38…`, identities `3c5344ef…`, per-form `6bcfeb66…`,
  per-CIK `68cc8173…`. Files: csv 22dfdfff…, summary c0a109a8…,
  fingerprints c01c038a…, meta d153da40…, complete 9e5ccc18…,
  authorization 2efb042f….
- `EXACT_FORENSIC_REPRODUCTION`: rows and digest equal to B2.14R run 1.
  Historical: −313 (61,941), `BYTE_DIGEST_COMPARISON_INCONCLUSIVE`,
  count-only comparator, not forced. Versus the superseded `a3e7df19…`:
  61,577 in both, 1,347 only old — exactly its 2021-filed targets — 51 only
  new; 0 targets filed 2021 in the authoritative plan.
- Independent audit over all 61,628 rows: every target a frozen candidate,
  not held, qualifying form, in window, estimate equal to its candidate's;
  every cover key `G1_SOLVABLE`, month-end ≥ filing date and ≤ 90 days
  after; all 164,572 solvable gaps claimed; ranks contiguous; 0 duplicates.
  Edges: 647,373 candidate-gap (0 future-invalid), 182,727 selected-plan
  (0 future-invalid); identity violations 0 (every covered gap's CIK is the
  target's); 45 co-registrant copies, 0 collapsed, 0 accession-only dedup
  errors. Spot audit seeded from the plan digest: 320 samples over top,
  middle, bottom, 8-K, 10-Q, 10-K, 20-F, 40-F, co-registrant, one-month
  marginal and high-marginal strata, 0 failures; plus a 200-row sample
  (seed 20260918) recorded with covered months.
- Mirror: 10 files as 20 objects under `control/…/a3-r1/`, all `MIRRORED`,
  read back equal; 1,302 control objects; superseded `a3/` (`a3e7df19…`,
  `SUPERSEDED.json`) and `a3_inputs/` byte-identical after. Recovery from
  B2 alone (`sqlite3.connect`, the engine factory and the assembly refused):
  27 package files from the newest `a3-inputs-r1/` snapshots → package
  `79f644f1…` → two planner runs → 61,628 / `0efa7d03…` = mirrored plan =
  mirrored authorization record. `A3_PLAN_RECOVERY_SUFFICIENT = YES`; 74
  control GETs, 76 lists, 0 puts, 0 evidence-prefix keys. Credential scan
  over 18 files (plan directory, descriptors, ledger, docs, logs): 0.
- `tests/integration/test_a3_regenerate.py` +12 (34 passed): the forensic
  gate classifies a match, a row mismatch and a digest mismatch without
  changing the plan; the authorization record is deterministic, names the
  chain, and is refused on a mismatch or a non-reproduced run; a superseded
  package is refused before it is read and a superseded plan directory is
  never written over; the mirror prefix keeps `a3-r1/` apart from `a3/` and
  carries the record; the command authorizes only an exact reproduction,
  stops on a mismatch with nothing put, and wants both halves of an
  expectation.

### B2.13R corrected PlanningInputs — 2026-09-18

- `evidence build-a3-inputs --database stage9k.db --expect-universe-sha
  b8eaed3e… --expect-database-sha … --expect-manifest-sha 13722e02…
  --expect-index-sha 3deb46b7… --supersedes-package-sha 83680ead…
  --supersedes-plan-sha a3e7df19… --forensic-commit 2a7d3b84…`, 22:45 UTC:
  both database digests unchanged before and after; every binding
  re-proven (index and five fingerprints, mirrored derived-index marker,
  resolution companion, universe); 0 SEC requests, 0 evidence reads or
  writes; assembly 11.3 s.
- Window evidence: `plan.WINDOW_START` 2022-01-01 / `WINDOW_END` 2026-07-31
  (byte-identical since 13d586b); no catalogue filing dated 2022-01-01 or
  2021-12-31; 348 dated 2026-07-31, which `supported_months` credits with
  the 2026-07-31 month-end; inclusive both ends.
- Corrected package `79f644f1f8af85422b68911ef5427e6150886294a8ae8b4da57a34e4c9a7622e`
  (`B2.13R/1`, `HISTORICAL_9L_V1`): 291,623 window filings, 22,057 held in
  window, **269,566 candidates** (9L.1: 269,521), 227,642 with a cover key,
  647,373 cover keys over exactly the **164,572** solvable gaps; open
  242,269 = G1 164,572 + G2 28,203 + G3 12,085 + G4 34,407 + G5 3,002;
  floor 77,697; held 32,413. Removed from the superseded package: 10,206
  candidates, all 2021 (Nov 7,133, Dec 3,073; 8-K 7,174, 10-Q 2,844, 10-K
  181, foreign 7) over 3,503 issuers, 0 added, common rows identical;
  1,503 months G1 → G4 (Jan 2022 1,319, Feb 2022 184; 1,319 identities).
  Component digests: coverage 1fc94fc1…, reachability 0ff895b3…, gaps
  2037534d…, candidates 56719b7d…, held 4ac8220f…, yield 4bc5064c…, bytes
  84c270fa…, conflicts 49350662… — reachability, held, yield, bytes and
  conflicts unchanged from the superseded package. 647,373 candidate-gap
  edges, 0 future-invalid, the same 3 SEC-index acceptance anomalies.
- Determinism: two in-process assemblies and a second invocation into
  another directory — every component and the package digest identical;
  manifest and marker differ only by `supersedes` and `timings`.
- Mirror: 27 files as 54 objects under `control/…/a3-inputs-r1/`, all
  `MIRRORED`, every one read back equal; the superseded package's 50
  objects intact and still recoverable; `SUPERSEDED.json` mirrored beside
  the old package and plan; mirror 1,282 objects; credential audit 0.
- `tests/integration/test_a3_inputs.py` +12 (49 passed): the window
  inclusive at both ends, the constants, November and December 2021
  filings never candidates while 2022-01-01 and 2026-07-31 are, January
  2022 reached only by an in-window filing, the summary accounting for
  every out-of-window row, a package under another window definition
  refused, the supersession record and sidecars written without touching
  the old artifacts, an existing sidecar never overwritten.

### B2.14R forensic A3 difference review — 2026-09-18

- Read-only over the frozen package (`83680ead…`), the frozen plan
  (`a3e7df19…`) and the V2 index; both database digests unchanged; plan and
  package byte-identical after; 0 SEC requests, 0 evidence reads or writes;
  16 forensic files mirrored as 32 snapshots under `control/…/a3/forensics/`
  and read back (96 GET / 32 PUT / 32 HEAD / 34 LIST, all control).
- Recovery: `V1_ROWS_NOT_RECOVERABLE` — no plan row or batch list in git
  history, docs, fixtures or the control root; the stash is B2.9R rescue
  tooling. Timeline: universe built 2026-09-04 15:56 UTC (proven; stage9k
  unwritten since), V1 acceptance ingest 2026-08-30 (proven), V1 baseline /
  batches / plan ≤ 2026-09-07 (inferred), V2 catalogues 2026-09-16/17
  (proven), V2 plan 2026-09-18 (proven).
- Identity: plan/reachability/join/coverage/sample byte-identical to
  `13d586b`; expand storage-only; inputs new. Configuration proven the same
  on strategy, score, limit, minimum marginal, stamp, forms, reachability and
  order key; **candidate window proven different** (historical strict window
  reproduces the 9L.1 inventory to within 45 candidates).
- Ablation: run 0 62,924 / `a3e7df19…`; run 1 (V1 window only) 269,566
  candidates, 61,628 targets, 6,599,925,841 bytes, packing 2.670, potential
  164,572 (1,503 Jan/Feb-2022 months unreachable), expected 155,114.5,
  `0efa7d038e063099dff86ff6e74ea9a2aab61feed62c45f29829511eba9b9507`; the
  difference is the 1,347 frozen targets filed in 2021 less 51 replacements,
  all within the 3,503 issuers holding 2021 candidates. Runs 2/3 not
  runnable (bound ≤ 800). No historical-count hunting.
- Bounded, unlisted: V1's batch 1 unheld in V2 (≤ 800); the 135 declined
  mappings (≤ 252 months of V1-only demand); V1's `NO_CIK` excess (36,661 vs
  28,203, identities unrecoverable); baseline −171 / window held 22,057 vs
  23,345; V2 yields (8-K 0.944 vs 0.922) raising the expectation ratio
  0.9425 vs 0.9204. Residual after run 1: −313 (−0.5%).
- Ties: faithful replay reproduces the frozen plan; 58,707 of 62,924 steps
  tied on all four scored components (max width 323), decided by
  `(cik, accession)`. Temporal: 657,826 edges, 0 future-invalid, 3 SEC-index
  acceptance anomalies (none selected). Co-registrants: 24 accessions, 49
  rows, all disjoint identity sets. Independent validation all zero; 28 spot
  samples, 0 failures.
- `tests/integration/test_a3_regenerate.py` +2: same-day filings of
  different issuers tie and order by identity regardless of input order; a
  candidate added for one issuer changes only that issuer's selection and
  the ordered digest, never the other issuer's targets or the per-form
  composition. **22 passed.**
- Verdict **C**; proposed fix (unapplied): decide the candidate window —
  restrict `inputs.py` to the 9L window, or version the extended window as
  policy — then rerun B2.13 and B2.14.

### B2.14 Plan A3 regenerated — 2026-09-18

- `evidence regenerate-a3 --expect-package-sha 83680ead… --database stage9k.db
  --expect-universe-sha b8eaed3e… --expect-database-sha … --expect-manifest-sha
  13722e02… --expect-index-sha 3deb46b7…`, 19:59–20:01 UTC: both database
  digests unchanged before and after; the package re-hashed component by
  component and bound to the live manifest, index, five fingerprints,
  resolution and universe; 0 SEC requests, 0 evidence reads or writes.
- Planner: `plan_coverage_first`, no limit, min marginal 1, plan stamp `v1`,
  written by `write_plan`; algorithm files digested into the metadata and
  byte-unchanged (`plan.py` `d6562cab…`, `reachability.py` `cd82fca6…`,
  `join.py` `1a3e00d2…`, `coverage.py` `a0b5816f…`, `sample.py` `12abc44e…`,
  `expand.py` `fb6a975e…`).
- Result: **62,924 targets**, SHA-256
  `a3e7df1929d3160158334de7c163b09bf5e644f6a7c353a6e377b532871dcf7b`; 4,174
  CIKs, 62,875 accessions (49 co-registrant copies); 6,807,725,520 bytes
  (6.34 GiB); safe potential 166,075 = every solvable gap, 4,213 of 4,213
  identities reached; expected 156,531.554 (0.9425 of potential); floor
  76,194; expected remaining 85,737.4 of 242,269 open; forms 8-K 61,160,
  10-Q 1,249, 10-K 378, 20-F 97, 20-F/A 20, 40-F 18, 40-F/A 2; months per
  target 2.639. Validation: 0 outside the pool, 0 held, 0 duplicates, 0
  invalid forms, 0 without cover, 0 wrong estimates. Run 2: identical rows,
  bytes, digest, metrics.
- Historical: 61,941 / `53e3f0ca…`, ~6.6 GiB, 165,553 potential, 152,381
  expected (0.9204), floor 76,029, 2.673 months per target. Row-count match
  **no** (+983, +1.6%); digest match **no**;
  `BYTE_DIGEST_COMPARISON_INCONCLUSIVE` for the bytes, a real difference for
  the selection. Decomposition from the frozen package alone: +190 targets
  from the 522 extra solvable months at historical packing, +793 from the
  lower packing — which is a property of the V2 candidate pool (279,772 vs
  ~269,5xx; catalogues two weeks fresher; the 800 and 1,008 V1 validation
  filings unheld and eligible; 22,108 held-excluded vs V1's 33,384). The 135
  declined mappings only remove demand (252 `G2_NO_CIK` months); the
  one-month boundary is shared code and contributes nothing; V2's higher
  yields (8-K 0.944 vs 0.922) raise the expectation, not the count. No row
  cause is provable: the historical rows are lost.
- Forensic fingerprints: ordered `a3e7df19…`; unordered targets
  `0dc99399853198cdd1259a3f6964acb1b586d690bc94d4e5c05743ac344b2f6a`;
  ordered identities `ae6c65f41d5e9a750a1748d98d4c4a7b0ac78f52dad0fd433ff99da3a0f01708`;
  per-form `8a5daade94f8e1e1f7d5dda1885401355d246d4edb51cfc30315b3cb56ab9da4`;
  per-CIK `f76135c794df72db484dd6fbc2c1dd814b37aa014e077a73da0d1291e768baec`.
- Mirror: 9 files as 18 objects under `control/…/a3/`, all `MIRRORED`,
  every one read back equal; 54 GET / 18 PUT / 18 HEAD / 18 LIST, all
  control; credential audit 0.
- `tests/integration/test_a3_regenerate.py`: **20 passed**, offline — the
  planner running with the database, network and assembly disabled, two
  runs byte-identical, a mutated component refused before the planner, a
  moved source refused, the inconclusive-not-mismatch comparison, a target
  outside the pool / already held / duplicated / uncovered / of a foreign
  form or estimate each failing validation, the real plan passing,
  regeneration stopping on an invalid plan, the writer's bytes for one
  target pinned with their digest, the writer and the in-memory bytes
  agreeing, fingerprints separating order from membership, every plan file
  mirrored, and the command planning and mirroring without evidence
  access, refusing a changed component and a moved index.

### B2.13 A3 planning inputs — 2026-09-18

- `evidence build-a3-inputs --database stage9k.db --expect-universe-count 8919
  --expect-universe-sha b8eaed3e… --expect-database-sha … --expect-manifest-sha
  13722e02… --expect-index-sha 3deb46b7…`, 18:39–18:42 UTC: both database
  digests verified before and after (unchanged), the derived-index marker
  verified against the manifest, the index, its recomputed fingerprints and
  its mirrored copy, the frozen resolution against its companion; 0 SEC
  requests, 0 evidence bodies read, 0 evidence writes. Assembly 12.8 s.
- Two assemblies in one process and a second invocation into another
  directory: every component byte-identical, package SHA-256
  `83680eadaa06317c10a0a26e68f5547a022207dc1bc1e5c1283a8427b5db3ce5` three
  times; only the manifest's `timings` differ. The package round-trips to
  equal `PlanningInputs`.
- Coverage: 268,780 months, 6,652 identities, 55 months; `DECIDED` 10,317,
  `COVERED` 16,194 (12,345 under the stricter classification rule),
  `OPEN` 242,269 = `G1_SOLVABLE` 166,075 + `G2_NO_CIK` 28,203 +
  `G3_AMBIGUOUS` 12,085 (5,878 symbol not attaching, 5,807 not credited
  under `SAFE_COMMON_CLASS`, 400 `IDENTITY_AMBIGUOUS`) + `G4_NO_CANDIDATE`
  32,904 + `G5_OTHER` 3,002 (1,793 no listing observation, 1,209
  `MULTI_CLASS_UNASSIGNED`). Raw `UNKNOWN` floor 76,194 against the
  historical 76,029; solvable 166,075 against the historical 165,553 safe
  potential months. Identity states at the month-end: 260,723 `EXACT`,
  6,260 `AMBIGUOUS`, 1,758 `OTHER_OCCUPANT` (78 live identities), 39
  `UNRESOLVED`.
- Reachability: 42,204 symbol-bearing cover rows, 31,464 `EXACT` / 819
  `AMBIGUOUS` / 9,921 `UNRESOLVED`; 28,849 common-stock rows joined; 6,048
  tracked identities on 5,733 issuers: `SAFE_SINGLE` 5,471,
  `SAFE_COMMON_CLASS` 201, `MULTI_CLASS_UNASSIGNED` 21, `IDENTITY_AMBIGUOUS`
  40; 5,720 credited, 0 under `MULTI_CLASS_UNASSIGNED` or
  `IDENTITY_AMBIGUOUS`; 222 multi-identity issuers with 537 identities, 249
  credited; 142 sole identities whose held rows are all non-common remain
  `SAFE_SINGLE` by the frozen rule.
- Candidates: 716,290 catalogue rows → 301,880 that can reach a window
  month-end → 279,772 after 22,108 held; 4,616 issuers; 235,630 carry a
  cover key; 657,826 cover keys over exactly the 166,075 solvable gaps;
  279,448 distinct accessions (324 co-registrant copies kept apart). Forms:
  8-K 210,223, 10-Q 50,762, 10-K 18,504, 20-F 198, 20-F/A 40, 40-F 36,
  40-F/A 9. Yield: 8-K 0.944, 10-Q 0.931, 10-K 0.883, 40-F 0.718, 20-F/A
  0.653, 40-F/A 0.619, 20-F 0.588; mean bytes 8-K 41,625, 10-Q 2,121,395,
  10-K 2,736,244, 20-F 5,460,753.
- The 135 declined map matches: 264 universe rows, 252 open, all
  `G2_NO_CIK`. All 2,871 unresolved identities: 29,674 rows, 28,203 open —
  every `G2_NO_CIK` gap.
- Conflicts (diagnostic; the frozen table untouched): of 54,998 rows with a
  `class_source_accession`, 5,333 are held in V2 and join to the same
  identity with the same acceptance date (0 timestamp disagreements), 785
  held but not joining, 44,625 catalogued but not held by the
  six-per-security baseline, 4,255 absent from the V2 catalogue.
- Mirror: 25 files as 50 objects, all `MIRRORED`, every one read back equal
  to the local file and its descriptor; mirror 1,174 objects; credential
  audit over every log, package file and control file: 0.
- `tests/integration/test_a3_inputs.py`: **37 passed**, offline — the PIT
  cutoff forward and never backward, acceptance date over filing date, a
  filing after the cutoff, a month without a listing observation, a decided
  month, the dashed accession form, `SAFE_SINGLE` and solvable versus
  no-candidate gaps, two genuine common classes both credited, an
  unattributable issuer crediting nothing, the baby bond excluded while the
  common line is credited, a symbol-less row never an observation, the
  foreign filer, no-CIK gaps, ticker reuse covering each occupant from its
  own filings only, the held set on `(cik, accession)` with co-registrants
  apart, candidates excluding held and reaching only open solvable
  month-ends, an out-of-window filing, measured yield and sizes, the status
  partition, round trip, byte-identical double assembly, every source
  binding and fingerprint enforced, tampered components and manifests
  refused, the resolution companion, mirroring every file, and the command
  freezing without planning, refusing a marker that does not describe the
  index, and refusing a differing mirrored marker.

### B2.12 derived index rebuild — 2026-09-18

- `evidence build-index --expect-manifest-sha 13722e02… --expect-trusted 38146
  --expect-database-sha …` in four invocations, 12:19 to 14:47 UTC, every
  one starting from `BASELINE_COMPLETE` verified locally and against its
  mirrored copy, both database digests verified before and after
  (`02a6660b…`, `20a77d24…`, unchanged), 0 SEC requests, 0 evidence `PUT`
  or `DELETE`, credential audit over every log, control file and metadata
  file: 0. Invocations 1 and 2 were `--stop-after 40` (sequential) and
  `--stop-after 300 --prefetch 8` smoke runs; invocation 3 (`--prefetch 12`)
  saturated boto3's default pool of 10 and was killed with `SIGTERM` in its
  seventh batch — SQLite rolled the hot journal back, the ledger stood at
  1,840 `COMMITTED` and `integrity_check` was ok; invocation 4
  (`--prefetch 8`) resumed at 1,840 without a download for any of them and
  ran to completion: 36,306 processed, 36,842,433,576 bytes, 8,468.9 s
  (2 h 21 min), 36,334 `GetObject` calls — 36,306 bodies, 1 marker verify,
  18 mirror reads, 9 reads retried after transport faults — 6 `PUT`, 6
  `HEAD`, 6 `LIST` (all control mirror), 0 discarded bodies. Across all
  four: **38,146 bodies read once, plus at most 262 discarded by the kill**
  — one corpus pass; 0 byte mismatches, 0 digest mismatches, 0 missing.
- Result: 5,733 catalogues parsed (50 name no qualifying filing; 2,052
  reference 2,605 older history files never held; 21 accessions stamped
  differently by two co-registrant catalogues, the later kept); 32,413
  filings parsed, 0 failures, all 32,413 dated `ACCEPTED` from their own
  catalogue's stamp (1,358 accepted after the close and so dated the
  business day before their filing date — the existing 9L.1 rule; 0 dated
  after); 43,001 registered-class rows — 29,999 `COMMON_STOCK`, 4,775
  `NOTE_OR_DEBT`, 2,241 `WARRANT`, 2,207 `UNIT`, 1,394 `PREFERRED_STOCK`,
  1,000 `DEPOSITARY_SHARES`, 778 `UNKNOWN`, 340 `RIGHT`, 267 `ADR_OR_ADS`;
  39,623 `TITLE_ONLY`, 2,526 `TITLE_AND_MEMBER`, 633 `ABSENT`, 145
  `CONFLICTING`, 74 `MEMBER_ONLY`; 42,849 with a `Security12bTitle`, 42,207
  a `TradingSymbol`, 42,691 a `SecurityExchangeName` (NASDAQ 25,235, NYSE
  16,339, NYSE American 1,037, `UNKNOWN` 314, `OTHER` 76); 17 co-registrant
  accessions kept as 29 surplus `(cik, accession)` rows with one distinct
  digest; symbol provenance 30,136 `CORROBORATED` / 2,277 `MISSING`. Form
  counts equal the manifest's exactly: 8-K 20,058, 10-Q 7,334, 20-F 3,040,
  10-K 945, 40-F 627, 20-F/A 346, 40-F/A 63.
- Validation: `integrity_check` ok; 0 filings without identity, 0
  duplicate `(cik, accession)`, 0 security rows without their filing, 0
  malformed accessions; table counts equal the ledger's; the fingerprints
  recomputed from the promoted file equal the mirrored fingerprint file;
  `span_statistics`, `form_value`, `class_breakdown`,
  `catalogue_opportunity` and `held_keys` open the V2 index unchanged
  (`catalogue_opportunity` reports 32,430 downloaded of 716,290 qualifying
  because it joins on accession alone — the 17 co-registrant accessions
  again). Plan A3 was **not** run.
- **V1, for context only** (the lost index): 32,584 filings, 43,163
  security rows, 718,265 catalogue rows, ~229 MB. V2 holds 171 fewer
  filings, 162 fewer security rows and 1,975 fewer catalogue rows, in line
  with the 38 fewer catalogues and 171 fewer documents the V2 baseline
  holds by resolution policy; the 234 MB file carries the 38,146-row
  ledger. No count is an acceptance criterion.
- `tests/integration/test_derived_index.py`: **34 passed**, offline — one
  read per artifact and never a digest, the existing extraction semantics,
  co-registrant rows kept apart, missing cover fields kept missing, the
  frozen input order, digest and size mismatches recording nothing, a
  missing object, resume after an integrity stop, resume without
  re-reading, resumed and uninterrupted fingerprints equal, a different
  manifest refused, a tampered ledger refused, `--fresh`, a completed build
  not repeated, prefetch reading once and fingerprinting identically, a
  stop under prefetch, a failure under prefetch discarding at most the
  depth, a storage fault leaving a resumable build and an untouched
  manifest, malformed catalogues classified, a parser exception ledgered,
  two builds fingerprinting identically, the marker and files agreeing with
  the report, a foreign kind accounted without a read, the consumers,
  snapshot mirroring with the index never mirrored, a second mirror as
  hits, and the command's binding refusals and resume.

### B2.11 full baseline rebuild — 2026-09-16 to 2026-09-18

- `evidence rebuild-baseline --live --expect-universe-sha b8eaed3e… --expect-database-sha …`
  three times against `stage9k.db` read-only; universe digest and both
  database digests verified before each run and at every milestone,
  unchanged throughout (`02a6660b…`, `20a77d24…`).
- Chunks 001–035 `COMPLETE` in order, each with its plans frozen and
  mirrored, its targets derived twice and byte-identical, every new artifact
  read back before its row, every target downloaded and hashed in the
  replay, its prefixes reconciled, its mirror proven (`recovery=proven`).
  Invocation 1 stopped at chunk 003 on a B2 `PUT` timeout (correct; the
  object never landed); invocation 2 resumed 003 as 167 + 669 `CACHE_HIT`
  and ran to 035, then stopped in the terminal walk on a broken stream;
  invocation 3 treated all 35 chunks as no-ops and passed the terminal gate.
- Milestones 005–035: objects = trusted at every one (6,667 … 38,146), 0
  orphans, 0 missing, 0 path violations; mirror audit clean; databases
  unchanged.
- Terminal gate 2026-09-18 00:09 UTC: **38,146 / 38,146 verified from
  downloaded bytes**, 0 hash mismatches, 0 byte mismatches, 0 read failures
  (one read retried); reconciliation 38,146 objects = 38,146 trusted,
  orphans 0/0, path violations 0, zero-byte 0, duplicates 0; final snapshot
  `manifests/evidence-13722e021e2d4e03.jsonl` mirrored; bucket-only recovery
  proof sufficient; `baseline_complete.json` mirrored (`6c25b3c3…`).
- Authoritative V2 baseline: 8,919 identities; 6,048 resolved; 2,871
  unresolved; 5,733 unique filers; 5,733 trusted submissions; 32,413 trusted
  filings; 38,146 trusted; 37,141,434,863 logical bytes; 38,146 manifest
  records; manifest SHA-256
  `13722e021e2d4e03d13784c5c829320bad5b7dc74055378057bf8804d356086b`.
- Network: SEC 37,152 attempts / 36,301 documents / 36,255,728,600 bytes,
  72 `503` and 18 no-response attempts all retried within policy, 0 `403`,
  0 `429`, ticker map never refetched; B2 38,110 PUT (37,045 evidence, 1,064
  control), 140,946 GET, 428,812 HEAD, 34,034 LIST, 3 transport faults, 0
  conflicts, 0 deletes; mirror 1,064 `MIRRORED` / 547 `MIRROR_HIT` / 0
  `CONFLICT`. Credential audit over every log and control file: 0.
- `tests/integration/test_baseline_rebuild.py`: **36 passed**, offline —
  progression and closure over a four-chunk universe, shared filers as one
  catalogue and `CACHE_HIT`, the partial last chunk, no ticker-map refetch,
  unresolved identities without targets, range and order refusals, no-op
  reruns, tampered frozen files, resume mid-chunk, a failing terminal gate
  leaving no marker, a `403` before the next request, `REMOTE_ORPHAN` and
  `REMOTE_UNTRUSTED` never overwritten, a stray object stopping the next
  chunk without a body fetch, clean milestones at listing cost, the
  milestone hook, frozen resolution and ticker-map drift, the per-chunk
  budget, transient and persistent transport faults, integrity never
  retried, the terminal walk's read retry, the mirror's per-chunk contents,
  the deterministic marker as a `MIRROR_HIT`, bucket-only recovery, mirror
  conflicts, structural reconciliation, and the command. Two harvest tests
  added (`refetch_invalid=False`, a shared replay state); two B2.10
  assertions updated to the scoped stop semantics (`REMOTE_ORPHAN` before
  any overwrite; the renamed replay step).

### B2.10 rebuild canary, chunk 000 — 2026-09-16

- `evidence rebuild-canary --live --expect-universe-sha b8eaed3e…` against
  `stage9k.db` read-only; both database digests unchanged before and after
  (`02a6660b…`, `20a77d24…`).
- Preflight: 0 trusted, 0 completed, every artifact prefix empty. Offline
  plans verified against their digests and mirrored, 6 files read back.
- Ticker map fetched once, 797,759 bytes, `82cd5fd9ccffda81…`, preserved
  raw with sidecar. Resolution of all 8,919 identities, deterministic:
  402 `STORED`, 5,646 `SEC_TICKER_MAP`, 2,871 `UNRESOLVED` (135 delisted
  symbols in the map declined); `filer_resolution_v1.jsonl`
  `161429f58606e0c069eb23ca79fc8b9a6aafe65a4b39238f7d8f32a315132c6b`.
- Chunk 000 frozen: positions 0–249, `identities.jsonl`
  `14f41c86200248179992eefb3b5d330e82792f1f0f040d79c1fb8519b22376d2`;
  180 resolved identities over 165 filers. Filing targets: 936 over 936
  `(CIK, accession)` pairs, cap 6, newest first, derived twice identical,
  `0c67536b6cc3c312466dd04659eb600e233bfd32a874f5f6df5890dbae3b2497`.
- Harvest: 165 catalogues (17,319,117 bytes, 185 s) then 936 documents
  (868,387,146 bytes, 1,315 s), every one read back from the bucket and
  hashed before its manifest row. Manifest 1,101 records, 1,101 trusted,
  0 `FAILED`. SEC 1,106 metered attempts (one `503`, two body timeouts on
  20-Fs, one no-response — all retried within policy; no `403`, no `429`).
  Bucket 1,136 PUT / 1,136 HEAD / 2,258 GET / 3 LIST / 0 delete. Mirror
  35 `MIRRORED`, 2 `MIRROR_HIT`, 0 `CONFLICT`. Credential audit: 0.
- First invocation's convergence replay stopped at 754 of 1,101
  `CACHE_HIT` by the bucket's `AccessDenied` — Backblaze's daily download /
  Class B cap, confirmed afterwards by one HEAD and one GET. Checkpoint
  `PASS2_DONE`, stop recorded in its notes.
- Resume (caps removed), same command, 02:46:49–03:14:07 UTC: preflight
  reconciliation clean over 1,101 trusted; mirror 26 `MIRROR_HIT` / 0
  `CONFLICT`; ticker map reused from disk; resolution, identities and
  targets reproduced byte-identical; passes 165 + 936 `CACHE_HIT`;
  convergence **1,101 / 1,101 `CACHE_HIT`, 0 fetches, 0 bytes, 0 PUTs**;
  full reconciliation trusted 1,101 = objects 1,101, orphans 0/0,
  mismatches 0/0, path violations 0, zero-byte 0, duplicates 0,
  885,706,263 logical bytes, every artifact downloaded and hashed;
  checkpoint `COMPLETE` (`accounting.trusted 1101`, `verification.full_corpus
  1101`); final manifest snapshot `4328d3b463ab08875c4dd54ab9519323cc1a33e3cd15f1e7ff3ff7c39fcac886`
  mirrored; recovery proven by the run (54 mirrored objects) and by an
  independent bucket-only script that hashed all 1,101 evidence objects
  against the mirrored manifest. **SEC requests 0; evidence PUTs 0**;
  evidence HEAD 6,606, evidence GET 3,633, control PUT 19, control GET 72,
  LIST 15. Credential audit: 0. Database digests unchanged.
- `tests/integration/test_rebuild_canary.py`: **45 passed**, offline —
  resolution rules and determinism; the pre-manifest read-back (tampered
  bytes → `EvidenceWriteError`, 0 manifest rows, object left in place; the
  HEAD check alone would have trusted them); mirror new/hit/conflict/
  read-back mismatch, unsafe keys and artifact prefixes refused before any
  request, digest-addressed snapshots never overwritten, mirrored files
  invisible to reconciliation; one chunk end to end with recovery proven,
  checkpoint digests, PUT-before-GET ordering, byte-identical frozen files
  across two generations, replay with 0 fetches / 0 PUTs, forms and
  ordering; stops on a non-empty bucket, a V1 checkpoint, a `403` before
  the next request, a persistent failure after two passes, a tampered
  object, a mirror conflict, the request budget; resume after submissions,
  mid-filings, an unrecorded object left as an orphan, a completed rerun
  all hits, first-run spend kept on the checkpoint, no stage demotion in
  mirrored snapshots; V2 zero start; the command refusing without `--live`, on a
  local backend and for any other chunk, and completing a seeded chunk
  with `evidence status` reporting it.

### B2.9X clean-room reconstruction — 2026-09-16

- `stage9k.db` bound read-only: 8,919 identities (5,769 LIVE, 3,150 DELISTED),
  universe digest `b8eaed3e737fb73a3f7288f0f96aa2bed2bef072f977d1abf67439e2af75f8b5`
  — exact match to the frozen value; 402 stored CIKs, 8,517 without;
  `filing_acceptance` 5,889,860 rows; `research_universe_months` 268,780 rows;
  `ftd_source_files` 433. Database digest unchanged after every read.
- `evidence generation-plan` run live (read-only): identity plan
  `3eac451154403f2705cce1679ad1455bdc6df39966f9feba8deebc05eb1c2934`,
  offline targets `c186934b4b638e8ff983f5ed8a67e428ada7d2af2a8c45e109fc84c024014f02`,
  both identical on a second run; production B2 `{'filings': 0,
  'submissions': 0, 'fulltext': 0}`; V2 progress 0 / 0; A3
  `MISSING_PREREQUISITE`.
- Repository archaeology: `PlanningInputs` is constructed nowhere in `src/`;
  the A3 assembly ran from uncommitted working files. `plan.py` holds the
  algorithm; `sample.py`, `expand.py`, `harvest.py`, `sweep.py` hold the
  baseline policy (universe order, chunks of 250, `resolve_ciks` STORED →
  EDGAR → UNRESOLVED, `FILING_FORMS`, cap 6 per security, most recent first).
- `tests/integration/test_generation_plan.py`: **15 passed**, offline —
  universe order and chunking, stored-CIK targets, `EDGAR_REQUIRED` never
  guessed, byte-identical plans and digests, universe digest enforced, zero
  start state, V1 checkpoints over an empty manifest reported inconsistent, a
  supported checkpoint counted, A3 missing with inputs named, an empty bucket
  costing three LISTs, bucket objects reported not adopted, the command with
  no SEC client and no write, a non-empty prefix stopping it, the wrong
  database refused.

### B2.9 migration planner — 2026-09-15

- `tests/integration/test_migration_plan.py`: **33 passed**, offline. Manifest
  replay (failed→downloaded→cache hit→second URL folds to one key; a trailing
  failure untrusts; conflicting bytes across URLs is `CONFLICT`; unsafe keys
  and unreadable lines are counted and excluded); manifest-only plan; metadata
  and verify probes with present, missing, size- and SHA-mismatched copies; an
  unmounted source asked once; a source failing mid-probe keeping two answers
  and marking the rest `UNAVAILABLE`; the source never walked; an empty bucket
  costing three LISTs; remote verified by GET, wrong size without a GET, wrong
  bytes despite a lying metadata claim, orphan, canary object ignored, listing
  failure stopping the planner, no PUT/DELETE ever; precedence and the
  exactly-once invariant; deterministic bytes, digest, batches and summary;
  A3 partition invariants; the command blocked on a missing manifest,
  writing a plan on a present one, and blocking on remote orphans.
- Live, read-only, 2026-09-15: `evidence migration-plan` → **BLOCKED —
  AUTHORITATIVE MANIFEST UNAVAILABLE**; remote `{'filings': 0,
  'submissions': 0, 'fulltext': 0}`; nothing written.

### B2.8 canary harness — 2026-09-15

- `tests/unit/test_b2_canary.py`: **38 passed**, offline. A full run over the
  fake passes every step and cleanup empties the prefix; every object written
  sits under `_canary/<run-id>/` and none under an artifact prefix; a
  truncated upload, a lying GET body, a dead endpoint at preflight and a
  non-empty prefix each stop the run before or at the right step and still
  clean up; cleanup refuses the bucket, the canary root, every artifact prefix
  and multi-run prefixes; `run_live_canary` through `open_evidence_layout`
  never opens the production control root; the command refuses without
  `--confirm` and reports without secrets with it.
- `tests/unit/test_storage_b2.py`: +3 for `NoSuchBucket` (**108 passed**).
- **Live, 2026-09-15**: `evidence b2-canary --confirm` → run
  `b28-20260915T233118Z-5a5c6689`, `CANARY PASSED`, 19 steps ok, 7 objects /
  2,098,604 bytes, 7 PUT / 83 HEAD / 32 GET / 15 LIST / 1 batch DELETE, zero
  SDK retries, 12 s wall; `pytest tests/live --live-b2` → run
  `b28-20260915T233201Z-a9b49b3b`, 1 passed, identical accounting. Output
  searched for both credentials: absent. Bucket afterwards: `filings/`,
  `submissions/`, `fulltext/`, `_canary/` all empty; production control root
  `.evidence/` holds no manifest.

### B2.7 backend implementation — 2026-09-15

- Shared contract: `test_storage_contract.py` now runs 57 cases × 3 backends
  (**171 passed**); `B2EvidenceStorage` over `FakeS3Client` passes every one
  the local and memory backends pass, unchanged.
- `tests/unit/test_storage_b2.py`: **105 passed**, offline — exists/stat/
  read/digest/write/list matrices (404 vs 403 vs 5xx vs 429 vs connection and
  read timeouts vs short body), unsafe keys issuing zero calls for all six
  operations, PUT+HEAD verification with length, metadata and vanished-object
  mismatches, digest from bytes over a lying metadata claim, pagination with
  out-of-order and repeating pages, a sloppy server's segment leak filtered,
  no delete ever issued, secrets absent from `repr`/exceptions/causes/logs,
  and `botocore.stub.Stubber` wire checks of the PUT parameters and the real
  SDK's 404/403/NoSuchKey.
- `test_storage_neutral.py`: the reconciliation matrix now runs over B2 too
  (**105 passed** across memory/local/b2) plus the provenance gate against
  B2: failed upload, truncated upload and failed verification HEAD each leave
  the manifest empty; replay is a cache hit by GET+SHA; a tampered object is
  refetched; extraction reads bucket bytes.
- 0 network requests in any test; no credential other than sentinels.

### B2.6 configuration boundary — 2026-09-15

- `tests/integration/test_storage_configuration.py`: **51 passed**, offline.
  Selector defaulted/explicit/invalid; credentials alone do not select `b2`; a
  local root does not pull a `b2` run back; each missing `B2_*` setting named,
  all at once; six malformed endpoints and six non-bucket-names refused; an
  unfamiliar https host accepted with no derived region; incomplete `b2` with a
  local root available raises and touches neither root; a complete `b2`
  configuration opens the control root and stops at the B2.7 seam; `b2` with
  no or a missing control root raises and creates nothing; a known application
  key absent from `repr`, `str`, `describe()`, four error messages, captured
  logs and every status output; status for local separated, legacy colocated,
  `b2` configured, `b2` missing a setting, `b2` without a control root, and a
  misconfigured `b2` harvest stopping with a `StorageConfigurationError`.
- Every pre-B2.6 evidence suite passed unmodified.

### B2.5 control-plane separation — 2026-09-15

- `tests/integration/test_control_plane.py`: **35 passed**. Artifact root
  removed with the control root intact — manifest entry, checkpoint (stage
  `COMPLETE`), target manifest and fingerprint all read back; every artifact
  operation raises `StorageUnavailableError` and the fake SEC client records no
  further request. Control root removed with the artifacts intact —
  `Manifest.entries`, `load_checkpoint`, `harvest_artifacts` and
  `open_control_root` all raise `ControlPlaneUnavailableError`, no directory is
  recreated, no request is spent.
- The manifest line written under the separated layout equals the line the
  colocated layout writes, `recorded_at` aside; neither root's path appears in
  it.
- A memory backend passes `preflight_corpus` with a one-petabyte reserve: no
  universal disk-capacity requirement remains.
- Every pre-B2.5 evidence suite passed unmodified: 613 tests across the storage,
  harvest, offline, expand, sweep, CLI, targets, plan, dedup, reachability,
  budget, manifest-scale and pagination files.

### B2.4 refactor verification — 2026-09-14

- Final focused storage/evidence pass: **417 passed**, exit 0. Suites:
  `test_storage_contract`, `test_storage_local`, `test_storage_neutral`,
  `test_storage_equivalence`, and `test_sec_evidence_{storage,harvest,offline,expand,sweep}`.
- Pre-commit `make check`: **3,234 passed, 0 failures, 88.22% coverage**, exit 0;
  lint, formatting and strict mypy also passed. `make docs-build` passed.
- Runtime filesystem audit: **0 unjustified artifact leaks**, classified in
  [Storage layout](../storage-layout.md#filesystem-search-audit).
- Read-only database SHA-256 checks matched the supplied baseline:
  - `compounder_radar.db`: `02a6660b81d96a948a1a5b8729290e301cbb9ab26155e5f07c3cf0b6beef7540`
  - `stage9k.db`: `20a77d24a4084caa49af723d488a1c9319562b32a34969b28780adfe898486e4`

### Phase 7F rollout — validated Stage C, against a copy

| | |
| --- | --- |
| Foreign cohort | 762 |
| Fundamentals recovered | 289 |
| Numerical scores | 206 |
| **Current-rank eligible** | **191** |
| Stale scored but excluded | 15 |
| Insufficient | 82 |
| Not eligible | 461 |
| Unsupported sector | 13 |
| Provider unavailable | 0 |

Cadence of the current-rank eligible: 191 `ANNUAL`, 0 `SEMIANNUAL`, 0
`QUARTERLY`. Taxonomy: 147 IFRS, 44 us-gaap.

Foreign entrants: **GFI (#11)** and **ERO (#19)** in the Top 20; DLO, ARIS, CYD,
KGC, IAG in the Top 50; TBBB, B, AU, MTA in the Top 100. Every Top-20 and Top-50
entrant was reconciled against its filed statements.

**CGAU keeps its 73.48 and leaves the ranking** — its newest statement is from
2023, against a 2026 market capitalisation.

### V1.1 → V1.2 parity

1,929 companies scored under both versions with **zero** numeric differences.
Every scoring file is byte-unchanged since the last V1.1 commit.

### Three defects the rollout exposed

Each was caught by running real companies, not by reasoning:

- The composite provider replaced the EDGAR profile wholesale, erasing the
  reporting currency only EDGAR knew. The profile is now merged field by field.
- The enrichment pass re-scored without an FX resolver, turning a complete
  `PRELIMINARY` score into a `FINAL` one missing every currency-sensitive metric
  — verification made the score *worse* for exactly the companies it verified.
- A deposit-funded bank (Kaspi.kz) scored 74.78 and ranked twenty-first because
  both available classifications called it a technology company.
  `domain.statements` now reads the statements instead.

### Liquidity pass economics

Running `update-eligibility-volume` before the metered pass took provider
requests for the 762-company cohort from **762 to 353**.
