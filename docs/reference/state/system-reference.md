---
type: reference
title: System reference
---

# System reference

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

## Architecture

### Two deployables, one repository

A deliberate exception to the one-deployable rule. They live together because the
dashboard's types mirror these endpoints and a response-shape change must land on
both sides in the same commit. **Do not move the frontend to another repository.**

| Deployable | Is | Owns |
| --- | --- | --- |
| `src/stock_screener/` | Python backend, CLI, read-only API | all data, every calculation, every score |
| `frontend/` | the dashboard, Next.js | rendering what the API returns |

A third deployable needs an ADR first and probably its own repository.

### Packages

| Package | Import | Holds | I/O |
| --- | --- | --- | --- |
| `packages/domain` | `domain` | models, metric engine, eligibility, CompounderScore, curves, sectors, statements, cadence, survivorship | none |
| `packages/data-access` | `data_access` | SQLAlchemy models, repositories, session | database |
| `packages/api-clients` | `api_clients` | Alpaca, EDGAR, FMP, research providers, external search, FX | HTTP |
| `packages/research` | `research` | Phase 3 contract, prompt, validation | none |
| `packages/deep-research` | `deep_research` | Phase 6 contract, brief, evidence, provenance, prompt, validation | none |

Placement rule: one caller → a module in `src/stock_screener/`; two or more
callers → a package. Never create one speculatively.

### Application modules

```
src/stock_screener/
  cli.py            every command; the only entry point a job may spawn
  api.py            the read-only API plus the job endpoints
  config.py         the typed settings — the only reader of the environment
  dashboard.py      read models for the dashboard endpoints
  providers.py      provider wiring and composition
  fx.py             rate resolution and storage
  jobs.py           JOB_KINDS, spawn, track
  logging.py        structlog setup
  scanning/         ingestion, scanner, report
  scoring/          engine, enrichment, rankings, report
  research/         candidates, brief, runner, report, store
  deep_research/    preparation, collection, sources, brief, runner, report
  pit/              point-in-time capture, metrics, actions, returns, delistings
  signals/          market-signal derivation from the feature record
  backtest/         readiness harness, score reconstruction, historical securities
```

### Frontend routes

`/` · `/stocks/[ticker]` · `/watchlist` · `/jobs` · `/research` ·
`/research/[ticker]`

## Score definitions

### Versions

| Version | State | What it is |
| --- | --- | --- |
| `COMPOUNDER_V1` | history only | the original rules |
| `COMPOUNDER_V1_1` | history only | V1 plus three guards; no weight or curve changed |
| `COMPOUNDER_V1_2` | **current** | V1.1's formulas exactly, plus one ranking-admission policy |

`CURRENT_SCORE_VERSION = COMPOUNDER_V1_2`, in
`packages/domain/src/domain/scores.py`.

**V1.1's guards:** redistribution capped at a 1.15 uplift; acceleration credit
withheld from a rebound against a flat three-year trend; revenue growth plus
acceleration capped where growth does not persist.

**V1.2's policy:** a score built on `STALE` fundamentals is excluded from current
rankings. Every formula, curve, weight, threshold and penalty is V1.1's. It
needed a version because it changes what a ranking *is*, not because a number
moved.

### Components

| Component | Points |
| --- | --- |
| Growth | 35 |
| Financial Quality | 25 |
| Valuation | 25 |
| Market Confirmation | 15 |

Risk penalties are applied after; full rules in
[CompounderScore](../compounder-score.md).

### Scoring status

`SCORED` · `INSUFFICIENT_DATA` · `UNSUPPORTED_SECTOR` · `NOT_ELIGIBLE` · `ERROR`.
`final_score` is a number only for `SCORED`.

### Freshness

`CURRENT` · `STALE`. Recorded on the snapshot, never derived by the reader,
because the bound scales with reporting cadence. `domain.is_rank_eligible` is the
single place the question is answered. Rows written before migration `0020` read
as `CURRENT`.

| | Stale score |
| --- | --- |
| Numerical score | kept |
| Stock detail page | shown, with a notice |
| Research and Deep Research | available |
| Historical snapshots | untouched |
| Current rankings — all four views | excluded |

### Ranking views

`rankings` (top) · `hidden-gems` · `wrong-price` · `improving`. All four are
current views and all four exclude stale scores.

## Data contracts

### Domain enums

| Enum | Members |
| --- | --- |
| `ScoringStatus` | `SCORED`, `INSUFFICIENT_DATA`, `UNSUPPORTED_SECTOR`, `NOT_ELIGIBLE`, `ERROR` |
| `Freshness` | `CURRENT`, `STALE` |
| `ExclusionReason` | `PRICE_BELOW_MINIMUM`, `MARKET_CAP_BELOW_MINIMUM`, `LOW_LIQUIDITY`, `INACTIVE`, `UNSUPPORTED_SECURITY_TYPE`, `UNSUPPORTED_CURRENCY`, `MISSING_REQUIRED_DATA` |
| `PeriodCadence` | `QUARTERLY`, `SEMIANNUAL`, `ANNUAL`, `UNKNOWN` |
| `StatementProfile` | `GENERAL`, `FINANCIAL_INSTITUTION` |
| `MarketCapSource` | provenance of a market cap; `CALCULATED` is withheld from 20-F/40-F filers |
| `VolumeBasis` | which tape a liquidity figure came from |

Anything a package exports lives in its `__all__`. Reaching into a submodule from
outside is a bug.

### Eligibility thresholds

`min_price` 2.0 · `min_market_cap` 100,000,000 · `min_avg_dollar_volume`
1,000,000 · `min_trading_days` 20. Defaults mirror `.env.example`; the
application builds `EligibilityThresholds` from `Settings`.

### Prompt versions

`research.CURRENT_PROMPT_VERSION = RESEARCH_PROMPT_V2` ·
`deep_research.CURRENT_DEEP_PROMPT_VERSION = DEEP_RESEARCH_PROMPT_V2`. A prompt
version change invalidates the deep-research cache.

### API surface

Read-only unless marked.

```
GET    /health
GET    /api/companies
GET    /api/companies/search
GET    /api/companies/{ticker}/score
GET    /api/scan
GET    /api/rankings
GET    /api/rankings/hidden-gems
GET    /api/rankings/wrong-price
GET    /api/rankings/improving
GET    /api/rankings/{view}/export
GET    /api/stocks/{ticker}
GET    /api/stocks/{ticker}/research
GET    /api/deep-research/{ticker}
GET    /api/deep-research/{ticker}/history
GET    /api/deep-research/reports/{report_id}
GET    /api/watchlist
POST   /api/watchlist/{ticker}          write
DELETE /api/watchlist/{ticker}          write
GET    /api/jobs/kinds
POST   /api/jobs                        write, spawns a process
GET    /api/jobs
GET    /api/jobs/{job_id}
```

### Job kinds

`daily` · `scan` · `score` · `enrich` (spends money) · plus the research kinds.
The map in `src/stock_screener/jobs.py` is the entire allowlist.

### CLI

`update-universe` · `update-market` · `update-eligibility-volume` ·
`update-benchmark` · `update-fundamentals` · `scan` · `run-scan` · `score` ·
`enrich` · `rankings` · `hidden-gems` · `wrong-price` · `improving` · `explain` ·
`run-daily`, plus the `research` group (`candidates`, `brief`, `update-filings`,
`update-filing-text`, `run`), the `deep-research` group (`prepare`, `run`)
and the `evidence` group (`status`, `sample`, `harvest`, `harvest-manifest`,
`sweep`, `migration-plan`, `generation-plan`, `b2-canary --confirm`,
`rebuild-canary --live`, `rebuild-baseline --live`).

### Paper runtime fill settlement

Added with P1-T10 on 2026-12-02, after this page was moved. Detail:
[paper operations](../paper-operations.md#every-fill-admitted-once-in-execution-time-order-p1-t10).

`RUNTIME_FILL_SETTLEMENT_V1` (`paper_runtime/settlement.py`,
`RuntimeSubmissionAuthority.settle`) is how the runtime books its venue fills:

- An order is outstanding while the execution journal does not hold it
  terminal with every fill applied.
- A batch is admitted only when every outstanding order is terminal at the venue
  and its listed executions sum to the venue's filled quantity. Until then
  nothing of it is admitted.
- Its fills are admitted in execution-time order across orders, ties broken by
  execution id, after a rehearsal on a copy of the ledger. A refused batch writes
  nothing.
- Settlement runs under the run lease, in every mode: after the execution run's
  last order, and at the start of every later run, before the health gates.

| Refusal code | Meaning |
| --- | --- |
| `FILL_ADMISSION_WOULD_REGRESS` | a fill takes effect before an event the book or the execution journal already holds |
| `FILL_ADMISSION_REFUSED` | accounting would refuse a fill for another reason, or its time cannot be read |
| `FILLS_AWAITING_SETTLEMENT` | an execution found an earlier batch outstanding; no new plan is sized |

The operational reconciliation (`AlphaTraderPaperOperationsEnvironment.reconcile`)
has three verdicts:

| Verdict | `may_execute` | When |
| --- | --- | --- |
| `RECONCILED` | true | nothing outstanding, no break |
| `PENDING_SETTLEMENT` | true | orders outstanding; every position difference lies within what their buys and sells can explain |
| `BREAKS_BLOCKING` | false | any break, an unresolved submission, or a refused settlement |

The result also carries `pending_settlement_orders`,
`positions_pending_settlement` and `pending_position_findings`. A working order
belongs to the runtime when its client order id is the one derived from an
order in the runtime's own execution journal.

### Paper deployment staging

Added with P1-T3 on 2026-12-02, after this page was moved. Detail:
[paper operations](../paper-operations.md#staging-a-deployment-for-review-p1-t3).

`PAPER_DEPLOYMENT_STAGING_V1` (`paper_runtime/deployment_plan.py`,
`paper-ops deployment-plan --out <dir>`) writes a staging directory and never
the operations root:

| File | Contract |
| --- | --- |
| `runtime/<artefact>.json` | each of the six operator artefacts in its existing `OPERATOR_AUTHORED_RUNTIME_INPUTS_V1` file format |
| `evidence/instrument_mapping.json` | `ALPACA_PAPER_INSTRUMENT_MAPPING_V1`, every record |
| `MANIFEST.json` | `version`, `staged_at`, `code_commit`, `approved: false`, `installed: false`, `target_binding` (version, fingerprint, runtime id, account and strategy fields, generations), `evidence` (account and asset reads: fingerprint, read time, request id; under the asset read, `repeated_symbols` with a `count` and, per symbol, the asset id `kept`, its `kept_status` and the ids `set_aside`, added by P2-T10; the identity source, date and count), `reviewed_source`, and `files` (artefact, path, `sha256`, fingerprint, binding field) |
| `REVIEW.md` | human-readable; not a contract |

| Refusal code | Meaning |
| --- | --- |
| `DEPLOYMENT_STAGING_REFUSED` | `--out` inside the root or non-empty without `--overwrite`; no candidate identities; a reviewed artefact missing |
| `DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH` | a reviewed risk policy or grant that does not digest to what it records or to what the code expects |
| `DEPLOYMENT_VENUE_UNREADABLE` | the venue's instrument list could not be read, or lists one symbol with more than one active asset. Since P2-T10 a symbol listed more than once otherwise keeps its one active row, or with none active its lowest asset id |

### Paper deployment install

Added with P1-T4 on 2026-12-02. Detail:
[paper operations](../paper-operations.md#installing-a-reviewed-deployment-p1-t4).

`PAPER_DEPLOYMENT_INSTALL_V1` (`paper_runtime/deployment_install.py`,
`paper-ops deployment-install --from <staging-dir> [--confirm]`) consumes a
`PAPER_DEPLOYMENT_STAGING_V1` directory. It adds no binding version.

| Step | Writes |
| --- | --- |
| plan (no `--confirm`) | nothing |
| 1 | `runtime/symbol_mapping.json`, `deployment_universe.json`, `deployment_capability.json`, `strategy_authorization.json`, `account_identity.json`, each byte-identical to the staged file |
| 2 | one `revise_deployment` record: `PAPER_OPERATIONS_RUNTIME_BINDING_V4`, `predecessor_fingerprint` the active binding, `account_binding_fingerprint` the predecessor's unchanged |
| 3 | `runtime/risk_policy.json`, the approved `paper_risk_policy_v2()` body |

It supersedes a V1 or V4 binding only. A re-run after success writes nothing.
A re-run after an interrupted install resumes. If step 2 completed, only
step 3 remains.

| Refusal code | Meaning |
| --- | --- |
| `DEPLOYMENT_INSTALL_REFUSED` | no staging directory, one inside the root, no readable `PAPER_DEPLOYMENT_STAGING_V1` manifest, or a V2/V3 predecessor |
| `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` | a file that does not match the manifest or fails its reader; artefacts that disagree; a risk policy that is not the approved one; an identity that is not the bound account's |
| `DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE` | the staged grant does not authorise the staged strategy over the staged universe |
| `DEPLOYMENT_TARGET_MISMATCH` | the manifest was staged against another binding |
| `DEPLOYMENT_RUNTIME_NOT_QUIESCENT` | armed, a run holds the lease, a decision is not terminal, a submission is unresolved, an order is unsettled, or one of those stores cannot be read |
| `DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT` | a V1 root holds any risk policy, or a V4 root holds one that is not the staged policy |
| `DEPLOYMENT_INSTALL_INTERRUPTED` | a step failed after the first write; the message names the step, the binding left active, and the code composition refuses it with |

### Paper deployment grant

Added with P1-T11 on 2026-12-03. Detail:
[paper operations](../paper-operations.md#drafting-the-strategy-grant-for-a-staged-universe-p1-t11).

`paper_runtime/deployment_grant.py`
(`paper-ops deployment-grant --staging <dir> --approved-by <name> [--confirm]`)
drafts a `STRATEGY_DEPLOYMENT_AUTHORIZATION_V2` grant for the universe in a
`PAPER_DEPLOYMENT_STAGING_V1` directory. It adds no contract version: the grant
contract and the manifest's shape are unchanged. It writes only the staging
directory:

| File | Change |
| --- | --- |
| `runtime/strategy_authorization.json` | the drafted grant; `supersedes` is the grant staging copied |
| `evidence/superseded_strategy_authorization.json` | new: the grant staging copied, byte for byte |
| `MANIFEST.json` | the `STRATEGY_AUTHORIZATION` row's `sha256`, `fingerprint` and `binding_field`; a new `SUPERSEDED_STRATEGY_AUTHORIZATION` row (binding field `""`) |
| `REVIEW.md` | the *Strategy authorisation* section and the opening line |

| Refusal code | Meaning |
| --- | --- |
| `DEPLOYMENT_GRANT_REFUSED` | empty `--approved-by`; staging directory absent, inside the root, without a staging manifest or `REVIEW.md`; a superseded grant already kept; a write target resolving outside the directory; a write that stopped part-way |
| `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` | a listed file that is missing, outside the directory, or does not match its SHA-256 or its fingerprint; an unknown or repeated manifest row; a risk policy that is not the approved one; a strategy this build does not produce; a directory that changed after it was verified |

### Paper operational calendar

Added with P1-T17 on 2026-12-05. Detail:
[paper operations](../paper-operations.md#calendar-versions-p1-t17).

`paper_runtime/operational_calendar.py` declares each version as a
`CalendarDeclaration`. `CURRENT_CALENDAR` is the one `run-due`,
`runtime-status`, `runtime-smoke`, the scheduler tick and soak V2 read.

| Version | Range | Fingerprint (`calendar_fingerprint`) | Status |
| --- | --- | --- | --- |
| `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1` | 2026-10-12 to 2027-03-31, 117 sessions | `582eebd1b4f1d1642368ee9c7d5da66d6f8aa8aa9a185bb61cb1fa76ae9e478c` | kept, never edited |
| `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1` | 2026-10-12 to 2028-03-31, 371 sessions | — | current |

## Database migrations

Head is **`0030`**. One revision per schema change; the chain is linear.

| Rev | Adds |
| --- | --- |
| `0001` | initial schema — `companies`, `financial_snapshots`, `price_history` |
| `0002` | `reporting_currency` |
| `0003` | consolidated average daily share volume |
| `0004` | `score_snapshots` — one score per company per day per version |
| `0005` | `benchmark_prices` |
| `0006` | point-in-time share counts and market-cap provenance |
| `0007` | gross-profit basis — which concept produced the figure |
| `0008` | `research_reports` |
| `0009` | `filings` |
| `0010` | `filing_excerpts` |
| `0011` | `watchlist` |
| `0012` | `jobs` |
| `0013` | `deep_research_reports` |
| `0014` | external collection reuse |
| `0015` | score coverage — market run or single company |
| `0016` | `score_snapshots.exclusion_reasons` |
| `0017` | `fx_rates`; splits reporting currency from quote currency |
| `0018` | `period_start` and `cadence`; existing rows backfilled `QUARTERLY` |
| `0019` | `statement_profile`, `consolidated_avg_volume`, `volume_source` |
| `0020` | score freshness; NULL reads as `CURRENT` |
| `0028` | `universe_membership` — effective-dated membership verdicts against both identity kinds, with the confidence behind each. Additive; no existing table touched |
| `0029` | `pit_feature_snapshots` and `pit_signal_snapshots` gain dual identity |
| `0030` | `listing_source_files`, `listing_observations` — free monthly venue evidence |
| `0027` | `security_identifiers`, `ftd_source_files`, `ftd_identity_observations` — the identity layer. Relaxes `historical_securities.cik` to nullable and opens `forward_returns` to a second identity with a check constraint and two partial unique indexes. Rebuilds two tables; see the safety note below |
| `0026` | `historical_securities` and its `historical_observations`, `historical_prices`, `historical_corporate_actions` children — delisted names keyed by CIK, separate from `companies`. Additive, no `batch_alter_table` |
| `0025` | `delistings` — the securities that left the market, keyed by ticker because they have no company row |
| `0024` | `forward_returns` — what a security did at 1/5/20/60/120 sessions from an observation date |
| `0023` | `filing_acceptance` — when the SEC accepted each filing, so availability is judged by instant rather than by date |
| `0022` | `pit_signal_snapshots` — the derived market-state layer, append-only and versioned |
| `0021` | the point-in-time layer — `pit_capture_runs`, `pit_score_snapshots`, `pit_feature_snapshots`, `fundamental_observations`, `universe_events`, `corporate_actions` |

### Tables

`companies` · `financial_snapshots` · `price_history` · `benchmark_prices` ·
`fx_rates` · `score_snapshots` · `filings` · `filing_excerpts` ·
`research_reports` · `deep_research_reports` · `watchlist` · `jobs`

Phase 8B's append-only layer, beside them: `pit_capture_runs` ·
`pit_score_snapshots` · `pit_feature_snapshots` · `fundamental_observations` ·
`universe_events` · `corporate_actions`

Phase 8C adds one more: `pit_signal_snapshots`.

Phase 8I adds the historical-security layer, separate from every table above:
`historical_securities` · `historical_observations` · `historical_prices` ·
`historical_corporate_actions`.

Phase 9A adds the identity layer over it: `security_identifiers` (dated CUSIP,
ticker and venue intervals against a stable `security_id`) and the evidence they
are built from — `ftd_identity_observations` and `ftd_source_files`.

### The migration safety rule

**Never verify a migration against `compounder_radar.db`.** Use a temporary
database or a throwaway copy.

A migration is not only DDL: `batch_alter_table` rebuilds a table on SQLite, and
dropping `companies` under enforced foreign keys cascades through every child
declaring `ON DELETE CASCADE` — price history, fundamentals, scores, filings,
excerpts, both research tables and the watchlist. Migration `0017` did exactly
that and deleted about 1.6 million rows from the primary database. That is why
`tests/integration/test_migrations.py::test_migrating_a_populated_database_preserves_its_rows`
exists.

**`0027` rebuilds two tables, and one of them is a parent.** Making
`historical_securities.cik` nullable needs a SQLite table rebuild, and that table
has three children declaring `ON DELETE CASCADE`. The revision disables foreign-key
enforcement for the rebuild — which SQLite's own documentation prescribes — and the
subtlety that makes it dangerous is that `PRAGMA foreign_keys` is **silently
ignored inside a transaction**, which Alembic normally has open. The naive version
appears to work, does nothing, and cascades. `_disable_foreign_keys` commits at the
driver level first and then *verifies* the pragma took effect, raising rather than
proceeding if it did not: a migration that cannot make itself safe must fail loudly.
`tests/integration/test_migrations.py::test_the_identity_migration_preserves_a_populated_historical_security`
is the proof on the real upgrade path. The `forward_returns` rebuild needs no such
care — nothing has a foreign key *to* it, so dropping it cascades to nothing.
