---
type: reference
title: Frozen decisions
---

# Frozen decisions

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

### B2 evidence storage boundary

- Artifacts under `filings/`, `submissions/` and `fulltext/` use `EvidenceStorage`.
  Manifest JSONL and all other control-plane files remain local in B2.4.
- Definite absence is distinct from unavailable storage. Parser I/O failures
  now propagate intentionally, protecting PIT evidence from silent omission.
- Unsafe manifest keys are path violations only, never normal missing artifacts.
  Subset audits list touched artifact prefixes against the whole trusted set.
- **ETag is never evidence SHA-256**, including for any future backend.
- No object-store backend or evidence migration is part of this checkpoint.

### B2.5 control plane

- **The control plane has its own root.** `SEC_CONTROL_DIR` names where the
  manifest, checkpoints, plans, the reserved migration ledger and the derived
  index live; `EvidenceControlRoot` is the only way to reach them and it holds
  paths, never artifacts. Unset means the legacy colocated layout beneath
  `SEC_EVIDENCE_DIR`, which every command reports as a shared failure domain.
  The fallback is transitional.
- **Neither root is ever created.** An unreachable control root raises
  `ControlPlaneUnavailableError`; an unreachable artifact root raises
  `StorageUnavailableError`. Nothing conjures a directory on the boot disk to
  stand in for a volume that is not mounted.
- **Unwritten is not gone.** A manifest or checkpoint whose directory is present
  but which has not been written reads as empty or unattempted; one whose
  directory is missing raises. A vanished control plane never presents as a
  project that has done nothing.
- **The manifest records which artifact, never where.** `Entry.path` is an
  artifact-plane key; the same line is written whichever backend stored the
  bytes, and no control-plane operation lists or reads the artifact namespace.
- **Capacity is a local-backend question.** `EvidenceStorage` carries no
  free-space operation; `LocalEvidenceStorage.free_bytes()` and the
  `LocalCapacity` protocol do, and `preflight_corpus` asks only a backend that
  can answer. The corpus reconciliation gate runs against every backend.
- **`sec_evidence_index_v2.db` is rebuildable, not evidence.** The manifest plus
  the artifact corpus is the source of truth; the index is a local cache under
  `derived/` and is never mirrored. Only its small build metadata — bindings,
  table counts, semantic fingerprints, the index file's digest — is mirrored,
  so a later phase can prove which index it read (B2.12).

### B2.6 backend selection and credentials

- **The backend is selected, never inferred.** `SEC_STORAGE_BACKEND` is
  `local` or `b2`; B2 credentials do not choose `b2` and their absence does not
  choose `local`. Unset means `local` for configurations that predate the
  setting, and every evidence command reports that as a default.
- **A `b2` run never falls back to a local directory.** Incomplete or
  malformed B2 configuration is a `StorageConfigurationError` before any
  backend exists; a configured local root does not rescue it. The backend
  chosen for a run is the backend for the whole run.
- **B2 configuration is validated offline.** Presence, shape and coherence
  only — `https` endpoint with no embedded credentials, a bucket *name*, both
  credentials present. No authentication, HEAD or listing during validation.
- **Secrets stay in `Settings`.** `B2_KEY_ID` and `B2_APPLICATION_KEY` are
  `SecretStr`; no `repr`, log, error or status line carries their values, and
  status reports `configured`/`MISSING` only. Credentials come from the
  environment; there is no credentials file.
- **`b2` still requires `SEC_CONTROL_DIR`.** The legacy colocated fallback
  belongs to the local backend alone.
- **One construction point.** `open_evidence_layout` builds the backend;
  downstream code takes `EvidenceStorage`. The contract gains no B2 method,
  and ETag is never SHA-256.

### B2.7 the Backblaze backend

- **A bucket write is trusted only after a HEAD agrees.** `write_bytes`
  computes SHA-256 here, uploads it as `sha256` metadata, then requires the
  remote length and metadata digest to equal what was sent before returning a
  receipt. Any failure or mismatch is `EvidenceWriteError` and the manifest
  learns nothing.
- **`digest()` hashes the bytes it downloads.** Never the metadata claim,
  never the ETag; `x-amz-content-sha256` is transport, not evidence.
- **404 is the only "absent".** 403, throttling past the SDK's retries, 5xx,
  connection and read faults and a short body are `StorageUnavailableError`,
  from every operation including `exists`.
- **The object key is the logical key**, unprefixed, so manifests are portable
  between a directory and a bucket.
- **Nothing deletes, nothing lists buckets.** The `S3Operations` protocol
  names the four calls made; the application key needs `readFiles`,
  `writeFiles` and `listFiles` only.
- **The client is explicit.** Credentials from configuration, region from the
  endpoint, SigV4, path-style, 3 retries, 10 s connect / 60 s read, no
  ambient `AWS_*`. Single PUTs; multipart is refused, not improvised.
- **No live validation has been performed.** Every B2.7 test is offline.

### B2.8 the canary

- **The first live request is the canary's.** `evidence b2-canary --confirm`
  writes only under `_canary/<run-id>/`, through production wiring with a
  temporary control root, and deletes what it wrote. The production key
  mapping is unchanged; `CanaryNamespace` confines the real backend.
- **Cleanup is not a contract operation.** `EvidenceStorage` still has no
  delete; the canary's cleanup works on the raw client and refuses every
  prefix but exactly one run's.
- **Live tests are opt-in.** `live_b2` is skipped unless `--live-b2` is
  passed; `make check` makes no Backblaze request and needs no credential.
- **`NoSuchBucket` is unavailability.** A missing bucket raises
  `StorageUnavailableError` from read, digest and list — never an empty
  listing or an absent artifact.

### B2.9 migration planning

- **The manifest is the only source of trust for migration.** The plan is
  built from trusted entries under the manifest's replay semantics; a file on
  the old volume or an object in the bucket is never an input on its own, and
  trust is never reconstructed when the manifest is unavailable.
- **Migration reproduces trusted bytes.** `Entry.bytes` and `Entry.sha256`
  are the target; a refetch that returns different bytes is a
  `REFETCH_SHA_MISMATCH`, not a new artifact. The manifest is not rewritten
  because storage changed, and no second manifest is created.
- **Exactly one action per trusted key**, in a fixed precedence
  (`CONFLICT` > `REMOTE_VERIFIED` > local copy > `REFETCH_REQUIRED` >
  `SOURCE_UNRECOVERABLE`), and the plan reproduces byte for byte from the
  same inputs; source observations are inputs and are recorded as such.
- **The old volume is asked, never walked.** Manifest keys only, in order;
  the first fault ends the probe, keeps what was learned, and is not retried.
- **The bucket is listed, never written.** A remote object is verified by
  downloaded digest, never by metadata; an object no entry claims is a
  `REMOTE_ORPHAN` that blocks execution; `_canary/` is never evidence.
- **Planner classification and execution state are separate fields.**
  `Action` versus `ExecutionState` plus `FailureCategory`; never merged.

### B2.9X the second generation

- **Generation V1 is history and creates no trust.** The drive is permanently
  unavailable; the manifest, the corpus, Plan A3 and the checkpoints are lost.
  A number in a report is not a record. V2 starts at zero trusted artifacts
  and zero completed batches, and a checkpoint claiming completion over an
  empty manifest is a contradiction, not progress.
- **The universe survived exactly.** `stage9k.db`, read-only, reproduces the
  8,919 identities and digest `b8eaed3e…` through the same `production_universe`
  the V1 sweep used. That is the root of every V2 target.
- **The baseline is PARTIAL offline; Plan A3 is not offline at all.** Stored
  CIKs give 402 exact submissions requests; the rest need the SEC ticker map.
  A3's inputs were the parsed baseline corpus and its assembly harness was
  never committed; it is regenerated after V2.3 and *compared* to
  `53e3f0ca…`, never forced to match. Target reproducibility is not byte
  reproducibility.
- **Artifact keys are generation-independent.** `filings/<cik>/<accession>/
  <document>` is the same key in every generation and in the bucket; the
  generation id is metadata.
- **V2 keeps two copies of its control state.** A mirror of manifest,
  checkpoints, batch manifests and generation metadata after every completed
  batch is a hard requirement of V2.2, not an option.

These are load-bearing. Each is enforced by structure or by a test, not by
convention, and none may be relaxed without an explicit instruction.

### B2.10 the rebuild canary

- **No manifest row before the bucket has proven the bytes.** The V2 chain is
  fetch → SHA-256 → `write_bytes` (PUT, HEAD) → `digest` (GET, hashed) equal
  to the fetched digest → manifest append → `state.record`. The read-back is
  `harvest_artifacts(verify_written=True)`, a generic flag with no backend
  test in it. A read-back that differs raises before the manifest is
  touched; the object stays for reconciliation to find; nothing is deleted.
- **The control mirror is not evidence.** `control/SEC_EVIDENCE_GENERATION_V2/`
  is outside every artifact prefix; reconciliation never lists it and no
  mirrored file can be an orphan or a trusted artifact. Its trust is full
  read-back, an existing key is never overwritten (`MIRROR_HIT` or
  `CONFLICT`, and a conflict stops the run), and mutable files are mirrored
  as content-addressed bytes with a microsecond-stamped descriptor — never
  a replaced "latest".
- **A chunk is arithmetic, never a selection.** Chunk 000 is positions 0–249
  of the production universe order, frozen with its digest in the
  checkpoint; an unresolved identity stays in the chunk and contributes no
  request; a filer shared by several identities is one catalogue; filing
  targets are one per `(CIK, accession)`, `FILING_FORMS` only, newest
  first, cap 6, derived twice and byte-identical before anything is
  fetched.
- **Resolution is stricter than V1 and says so.** STORED → SEC_TICKER_MAP
  (live companies only) → UNRESOLVED. A delisted security without a stored
  CIK is not resolved from today's map even when its symbol is there; the
  declined count is recorded. The first generation asked the map for every
  symbol; the difference is reported, never corrected back.
- **A SEC refusal stops before the next request.** Targets go through the
  harvester one at a time; a `403` or a rate-limit failure raises at once.
  A `200` with an empty body is never stored. Anything still failed after
  a second pass stops the run; what succeeded stays trusted.
- **Chunk 001 is not authorised.** The command refuses any other chunk. The
  full baseline rebuild is a separate decision, taken on the canary's
  evidence.

### B2.11 the baseline rebuild

- **Chunks are built in order, one at a time, and a chunk is a no-op only
  when its mirror was proven.** Chunk N requires chunk N−1 `COMPLETE`. A
  rerun skips a chunk only if its checkpoint is `COMPLETE`, carries
  `recovery=proven`, and its frozen files hash to their companions and to
  the checkpoint; anything less runs again and converges as `CACHE_HIT`.
  Work is derived from the manifest, the checkpoints and the frozen plans,
  never from a report.
- **Verification is per artifact at write, per chunk in the replay, and
  whole-corpus once.** Every chunk downloads and hashes its own targets in
  the convergence replay and reconciles its own prefixes; every fifth
  chunk the namespace is walked at listing cost; after the last chunk
  every trusted artifact is downloaded and hashed once and the namespace
  fully reconciled. No chunk downloads an earlier chunk's corpus again.
- **Nothing in the bucket is ever overwritten or repaired by the run.** An
  untrusted target the bucket already holds is `REMOTE_ORPHAN`; a trusted
  artifact whose bytes no longer hash is `REMOTE_UNTRUSTED`, reported and
  left as found, never refetched (`harvest_artifacts(refetch_invalid=False)`
  is the generic form). Both stop the run for an operator.
- **The generation's resolution is frozen.** The preserved ticker map and
  the resolution snapshot are verified against their digests and against
  chunk 000's checkpoint before any chunk, and re-resolution that differs
  stops the run. The ticker map is never fetched again; the 8,919
  decisions — 402 `STORED`, 5,646 `SEC_TICKER_MAP`, 2,871 `UNRESOLVED` — do
  not change because the live map changes.
- **`BASELINE_COMPLETE` is written last and is deterministic.** Only after
  the last chunk, the terminal download-and-hash, the full reconciliation,
  the mirrored final snapshot and the bucket-only recovery proof; a rerun
  mirrors it as a `MIRROR_HIT`. Plan A3 is not regenerated by the baseline.

### B2.12 the derived index

- **One download is the verification and the parse.** The body fetched to
  be parsed is compared to the manifest's size and SHA-256 before the
  parser sees it; there is no separate digest pass and no HEAD, so a build
  costs one GET per trusted artifact. Bytes that do not reproduce the
  manifest are never parsed, inserted or ledgered — the build stops and
  names the artifact. `tests/integration/test_derived_index.py`.
- **The ledger is the resume state, and it is bound to the source.**
  `build_ledger` records every trusted artifact's key, expected digest,
  size and outcome (`COMMITTED`, `FAILED` with the reason, `NOT_INDEXED`
  for a kind the index does not consume); an artifact's rows and its ledger
  row commit together, in bounded batches, each artifact under a savepoint.
  `build_state` binds the build to the generation, the manifest SHA-256,
  the trusted counts, `PARSER_VERSION`, the schema version and the frozen
  input order, and a resume refuses on any difference. `--fresh` discards
  an in-progress build; nothing discards evidence.
- **The input order is frozen: catalogues, then filings, each by key.**
  Filings take their acceptance stamps from the committed `catalogue` rows,
  so an interrupted-and-resumed build and an uninterrupted one produce the
  same rows. Prefetching overlaps only the waiting.
- **A parser failure blocks completion; it is never missing evidence.** A
  catalogue that is not a JSON object, or a filing the cover parser raises
  on, is ledgered `FAILED` with its reason and the index is not promoted.
  A well-formed catalogue naming no qualifying filing, and a filing with no
  cover facts, are ordinary `COMMITTED` outcomes with empty derived rows.
- **Semantic fingerprints are the reproducibility contract, not file
  bytes.** SHA-256 over each table's rows in a total order — `catalogue`,
  `catalogue_stats`, `filings`, `securities` and the raw-evidence `cover`
  projection — excluding autoincrement ids and build timestamps. The index
  file's digest is reported as the digest of the artifact built.
- **Completion is written last and mirrored as a snapshot.** Only after
  every planned input is `COMMITTED`, `integrity_check` is `ok`, the
  structural checks pass, the fingerprints are computed and the file is
  promoted by one rename; `derived_index_complete.json` is deterministic
  (no timestamp) and, with the metadata and fingerprint files, is mirrored
  under `control/<generation>/derived/` as digest-addressed snapshots and
  read back. The index itself is never mirrored.
- **The same schema, the same parser, the same row meaning as V1.** No table
  was redesigned for V2; provenance lives in `meta`, `build_state` and the
  companion metadata file. Exact V1 row counts are diagnostic, not an
  acceptance criterion.

### B2.13 the A3 planning inputs

- **The planner's inputs are assembled, never the planner changed.**
  `sec_evidence/inputs.py` populates `plan.PlanningInputs` from surviving
  contracts — `join_symbol`, `build_reachability`, `supported_months`,
  `held_from_manifest`, the V2 index and the frozen universe — and
  `plan.py`, `reachability.py`, `join.py`, `coverage.py`, `sample.py` and
  `expand.py` are byte-unchanged. The command cannot run the planner
  (`tests/integration/test_a3_inputs.py::TestTheCommand`).
- **Two dated rules, each used where the code that owns it does.** A
  universe month is *classified* by a filing accepted by the month's first
  day (9K.7, read as frozen input); a month-end is *supported for planning*
  by evidence dated on or before it and within 90 days (9L). Held evidence
  is dated by its SEC acceptance date; an undownloaded candidate by its
  catalogue filing date, as `plan.Candidate` documents. The one-month
  boundary difference is reported (`covered_under_classification_rule`)
  and not reconciled.
- **Class-aware credit is the 9L.4 model, unchanged.** Observations are
  common-stock cover rows joined `EXACT` to an identity at their own
  acceptance date; issuer reach credits exactly the identities the record
  shows carrying common stock; `MULTI_CLASS_UNASSIGNED` and
  `IDENTITY_AMBIGUOUS` credit nothing; a sole tracked identity is
  `SAFE_SINGLE` whatever its held rows say, by the frozen rule. No identity
  is credited from CIK sharing.
- **A month no listing observed is not covered by anything.** Held class
  evidence for such a month is real and changes nothing; it is `G5_OTHER`,
  non-actionable, never `COVERED` and never in a candidate's `covers`.
- **The frozen universe is an input.** `ResearchUniverseMonth` is read,
  compared and never written; `class_source_accession` is compared in the
  dashed form the index uses and only in a diagnostic.
- **The package is bound to its sources.** `load_planning_inputs`
  recomputes every component digest, checks the package digest, and refuses
  a package frozen against another database, universe, resolution,
  manifest, index or fingerprint. B2.14 loads the package; it recomputes
  nothing.

### B2.13R the candidate window restored

- **A candidate is a catalogue filing dated inside the research window.**
  `WINDOW_START <= filing_date <= WINDOW_END`, both inclusive — the 9L
  definition that reproduces the 9L.1 inventory to within 45 candidates.
  This is acquisition scope, not point-in-time: a December 2021 filing is
  PIT-valid for January 2022 under the planning rule and is still not a
  candidate. Widening the window is a policy change under its own
  `CANDIDATE_WINDOW_DEFINITION`, never a quiet default.
- **A package names its window and is refused under another.**
  `candidate_window_definition` is a binding; `load_planning_inputs`
  refuses a package whose definition differs from the caller's. The manifest
  also records the bounds, the comparison semantics and `assembly_sha256`.
- **Supersession is additive.** A corrected package is written to a new
  directory and mirror prefix (`a3_inputs_r1` / `a3-inputs-r1`), carries a
  `supersession.json` naming the old package and plan digests, the forensic
  verdict and commit; the old artifacts gain a `SUPERSEDED.json` beside them
  and lose nothing, locally or remotely.

### R1.7 what building the runner settled

- **Capability is a code property, not a text one.** The order guard parses
  imports, attributes and call targets instead of grepping, so it cannot be
  fooled by a string and cannot be tripped by its own declarations. A shadow
  runner that merely does not call a broker today is one import away from being
  something else; one that contains no order capability cannot become one by
  accident.
- **Idempotency keys on what is stored, never on a fresh stamp.** A restart
  re-reads the activation and arm records. Comparing against a newly minted
  record would make the clock alone look like a second activation, which would
  turn every restart into a protocol conflict.
- **A derived date is a rule executed once, not a value written down.** The
  first eligible decision is computed at arming from the activation instant and
  the calendar, recorded with its cutoff comparison, and never accepted as
  input.
- **A durable arm record must predate the decision it vouches for.** Arming is
  written and mirrored before any capture, because a later claim that the runner
  was armed is worth nothing without a record that came first.
- **The observation count is derived from packets, never incremented.** A
  counter can be advanced twice; a count of the packets that exist cannot.
- **A frozen calendar is verified against the record it replaces.** One that
  cannot reproduce the sessions the research already used is not one to take a
  prospective observation under, and an unscheduled future closure is a data
  event the runner must fail closed on rather than a rule it can derive.
- **Sealing beats discipline.** Status reports the criteria as sealed rather
  than as a running total, so nobody has to decide whether to look at an interim
  reading.

### R1.6 what freezing the candidate settled

- **A candidate records why it was frozen, and why it was not.** H2 is frozen on
  its preregistered mechanism result. The performance edge is written into the
  same block as the reason, labelled noise, with
  `performance_entered_the_verdict: false` — so no later reader can mistake the
  return for the justification.
- **A prospective criterion is paired and directional, never a historical
  magnitude.** Requiring the prospective test to reproduce 28.23% would fit it to
  an effect size that came out of the data which generated the hypothesis. The
  claim is directional: less turnover, less churn, same exposure, safe execution.
- **A first observation date is a rule, not a date.** A protocol whose validity
  depends on when someone happened to deploy is not a protocol. The first
  eligible decision is derived at activation, and a quarter the runner did not
  capture live is skipped rather than reconstructed — a reconstruction is a
  backtest whatever it is labelled.
- **Protocol integrity is a pass condition, not a caveat.** P4 counts a
  retrospectively replaced decision packet as a violation, so rewriting history
  fails the test rather than being absorbed by it.
- **A live stream does not inherit a frozen dataset's contract silently.**
  `PROSPECTIVE_SHADOW_CONTRACT_V1` writes the bridge out, and names the
  asymmetry: historically a late filing was absent, prospectively it arrives and
  sits there, so the obligation becomes active rather than incidental.
- **Historical and prospective observations never share a namespace.** The
  stream is separate by construction, so provenance cannot blur later.
- **Shadow, paper and live are three different authorisations.** R1.6 authorises
  preparation for the first only. The ladder is recorded so that promotion is a
  decision someone has to make rather than a drift.

### R1.5 what executing H2 settled

- **A mechanism verdict must be unable to see performance, not merely
  uninfluenced by it.** `evaluate` takes turnover, exposure and safety and has
  no parameter a return could arrive in; performance is computed by a separate
  function after the verdict is written. Intent is not a control.
- **A preregistered specification is spent once, and is never edited.**
  `ExecutionLock` writes a durable marker before the run and refuses a second;
  the spec keeps its original digest, and results live in their own artifacts. A
  document that gains a result afterwards is no longer the document that was
  frozen.
- **Two strategies are only comparable if they share their inputs.** The
  calendar, cross-sections, scores and target counts come from the comparator's
  frozen ledgers, and the target-count sequence and the first selection are
  asserted against it at run time. A rebuilt decile count would have made C1 a
  comparison between two portfolios rather than two rules.
- **When two measurement bases exist, use the stricter and publish both.** C2's
  frozen threshold came from a share of all traded notional including terminal
  legs; this phase measures churn against the turnover metric's own numerator.
  The frozen figure is the lower, so it is the harder test, and both appear in
  `r1_5_turnover.json`.
- **A turnover reduction is only the claimed mechanism if it comes from the
  claimed place.** C2 exists so that a fall in total turnover cannot be credited
  to the hysteresis when it came from somewhere else, and C3 exists so it cannot
  be bought by holding fewer names or more cash.
- **An exploratory result stays exploratory however good it looks.** SUPPORTED
  here means the mechanism behaved as claimed on data that generated the
  hypothesis. It is not confirmation, and the blocks are renamed
  `LEGACY_*_BLOCK` so none can be mistaken for a holdout.

### R1.4 what preregistering H2 settled

- **A hypothesis states its aggregate rule.** H1 stated five criteria and no way
  of combining them, and R1.2 had to respect that absence after the fact. H2
  fixes `C1 AND C2 AND C3 AND C4` before execution. A frozen criterion set with
  no combination rule is an ambiguity, and it is not to be repeated.
- **A threshold with an undeclared component is a diagnostic, not a criterion.**
  1.95× stays in the record as `LEGACY_H1_TURNOVER_REFERENCE` and is never an H2
  pass condition. It is also never moved: retiring a bound and rewriting one are
  different acts.
- **A rule's parameters are structural where they can be.** H2's band is two
  selection widths, and its target count is R1.2's. Neither was chosen from
  R1.3's distributions, because R1.3's distributions are the outcome H2 will be
  judged against. Where a number cannot be derived structurally, it is not
  chosen at all — no prospective duration is fixed here.
- **Contamination is recorded, never engineered around.** Every month of the
  frozen dataset has been exposed to the research process, so no subperiod may
  be relabelled as an H2 holdout, and a historical H2 run is an
  `EXPLORATORY_HISTORICAL_TEST` however carefully it was preregistered.
  Independent confirmation requires data the generating process could not see.
- **A preregistration phase cannot price anything.** `membership_hypothesis`
  imports no simulator and no pricing path, proved by reading its own source at
  bind time. The experiment does not exist until R1.5 runs it once.
- **One run, then a new hypothesis id.** If H2's result is poor, the band, the
  frequency, the entry threshold, the weighting and the execution rule are not
  adjusted and re-run. Any variation is a new hypothesis, a new preregistration,
  and contaminated for the same reason this one is.

### R1.3 what the failed turnover premise settled

- **Turnover is one-way, denominated on pre-trade NAV at the rebalance open,
  and annualised by nominal frequency.** `Σ|notional|` over BUY and SELL legs
  ÷ `2 × pre-trade NAV`, then `mean × rebalances per year`. Terminal
  settlements are outside the numerator; notional is pre-cost. That is the
  definition C3's 3.90× anchor was computed under and the one the quarterly
  figure is compared against, so the criterion compares like with like. The
  matched comparator's elapsed-years annualisation is a second convention
  reported alongside, never substituted for the first.
- **A forensic phase cannot simulate.** `turnover_forensics` imports no
  simulator, and `simulation_reachable` proves it by reading the package's own
  source at bind time rather than trusting a loaded module. A non-empty result
  refuses the run. Explaining a result and producing one are different phases.
- **An availability change is not a score decision.** `CAUSE_BY_EXCLUSION` maps
  every cross-section exclusion to tradability, score readiness, feature
  freshness, execution availability or evidence timing, and maps **nothing** to
  `RANKING` — that label is reachable only by a row no exclusion applied to.
  Attributing all churn to the ranking would credit the score with decisions the
  universe made: 13.0% of exits and 24.4% of entries are availability changes.
- **A mechanism working as specified is not a defect.** `classify` returns
  `M1_IMPLEMENTATION_OR_ACCOUNTING_DEFECT` only on positive evidence — a figure
  that does not reproduce, a decomposition that does not close, or a broken
  accounting invariant. Trading that follows correctly from a changed target set
  is the strategy's mechanism whatever the verdict on it.
- **The floor is arithmetic on trades that already happened.** An exit must be
  sold in full and an entrant bought to its target, so removing every resizing
  trade while holding the executed selections fixed gives the least trading those
  selections could have required. It is not a strategy, was not executed, and is
  what makes C3 unreachable rather than merely unmet.
- **H1 is closed, and closing it settles nothing about the score.** C1, C2, C4
  and C5 were met and are untouched. `H1_MECHANISTICALLY_FALSIFIED` answers the
  question H1 asked — whether frequency alone would halve turnover — and no
  member of `H1_STATUSES` is confirmation.
- **No replacement parameter was chosen, deliberately.** R1.3 measured where
  entrants and exits sit relative to the cutoff and chose no hysteresis width, no
  buffer, no minimum holding period, no selected fraction, no position count and
  no cadence. These data are the outcome such a rule would be judged against;
  picking the width here would fit the parameter to the result. The recommended
  dimension is `MEMBERSHIP_STABILITY_OF_THE_SELECTED_SET` and the numeric rule is
  R1.4's to preregister.

### R1.2 the quarterly experiment and what it settled

- **The executor is held to the frozen specification, not to its own memory.**
  `EXPECTED_RULES` lists what R1.2 is about to apply and `bind_experiment`
  refuses unless every entry matches `r1_2_experiment_spec.json` verbatim. It
  also refuses a spec that tests more than one frequency, fraction, weighting,
  execution rule or cost level, that carries a sweep, that is already marked
  executed, or whose hypothesis was not accepted.
- **The comparison is the same sessions, not the same calendar.** A quarter's
  last benchmark session is also that month's last session, so every quarterly
  decision date is one of R1.0's monthly decision dates. The quarterly
  cross-sections are therefore **sliced from R1.0's frozen ledger** rather than
  recomputed, and the monthly comparator
  (`R1_0_MONTHLY_TOP_DECILE_MATCHED_WINDOW`) is R1.0's own NAV and trade
  ledgers restricted to the quarterly window. Nothing is re-simulated; a test
  asserts the comparator contains no simulation call.
- **No aggregate rule was invented.** The frozen specification states five
  falsification criteria and no way of combining them, so R1.2 reports each
  individually and reduces them only to the unavoidable all/none/mixed summary,
  recording in the artifact that this applies no weights and treats no
  criterion as decisive.
- **A failed premise is a result, not a prompt to re-specify.** Criterion 3
  failed on its frozen threshold and the threshold stands. No second frequency
  was tried, and none may be tried before R1.3 reviews why the premise failed.
- **2025-01…2026-03 is still not confirmation.** Every R1.2 artifact carries
  `independent_out_of_sample_confirmation: false` and
  `REPORTABLE_BUT_CONTAMINATED_FOR_NEW_HYPOTHESIS_CONFIRMATION`. No replacement
  holdout was manufactured by re-cutting the split.
- **Benchmark-relative return is called benchmark-relative return.** Not alpha,
  and not attributed to any sector: historical sector remains blocked and a
  test scans every module in the package for a sector reference.

### R1.1 the signal review and the one hypothesis

- **R1.0's outputs are immutable inputs.** `bind_r1_0` re-derives every R1.0
  fingerprint — document digests from the bytes, ledger digests from the parsed
  rows, the cross-section digest from its seven-field projection — and refuses
  on any mismatch before a single statistic is computed. R1.1 changed nothing
  in the R1.0 record and executed no strategy.
- **Two contrasts, both reported, neither alone.** `D10 - D1` is what a
  long-short book earns and is a fair summary only of a monotone profile;
  `D10 - cross-section mean` is what a long-only top-decile portfolio is
  exposed to. Every block publishes both plus the full ten-decile profile and
  its shape (`RISING`, `U_SHAPED`, `FLAT`). The second measure was added during
  R1.1 after the holdout's U-shape was observed; **the classification rubric
  was not changed to use it.**
- **The rubric precedes the diagnostics.** `review.RUBRIC` holds eight
  conditions written as code before the leave-one-out, concentration,
  persistence and cost results existed. Statistical significance is
  deliberately not among them, because the question is whether one further
  preregistered experiment is warranted — not whether the effect is
  established.
- **The already-observed interval is named as such.**
  `R1_0_HOLDOUT_STATUS: VALID_FOR_R1_0_PREREGISTERED_STRATEGIES` and
  `NEW_DERIVED_HYPOTHESES: HOLDOUT_ALREADY_OBSERVED`. No untouched historical
  holdout exists in the frozen dataset and none is manufactured by re-cutting
  the split. Genuine confirmation requires observations that did not exist when
  a hypothesis was frozen, a paper period under exactly its rules, or an
  independently frozen future extension.
- **A specification cannot exist without a hypothesis.** `experiment_spec`
  raises unless the hypothesis reached `ACCEPTED_FOR_ONE_EXPERIMENT`, so R1.2's
  rules cannot become a strategy somebody simply wanted to try. The spec fixes
  one frequency, one selection fraction, one weighting, one execution rule and
  one cost level, and carries falsification criteria fixed in advance.
- **Two sections are skipped rather than invented.** The score-change
  diagnostic is `SKIPPED` because the frozen system defines no canonical notion
  of a score change; the regime diagnostic is
  `REGIME_DIAGNOSTIC_NOT_AVAILABLE` because no frozen point-in-time market
  state exists. Sector remains forbidden, and market capitalisation is not used
  as a size control because the contract records it as a lower bound.
- **`MARKET_SIGNALS_V1` was documented, not tested.** Its output semantics are
  written down and three candidate future questions listed. No scalarisation,
  no combination with the Compounder score, no performance test.

### R1.0 the backtest harness and the first frozen baselines

- **R1 evaluates the frozen systems; it does not revise them.**
  `COMPOUNDER_V1_2`, `MARKET_SIGNALS_V1`, `ResearchUniverseMonth`, the PIT
  identity and availability semantics, price history and the forward-return
  labels are inputs to this phase and are unchanged by it. A weak result is a
  result, not a reason to move a rule.
- **A research run binds or refuses.** `backtest_harness.verify_bindings`
  re-hashes the research database, the contract file and the two frozen
  point-in-time files, then loads `BACKTEST_DATA_CONTRACT_V1` through
  `load_contract`, which refuses any binding that has moved. There is no
  `--force`, and a test asserts the parameter does not exist.
- **The research universe is read, never recomputed.** A security is in month
  `M` when the frozen universe holds the identity-month and either the Phase
  9K build classified it `ELIGIBLE` or the B2.16 materialisation records the
  month `COVERED`. One rule is deliberately stronger than the frozen files':
  the establishing filing must have been accepted **strictly before** the
  decision session, because coverage was computed against the calendar month
  end and an acceptance date says nothing about the hour.
- **`CLOSE_SIGNAL_NEXT_SESSION_OPEN`.** The signal is the close of the
  month's last benchmark session; the fill is the open of the next. There is
  no same-close execution, no intraday model, and the only future price a
  decision uses is the execution session's open — a test proves changing any
  later bar changes nothing at all.
- **The decision path reads no label.** `crosssection`, `portfolio` and
  `universe` do not import the forward-return layer; a static test holds it,
  and a canary changes a stored label and asserts every cross-section row is
  byte-identical.
- **Nothing is dropped silently.** Every identity the universe admits is a row
  carrying the stage it reached and why it stopped. A missing execution price
  is recorded as `NO_EXECUTION_PRICE` and never backfilled from a previous
  close, a later price or zero.
- **`TERMINAL_LEG_POLICY_V1`.** A stated consideration settles the position on
  its effective date; a reported wind-up settles at zero; an unknown terminal
  value is carried at the last observed close, flagged, and reported beside a
  floor NAV that values every such leg at nothing. A falling price is never
  read as a settlement.
- **The split and the preregistration precede the results.**
  `research_split_v1.json` is written before the first score is reconstructed;
  `r1_0_preregistration.json` is written and hashed before any performance is
  evaluated; and `first_holdout_access` refuses to record an access event
  unless the preregistration on disk hashes to what the caller presents.
- **No optimisation happened, and the record says so.** `variants_tried` is 1,
  `parameter_sweeps` is empty and `selection_criterion` is `NONE` on every run
  manifest and in the research ledger. No threshold, top-N, horizon, weight or
  cost level was searched; one cost sensitivity
  (`SIMPLE_10BPS_PER_SIDE_V1`) was preregistered because the repository holds
  no frozen cost convention.
- **No sector logic.** Sector history is `BLOCKED`, so no ranking, cap, limit
  or attribution uses it; a test scans every harness module for a sector or
  industry reference. The frozen `COMPOUNDER_V1_2` reads an undated
  classification internally and that is recorded per observation as
  `classification_is_current`, not removed.
- **`MARKET_SIGNALS_V1` is deferred, not used as a ranking.**
  `MARKET_SIGNALS_V1_REQUIRES_R1_1_HYPOTHESIS_DEFINITION`: it emits
  multi-label setups, a three-state tradability verdict and peer percentiles,
  and defines no canonical standalone scalar ranking. Its tradability verdict
  *is* the frozen readiness rule every portfolio here honours.

### B2.18 the research dataset and the backtest contract

- **The evidence program is closed.** `SEC_EVIDENCE_GENERATION_V2` is the
  last evidence generation; no baseline expansion, A3 continuation, A4,
  ticker-map refresh or submissions refresh for the frozen window, and no
  retrospective use of September 2026 information. Reopening acquisition
  takes an independently reviewed correctness defect. The residual plan
  stays `FORENSIC_ONLY` / `NOT_AUTHORIZED_FOR_ACQUISITION`.
- **Three names, three concepts.** `SEC_EVIDENCE_GENERATION_V2` (evidence)
  → `PIT_RESEARCH_DATASET_V2` (the frozen research dataset) →
  `BACKTEST_DATA_CONTRACT_V1` (the rules and digests a backtest binds to).
  None is overloaded for another.
- **A backtest binds or refuses.** `load_contract(expect=)` refuses a
  contract whose dataset id, contract version, universe, evidence manifest,
  post-A3 index, PIT marker, planning inputs, plan, audit marker, database
  digest or dataset fingerprints differ from the caller's, or whose files
  do not hash as its completion marker recorded. No research code may run
  against whatever database is present.
- **The contract states rules the code already enforces, and names their
  owners.** `as_of` is the close (`pit.decision_time`); availability is an
  acceptance instant for companies and `filed_date < as_of` for historical
  securities (a documented lag); execution is the next session's open;
  forward returns are labels; missing is not zero; identity is
  `(kind, identity_id)`; current exchange/sector/statement profile are
  `CURRENT_APPLIED_BACKWARD` and sector is `BLOCKED`. The contract adds no
  semantics.
- **Labels never enter features.** `domain.scoring`, `domain.signals`,
  `domain.metrics`, `domain.eligibility`, `stock_screener.scoring`,
  `stock_screener.signals`, `pit.metrics`, `pit.capture`,
  `backtest.scores` and `backtest.historical` may not import
  `domain.outcomes` or `ForwardReturnRepository`; a static test holds it and
  a canary proves a future bar moves the label and not the feature.
- **Every research run emits a manifest** (`backtest_run_manifest_schema.json`):
  dataset and contract ids, the fingerprints it bound, strategy version and
  commit, rebalance and execution rules, cost and terminal-leg assumptions,
  date ranges, parameters, variants tried and the selection criterion, the
  benchmark, output fingerprints. A result names the population it was
  selected from.
- **READY does not mean every strategy.** It means the first safe class —
  monthly cross-sectional, close signal, next-open execution, long-only,
  delisted names included with a stated terminal-leg policy — is explicitly
  defined and honest. Intraday, sector-neutral, consolidated-liquidity and
  regime-overlay research are not supported yet and the contract says so.

### B2.17 the residual audit and the acquisition freeze

- **V2 SEC evidence acquisition is frozen.** The final corpus is 99,774
  trusted artifacts under manifest `a5653f1c…`; the final PIT state is the
  B2.16 materialization over the post-A3 index `e6ce97d6…`. No further
  SEC filing acquisition is justified by the residual, and none is planned:
  the residual counterfactual (`residual_sec_forensic_plan.jsonl`, 3,640
  targets) is `FORENSIC_ONLY` / `NOT_AUTHORIZED_FOR_ACQUISITION` and never
  becomes an A4 by default. A future acquisition is a reviewed decision
  under its own inputs version.
- **A residual month is classified by the assembly's own reason, once.**
  `audit-pit` gives each of the 86,649 months one audit class and one
  sufficiency category derived from the reason the unchanged assembly
  states, plus diagnostic flags; `SEC_MORE_MAY_HELP` is granted only to a
  month an existing unheld, in-window candidate reaches under the frozen
  semantics — never to speculation.
- **Utility is participation and prefix union, never causal credit.** The
  A3 marginal curve is the union of resolved months supported by the first
  N targets in plan order; a document's utility is the months it
  participates in. No month is attributed to one document.
- **The remaining gap is mostly not a filings problem.** 47.3% needs
  identity data (historical CIK, security-class continuity, symbol
  occupancy), 35.6% needs evidence a qualifying SEC filing cannot supply
  within 90 days (foreign annual filers, funds), 2.1% the model refuses by
  design (no listing observation); 9.8% is SEC-reachable, on the declining
  part of the curve. Those numbers, not a threshold, are the decision.
- **The audit changes nothing.** `ResearchUniverseMonth`, the index, the
  PIT package, the plan and the planner are read only; the audit's rows
  are rebuildable; only its small summaries are mirrored.

### B2.16 the post-A3 index and the measured outcome

- **The final index is the verified baseline plus exactly the delta.** The
  B2.12 index is re-proven (digest, metadata, marker, integrity, every
  fingerprint) and copied; the copy is re-proven; only the delta is parsed
  into it. The B2.12 file is never opened for writing and the baseline
  corpus is never read again. Any disagreement is a conflict, never a
  reason to fall back to a full rebuild silently.
- **The delta is the manifest beyond the baseline ledger, and it must be
  the plan.** Missing, extra and duplicate identities are counted and any
  of them refuses the build; dates, listing order and modification times
  identify nothing.
- **One read is the verification and the parse.** Length and digest are
  checked against the manifest on the bytes the parser consumes; bytes
  that disagree yield no rows and no ledger entry. The extraction is
  B2.12's, unchanged.
- **Adding the delta changes no baseline row.** The B2.12 fingerprint
  queries over the non-delta rows must reproduce the B2.12 fingerprints
  before the index is promoted.
- **The outcome is observed, never fitted.** `materialize-pit` runs the
  unchanged B2.13 assembly over the post-A3 index and compares month by
  month with the frozen pre-A3 rows; `RESOLVED`, `STILL_OPEN` (class
  re-measured) and `REGRESSED` are all counted. The planner's 155,114.479
  is printed beside the observed count and gates nothing.
- **Attribution is the model's source rule; participation is a set.** A
  covered month's source is the assembly's newest common-stock
  observation; which other A3 filings fall inside the window is reported
  separately and never called a cause. Every realized edge is rechecked
  for the temporal and identity rules; a violation is a defect.
- **`ResearchUniverseMonth` is read, never written.** The materialization
  is a derived package under `plans/generation_v2/post_a3_pit/`; its small
  files are mirrored under `post-a3-derived/pit/`; the row files are
  rebuildable and are not.
- **No A4.** Measurement ends the phase; a further acquisition is a
  reviewed decision, not a consequence of residual gaps.

### B2.15 the expansion

- **Execution authority is the record plus exact digests.** `expand-a3`
  refuses a plan directory carrying `SUPERSEDED.json`, one without
  `authoritative_a3_plan.json`, a record not marked
  `AUTHORIZED_FOR_EXPANSION`, a record naming another plan, or a plan that
  does not hash to `--expect-plan-sha`. The newest file or directory is
  never authority. The superseded plan `a3e7df19…` is never executed.
- **Batches are frozen once, mirrored before the first request.** Plan
  order, 1,000 per batch, each with its content digest and a record
  binding it to the plan, package and authorization record; one digest
  over the set. A file that exists must be byte-identical: membership is
  never recomputed on resume.
- **The manifest learns of an artifact only after its remote body read
  back.** Per target: SEC GET → PUT → HEAD → body GET → equal digests →
  manifest append, in plan order. The PUT response, the HEAD, the ETag and
  the metadata digest vouch for nothing. The SEC side is sequential through
  the existing rate-limited client; only the bucket side runs bounded in
  parallel.
- **A failed target keeps its identity.** Retried in a second pass over the
  same targets, never replaced; a persistent `404`/`410` stops the run as
  verdict C naming the targets; a refusal (401/403/429) stops before the
  next request; a transport fault stops as B, resumable. No target is
  skipped silently.
- **An unrecorded object is adopted only as the SEC's bytes.** An object at
  a target's key with no manifest row is fetched again from the SEC and the
  remote body read back; equal length and digest → adopted without a PUT,
  and the row says so; other bytes → verdict D, nothing overwritten. A
  transport fault on the PUT or its verifying HEAD is retried, bounded,
  through the same question — is the object there, and is it the SEC body.
- **The baseline is inherited, not rehashed.** The final state binds to the
  B2.11 marker, the baseline manifest digest, the authorization record and
  the expansion delta; the terminal body verification covers the A3
  artifacts only. Structural reconciliation is a LIST, never a HEAD per
  object.
- **Filing identity is `(cik, accession)`.** Co-registrant copies are
  distinct keys and distinct rows; nothing deduplicates on the accession,
  the URL or the document digest.

### B2.14R2 the authoritative plan

- **A forensic expectation is a gate, never a target.** `regenerate-a3`
  takes the rows and ordered digest an earlier forensic run produced over
  the same inputs and classifies the production result
  `EXACT_FORENSIC_REPRODUCTION` or `FORENSIC_PRODUCTION_MISMATCH`; a
  mismatch stops the command before authorization or mirroring. The
  expectation is compared after the run and read by nothing in it; the
  planner, its configuration and the package are unchanged.
- **Authorization is a record written after every gate.**
  `authoritative_a3_plan.json` names the plan digest, rows and fingerprints,
  the package digest and its window definition, the count-only historical
  comparison, and the chain superseded package → superseded plan →
  forensic commit → correction commit → corrected package → this plan.
  `write_authorization` refuses a plan that did not validate, did not
  reproduce, or missed its forensic expectation. The record has no
  timestamp, so a rerun over the same plan mirrors as a hit.
- **Superseded artifacts are refused by code, not avoided by care.** A
  package or plan directory carrying `SUPERSEDED.json` is refused by
  `regenerate_a3` and `write_a3`; the mirror prefix follows the plan
  directory (`a3_r1` → `a3-r1/`), so the superseded `a3/` objects are never
  written to. The superseded plan `a3e7df19…` is never executed.
- **The authoritative plan must be recoverable from B2 alone.** With the
  local package, index, databases and assembly refused, the package is
  recovered from its newest control snapshots and the unchanged planner
  reproduces the mirrored plan digest. Recovery that needs the working tree
  is not recovery.

### B2.14R the forensic review

- **A reconstruction is checked against the counts it must reproduce.** The
  9L.1 record gives the historical candidate inventory (292,866 window
  filings, 269,521 candidates); a reconstruction that lands within 45 of it
  under one definition and 10,251 away under another has found the
  historical definition. The candidate window is `filing_date` within
  `[WINDOW_START, WINDOW_END]`; the B2.13 extended window is a discrepancy
  to be decided, not a source difference to be explained away.
- **The historical Plan A3 digest is a count-only comparator.** 58,707 of
  62,924 selections are tie-breaks on `(cik, accession)` among candidates
  that cover disjoint gaps, and the rank is in every row; the digest moves
  with any local change while membership does not. Row counts and identity
  fingerprints carry the comparison; `53e3f0ca…` never becomes a gate.
- **A counterfactual must correspond to one proven difference.** Run 1
  changed the candidate window and nothing else; the held-set runs were not
  run because the batch lists are lost and are reported as bounds. No
  combination was searched toward 61,941.
- **Review does not touch what it reviews.** The plan, the package and both
  databases were byte-identical after the review; the fix is proposed, not
  applied.

### B2.14 the regenerated plan

- **The planner is run, never tuned.** `regenerate_a3` loads the frozen
  package through `load_planning_inputs` — refusing a package whose sources
  moved — and calls `plan_coverage_first(candidates)` with no limit, the
  historical Plan A configuration. Nothing is reassembled (the command's
  tests disable the database, the network and the assembly), no parameter
  moves the count toward 61,941, and `plan.py` is byte-unchanged.
- **A plan is validated against the package it was planned from.** Every
  target is a frozen candidate, not held, unique on `(cik, accession)`, of a
  qualifying form, carrying its candidate's byte estimate, and covering a
  solvable gap; two runs must agree byte for byte. A plan that fails is not
  written.
- **A digest that differs is inconclusive; a count that differs is not.**
  The historical `53e3f0ca…` is SHA-256 over `write_plan`'s JSONL, and the
  writer survives — but its state when A3 was written cannot be proven and
  the rows are lost, so the byte comparison alone says nothing about the
  selection. The count and the identity fingerprints do. The comparison is
  reported either way; the historical plan is never labelled invalid.
- **The plan is frozen, not executed.** B2.14 ends at the mirrored plan;
  no filing is fetched until the difference has been reviewed.

### Cross-cutting

- **Missing is not zero.** A metric the data cannot support is `None` all the way
  through — model, column, CSV cell, JSON. `0.0` means the company reported zero.
  In scoring, a missing metric earns neither zero points nor full marks; its
  weight is carried by the other metrics in its own component, never by another
  component. (ADR-0007)
- **The score records its own rules.** Every snapshot carries a `score_version`
  and no comparison crosses versions. A curve, weight, cap, coverage minimum or
  ranking-admission rule means a *new* version — never an edit to an existing
  one — and `docs/reference/compounder-score.md` changes in the same commit.
  (ADR-0006)
- **A data-quality fix is not a policy change.** The test is one question: *does
  any company's number change?* Recognising a company the existing policy already
  excluded, or correcting a misread input, is not a version bump. Prove it with a
  test rather than asserting it.
- **Historical snapshots are never rewritten.** A company excluded today keeps
  the rows it earned under the rules of the day it was scored.
- **Not every company gets a number.** A bank, an ineligible security and a
  company with two quarters of history each get a stored row carrying the status
  that says why.
- **No metered provider gates the market.** The broad scan runs on Alpaca and
  EDGAR alone. FMP is optional enrichment. A `PRELIMINARY` ranking is a valid
  ranking. A provider failure or `429` must never prevent scanning, scoring or
  ranking. (ADR-0008)
- **The frontend calculates nothing.** Every score, subscore, metric and claim on
  a screen came out of the database through `stock_screener.api`.

### Phase 3 — research

- A brief is bounded by the `score_date` of the snapshot it explains and prefers
  the figures the score itself recorded.
- Nothing reaches the database without passing validation. The order is
  brief → draft → `validate_report` → persist; `save_report` takes a
  `ResearchReport`, which only validation builds.
- A provider failure is a `FAILED` report, never an exception that ends a run.
- **`D.` proves a filing exists; `X.` quotes what it says.** An `EXTRACTED` claim
  must cite an `X.` excerpt, and a number found in filing text supports only a
  claim citing the excerpt it appears in — never pooled across a brief.

### Phase 5 — jobs

- **A job is an existing command, never new pipeline code.** `JOB_KINDS` maps a
  key to a CLI argument list and is the entire allowlist. A caller picks a key,
  never an argument.
- **A job carries no result.** It answers "is it running, did it work" and
  nothing else.
- **One pipeline run at a time, and research beside it.** Pipeline kinds are
  mutually exclusive; `research` is guarded per ticker.
- **The job endpoints spend money and have no authentication.** They are only
  reasonable because the API binds localhost. `JOBS_ENABLED=false` is the off
  switch, and binding the API elsewhere without one is a mistake.

### Phase 6 — deep research

- **Web evidence never changes the CompounderScore.** `research.EvidenceKind` has
  no `W.` member; score-explaining sections accept `DETERMINISTIC` claims only;
  `DeepResearchReport` has no score field. All three are load-bearing.
- **Phase 3 is frozen and reused, never edited.** `deep-research` imports Phase 3
  types outright. Never add a member to a Phase 3 enum, never subclass a Phase 3
  class. `ResearchReport` and `DeepResearchReport` are unrelated types in
  different tables.
- **Deep reports append; they never overwrite.** `deep_research_reports` has no
  unique constraint, because a deep report is a dated investigation.
- **A deep report issues no instructions.** No BUY/SELL/HOLD, no price target, no
  position sizing — absent from the contract structurally.
- **A stage is an existing pass, never new pipeline code.** No second
  fundamentals engine, no deep-research metric, no second score.
- **Network first, assembly second.** Everything that fetches lives in
  `preparation`; `brief` only reads.
- **An unrecognised domain is rejected, not demoted.** The allowlist in
  `sources.py` is the whole policy and its default is refusal.
- **`X.` stays authoritative for filings.** A web copy of a filing the brief
  already quotes is rejected; commentary about one is not.
- **Collection is optional and never fatal.** `external=()` is a complete brief.
- **Nothing unvalidated is stored or served.**
- **An empty section says which kind of empty it is.** `NO_EVIDENCE` means the
  brief had nothing; `NO_VALID_CLAIMS` means nothing survived validation.

### Phase 8B — point-in-time capture

- **The operational tables stay mutable; the record does not.** `score_snapshots`
  upserts and `financial_snapshots` overwrites, because a screener must be able to
  re-score and to accept a restatement. The `pit_*` tables and
  `fundamental_observations` sit beside them and are never updated. Both layers
  are correct; conflating them is what makes a backtest dishonest.
- **A day is wholly captured or wholly absent.** The run row reaches `COMPLETE`
  in the same transaction as the snapshots. A failure rolls everything back and
  records a `FAILED` run carrying no rows.
- **`filed_date` is the availability date; `period_end` never is.** Point-in-time
  selection compares `filed_date <= as_of`. An observation with no filing date is
  excluded from selection rather than falling back to its period end.
- **A restatement appends.** Two filings of one period are two rows. Idempotency
  comes from a content fingerprint, not from a unique constraint over nullable
  columns, which SQL would let duplicate.
- **`BASELINE` is not an event.** A state seen for the first time is dated the day
  it was seen and asserts nothing about when it began. Only `OBSERVED` rows are
  transitions the system watched. No historical membership is ever invented.
- **A corporate action is never inferred from a price movement.** An unadjusted
  split and a genuine halving are the same bar. The table is created empty and
  stays empty until a source is wired to it.
- **Windows are strict.** A feature named `_60` used exactly 60 sessions or is
  `None`. A window that quietly shortens itself makes two rows of a time series
  incomparable while looking identical.
- **Features are structured values, never a composite.** No OpportunityScore, no
  ranking, no signal — Phase 8A showed the dimensions are anti-correlated and a
  scalar over them means nothing.

### Phase 8C — market signals

- **No composite, ever.** The dimensions are anti-correlated (volatility against
  distance-from-high, Spearman -0.58), so an averaged 0-100 score ranks highest
  whatever is mediocre at everything. There is no score column in
  `pit_signal_snapshots` and there must never be one.
- **No blend with CompounderScore.** A 50/50 percentile blend retained one name
  of the fundamental top twenty. The layers stay separate and a future strategy
  decides how to weigh them.
- **Tradability is three-valued.** `UNVERIFIED` is never collapsed into either
  neighbour. Missing data is its own answer.
- **Liquidity reads in one direction only.** Stored volume is a single venue and
  a strict subset of the tape, so clearing a floor proves a minimum and failing
  it proves nothing. No IEX-to-consolidated ratio is ever assumed.
- **Structural activity outranks volatility.** Flat-bar share, zero-move share
  and closing-band width are checked before anything else, because HBB carried a
  3.91% average true range while printing an unchanged bar on 59.9% of sessions.
- **Every threshold is provisional.** None is fitted to returns, because one day
  of history cannot support calibration. They live in a parameter object so a
  future version calibrates without touching the rules.
- **Signals read the feature record and nothing else.** Not `score_snapshots`,
  not `financial_snapshots`, not `companies` — that is what makes a past
  signal unable to drift.

### Phase 8D — point-in-time metrics

- **The temporal bound has exactly one home.** `available_as_of` selects
  observations by `filed_date`; everything downstream is indifferent to when it
  is called. `build_company_metrics` was already a pure function over injected
  periods, so no arithmetic changed.
- **The provider's normalisation is reused, never reimplemented.**
  `periods_from_facts_document` is shared byte for byte by the live path and the
  point-in-time path. A second normaliser would drift, and drift here would look
  like history rather than like a bug.
- **No new metric version.** The definitions are unchanged; only the source and
  its bound differ. Minting a version to record that nothing moved would devalue
  the mechanism `score_version` depends on. See ADR-0012.
- **Nothing is persisted.** A metric is a function of one company's own facts and
  can be rebuilt exactly from the immutable observation record, so a second copy
  would earn nothing.
- **`period_end` is never a proxy for availability**, at any level, with no
  fallback. An observation without a filing date is stored, counted, and never
  selected.

### Phase 8F — availability semantics

- **`as_of` means the close of that trading day**, 16:00 America/New_York, and
  the close follows daylight saving. Stated once in
  `stock_screener.pit.decision_time` rather than implied by a comparison
  operator.
- **Availability is decided by an instant, never by a date.** Measured on the
  full 5.78M-observation record: 61.0% of observations come from filings
  accepted after the close, so `filed_date <= as_of` reveals 3.5M of them early;
  39.0% were public before it, so `filed_date < as_of` would withhold 2.3M
  unnecessarily. Neither operator is a correct test — which is why the fix was
  a new table and not a changed character.
- **Where the instant is unknown, the filing waits.** The fallback requires
  `filed_date < as_of`. It can delay a filing by a day and can never reveal one
  early.
- **Raising the price window does not backfill.** The market pass resumes from
  each company's last stored session, so `update-market --since` is the only way
  to deepen existing history.
- **Feeds are never mixed in one series.** IEX and SIP disagree by 36x on volume
  and differ on the close, and `price_history` records no provenance, so a
  partial SIP backfill would create an invisible discontinuity.

### Phase 8G — research outcomes

**Migrations `0024` (`forward_returns`) and `0025` (`delistings`).** Both
additive, neither uses `batch_alter_table`.

- **A market capitalisation is anchored on the share count's date, not the
  valuation's.** AAPL split four-for-one on 2020-08-31 and did not file again
  until 2020-10-30; for those two months the newest available count is pre-split
  and the price is not. Anchoring on the valuation date applies no factor and
  values Apple at $557bn. `domain.pricing.market_cap_as_of` takes
  `share_count_date` for this reason, and two regression tests name the wrong
  anchor so reintroducing it fails.
- **A recovered price is a lower bound, never an estimate.** Splits are undone
  exactly; distributions are not, because `adjustment=all` removes them too.
  The residual is one-directional and roughly the cumulative distribution yield
  since the date — about 3% for AAPL over six years. Removing it needs a raw
  price series, which the provider serves and this project does not store.
- **The entry is the next session's open.** A snapshot computable at a close
  cannot be filled at that close. Close-to-close would pay the entry at a price
  the decision depended on.
- **The horizon is counted on the market's calendar**, taken from the benchmark.
  A security's own bars would let one that stopped trading appear to reach its
  horizon on schedule.
- **A security that stops trading has no return, and saying so is the point.**
  `INTERRUPTED` carries no number: -100% would libel every company acquired for
  cash, 0% would erase every failure, and omitting the row would rebuild the
  survivorship bias. `UNPRICED` is kept separate for a gap in our own record, so
  a count of delistings never counts our missing bars.
- **`delistings` is keyed by ticker, not `company_id`.** Giving each delisted
  security a company row would fix the join by putting thousands of untradeable
  tickers into the table the scanner, the rankings and the dashboard all read as
  the investable set.
- **Delisting discovery is by date range, not by symbol.** Asking about a symbol
  can only confirm the fate of one already known. The provider's inactive-asset
  list is not a registry: 18 of 20 well-known large-cap delistings appear in
  neither the active nor the inactive list, while the corporate-action record
  has all of them with terminal values.
- **Receivership is not covered.** SVB and First Republic appear under no type.
  Documented, not guessed at.
- **`build_company_metrics` gained `share_basis_close`, defaulting to None.**
  The default path is byte-identical to before, which is what allows a
  point-in-time caller to correct the market capitalisation without touching a
  live score. No score version changed; no company's number moved.

### Phase 8I — historical securities

- **Identity is the CIK, never the ticker.** *Superseded by Phase 9A*, which
  found the availability wall: the free record establishes a CIK for about an
  eighth of delisted symbols, so `cik NOT NULL` made the table unable to hold the
  names it exists to hold. The identity is now `historical_securities.id`; the CIK
  remains stored and unique where it exists. The reasoning that a ticker is not an
  identity is unchanged and is what Phase 9A generalises.
- **A historical security is never a `companies` row.** `companies` is the
  current investable universe; the historical layer is separate tables with no
  foreign key to it, so the two sets cannot contaminate one another and a
  reconstruction cannot read today's company state — a delisted name has none.
- **Activity is decided by the date, not by today.** A historical security is
  eligible only on a date at or before its last trading session; the live path's
  current `is_active` flag is a look-ahead for a delisted name and is closed here.
- **The frozen machinery is reused, never reimplemented.** Fundamentals go through
  `periods_from_observations`, the market cap through `as_traded_price`,
  eligibility through `evaluate_eligibility`, the score through `score_company` —
  the same functions the live path calls. A test asserts the two paths produce an
  identical score from identical data.
- **UNKNOWN is preserved wherever free data cannot establish the truth.** An
  FDIC-only bank's fundamentals (absent from EDGAR), a pre-2009 filer (no XBRL),
  pre-2021 prices (beyond the free feed's reach) and a receivership's terminal
  equity value (in no feed) are recorded as gaps and left NULL — never a guessed
  zero. A receivership takes its status only from asserted evidence, never the
  action feed.

### Phase 9A — security identity

- **The identity is an opaque internal id, and every external handle is a dated
  interval against it.** A ticker is a lease, a CUSIP is a dated identifier of an
  *issue* remade by a reverse split, and a CIK exists for a minority of delisted
  names. None of the three may be the key: keying on a ticker splices two
  companies into one history, keying on a CUSIP splits one company's history in
  two, and requiring a CIK stores neither.
- **CUSIP is never promoted to the primary key.** It is stored as a dated
  identifier — `(security_id, cusip, ticker, venue, valid_from, valid_to, source,
  confidence)` — and a reverse split closes one interval and opens another
  against the *same* `security_id`.
- **The CUSIP issuer base is a rule, not a heuristic.** The standard reserves
  characters 1–6 for the issuer, so two issues sharing them are one company's and
  two that differ are two companies'. No lineage is ever drawn across that
  boundary, which is what keeps `BBBY`'s two occupants apart.
- **The issuer holding a symbol on a date is the latest to have taken it up by
  then** — the same rule `universe_members_as_of` uses for membership. *Corrected
  in Phase 9B.* The original test asked whether a span had begun by the date and
  stopped being seen shortly after it, which bounds a span's end from above and
  never from below, so any long-dead earlier occupant also qualified: `ATVI` came
  back ambiguous between Activision Inc (last seen 2008) and Activision Blizzard,
  and `TWTR` between Tweeter Home Entertainment (2007) and Twitter. Resolution
  went from 2,410 to **3,144** symbols and ambiguity from 680 to **14**.
- **A positive fails-to-deliver match is evidence; an absence is not.** A
  security appears in the SEC's file only when a delivery failed, and before
  2008-09-16 only above a reporting threshold. `domain.EvidenceVerdict` has
  exactly two members, `PRESENT` and `UNPROVEN`, and **no `ABSENT`** — so no code
  path can record the opposite conclusion even by accident.
- **Nothing is fabricated.** No CUSIP, CIK, ticker or issuer mapping is invented,
  and no interval endpoint is interpolated: every `valid_from` and `valid_to` is a
  settlement date the record actually carries. Evidence that fits two issuers
  produces `AMBIGUOUS` and creates nothing.
- **Evidence is stored apart from conclusions.** `ftd_identity_observations`
  holds evidence for symbols that resolved to nothing, which is exactly what an
  audit of what is missing is made of. An interval presupposes an identity;
  evidence presupposes none.
- **The two identity spaces stay separate.** Nothing in the identity layer writes
  to `companies`. Contaminated live rows are **detected and reported, never merged
  or split** — re-attributing a row's prices, filings and scores between two
  issuers is a data operation requiring its own authorisation. No `cusip` column
  was added to `companies`: there is no authoritative free source for a live
  company's CUSIP, and deriving one from the fails record means joining on the
  ticker, which is the contamination being detected.
- **A forward return names exactly one identity.** `company_id` or
  `historical_security_id`, enforced by a check constraint, with uniqueness held
  by two partial unique indexes — one per identity kind. A single constraint over
  a nullable pair would enforce nothing, SQL holding every NULL distinct from
  every other. **No existing measurement was migrated**; attaching a delisted
  name's outcomes needs its identity proven first.
- **No score, signal, threshold or ranking rule moved.** `COMPOUNDER_V1_2` and
  Market Signals V1 are byte-unchanged and their parity tests are untouched.

### Phase 9B — historical-security outcomes

- **A delisted security's outcome is a row, not a dataset.** `forward_returns`
  carries `company_id` **or** `historical_security_id`, so an ordinary query over
  a decision date returns both kinds. There is no `include_delisted` flag and no
  `UNION` for a caller to remember — which matters because the failure mode of
  every alternative is silent: a forgotten union does not raise, it returns a
  tidy survivor-only answer.
- **The measurement is the company path with one substitution.** The same
  `domain.forward_returns`, the same benchmark calendar, the same four statuses,
  the same table; only the bars come from `historical_prices`. The calendar stays
  the benchmark's, so a security that stopped trading is `INTERRUPTED` rather
  than appearing to reach its horizon on time.
- **Phase 9B adds no schema.** No migration, table, column, index or constraint —
  `0026` and `0027` were already sufficient. Terminal outcomes are **derived on
  read** for the same reason `classify_delisting` is: a stored second copy could
  only disagree with the columns it was derived from.
- **A ticker-keyed price fetch is bounded to the security's own era.** Prices come
  from a symbol-keyed feed, which is where the identity model could be undone by
  its own plumbing. Every request spans `[earliest identifier interval, last
  trading date + 5 days]`, so a reissued symbol cannot pull a later occupant's
  bars into this security's series.
- **A terminal event is matched by identity, never by symbol.** A security's exit
  is the delisting falling inside one of *its* identifier intervals. VMware has
  three rows under `VMW`; only the intervals say which is this security's, and the
  one stating a consideration is preferred over the ones that do not.
- **A price is never evidence of a terminal value.** `domain.terminal_outcome` is
  handed reported considerations and no price series, so a collapsing tape cannot
  become a settlement. Bed Bath traded to $0.0743 and its terminal value is
  `UNKNOWN`; every receivership is `UNKNOWN`, because no feed files one.
- **Price availability and score availability are separate.** A CIK-unresolved
  security has no EDGAR fundamentals and is `INSUFFICIENT_DATA`, and keeps its
  prices, its identity and its outcomes regardless. `CompounderScore V1.2` was
  not widened to reach it, and is byte-unchanged.

### Phase 9C — historical universe membership

- **Identity, membership and eligibility are three concepts, not one boolean.**
  Identity is `security_identifiers`; membership is a slow-moving listing fact
  stored as dated intervals in `universe_membership`; eligibility is the frozen
  threshold screen applied per date. Collapsing any two is how a universe becomes
  today's roster wearing a date.
- **No `MEMBER` verdict can currently be `OBSERVED`, and the schema says so per
  row.** Exchange, security type and sector are undated everywhere in this
  system — every stored exchange carries the day capture first ran. A member
  verdict therefore carries an attribute backwards, `confidence` records that it
  did, and `inferred_inputs` names which. `ListingAttributes.fully_dated` is the
  single gate on promotion, and becoming observed requires a dated venue source
  rather than a change of opinion.
- **Price presence is never membership.** Price and settlement evidence bound an
  interval; the membership claim rests on the listing attributes. A security with
  a full price series and no recorded venue is `UNKNOWN`.
- **`UNKNOWN` is a first-class state and is always reported.** Every security
  lands in exactly one of members, non-members or unknown — a universe that loses
  securities between its groups hides its own size, which the first
  reconstruction did for 1,530 of 8,919 securities before it was caught.
- **The record's own reach is not evidence about the market.** `NOT_YET_IN_RECORD`
  is only asserted when a security's first dated trace is strictly after the
  observation record's floor; at the floor the period stays `UNKNOWN`.
- **Membership is dual-identity, like outcomes.** `company_id` or
  `historical_security_id`, exactly one, so `members_as_of(D)` returns delisted
  securities without an `include_delisted` flag.

### Phase 7 — international

- **The filing's unit is authoritative, never the vendor's.** `reporting_currency`
  comes from the XBRL unit key; `quote_currency` is what the listed share trades
  in. One field held both and whichever provider wrote last won — mixing TSM's
  TWD statements with its USD market cap yields an EV/Revenue of 0.38x against a
  true 24.07x.
- **Convert the market side, never the statements.** Only the market
  capitalisation crosses currencies. Every ratio reads
  `CompanyMetrics.market_cap_for_ratios` — converted where a rate exists, `None`
  where one does not, never the unconverted figure.
- **A rate belongs to a date and a source.** `fx_rates` stores one row per
  `(base, quote, rate_date, provider)`. Rates are bounded to five days before the
  score date, never after it. `FX_UNAVAILABLE` is a warning, not an exclusion.
- **Coverage is never bought with a fabricated period.** Four annual periods are
  not a trailing year; six-month figures are never halved into quarters.
- **A share count that cannot be multiplied by the price is not read.**
  `MarketCapSource.CALCULATED` is never produced for 20-F/40-F filers.
- **A score built on `STALE` fundamentals keeps its number everywhere the number
  describes the company, and is excluded from current rankings.**

---

### Phase 9K.1 — free listing evidence

`listing_observations` records where a security traded, month by month, from
Nasdaq's public *Market Share by Symbol* files. Four rules govern it.

- **The `Listed*` family changed meaning and the code must know it.** Tape B
  (Arca, NYSE American, regional) through 2021-12; Tape A (NYSE) from 2022-01,
  with 2021-07 an exception inside the earlier era. `domain.tape_for` predicts a
  tape from the month, `domain.classify_tape` reads one from the file's own
  contents, and only a file where the two agree is imported. The rest are
  `QUARANTINED` rows carrying both tapes and the reason.
- **Absence is never non-membership.** `ListingEvidenceState` has no
  `NOT_LISTED` member, so no caller can write one. A security that did not trade
  in a month is simply missing, and 34.6% of observed symbols have a hole inside
  their own run.
- **Monthly is never daily.** `month_state` may return `MARKET_SHARE_OBSERVED`;
  `daily_state` never does, because the file attests to a month and a security
  that left on the 5th appears in it exactly as one that traded all month.
- **NYSE American is censored, and counted.** It appears in no importable file.
  247 live companies are stored on it; the audit reports them rather than
  treating them as absent.

Scope is **2022-01 onward** — the first month Nasdaq and NYSE are both covered.
Nothing before it is imported.

### Phase 9L.5 — the repaired planner, validated on fresh data

A representative 1,008-filing batch was harvested and measured against a
prediction frozen before any of it was downloaded. **actual / yield-adjusted
expected = 0.979** — inside the 0.90–1.10 gate, against v1's 0.412 on the same
kind of test.

Acquisition was clean in a single pass: 1,008/1,008 downloaded, 1,010 requests
(two 503s retried), no recovery pass needed, and a replay of the same manifest
issued **0 HTTP requests**. The corpus grew by exactly +1,008 trusted filings to
40,163 / 34,392, every integrity category zero, 1,008 new artifacts rehashed and
1,957 prior artifacts sampled, all clean.

What the batch was built to test, it tested. The dominant single-identity
stratum — 95% of Plan A3 — landed at **1.004**. The rank deciles are flat
(D1–D3 0.950, D4–D7 1.002, **D8–D10 0.985**), so calibration does not decay in
the low-ranked targets that make up the tail of the plan; years run 0.950–1.000
with no temporal bias; live 0.982 against delisted 0.903. **Zero future leakage,
zero incorrect cross-class joins, zero CIK-sharing over-credit.**

Two things needed care rather than acceptance.

- **The multi-CIK stratum reads 0.640 as frozen and 0.876 once corrected.** The
  frozen gap set predates batch 1's parse, and batch 1 over-represented
  multi-class filers 19x — so it had already closed 55 of the 203 months this
  batch was credited with. No download supplies a month twice. Both figures are
  reported; the corrected one meets the ≥0.80 guide, and the residual decomposes
  to already-covered 51, no-cover-row 24, subset-naming 9, with nothing
  unexplained. The traces confirm the repair holds where it matters:
  `HEI`/`HEI.A`, `GTN`/`GTN.A`, `KELYA`/`KELYB`, `SENEA`/`SENEB`, `MKC`/`MKC.V`
  and `UHAL`/`UHAL.B` are all genuine dual common classes, each credited *and*
  delivered.
- **The held-set source was wrong and is now the manifest.** `held_keys` read the
  derived index, a snapshot that lags the corpus; that is what let 9L.4 plan 800
  filings already on disk. `held_from_manifest` replaces it in the CLI, and a
  `--replay` flag makes re-running a completed manifest a deliberate act rather
  than something the overlap guard has to permit by accident.

Plan A3 is unchanged and now 1,008 targets closer: **60,933 remaining**, verified
by `(CIK, accession)` set arithmetic rather than subtraction, 6.53 GiB,
calibrated expectation 152,076 months. The final 1,941 targets beyond the 60k
knee buy 1,941 safe months for 1.28 GiB — 0.15% of free space — so they are
kept.

### Phase 9L.4 — separating issuer reach from security coverage

The planner is repaired structurally rather than statistically, and revalidated
against two independent samples with no network access.

The confusion was between two questions that share a filing but not an answer:
*can we obtain this?* (`(CIK, accession)`, issuer level) and *what may it
support?* (`(identity, month-end)`, security level). `sec_evidence/reachability.py`
answers only the second, from evidence that already exists.

The rule is not "distrust multi-identity issuers" — that would be a second wrong
answer of the same shape, since `LSXMA`/`LSXMB`/`LSXMK` are three genuine Liberty
tracking classes. A filing is credited with exactly the identities the record
already shows carrying common stock; where several identities share an issuer and
none is yet known to be the common one, the credit is **zero**, not a share. Of
264 multi-security CIKs: 191 resolve to exactly one common identity, 58 carry
more than one real common class, 15 remain unassigned. 312 identities the old CIK
rule would have credited are now excluded, and `AIZ`/`AIZN` credits one and
excludes one.

Both revalidations pass on their large samples. Against the 800-document batch:
raw ceiling 2,891, expectation 2,679, actual 2,544 — **0.950**, with the
multi-class stratum at **0.947** where v1 scored 0.397. Against an independent
3,000-document holdout drawn from the pre-existing corpus (SHA `91b9ef4b…`),
simulated by removing those observations from planner-visible evidence:
**0.940** overall and **0.951** single-identity.

Two things the measurement forced.

- **The raw prediction is a ceiling, and the expectation needs a measured rate.**
  The residual decomposes with nothing unexplained: 81.7% is filings carrying no
  usable common-stock cover row, 12.4% joins that are not `EXACT`, and only
  **5.8%** the remaining subset-naming effect. So the expectation multiplies the
  ceiling by a measured usable-common-row rate per form (8-K 92.2%, 10-Q 90.8%,
  10-K 85.8%, 20-F 57.9%) — computed with the holdout excluded, and materially
  lower than the 9L.1 any-symbol yields it replaces.
- **The candidate pool must exclude what is already held, from the live
  manifest.** The derived index predates the 9L.3 harvest, which makes it the
  right snapshot for *evidence* (no leakage into its own prediction) and the
  wrong one for *acquisition*. A batch-2 overlap assertion caught v3 planning 800
  filings already on disk.

`expansion_plan_v3` — 61,941 targets, 6.6 GiB, 165,553 safe months, 152,381
expected, 70.6% `UNKNOWN` reduction. The repaired gap model moves 6,717 months
out of solvable into `G3_IDENTITY_AMBIGUOUS` (8,016) and
`G5_MULTI_CLASS_UNASSIGNED` (702); the floor rises to 76,029 (29.4%). A knee now
exists: 60,000 targets reach 98.8% of the gap for 5.4 GiB. 8-K remains
overwhelming at 68,897 months/GiB against 10-Q's 1,429.

Plan status: **v1 superseded** (CIK-sharing over-credit), **v2 provisional** — a
structural recomputation from observed reach, not a haircut, but not the
class-aware model either, and its rows carry a `plan_version` of `v1` from a
stamping defect — **v3 the structurally repaired candidate**, not authoritative
until a representative network sample validates it.

### Phase 9L.3 — the planner was wrong, and the validation caught it

The 800-target validation batch was acquired, verified and measured. Acquisition
is sound; **the planner's coverage arithmetic was not**, and the batch existed
precisely to find that out before 61,984 filings were fetched on a false premise.

Acquisition passed cleanly. All 800 targets reached a terminal state, the corpus
grew by exactly +800 trusted artifacts and +63,954,126 bytes, every error
category reconciled to zero, and a third replay of the same manifest issued
**0 HTTP requests** — exact-manifest convergence. Storage came in at 0.0596 GiB
against 0.08 estimated, with the 8-K mean within 3% of the 9L.1 prior.

The defect: the planner credited a filing with covering **every identity sharing
its CIK**. Those secondary identities are baby bonds, preferred stock and
depositary shares. CIK 1042046 (`AFG`, `AFGB`, `AFGC`, `AFGD`, `AFGE`) yields 16
common-stock rows and 64 `NOTE_OR_DEBT`; CIK 7323 yields no common-stock row at
all. Measured: 2,238 identities assumed reachable, **784 actually reached**.

The split is decisive. Targets on single-identity CIKs realised **98.3%** of
prediction; targets on multi-identity CIKs realised **37.8%**. The identity layer
was never at fault — it correctly refused 1,821 non-common rows and made 842 safe
common-stock joins, with **zero future leakage** and correct dated-occupant
attribution for `LSXMA`/`LSXMB`/`LSXMK` and `PARA`/`PARAA`.

Two rules follow.

- **A filing covers an identity only where that CIK's cover pages actually yield
  a common-stock row that joins to it.** Never inferred from CIK sharing. The
  corrected model predicts 2,891 for the batch against 2,544 observed — 1.14x,
  where the original predicted 6,402 — 2.52x.
- **A stratified validation sample is not a representative one.** The batch was
  built to over-weight multi-class filers and does so by **19.3x** (92.6% of its
  targets versus 4.8% of the candidate pool). Its 39.7% realisation is a
  worst-case stress result, and reading it as the plan-wide expectation would be
  as wrong as the defect it exposed. Across the whole pool the correction costs
  5.1%, not 60%.

`expansion_plan_v2` (61,007 targets, 6.2 GiB, 163,413 calibrated months, 70.5%
`UNKNOWN` reduction) is proposed alongside v1, which is left untouched.

### Phase 9L.2 — the selective expansion plan

"Expand selectively" now has a number. **61,984 filings and 6.4 GiB close 100% of
the solvable gap**, against 269,538 filings and ~150 GiB for the naive
fetch-the-whole-window approach — 77% fewer documents and 96% less storage for
identical coverage. Nothing was downloaded.

The gap was classified before anything was planned, because the distinction
between gaps filings can close and gaps they cannot is the whole decision. Of
258,463 `UNKNOWN` month-verdicts: **172,270 (66.7%) are solvable**, 36,661
(14.2%) have no resolvable CIK, 30,070 (11.6%) have a CIK but no catalogue filing
that could cover them, 606 (0.2%) are identity-ambiguous, and 18,856 (7.3%) are
already covered. The floor is therefore **67,337 `UNKNOWN` (26.1%)** — a 73.9%
reduction is the ceiling, and no budget moves it.

Three findings shaped the plan.

- **8-K carries the phase.** Alone it reaches 98.0% of the solvable gap for 2.4
  GiB across 60,701 filings. 10-Q reaches 70% for 81.3 GiB; 10-K 27% for 40.2
  GiB. The 8-K population is genuinely useful rather than merely numerous: 42 KB
  mean, 96.4% observed cover yield, and event-driven timing that spreads through
  the year where periodic reports cluster.
- **Coverage-first greedy run to exhaustion *is* the interval cover.** Plan A and
  the minimum-temporal-cover plan return the same 61,984 filings, because each
  selection re-scores against what is already covered and a filing whose months
  are wholly taken contributes zero. They are reported as one result, not two.
- **The co-registrant duplicate is real and now explained.** 9L.1's "32,601 vs
  32,584" was an artifact of matching on accession alone: 17 accessions are held
  under more than one CIK — Entergy and Southern Company utility families filing
  one document for several registrants — giving 29 surplus artifacts, all with a
  single distinct SHA-256. Matching on `(cik, accession)` reconciles exactly, and
  that pair is the planner's filing identity.

The shared-CIK limitation was quantified rather than fixed: 264 CIKs are claimed
by more than one tracked identity, covering 620 identities, 69 of which keep
`cik=NULL`, across 20,428 month rows and 19,201 `UNKNOWN`. Almost all are
preferred and baby-bond tickers (`RILYG`, `AFGB`, `SOJC`, `MGRB`) — non-common
securities a common-stock universe excludes anyway — with `AIZ`/`AIZN` at CIK
1267238 the worked case. **Recommendation for a later phase: model CIK as
issuer-level evidence in its own relation rather than as a unique column on
`historical_securities`.** No migration was run.

Catalogue completeness was checked offline: of 2,604 referenced history files,
2,415 end before 2022 and only **189 could overlap the window**, so the 269,538
candidate set is essentially complete for the period being reconstructed.

Plan artifacts live under `derived/` — `expansion_plan_v1.{csv,jsonl,sha256}` and
`validation_batch_1.jsonl` — and are excluded from reconciliation: trusted ==
files_on_disk == 38,355, 0 orphans, and the corpus fingerprint is unchanged.

### Phase 9L.1 — what the corpus can actually support

The corpus was read offline and measured against the monthly universe. **Six
filings per security is not enough, and the reason is time, not volume.**

Extraction succeeded completely: 32,584 of 32,584 filings parsed, no failures and
no missing files, yielding 43,163 registered-class rows in 1,086 s. 30,093 of
those rows are common stock, 12,274 something else, and 796 the evidence cannot
place. Classification is overwhelmingly title-led (39,760 `TITLE_ONLY`, 2,532
`TITLE_AND_MEMBER`, 147 `CONFLICTING`), exactly as the 9K.2 policy intends.

The binding constraint is *when* the filings are from. A harvest capped at the
six most recent filings per security produced a corpus that is 98.2% dated 2022
or later and 81.9% dated 2026, spanning a median of **100 days** per filer. The
research universe spans 55 months. Six recent filings cannot describe it, and the
measured result is that this corpus closes only **8.0%** of the universe's
258,463 `UNKNOWN` month-verdicts at the current 90-day carry-forward.

Three rules were established here.

- **A source database is named, never inherited.** `bind_source` takes an
  explicit path, opens it `mode=ro`, and refuses unless the universe it holds
  matches the expected count and digest. This is the 9K.25 near-miss made
  impossible: the wrong database produced a fully green run over a population
  3,150 identities smaller, and nothing in the output said so.
- **A filing is a point, not an interval.** Everything that turns dated cover
  facts into monthly coverage is inference, so direct and carried figures are
  never pooled. Carry-forward is forward-only; measured across 0/30/60/90/120/180
  days it buys 0 / 61.5 / 107.1 / 147.2 / 186.0 / 263.3 percent more
  security-months over the exact-date floor. **90 days is retained** — it is the
  point where the curve is still steep without a filing speaking for two quarters
  it cannot see.
- **Derived output is not evidence.** The 229 MB index lives under `derived/`,
  excluded from reconciliation exactly as `checkpoints/` is, and is rebuildable
  from the manifest and the stored bytes. The corpus fingerprint was identical
  before and after the whole analysis.

What expansion would buy is now measured rather than guessed. Every qualifying
filing inside the universe's own window is 292,866 documents, of which 269,521
are not held; at measured per-form sizes that is **≈150 GiB** (8-Ks dominate the
count at 42 KB mean, while 10-Qs and 10-Ks carry the bytes). Fetching them would
raise the reachable `UNKNOWN` share from 8.0% to **76.7%**.

It cannot reach 100%, and the residue is a different problem: **37,949 monthly
rows (14.1%) belong to identities with no resolvable CIK**, and 978 of the 1,252
historical securities in the universe have no CIK at all. No quantity of SEC
filings answers those — that gap is a historical ticker→CIK limitation of the
free record, not a harvesting shortfall.

Two structural limits were also recorded. `historical_securities` carries
`UniqueConstraint("cik")`, so a multi-class filer cannot store both classes under
one CIK; the second keeps `cik=None` and loses its filer handle. And 2,053 of
5,771 submissions catalogues reference 2,604 further history files that were
never fetched, so even the *metadata* of the deep past is incomplete.

Retaining whole documents is justified rather than assumed: on a deterministic
400-document sample, 98.5% carry at least one material-event signal — 56.2%
earnings, 53.8% an explicit 8-K item, 49.5% acquisition language, 12.0% listing
or delisting events.

### Phase 9K.25 — the production SEC evidence corpus

> **Historical (Generation V1).** The corpus described below, its manifest
> and its checkpoints lived on the BEK drive, which is permanently
> unavailable as of B2.9X. The figures are a record of what was built, not of
> what exists. See [B2.9X](../storage-layout.md#b29x-the-second-generation).

The corpus was complete. All 8,919 production identities had been harvested
across 36 chunks of 250 (the last holds 169), and the terminal state is **38,355
trusted artifacts** — 5,771 submissions catalogues and 32,584 filing documents —
over 38,540 manifest records and 37,695,067,178 logical bytes. Every artifact's
SHA-256 was recomputed from disk at the end and matched what the manifest
recorded.

29,479 HTTP requests were issued in this phase for 3 non-200 responses, all
`503 Service Unavailable` and all recovered by the retry policy: each of the
three URLs ends `DOWNLOADED status=200` in the manifest with real bytes and a
digest. No target finished `FAILED` or `SKIPPED`. Every one of the 28 chunks
converged on its third pass with zero new bytes, so two fetching passes were
always sufficient.

Two rules were added here.

- **Verification is tiered, and the tiers are reproducible.** Rehashing the whole
  corpus after every chunk reached 1,523 s at 8,963 artifacts and grows with the
  corpus, so 28 more of those would have cost more hours than the fetching did.
  Instead every chunk gets a full structural reconciliation and a full SHA of
  everything it wrote, plus a sample of the older corpus taken by a fixed rule —
  **sorted by `(sha256, url)`, even stride, `max(500, 5%)`**. The ordering comes
  from the artifacts' own digests, never from process state or the clock, so
  anyone can reproduce exactly which artifacts were checked. Five full-corpus
  rehashes at offsets 3000, 4250, 5500, 6750 and 8000 and a sixth at the end
  confirmed the tiers: no artifact the sampling passed was later found to have
  drifted.
- **The sweep's database is named explicitly, and read-only.** `.env` points
  `DATABASE_URL` at `compounder_radar.db`, but the production universe lives in
  `stage9k.db`; a sweep run without the override selects a *different* 5,769
  identities and every chunk still passes its gates. The completed checkpoints
  are what settle it — each stores the SHA-256 of its frozen identity list, and
  all six from 9K.23–9K.24 reproduce from `stage9k.db` and from nothing else.
  The sweep now opens it `mode=ro&uri=true` so it cannot be written at all.

Of the 6,919 identities in this phase, 4,763 (68.8%) resolved to a CIK and were
requestable — 4,475 through the EDGAR ticker map and 288 already stored — and
2,156 did not. An unresolved identity is recorded as such and never guessed at.

The primary database is untouched: `compounder_radar.db` is byte-identical
(`02a6660b…`, 249,155,584 bytes) with an unchanged mtime and no WAL or journal
sidecar, as is `stage9k.db` (`20a77d24…`), whose WAL is empty and predates the
sweep.

### Phase 9K.13 — the SEC evidence writer

Phase 9K.12 found that the SEC harvest had no code: `SEC_EVIDENCE_DIR` was
referenced only by the setting that declares it and the resolver that verifies
it. `src/stock_screener/sec_evidence/` is that subsystem — storage, manifest,
harvest and sample — plus `api_clients.SecDocuments`, which fetches one document
and returns the response facts a stored artifact needs to be auditable.

Four rules govern it.

- **The root is verified, never created.** `open_evidence_root` requires the
  configured directory to already exist and only then creates the four known
  subdirectories beneath it. An unmounted drive raises.
- **Writes are anchored to that root.** An earlier draft created missing parents
  by walking up to the nearest directory that exists, which protects nothing:
  `/Volumes` always exists, so an unmounted `BEK` would have had the whole
  evidence tree built underneath it on the boot disk. Directories are now only
  created *below* a root just confirmed present, and a destination outside it is
  refused.
- **An artifact is whole or absent.** Temporary file in the destination
  directory, flush, `fsync`, atomic rename. A partial download never becomes a
  file the next run trusts.
- **Cache reuse is proved, not assumed.** An artifact is reused only when the
  manifest records it as stored *and* the bytes still hash to the recorded
  digest. Anything else is `INVALID_CACHE` and re-fetched, and a file with no
  manifest entry is re-fetched too — adopting it would invent provenance.

Outcomes are `DOWNLOADED`, `CACHE_HIT`, `INVALID_CACHE`, `FAILED`, `SKIPPED`.
Budgets (`max_requests`, `max_bytes`) are checked before each request and end a
run with `SKIPPED` entries, which is what makes the next run a continuation. The
CLI is `stock-screener evidence status | sample | harvest`, and a dry run issues
no request and writes nothing, the manifest included.

**No harvest was run.** No network request was made in this phase.

### Phase 9K.11 — point-in-time occupant attribution

Attributing a monthly observation asked "is this symbol in `companies`?" first and
stopped there if it was, which reads today's roster as a description of every
month the symbol ever had. `BBBY` was the measured case: all 29 observed months —
Bed Bath & Beyond's 17 on Nasdaq through 2023-05 and Beyond, Inc.'s 12 on NYSE
from 2025-08 — were credited to the live company. One occupant where the record
plainly holds two, and survivorship bias written directly into the universe.

Three rules now govern it.

- **The first question is whether the symbol changed hands, not who holds it.**
  `classify_symbol` answers it from the published fails-to-deliver record. Where
  one issuer ever held a symbol, the live row and any stored delisted row are the
  same business and the live one answers, exactly as before.
- **`last_trading_date` is not the boundary, though it reads like one.** Of the
  138 symbols carrying both a live row and a delisted row, **127** have a last
  trading date within days of the present, because the free record's last trading
  date is the last settlement its files happened to show. Leggett & Platt is not
  its own dead predecessor. Trusting that field would have moved 127 symbols off
  the live roster wholesale.
- **The live roster is reachable only from the most recent span.** Inside a
  sequence, `holder_spans` names the month's occupant and `security_identifiers`
  says which stored security carried that issuer's CUSIP. A month between two
  occupants' evidence is `REUSED` — recorded as a change of hands whose holder
  cannot be named — never handed to whoever holds the letters now.

The same defect had a mirror image in the class join: `build_universe` passed one
occupancy span, and `occupancy_of` places a date before the first run with the
first occupant, so a predecessor's cover page could still classify a successor's
months. A live company that inherited its symbol now carries its predecessor's
tenure as a run of its own, and the occupancy test refuses the old filing.

Measured over the staging record (458,708 observations, 268,780 monthly verdicts):

| | before | after |
| --- | --- | --- |
| `RESOLVED_COMPANY` | 233,480 | 226,469 |
| `RESOLVED_HISTORICAL` | 33,458 | 45,492 |
| `REUSED` | 11,629 | 35,102 |
| `UNRESOLVED` | 180,136 | 151,530 |
| `ELIGIBLE` monthly verdicts | 9,256 | 9,066 |
| live securities ever `ELIGIBLE` | 1,714 | 1,659 |
| delisted securities ever `ELIGIBLE` | 486 | 522 |

301 `ELIGIBLE` rows moved off a live company. 55 live companies lost months they
never traded in and 36 delisted securities gained months they did.
