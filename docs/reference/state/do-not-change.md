---
type: reference
title: Things explicitly not to change
---

# Things explicitly not to change

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

Not a backlog. These exclusions are deliberate.

**Do not build without being asked:**

- a live broker adapter, or an external paper brokerage of any kind — not even
  read-only. The broker is deterministic and local, and external brokerage comes
  only after the internal semantics are frozen
- randomness in a paper fill, under any name
- a market-impact model, latency simulation, queue position, hidden liquidity,
  venue routing or auction behaviour — each is a new engine version, never an
  edit to V1.1
- any execution-parameter optimisation, or a friction value calibrated from a
  strategy's returns
- a negative slippage, a price-improvement branch, or a participation ceiling
  above 1
- reviving an expired DAY order, or any order that spans two sessions
- a next-session rule other than the explicit calendar — never `date + 1`
- posting spread, slippage or shortfall into the accounting book as an expense:
  the price the book paid already contains it
- TWAP, VWAP scheduling, participation algorithms, smart routing or icebergs
- a broker that maintains its own cash, positions, P&L or buying power
- an unauthorised-order path: no `force`, no `unsafe_submit`, no arbitrary submit
- an accounting path that writes a risk target into a holding, or any `apply` /
  `execute` seam between `portfolio_risk` and `portfolio_accounting`
- a reconciliation auto-repair, an "adopt external" flag, or a cash tolerance
  defaulted to anything but zero
- **live trading, in any form**: no `USE_LIVE`, no `--live`, no `mode=live`, no
  `fallback_to_live`, no live host in the allow-list, no live key prefix accepted,
  and no third `ExecutionVenue` member
- treating an unrecognised host, key prefix or environment name as paper: the
  default is refusal, because the cost of guessing wrong is a real order
- a retry of a mutating broker request, or any generic retry helper that could be
  pointed at one
- a generated client order id — a UUID, a counter, or anything carrying a clock:
  it must be derived from the local order id so a crash cannot orphan an order
- downgrading `REMOTE_STATE_UNKNOWN` to `NOT_SUBMITTED`, or submitting an order
  while its earlier intent is unresolved
- a fallback from an identity's declared venue symbol to its display ticker, or a
  default branch in the provider status map
- substituting zero for a fee the venue did not state, or an empty list for a
  position read that failed
- an account funding, transfer, close-all, liquidate, flatten, replace or amend
  call, or a streaming subscription
- persisting or logging a credential, authorization header, token or cookie, or
  writing an account number into a report
- an HTTP client imported anywhere in `execution/` outside `execution/external/`
- `trust_env=True` on the paper transport's client, or any client construction
  that lets `HTTPS_PROXY` / `ALL_PROXY` re-route a submission
- `follow_redirects=True` on the paper transport, or following a 3xx on any
  mutation
- a second `BrokerTransport` implementation that is not host-locked in its
  constructor, or any way to re-point an existing transport after construction
- a retry loop inside the transport module, for any HTTP method
- classifying a local failure — a serialisation error, a host-lock violation —
  as a transport outcome: it would be marked ambiguous and strand an intent
- rendering an exception's message, a request URL, or any request header into a
  detail string, an evidence body or an artefact
- fingerprinting a request: the evidence digest is over the response only,
  because the request carried the credential
- a response-header deny-list in place of the allow-list
- reusing `alpaca_api_key` / `alpaca_secret_key` as paper trading credentials:
  they are a market-data credential and `alpaca_trading_base_url` defaults to the
  live host
- making `ALPACA_PAPER_ACCOUNT_ID` optional: authenticating against some paper
  account proves nothing about whether it is this book's
- filtering provider fill activities by anything but the provider `order_id`, or
  adding a client-order-id fallback to that path
- admitting a returned activity without checking it names the order it was
  requested for: an ignored query filter is invisible in the response
- adopting a cancellation from a mutation's status code instead of reading the
  order back, or cancelling by any identifier but the provider order id
- a paper-environment gate satisfiable from configuration, or any constructor on
  `ProviderPaperEnvironmentProof` that takes `Settings`
- reading an endpoint a second time to fingerprint it: the digest must come from
  the response whose values are reported
- labelling a `status=all` order listing as open or working orders
- clearing, cancelling or liquidating pre-existing paper positions the user owns
- a third `OperationsMode` member, or any live operations mode
- an operational default other than `NOT_ARMED`, or a missing/corrupt control
  state that resolves to anything but `KILLED`
- an arming grant that authorises a security, a quantity or an order, or one
  covering a wildcard account
- a kill that liquidates a position, cancels an order it cannot prove it owns,
  or requires the provider to be reachable before becoming durable
- resuming from `KILLED` by restarting a process, or any outgoing edge from
  `RunState.KILLED` in the transition table
- caching kill-switch permission for the duration of a run instead of re-reading
  it before every order
- a generated (non-derived) operations run id, or a run id that includes a clock
- taking a stale run lease on age rather than recovering the recorded run
- a `DEGRADED` health state that permits a mutation, or treating a required
  check that did not run as passed
- falling back to `LOCAL_DETERMINISTIC_PAPER` when the external venue is
  unreachable
- backfilling a missed scheduled slot, or submitting a plan built for an earlier
  session
- isolating a `REMOTE_STATE_UNKNOWN` so other names keep trading
- an incident that resolves itself automatically, or any operational auto-repair
- widening `CRITICAL_AUTO_KILL_REASONS` to ordinary trouble such as a stale
  input or an unreachable provider
- writing operational control state into the evidence, research, accounting or
  execution-journal namespaces
- a control-state write that is not read back and verified
- closing a canary position with a cancel, a close-all or a liquidation instead
  of a compensating authorised order
- a canary that calls the transport directly to trade rather than originating
  from an accounting-V2 book and an authorised plan
- concluding "no fill" from one empty activities read: the venue reports an order
  filled before its FILL activity is queryable
- a randomly generated canary plan id: it must be run-scoped and derived, so a
  retry within a run stays idempotent
- a venue-level fractional default standing in for the instrument's own
  `fractionable` flag
- substituting an observed fee for a declared one, or letting a declared cash
  tolerance change the global default away from zero
- a session that mixes `LOCAL_DETERMINISTIC_PAPER` and `EXTERNAL_PAPER` fills, or
  any fallback from one venue to the other
- widening `EXECUTION_MANIFEST_V1_1` to describe the external adapter: a V1.1
  engine has none, and each manifest version keeps its own answers
- any claim that a paper fill demonstrates a trade was achievable
- a second supported corporate action, tax lots, FIFO or specific-lot
  identification — each is a new cost-basis version, never an edit
- a SQLite or SQLAlchemy ledger backend; the file format is what makes the
  append-only guarantee structural rather than a matter of discipline
- an automatic V1-to-V2 accounting migration, or any migration from a V1
  snapshot: the per-owner bases are not in it and must not be fabricated
- a head anchor that can move backward, or an optional-anchor commit path
- a network client inside `portfolio_accounting`; a remote external anchor
  implements `ExternalAnchorSink` outside the package and is injected
- any claim that local files alone make the ledger rollback-proof
- a second LLM provider, or a second execution path for a job
- scheduled or automatic deep research, report diffing, alerts, notifications
- charts, portfolios, positions, price targets
- authentication or deployment config
- filing exhibits, 6-K exhibit discovery
- converting *statements* into another currency
- annual or semiannual period semantics, ADR ratio lookup
- reading filing documents to recover figures the companyfacts API omits

**Do not touch:**

- B2.4 through B2.7 leave `COMPOUNDER_V1_2`, `MARKET_SIGNALS_V1`,
  `ResearchUniverseMonth`, PIT identity semantics, Plan A3, forward returns,
  price history and database schema frozen. No BEK access, no credentials
  created, no corpus migration. B2.7 adds `boto3` as the one cloud SDK.
- **The SEC/PIT evidence program is closed (B2.18).** No SEC evidence
  acquisition — no baseline expansion, A3 continuation or A4, no ticker-map
  or submissions refresh for the frozen window — without an independently
  reviewed correctness defect. `residual_sec_forensic_plan.jsonl` is never
  executed. `PIT_RESEARCH_DATASET_V2` and `BACKTEST_DATA_CONTRACT_V1` are
  read through `load_contract`; research code that bypasses the contract's
  bindings is a defect.
- **The R1.2 result and its criteria (R1.2).** The five falsification criteria
  and their thresholds are frozen and were not revised after the measurements.
  `COMPOUNDER_QUARTERLY_TOP_DECILE_V1` is not re-specified, and no second
  rebalance frequency, selection fraction, weighting, cost level, buffer or
  minimum-holding rule is tried on the strength of R1.3's findings.
  2025-01…2026-03 is never described as confirmation of H1.
- **The prospective runner and its activation (R1.7).** The activation record
  and the arm record are written once and never rewritten; the activation instant
  comes from the runtime clock and cannot be supplied; the first eligible
  decision is derived by the protocol and never manually assigned. The runner
  must never gain an order-submission capability, a `force` parameter, or a
  broker credential, and `NYSE_SESSION_CALENDAR_V1` must keep reproducing every
  frozen benchmark session. A missed arm cutoff skips its quarter permanently —
  a reconstruction is a backtest and may never enter the confirmatory sample.
  Prospective state stays out of `research/r1_*`.
- **The H2 candidate and its prospective protocol (R1.6).**
  `H2_MEMBERSHIP_STABILITY_CANDIDATE_V1` is frozen with `ONE_DECILE_HYSTERESIS_V1`
  unchanged, and historical development on it is closed: no further retention
  width, frequency, weighting or holding rule under this candidate id.
  `H2_PROSPECTIVE_SHADOW_PROTOCOL_V1` fixes four transitions, four paired
  criteria and the rule `P1 AND P2 AND P3 AND P4` before any observation; none
  of these may be revised once the window opens, the historical 28.23% and the
  legacy 1.95× are never prospective thresholds, and performance never enters
  the verdict. No historical subperiod is relabelled, no reconstruction counts as
  prospective, and no frozen decision packet is ever rewritten. Broker paper and
  live capital are unauthorised, and `prospective_protocol` must never gain an
  import that lets it simulate, fetch or trade.
- **The R1.5 result and its criteria (R1.5).** The four criteria, their
  thresholds and the aggregate rule were fixed before execution and are not
  revised after it. `ONE_DECILE_HYSTERESIS_V1` is not re-specified, no second
  band width, cadence, weighting, holding period, fixed position count, turnover
  penalty or score smoothing is tried under the H2 name, and the specification
  is not run again — `r1_5_execution_state.json` refuses it. The result is never
  described as confirmation, out-of-sample or a clean holdout, and 1.95× stays
  out of the verdict. Any new rule needs a new hypothesis id and its own
  preregistration.
- **The H2 preregistration (R1.4).** `H2_MEMBERSHIP_STABILITY` and
  `ONE_DECILE_HYSTERESIS_V1` are frozen: one entry threshold, one retention band
  of two selection widths, one frequency, one weighting, one execution rule, one
  cost level. The four criteria, their thresholds and the aggregate rule
  `C1 AND C2 AND C3 AND C4` are fixed and are not revised after the result.
  1.95× is a diagnostic and never an H2 criterion. No historical subperiod is
  relabelled as an H2 holdout, and a historical H2 run is never called
  out-of-sample, clean-holdout or prospective confirmation. `verify_h2` enforces
  all of it and has no `--force`; `membership_hypothesis` must never gain an
  import that lets it price or simulate.
- **The R1.3 forensic record and what it withheld (R1.3).** The turnover
  definition, the membership-change floor and the cause attribution stand as
  measured; the C3 threshold is not altered retrospectively; R1.2's
  four-of-five is not re-read as H1 passing, because the specification states no
  aggregate rule and none has been invented. Above all, **no numeric rule may be
  taken from R1.3's boundary or rank-move distributions.** R1.3 chose none on
  purpose — they are the outcome a stability rule would be judged against — and
  R1.4 must state its rule before evaluating it. `turnover_forensics` must never
  gain an import that lets it simulate.
- **The R1.1 hypothesis and the R1.2 specification (R1.1).**
  `r1_1_hypothesis.json` and `r1_2_experiment_spec.json` are frozen. Their
  rules, thresholds and falsification criteria are not edited after the fact,
  and R1.2 does not try a second frequency, fraction, weighting or cost level
  alongside the one they name. The 2025-01…2026-03 interval is never described
  as untouched confirmation of anything derived after R1.0 read it.
- **The R1.0 research protocol (R1.0).** `research_split_v1.json` and
  `r1_0_preregistration.json` are frozen: their boundaries, strategy
  definitions, execution rule, cost assumption, terminal-leg policy, metric
  set and benchmark are not edited after the fact, and a changed definition is
  a new strategy version with its own preregistration. The holdout is not
  re-read under a definition altered after seeing it. No parameter, threshold,
  top-N, horizon or cost-level search; no signal combination; no sector logic;
  no second cost level reported in place of the preregistered one. Negative
  results stay in `research_ledger.jsonl`.
- any scoring file, without a new `score_version` and a doc change in the same
  commit
- a Phase 3 enum or class — `deep-research` imports them, never extends them
- `uv.lock` by hand — use `uv add` / `uv remove`
- `.github/workflows/` — ask first
- the frontend's location — it stays in this repository
- `compounder_radar.db`, for any migration verification

**Never:**

- read `os.environ` directly — add a typed field to `config.py` and a line in
  `.env.example`
- commit a secret, in code, tests, fixtures or docs
- leave a failing or skipped test without saying so explicitly
- let a calculated figure become indistinguishable from a supplied one
