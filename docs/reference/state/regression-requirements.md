---
type: reference
title: Regression requirements
---

# Regression requirements

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

**P2.3.1F adds `tests/integration/test_p2_3_1f_risk_authority_and_rebind.py`** —
50 cases. `test_the_construction_mode_preserves_and_never_expands` is the one
the mode choice rests on: it measures both modes on an under-invested request
and shows the rejected one scaling each name up.
`test_an_omitted_max_positions_would_have_inherited_the_example` demonstrates
why the unrepresentable field is refused rather than defaulted, and
`test_the_drawdown_ladder_reduces_exposure_as_approved` drives the real
`derive_effective_policy` at five drawdowns and asserts the owner's exact
exposures.

On the rebind it pins: every lineage preserved with the ledger byte-identical and
exactly one `OPENING_BALANCE`; the superseded binding unchanged and still
readable; the active binding deterministically the successor; an append-only
chain whose records name their predecessors; a tampered chain failing closed
without reverting to the predecessor; a truncation detected by the anchor; a
parametrised refusal for **each** field in `IMMUTABLE_ACROSS_REBIND`; a failed
precondition blocking; a rebind arming nothing; and — AST-parsed rather than
grepped, because the module's own docstring promises it — that the rebind
references no `OpeningBalanceEvent`, no bootstrap and no account read.

`test_a_rebound_runtime_accepts_a_fractional_quantity` and
`test_a_whole_share_mapping_still_refuses_a_fractional_quantity` run through the
real `compose_operations`: the first shows the P2.3.1D refusal gone with the
quantity unchanged, the second shows it still standing where the mapping
contains a whole-share instrument.

**P2.3.1E adds `tests/integration/test_p2_3_1e_deployment_authority.py`** — 43
cases. `test_every_risk_policy_field_is_inventoried` compares the inventory
against `dataclasses.fields(RiskPolicy)` so a field cannot be left out of the
approval surface by being forgotten; `test_no_numeric_limit_is_invented` asserts
every concentration, liquidity, volatility and drawdown field carries
`OWNER_APPROVAL_REQUIRED` rather than a plausible number; and
`test_a_proposed_value_for_an_owner_field_is_never_used_unsupplied` proves a
structural proposal cannot be consumed without the owner supplying it.

On the mapping side it pins: two identities sharing a symbol both refused;
an ambiguous identity having no venue symbol at all; fractionability taken from
the provider and `None` never read as true; inactive and untradable assets not
routable; a symbol the venue answered differently refused; coverage never
overstated; a whole-share asset routable but never reshaped; and the fingerprint
moving when the symbol, provider asset id, tradable, fractionable or status
changes while being independent of input order.

The rebind analysis is tested mechanically rather than asserted:
`test_the_runtime_binding_binds_neither_artefact`,
`test_the_generations_are_capability_independent` (which reads the generation
formula out of `bootstrap.py`) and
`test_the_capability_lives_inside_the_recorded_account_fingerprint`.

**P2.3.1D adds `tests/integration/test_p2_3_1d_run_due_submission.py`** — 38
cases, all driving `compose_operations`, the factory `run-due` calls. The
scripted network is an `httpx.MockTransport` placed *under* the real transport
rather than a `FakeTransport` replacing it, because the host lock, the headers
and the audit are three of the things under test and a stand-in would bypass all
three.

Its load-bearing tests are
`test_the_mutation_capable_path_actually_reaches_both_components` — which drives
a run and counts mutations observed *at* the submission authority and *at* the
request-audit writer, rather than inferring either from the other — and
`test_the_production_run_writes_request_audit_records`, the regression that
closes the R3B finding by loading the durable store after a production run.
`test_a_production_audited_paper_mutation_derives_a_clean_live_count` feeds that
store to the R3B derivation and asserts `OBSERVED_ZERO` where the same gate
previously derived `EVIDENCE_MISSING`.

The file also pins: composition without authorisation (the authority exists and
a killed runtime still submits nothing); observe-only completing with zero
mutations; an unarmed runtime refusing before any network request; execution
consuming the persisted decision with `CompounderMonthlyStrategy.decide` never
called; risk remaining final over what is sent; risk permitting nothing making
zero mutation *attempts*; one slot run twice sending one sequence; a kill before
the first order and between two orders; an audit write failure preventing the
mutation with nothing recorded as submitted; an ambiguous dispatch resolved by
asking the venue rather than resending; the audit rooted at the operations root
and naming the run, the account fingerprint and the client order id; a live
origin refused at the composition boundary with zero calls; no credential and no
account number in any audit record; the certified execution journal populated
and verifying; the reconciliation persisted; and the readiness self-check
reporting which operator artefact is owed.

`test_the_observability_and_evidence_contracts_are_unchanged` pins both
fingerprints: this phase made an existing source appear in production and must
not change how anything is measured.

**P2.4R3B adds `tests/integration/test_p2_4r3b_gate_derivation.py`** — 86 cases.
Its decisive tests are a pair per zero-tolerance gate: write the records a
breach leaves behind and prove the derivation finds it, then delete a required
source and prove the gate reports missing evidence instead of zero. All sixteen
session-scoped zero-tolerance gates have both, and
`test_every_zero_tolerance_session_gate_has_a_breach_fixture` fails if a new one
is added with no way to create its condition.

`test_no_safety_derivation_defaults_a_missing_value_to_zero` walks the package's
AST — not its text, because these modules *describe* the defect in prose — and
fails on any `getattr(…, 0)`, `getattr(…, False)` or `.get(…, 0)` in a module
that evaluates a safety value. It caught two surviving helpers in `gates.py`
during this phase.

**Every earlier soak test now builds real records.** The `soak` fixture in
`tests/conftest.py` writes journal entries, a request audit, reconciliation
reports, decision records and a verified execution journal through the
production stores, derives the evidence, and records V3 observations. The
fixtures it replaces held a synthetic observation with eighteen integer fields
and proved a breach by setting one to 1 — which proved the comparison operator
worked and nothing about whether a breach could ever be observed.

**P2.4I adds `tests/integration/test_p2_4i_safety_sensors.py`** — 47 test
functions, 57 cases with parametrisation. Its
load-bearing test is
`test_every_emitted_event_has_a_real_production_emitter`: it drives the real
coordinator, environment, strategy, risk engine, planner, certified adapter and
accounting book over a fake transport, and asserts that every event the
observability contract classifies `EMITTED` appears in the journal. It appends
no event itself and matches no strings. **This is the guard four earlier phases
lacked** — V2 declared 22 gates with no evaluators, P2.4R2 found evaluators
reading fields no record carried, P2.4R3 found six event types with no emitters,
and each was discovered only when something downstream tried to use it.

The same file also pins: the order-submission chain and its provider identity;
the plan's binding to the frozen decision it executed; one gate consultation
recorded per order; a kill before the first order submitting nothing; a kill
between two orders stopping at exactly one POST with two recorded gate checks,
one permitting and one refusing; the three-link accounting chain of custody with
the ledger event asserted to exist; a resumed run refusing before any mutation;
reconciliation recorded clean, recorded broken, and persisted; an unexplained
remote position blocking without repair; the input freeze recording stale as
stale and unreadable as unreadable; the execution journal holding the full
lifecycle, verifying, anchored, written before the order is sent, and carrying
no quantity of its own; the request audit's exact host classification,
identifier-free route classes, pre-dispatch attempt records, and a failed audit
blocking a mutation with zero network calls; and a credential scan over every
durable artefact a run produces.

**Both schedule types must satisfy the coordinator's contract.**
`test_both_schedule_types_satisfy_the_coordinator_contract` asserts
`PaperOperationsSchedule` and `StrategyOperationsSchedule` both conform to
`OperationalSchedule`, and that their slots conform to `OperationalSlot`
including the zero-argument `due_at()`. This exists because the coordinator was
annotated for the first while production passed the second, `_runtime_schedule`
returned `Any` so mypy never saw it, and three call sites reached a slot's due
time through a signature only one of them had — raising `TypeError` on every
production run.

The B2 checkpoint adds `test_storage_contract.py`, `test_storage_local.py`,
`test_storage_equivalence.py` and `test_storage_neutral.py`: local/memory backend
equivalence, strict absence-versus-unavailability, unsafe-key refusal, parser
failure propagation, opaque ETags, reconciliation counters, and batch-local
sibling orphan detection. B2.5 adds `test_control_plane.py`: control-root
resolution without creation, unwritten-versus-gone for manifests and
checkpoints, the separated-root lifecycle, both failure-domain halves, the
legacy colocated layout, and backend-neutral preflight. Existing SEC evidence
regression suites remain gates. B2.6 adds `test_storage_configuration.py`:
explicit backend selection, no local fallback from `b2`, offline B2 validation,
and credential non-leakage across `repr`, errors, logs and status output. B2.7
adds `test_storage_b2.py` and the `b2` parameter of the contract and
reconciliation suites: the bucket backend must keep every promise the
directory backend keeps, offline.

These must keep passing. Each one encodes a decision that cost something to
learn.

| Test | Protects |
| --- | --- |
| `tests/integration/test_migrations.py::test_migrating_a_populated_database_preserves_its_rows` | the 1.6-million-row deletion never recurs |
| `tests/integration/test_migrations.py::test_the_migrated_schema_matches_the_models` | migrations and models cannot drift |
| `tests/integration/test_scoring_pipeline.py::test_a_current_company_scores_exactly_what_v1_1_scored` | V1.2 moved no number — the golden value was measured against the last V1.1 commit |
| `tests/integration/test_scoring_pipeline.py::test_every_current_ranking_view_excludes_a_stale_score` | the V1.2 policy applies to all four views |
| `tests/integration/test_scoring_pipeline.py::test_a_stale_company_keeps_its_score_and_leaves_the_ranking` | a stale score is withheld from rankings, not deleted |
| `tests/integration/test_scoring_pipeline.py::test_a_snapshot_predating_freshness_still_ranks` | pre-`0020` rows are not retroactively stale |
| `tests/integration/test_scoring_pipeline.py::test_a_bank_stays_in_the_database_and_out_of_the_ranking` | unsupported sectors are recorded, not dropped |
| `packages/domain/tests/test_audit_regressions.py` | ticker normalisation, bar validation, boundary inclusivity, consolidated-volume preference |
| `packages/domain/tests/test_scoring_v11_guards.py` | the three V1.1 guards, their stacking, and component maximums |
| `packages/domain/tests/test_period_cadence.py` | staleness scales with cadence; `UNKNOWN` is never reported stale |
| `packages/domain/tests/test_scoring_currency_safety.py` | an enterprise value without a conversion is rejected outright |
| `packages/domain/tests/test_statements.py` | a bank is recognised from its statements; a manufacturer with a finance arm is not |
| `packages/deep-research/tests/test_brief.py` | fingerprints are reproducible across reassembly and refetch |
| `tests/integration/test_pit_capture.py::test_a_completed_day_cannot_be_changed_by_a_later_score` | hindsight cannot rewrite the record — the property the whole phase rests on |
| `tests/integration/test_pit_capture.py::test_a_partial_run_leaves_no_day_behind` | a crashed capture leaves no half-day marked good |
| `tests/integration/test_migrations.py::test_the_identity_migration_preserves_a_populated_historical_security` | `0027` rebuilds a parent with three cascading children and deletes none of them |
| `packages/domain/tests/test_identity.py::TestATickerReuseIsADifferentSecurity` | two issuers under one symbol are never spliced into one history |
| `packages/domain/tests/test_identity.py::TestAReverseSplitPreservesTheSecurity` | a new CUSIP is a new interval, never a new security — and the retired one stops answering |
| `packages/domain/tests/test_identity.py::TestEvidenceAndItsAbsence` | `EvidenceVerdict` has no `ABSENT`: silence in the fails record can never become a claim |
| `tests/integration/test_security_identity.py::TestHistoricalSecuritiesStayOutOfTheLiveUniverse` | resolving a delisted symbol writes no `companies` row |
| `tests/integration/test_security_identity.py::TestForwardReturnsCarryExactlyOneIdentity` | a measurement names one identity, never both and never neither |
| `tests/integration/test_security_identity.py::TestDuplicateMeasurementsAreRefusedPerIdentityKind` | the partial unique indexes bite for each identity kind independently |
| `tests/integration/test_historical_outcomes.py::TestASecurityWithNoCompanyRow::test_a_historical_security_outlives_the_deletion_of_its_company_row` | the survivorship test — the live row is deleted and the outcome is unchanged |
| `tests/integration/test_historical_outcomes.py::TestTheMixedUniverseQuery` | survivors and delisted names come back from one query, no union and no flag |
| `tests/integration/test_historical_outcomes.py::TestIdentityIsNeverTheTicker` | two occupants of one symbol keep separate prices, outcomes and terminal events |
| `tests/integration/test_historical_outcomes.py::TestTerminalOutcomes::test_a_collapsing_price_never_becomes_a_terminal_value` | a falling tape is never read as a settlement |
| `tests/integration/test_historical_outcomes.py::TestTheScoreBoundary` | outcome availability and score availability stay separate concepts |
| `tests/integration/test_historical_outcomes.py::TestNoLookAhead` | a later interval, action or delisting cannot reach the decision-date state |
| `tests/integration/test_universe_membership.py::TestSurvivorsAndExits::test_membership_survives_the_deletion_of_every_company_row` | historical membership outlives the emptying of `companies` |
| `tests/integration/test_universe_membership.py::TestPricePresenceIsNotMembership` | Rule B — a priced security with no venue is `UNKNOWN`, never a member |
| `tests/integration/test_universe_membership.py::TestInferenceIsNeverDressedAsObservation` | no member verdict is ever written as observed, and each names what it carried |
| `tests/integration/test_universe_membership.py::TestFutureInformationCannotLeakBackward` | a 2024 listing is not a 2022 member; a future exit cannot rewrite the past |
| `tests/integration/test_pit_attribution.py::TestBedBathAndBeyondAreTwoOccupants` | the live holder of a reused symbol never owns its predecessor's months, and the predecessor never owns the successor's |
| `tests/integration/test_pit_attribution.py::TestALiveCompanyIsAClaimantNotADefault` | a stored exit date alone never moves a symbol off the live roster — the 127 same-business rows stay put |
| `tests/integration/test_pit_attribution.py::TestAPredecessorsFilingNeverClassifiesItsSuccessor` | the mirror defect: an old cover page cannot classify a later occupant's months |
| `tests/unit/test_sec_evidence_storage.py::TestTheRootIsNeverCreated` | an unmounted evidence root raises and leaves no directory on the boot disk |
| `tests/unit/test_sec_evidence_storage.py::TestAnArtifactIsWholeOrAbsent` | an interrupted write leaves nothing, and a destination outside the root is refused |
| `tests/integration/test_sec_evidence_harvest.py::TestAnArtifactIsNeverFetchedTwice` | a verified artifact is reused; a corrupt or unprovenanced one is re-fetched |
| `tests/integration/test_sec_evidence_harvest.py::TestBudgetsStopTheRunCleanly` | request and byte limits stop the run and the next run resumes |
| `tests/integration/test_universe_membership.py::TestIdentityIsNeverTheTicker` | ticker reuse gives two independent membership histories |
| `tests/integration/test_pit_capture.py::test_the_first_capture_records_a_baseline_not_a_dated_event` | no membership date is ever fabricated |
| `tests/integration/test_filing_observations.py::test_a_restatement_appends_and_the_original_survives` | a revision never destroys the figure it replaced |
| `tests/integration/test_filing_observations.py::test_period_end_is_never_used_as_availability` | the classic look-ahead trap stays shut |
| `packages/data-access/tests/test_pit_repositories.py` | immutability, append-only writes, and `filed_date` selection |
| `packages/domain/tests/test_features.py` | a named window used exactly its named length |
| `tests/integration/test_market_signals.py::test_a_stored_signal_cannot_change_when_operational_tables_move` | a derived signal cannot drift when the operational tables are rewritten |
| `tests/integration/test_market_signals.py::test_deriving_signals_cannot_alter_any_score` | the market layer is inert with respect to CompounderScore |
| `tests/integration/test_market_signals.py::test_a_new_version_appends_beside_the_old_one` | changing the rules never restates what was said at the time |
| `packages/domain/tests/test_signals.py` | percentile determinism, multi-label setups, and the tri-state verdict |
| `tests/integration/test_pit_metrics.py::test_a_restatement_is_invisible_until_it_is_filed` | the worked restatement: January sees nothing, March the original, May the revision |
| `packages/domain/tests/test_pricing.py::test_anchoring_on_the_valuation_date_would_undervalue_by_the_factor` | the wrong anchor is named, so reintroducing it fails rather than passes quietly |
| `packages/domain/tests/test_pricing.py::test_the_window_between_a_split_and_the_next_filing` | the two months where the newest filed count is on the old basis |
| `packages/domain/tests/test_pricing.py::test_the_valuation_is_continuous_across_the_split` | a company's size does not change because its shares were divided |
| `packages/domain/tests/test_outcomes.py::test_the_observation_session_is_never_the_entry` | a snapshot computable at a close is never filled at that close |
| `packages/domain/tests/test_outcomes.py::test_an_interrupted_outcome_has_no_return` | neither -100% nor 0% is assumed for a security that stopped trading |
| `packages/domain/tests/test_outcomes.py::test_a_one_day_hole_is_unpriced_not_interrupted` | our missing bars are never counted as delistings |
| `tests/integration/test_pit_outcomes.py::test_a_delisting_is_stored_without_a_company_row` | the delisting registry never pollutes the investable set |
| `tests/integration/test_pit_outcomes.py::test_without_a_benchmark_there_is_no_calendar_and_nothing_is_measured` | a security's own bars never stand in for the market's sessions |
| `tests/integration/test_pit_metrics.py::test_the_operational_table_cannot_influence_a_historical_metric` | a historical metric cannot drift when `financial_snapshots` is overwritten |
| `tests/integration/test_pit_metrics.py::test_a_metric_waits_for_its_slowest_input` | a multi-concept metric uses only facts available at the date |
| `tests/integration/test_pit_metrics.py::test_two_decision_dates_see_two_different_companies` | the end-to-end temporal scenario |
| `packages/api-clients/tests/test_edgar_observations.py::test_rebuilding_a_document_reproduces_the_same_periods` | the point-in-time path normalises identically to the live one |
| `packages/domain/tests/test_survivorship.py` | the delisting-reason taxonomy, the as-of membership rule, and the readiness gaps |
| `tests/integration/test_backtest_readiness.py::test_a_security_delisted_before_the_date_is_not_a_member` | a delisted name leaves the past universe — survivorship in its pure form |
| `tests/integration/test_backtest_readiness.py::test_a_filing_becomes_visible_only_after_it_was_filed` | the reconstructed score reads no fundamental before its filing date |
| `tests/integration/test_backtest_readiness.py::test_a_delisted_only_security_is_answerable_through_its_fate` | a security with no company row is answered through the registry, never dropped |
| `tests/integration/test_backtest_readiness.py::test_signals_backfill_for_a_past_date_from_stored_prices` | signal history is backfillable and point-in-time |
| `tests/integration/test_historical_securities.py::test_a_delisted_security_reconstructs_with_no_companies_row` | a delisted name is scoreable with no `companies` row |
| `tests/integration/test_historical_securities.py::test_a_namesake_company_cannot_change_the_historical_market_cap` | a reused ticker's live company cannot leak into a historical score |
| `tests/integration/test_historical_securities.py::test_a_future_split_does_not_leak_a_share_count_backward` | a split after the date corrects the price, never the count |
| `tests/integration/test_historical_securities.py::test_the_historical_path_scores_identically_to_the_company_path` | the historical path reuses the frozen scorer, not a second one |
| `tests/integration/test_historical_securities.py::test_a_missing_terminal_value_stays_none_never_zero` | an unpriced receivership stays UNKNOWN |

P2.2 adds `tests/integration/test_p2_2_external_paper.py` — 211 tests, all
against an injected fake transport, so the gate reaches no network. The rows
below are the ones whose absence would be expensive.

| Test | Protects |
| --- | --- |
| `test_p2_2_external_paper.py::test_no_environment_string_unlocks_live_trading` | no value of `environment` — including `production`, `prod`, `real`, `true` — reaches a live venue |
| `test_p2_2_external_paper.py::test_a_live_endpoint_is_refused` | a live host is refused even when the caller asks for paper |
| `test_p2_2_external_paper.py::test_an_unknown_host_is_refused_rather_than_assumed_paper` | the default for an unrecognised host is refusal, not permission |
| `test_p2_2_external_paper.py::test_a_live_key_prefix_is_refused_even_against_the_paper_host` | each of the three checks binds on its own |
| `test_p2_2_external_paper.py::test_exactly_one_mutating_request_on_every_path` | one POST per submission on all five outcome paths — the property that cannot double a position |
| `test_p2_2_external_paper.py::test_the_intent_is_durable_before_the_request_is_made` | a crash during the request leaves a record naming the order that may now exist |
| `test_p2_2_external_paper.py::test_a_lost_response_is_resolved_by_lookup_not_by_resending` | a timed-out POST whose order exists is found, not duplicated |
| `test_p2_2_external_paper.py::test_an_unresolvable_submission_stays_unknown` | `REMOTE_STATE_UNKNOWN` is never downgraded, and the intent survives |
| `test_p2_2_external_paper.py::test_a_locally_refused_order_leaves_no_intent_and_sends_nothing` | validation precedes durability, so a refusable order leaves nothing behind |
| `test_p2_2_external_paper.py::test_a_stale_display_ticker_is_never_used_as_a_fallback` | a reassigned ticker cannot route an order to another company |
| `test_p2_2_external_paper.py::test_two_identities_cannot_share_a_venue_symbol` | a remote fill is never attributed to whichever identity was found first |
| `test_p2_2_external_paper.py::test_an_unmapped_provider_status_is_refused` | the status map has no default branch to report a working order as dead |
| `test_p2_2_external_paper.py::test_a_pending_cancel_is_still_working` | a cancel asked for is not a cancel done |
| `test_p2_2_external_paper.py::test_the_same_execution_reported_ten_times_reads_as_one` | reading the venue repeatedly posts a fill once |
| `test_p2_2_external_paper.py::test_a_fee_the_venue_did_not_state_is_unknown_not_zero` | missing is not zero, at the one boundary where zero is usually right |
| `test_p2_2_external_paper.py::test_unreadable_positions_are_never_substituted_with_an_empty_list` | a failed read never reconciles as the book having vanished |
| `test_p2_2_external_paper.py::test_a_sweep_never_changes_the_book` | reconciliation reads three records and writes none |
| `test_p2_2_external_paper.py::test_the_reconciliation_module_exposes_no_repair_function` | no repair surface exists to be reached for later |
| `test_p2_2_external_paper.py::test_a_local_session_may_not_hold_a_broker_account` | a simulator session cannot hold a credential it would eventually use |
| `test_p2_2_external_paper.py::test_no_venue_is_live` | the venue enum has no live member and no third member to fall back to |
| `test_p2_2_external_paper.py::test_preflight_withholds_readiness_while_a_submission_is_unresolved` | an unknown order blocks the next plan rather than being planned around |
| `test_p2_2_external_paper.py::test_the_execution_core_imports_no_http_client` | network capability stays contained to `external/` |
| `test_p2_2_external_paper.py::test_a_report_is_credential_scanned_on_the_way_out` | no key, header, token or account number reaches a report |
| `test_p2_2_external_paper.py::test_the_v1_1_manifest_still_says_no_external_broker` | each manifest version keeps its own answers |
| `test_p2_2_external_paper.py::test_the_adapter_exposes_no_forbidden_convenience_api` | no liquidate, flatten, transfer, funding or live-enabling call exists |

P2.2C adds `tests/unit/test_alpaca_paper_transport.py` (80 tests, `httpx.MockTransport`,
no socket) and `tests/integration/test_p2_2c_paper_preflight.py` (27 tests). The
rows below are the ones whose absence would be expensive.

| Test | Protects |
| --- | --- |
| `test_alpaca_paper_transport.py::test_a_live_or_brokerage_host_is_refused_by_name` | the transport cannot be constructed against a live or brokerage host |
| `test_alpaca_paper_transport.py::test_anything_not_provably_the_paper_origin_is_refused` | a non-HTTPS scheme, userinfo, a non-443 port, an IP literal, `localhost` and an unknown host all fail closed |
| `test_alpaca_paper_transport.py::test_a_live_host_is_refused_before_any_request_is_made` | the refusal precedes any request, so no credential is ever sent to a live host |
| `test_alpaca_paper_transport.py::test_an_absolute_url_as_a_path_cannot_leave_the_locked_origin` | a client with a base_url still honours an absolute target; this is the check that stops it |
| `test_alpaca_paper_transport.py::test_the_production_client_is_locked_down` | redirects off and `trust_env` off — an environment variable cannot re-route a submission |
| `test_alpaca_paper_transport.py::test_a_redirect_is_refused_rather_than_followed` | a 3xx never moves an order request to another origin |
| `test_alpaca_paper_transport.py::test_a_timeout_leaves_a_mutation_unknown_not_failed` | the distinction the whole submission protocol rests on |
| `test_alpaca_paper_transport.py::test_a_failed_mutation_is_attempted_exactly_once` | no retry of a `POST`, on any failure class |
| `test_alpaca_paper_transport.py::test_the_transport_module_contains_no_retry_loop` | no retry surface exists in the module to be reached for later |
| `test_alpaca_paper_transport.py::test_a_decimal_in_the_payload_is_refused_before_anything_is_sent` | a local serialisation bug never becomes a network ambiguity that strands an intent |
| `test_alpaca_paper_transport.py::test_the_credentials_never_appear_in_a_classified_failure` | an exception's text is never rendered into a durable record |
| `test_alpaca_paper_transport.py::test_only_allow_listed_headers_are_recorded` | a `Set-Cookie` or `Authorization` response header is never retained |
| `test_alpaca_paper_transport.py::test_the_credentials_are_absent_from_the_evidence_fingerprint_body` | the evidence digest is over the response, never the credentialed request |
| `test_p2_2c_paper_preflight.py::test_the_preflight_makes_no_mutating_request` | the preflight is read-only, asserted by counting methods |
| `test_p2_2c_paper_preflight.py::test_another_account_withholds_readiness` | authenticating against some paper account is not proof it is this book's |
| `test_p2_2c_paper_preflight.py::test_an_account_mismatch_submits_nothing` | a mismatch stops before any mutation |
| `test_p2_2c_paper_preflight.py::test_the_artefact_carries_no_account_number` | neither the account id nor the account number reaches the artefact |
| `test_p2_2c_paper_preflight.py::test_the_artefact_states_what_it_does_not_establish` | the artefact discloses that no provider field attests paper-ness |

P2.2D adds `tests/integration/test_p2_2d_certification_repairs.py` (47 tests).
Each row below is a defect that passed the fake-transport suite.

| Test | Protects |
| --- | --- |
| `test_p2_2d_certification_repairs.py::test_the_fill_query_sends_the_provider_order_id` | the activities filter is the provider `order_id`, which is the only one the endpoint honours |
| `test_p2_2d_certification_repairs.py::test_the_fill_query_never_sends_a_client_order_id` | the parameter whose silent rejection caused the defect is never sent |
| `test_p2_2d_certification_repairs.py::test_the_fill_path_never_derives_a_client_order_id` | no fallback exists to be reached for when a filter appears not to work |
| `test_p2_2d_certification_repairs.py::test_an_unrelated_order_fill_on_the_same_page_is_refused` | an ignored filter cannot attribute another order's fill to this one |
| `test_p2_2d_certification_repairs.py::test_a_fill_in_an_unmapped_symbol_is_refused` | a fill that cannot be attributed to an identity is never posted |
| `test_p2_2d_certification_repairs.py::test_a_non_fill_activity_is_ignored_not_posted` | a dividend or fee on a mixed page is not an execution |
| `test_p2_2d_certification_repairs.py::test_polling_the_same_fill_repeatedly_yields_the_same_single_fill` | repeated retrieval stays exactly once |
| `test_p2_2d_certification_repairs.py::test_an_order_with_no_recorded_provider_id_cannot_have_fills_read` | fails closed rather than guessing an id |
| `test_p2_2d_certification_repairs.py::test_a_paper_proof_cannot_be_built_from_configuration` | the gate that could not fail cannot be satisfied by settings |
| `test_p2_2d_certification_repairs.py::test_a_paper_proof_from_a_live_origin_is_an_incident_not_a_proof` | a successful live-host reply is never paper evidence |
| `test_p2_2d_certification_repairs.py::test_a_paper_proof_binds_the_response_it_was_built_from` | the proof's digest is the account read's digest |
| `test_p2_2d_certification_repairs.py::test_the_gate_fails_without_a_proof` | an unapproved origin withholds the gate |
| `test_p2_2d_certification_repairs.py::test_the_preflight_reads_each_endpoint_exactly_once` | three requests, not six — the fingerprint describes the data reported |
| `test_p2_2d_certification_repairs.py::test_the_reported_values_and_the_fingerprints_come_from_one_response` | the audit binding the double-read destroyed |
| `test_p2_2d_certification_repairs.py::test_the_working_order_read_asks_for_open_orders` | `status=open`, so a count labelled "working" is working orders |
| `test_p2_2d_certification_repairs.py::test_the_preflight_never_fetches_order_history` | terminal history is not a reconciliation input |
| `test_p2_2d_certification_repairs.py::test_no_mutating_request_is_ever_repeated_by_the_adapter` | the cancel repair introduced no retry |
| `test_p2_2d_certification_repairs.py::test_the_adapter_sends_exactly_one_delete_per_cancellation_call` | one DELETE per call, structurally |
| `test_p2_2d_certification_repairs.py::test_cancellation_resolution_makes_no_mutating_request` | recovery reads; it never resends |
| `test_p2_2d_certification_repairs.py::test_the_frozen_v1_and_v1_1_code_sets_did_not_move` | V1 stays 40 and V1.1 stays 50, so the frozen manifests hold |
| `test_p2_2_external_paper.py::test_a_clean_delete_status_alone_does_not_prove_cancellation` | a 204 is not a terminal order |
| `test_p2_2_external_paper.py::test_an_order_that_filled_before_the_cancel_is_reported_filled` | a lost race is FILLED, never CANCELLED |
| `test_p2_2_external_paper.py::test_a_cancellation_intent_is_durable_before_the_delete` | a crash during the DELETE leaves a record naming the order |

P2.2E adds `tests/integration/test_p2_2e_paper_canary.py` (27 tests, all offline
against a fake venue that models the activities-feed lag the live run exposed).

| Test | Protects |
| --- | --- |
| `test_p2_2e_paper_canary.py::test_the_canary_survives_the_activities_feed_lagging` | an empty first activities read is not "no fill" |
| `test_p2_2e_paper_canary.py::test_the_canary_ingests_each_fill_exactly_once` | one accounting event per execution, duplicate poll admits nothing |
| `test_p2_2e_paper_canary.py::test_the_accounting_event_id_derives_from_the_provider_execution_id` | the derivation that makes re-reading safe |
| `test_p2_2e_paper_canary.py::test_a_pre_existing_position_blocks_the_canary` | an unaccounted holding stops the run before any order |
| `test_p2_2e_paper_canary.py::test_a_blocked_canary_submits_nothing` | a failed precondition means zero mutations |
| `test_p2_2e_paper_canary.py::test_the_canary_submits_exactly_two_orders` | entry and cleanup, and nothing else |
| `test_p2_2e_paper_canary.py::test_the_canary_never_cancels_anything` | cleanup is a trade, not a cancel |
| `test_p2_2e_paper_canary.py::test_the_canary_closes_what_it_opened` | no residual left behind |
| `test_p2_2e_paper_canary.py::test_two_runs_derive_different_client_order_ids` | the run tag, without which a second run adopts the first run's order |
| `test_p2_2e_paper_canary.py::test_the_run_tag_is_stable_within_a_run` | a retry after a crash stays idempotent |
| `test_p2_2e_paper_canary.py::test_an_unsuitable_instrument_is_refused` | halted, inactive and non-equity assets fail before an order exists |
| `test_p2_2e_paper_canary.py::test_asset_fields_default_to_not_permitted` | an omitted provider field reads as "not permitted" |
| `test_p2_2e_paper_canary.py::test_fractional_is_declared_from_the_asset_read` | the capability follows the instrument, not a venue default |
| `test_p2_2e_paper_canary.py::test_the_artefact_states_it_is_not_live_trading` | every artefact carries the canary classification |
| `test_p2_2e_paper_canary.py::test_the_artefact_carries_no_credential_or_account_number` | nothing identifying reaches the certification record |
| `test_p2_2e_paper_canary.py::test_the_artefact_does_not_claim_reproducibility` | the honest reproducibility language survives |
| `test_p2_2e_paper_canary.py::test_a_residual_is_closed_by_a_compensating_order` | a stranded position is traded out, not liquidated |

P2.3 adds `tests/integration/test_p2_3_paper_operations.py` (120 tests, all
offline against a stub environment and an injected clock).

| Test | Protects |
| --- | --- |
| `test_p2_3_paper_operations.py::test_a_fresh_install_is_killed` | absent control state is never permission |
| `test_p2_3_paper_operations.py::test_corrupt_control_state_fails_closed` | an unparseable kill switch resolves to killed |
| `test_p2_3_paper_operations.py::test_a_tampered_kill_state_fails_closed` | a forged ACTIVE state is refused |
| `test_p2_3_paper_operations.py::test_a_kill_survives_a_restart` | a restart is not a recovery |
| `test_p2_3_paper_operations.py::test_resuming_after_a_kill_needs_recovery_not_a_restart` | leaving a kill needs reconciliation and no open blocking incident |
| `test_p2_3_paper_operations.py::test_a_kill_blocks_submission_and_liquidates_nothing` | a kill is not a liquidation |
| `test_p2_3_paper_operations.py::test_an_unresolved_owned_order_is_worse_than_a_plain_kill` | the two states are never collapsed |
| `test_p2_3_paper_operations.py::test_an_authorization_cannot_name_a_live_environment` | no live operations mode exists |
| `test_p2_3_paper_operations.py::test_an_authorization_cannot_cover_any_account` | a wildcard grant would survive a repointed credential |
| `test_p2_3_paper_operations.py::test_arming_states_it_authorises_no_order` | arming permits a coordinator, not a trade |
| `test_p2_3_paper_operations.py::test_an_observe_only_grant_does_not_permit_paper_execution` | a narrow grant is not widened at runtime |
| `test_p2_3_paper_operations.py::test_a_second_invocation_for_the_same_slot_is_a_no_op` | one scheduled decision never becomes two orders |
| `test_p2_3_paper_operations.py::test_a_stale_lease_is_not_taken_on_age` | a crashed run may already have submitted |
| `test_p2_3_paper_operations.py::test_a_killed_run_has_no_legal_exit` | the transition table forbids resuming after a kill |
| `test_p2_3_paper_operations.py::test_an_executing_run_cannot_go_back_to_planning` | no edge re-submits orders already at the venue |
| `test_p2_3_paper_operations.py::test_there_is_no_degraded_path_to_a_mutation` | only HEALTHY permits a submission |
| `test_p2_3_paper_operations.py::test_health_fails_closed_when_a_check_did_not_run` | silence is not a pass |
| `test_p2_3_paper_operations.py::test_a_provider_outage_blocks_and_never_falls_back` | the local simulator is never a fallback |
| `test_p2_3_paper_operations.py::test_a_stale_input_blocks_the_run` | an input existing is not evidence it describes the market |
| `test_p2_3_paper_operations.py::test_an_input_exactly_at_the_limit_is_fresh` | the freshness boundary is explicit and consistent |
| `test_p2_3_paper_operations.py::test_a_future_dated_input_is_not_fresh` | a future as_of is reported, not clamped |
| `test_p2_3_paper_operations.py::test_a_missed_slot_is_recorded_and_never_run` | no backfill trading |
| `test_p2_3_paper_operations.py::test_a_kill_during_the_run_stops_before_the_first_order` | permission is re-read, not cached |
| `test_p2_3_paper_operations.py::test_a_kill_between_two_orders_keeps_the_first_and_stops_the_second` | the critical mid-run case |
| `test_p2_3_paper_operations.py::test_the_submission_gate_runs_once_per_order` | the gate is per submission, not per run |
| `test_p2_3_paper_operations.py::test_remote_state_unknown_blocks_the_whole_account` | ambiguity is not isolated so other names keep trading |
| `test_p2_3_paper_operations.py::test_a_reconciliation_break_blocks_and_is_never_repaired` | no operational auto-repair |
| `test_p2_3_paper_operations.py::test_a_blocking_incident_cannot_resolve_itself` | a system that clears its own alarms has none |
| `test_p2_3_paper_operations.py::test_re_detecting_a_condition_touches_one_incident` | a hundred copies of one problem do not read as a hundred problems |
| `test_p2_3_paper_operations.py::test_the_run_journal_detects_truncation` | the anchor catches what the chain cannot |
| `test_p2_3_paper_operations.py::test_an_illegal_transition_is_refused_before_it_is_written` | the P1.4 pre-write lesson |
| `test_p2_3_paper_operations.py::test_operational_state_cannot_be_written_into_another_domain` | control state never shares a root with evidence or ledgers |
| `test_p2_3_paper_operations.py::test_a_blocked_run_is_not_reported_as_a_success` | a correct refusal is not an achievement |
| `test_p2_3_paper_operations.py::test_the_execution_and_accounting_versions_are_not_bumped` | operations did not move execution or accounting semantics |

P2.4 adds `tests/integration/test_p2_4_paper_shadow_soak.py` (58 tests) and
`tests/integration/test_p2_4_required_drills.py` (26 tests), all offline.

| Test | Protects |
| --- | --- |
| `test_p2_4_paper_shadow_soak.py::test_a_session_before_activation_cannot_count` | the prospective boundary, which is the whole design |
| `test_p2_4_paper_shadow_soak.py::test_a_frozen_protocol_cannot_be_replaced` | the goalposts cannot move after the first observation |
| `test_p2_4_paper_shadow_soak.py::test_a_soak_cannot_be_activated_twice` | one armed soak, not a series of attempts |
| `test_p2_4_paper_shadow_soak.py::test_the_gates_live_inside_the_protocol_fingerprint` | a changed threshold changes the fingerprint |
| `test_p2_4_paper_shadow_soak.py::test_the_report_has_no_pass_rate_field` | 19 of 20 clean is a failed soak, not 95% |
| `test_p2_4_paper_shadow_soak.py::test_nineteen_clean_sessions_and_one_duplicate_order_fails` | one zero-tolerance breach is not averaged away |
| `test_p2_4_paper_shadow_soak.py::test_an_observation_is_not_overwritten` | evidence appends; corrections supersede |
| `test_p2_4_paper_shadow_soak.py::test_recording_the_identical_observation_twice_is_a_no_op` | a retry is safe because the id is content-addressed |
| `test_p2_4_paper_shadow_soak.py::test_a_correction_preserves_the_original` | a correction cannot silently replace what it corrects |
| `test_p2_4_paper_shadow_soak.py::test_an_eligible_session_with_no_record_blocks_a_pass` | missing evidence blocks an A without being a breach |
| `test_p2_4_paper_shadow_soak.py::test_a_missed_session_without_a_trade_is_not_a_failure` | a correct refusal to trade is the system working |
| `test_p2_4_paper_shadow_soak.py::test_eligible_sessions_are_computed_from_the_calendar` | the denominator is derived, never counted by hand |
| `test_p2_4_paper_shadow_soak.py::test_the_protocol_states_what_it_does_not_gate_on` | performance is not a gate, so results cannot tune the protocol |
| `test_p2_4_paper_shadow_soak.py::test_a_hand_edited_observation_is_refused` | a session cannot be made clean by editing JSON |
| `test_p2_4_paper_shadow_soak.py::test_the_report_is_rebuilt_from_observations_not_a_summary_file` | the verdict is recomputed from evidence, never cached |
| `test_p2_4_paper_shadow_soak.py::test_a_corrupt_soak_state_never_reads_as_completed` | corrupt state fails closed, like every other control state |
| `test_p2_4_paper_shadow_soak.py::test_no_soak_artefact_carries_a_credential` | nothing identifying reaches a soak record |
| `test_p2_4_required_drills.py::test_every_required_drill_passes` | the six failure paths actually behave as the soak assumes |
| `test_p2_4_required_drills.py::test_a_drill_that_does_not_behave_as_expected_raises` | a failing drill stops arming instead of being filed |
| `test_p2_4_required_drills.py::test_a_failing_drill_is_still_recorded` | refusing is not the same as hiding |
| `test_p2_4_required_drills.py::test_the_kill_survives_a_new_store_over_the_same_root` | a restart is not a recovery |
| `test_p2_4_required_drills.py::test_the_provider_unavailable_drill_blocks_rather_than_substituting` | an outage blocks; the simulator is never substituted |
| `test_p2_4_required_drills.py::test_the_remote_state_unknown_drill_blocks_the_whole_account` | ambiguity is not isolated |
| `test_p2_4_required_drills.py::test_a_drill_never_writes_outside_its_own_root` | a drill cannot alter the state the soak is judged on |
| `test_p2_4_required_drills.py::test_no_soak_command_offers_a_live_flag` | no runtime flag unlocks live trading |
| `test_p2_4_required_drills.py::test_the_declared_soak_calendar_lists_no_declared_closure` | a closure listed as a session would strand the soak forever |
| `test_p2_4_required_drills.py::test_no_declared_session_closes_before_the_soak_would_run` | no session is scheduled into a market that already shut |
| `test_p2_4_required_drills.py::test_the_soak_run_time_is_inside_every_declared_session` | the run time holds on all 76 declared sessions |
| `test_p2_4_required_drills.py::test_the_first_eligible_session_is_the_next_declared_one` | the day somebody arms on is usually not itself a session |
| `test_p2_4_required_drills.py::test_the_operational_root_is_not_committable` | `git add -A` must never stage kill state or an account fingerprint |

S1.0 adds `tests/integration/test_s1_0_strategy_authority.py` (93 tests), all
offline.

| Test | Protects |
| --- | --- |
| `test_s1_0_strategy_authority.py::test_the_look_ahead_check_compares_instants_not_strings` | the string-comparison bug that admits evidence from after the decision |
| `test_s1_0_strategy_authority.py::test_evidence_in_a_different_offset_before_the_close_is_admissible` | the mirror case, which would withhold good evidence |
| `test_s1_0_strategy_authority.py::test_evidence_computed_after_the_close_is_refused` | no future input reaches a decision |
| `test_s1_0_strategy_authority.py::test_no_older_record_is_substituted_for_a_future_one` | no fallback that would be a different decision wearing this fingerprint |
| `test_s1_0_strategy_authority.py::test_a_record_without_a_timestamp_is_refused_not_dropped` | dropping it would move the decile boundary silently |
| `test_s1_0_strategy_authority.py::test_a_naive_timestamp_is_refused` | a timestamp whose zone was guessed is worse than one that failed |
| `test_s1_0_strategy_authority.py::test_the_decile_rule_is_frozen_at_the_boundaries` | the exact target count at N=0,1,9,10,11,19,20,21,100,101 |
| `test_s1_0_strategy_authority.py::test_ties_resolve_on_durable_identity_not_ticker` | a reassigned symbol cannot reorder the ranking |
| `test_s1_0_strategy_authority.py::test_reversing_the_input_order_changes_nothing` | the decision is invariant to input ordering |
| `test_s1_0_strategy_authority.py::test_no_clock_reading_enters_the_decision_identity` | a retry is recognisable as a retry |
| `test_s1_0_strategy_authority.py::test_a_missing_score_is_never_treated_as_zero_or_a_median` | missing remains missing |
| `test_s1_0_strategy_authority.py::test_no_decision_due_never_implies_liquidation` | a mid-month session does not exit the portfolio |
| `test_s1_0_strategy_authority.py::test_month_ends_come_from_the_calendar` | never weekday arithmetic; a Saturday 31st moves the month end |
| `test_s1_0_strategy_authority.py::test_a_decision_is_never_executable_in_its_own_session` | a close-derived decision is not executed earlier that session |
| `test_s1_0_strategy_authority.py::test_a_decision_with_no_following_session_is_refused` | a decision nothing can execute is not recorded as actionable |
| `test_s1_0_strategy_authority.py::test_a_name_just_outside_the_decile_is_not_retained` | no hysteresis; H2's rule is not borrowed |
| `test_s1_0_strategy_authority.py::test_risk_can_cut_the_strategy_exposure_and_the_strategy_cannot_object` | the risk engine remains the only sizing authority |
| `test_s1_0_strategy_authority.py::test_the_strategy_package_reads_no_cash_or_buying_power` | the structural reason it cannot size around risk |
| `test_s1_0_strategy_authority.py::test_the_strategy_package_imports_no_broker` | no order path exists to be reached for later |
| `test_s1_0_strategy_authority.py::test_the_strategy_package_imports_no_h2_module` | H2 stays frozen and isolated |
| `test_s1_0_strategy_authority.py::test_a_changed_strategy_fingerprint_is_refused` | an edited strategy does not inherit an old approval |
| `test_s1_0_strategy_authority.py::test_a_live_environment_cannot_be_granted` | no grant creates live trading |
| `test_s1_0_strategy_authority.py::test_the_policy_makes_no_efficacy_claim` | the artefact never implies a validated edge |
| `test_s1_0_strategy_authority.py::test_corrupt_state_is_refused_not_defaulted` | a defaulted previous selection would exit every holding |
| `test_s1_0_strategy_authority.py::test_the_golden_decision_is_exactly_as_expected` | the whole selection path, pinned |

P1-T10 (added 2026-12-02, after this page was moved) pins
`RUNTIME_FILL_SETTLEMENT_V1` in
`tests/integration/test_p1_t8_end_to_end_cycle.py`, against the scripted venue
with sockets disabled, and in `tests/unit/test_p1_t10_settlement.py`.

| Test | Protects |
| --- | --- |
| `test_p1_t8_end_to_end_cycle.py::test_interleaved_partial_fills_are_admitted_in_execution_time_order` | fills from different orders are booked in execution-time order, not order by order |
| `test_p1_t8_end_to_end_cycle.py::test_a_fill_reported_after_the_execution_run_is_admitted_by_a_later_run` | a fill reported after the execution run's read still reaches the book |
| `test_p1_t8_end_to_end_cycle.py::test_between_runs_the_unsettled_orders_are_pending_not_breaks` | an unsettled batch reconciles `PENDING_SETTLEMENT`, not as a break |
| `test_p1_t8_end_to_end_cycle.py::test_a_difference_the_pending_orders_cannot_explain_is_a_break` | the pending band never excuses more than the outstanding orders could explain |
| `test_p1_t8_end_to_end_cycle.py::test_once_every_order_is_terminal_a_remaining_difference_blocks` | a difference after settlement is a blocking break |
| `test_p1_t8_end_to_end_cycle.py::test_an_order_filled_before_its_execution_is_listed_stays_pending` | one activities read is never taken as proof that nothing else filled |
| `test_p1_t8_end_to_end_cycle.py::test_no_fill_is_admitted_twice_across_any_number_of_runs` | admission is exactly once across runs and repeated settlements |
| `test_p1_t8_end_to_end_cycle.py::test_a_fill_that_would_regress_blocks_the_run_and_leaves_the_book_unchanged` | a regressing batch blocks the run by name and writes nothing |
| `test_p1_t8_end_to_end_cycle.py::test_settlement_refuses_a_regressing_batch_by_name` | the refusal is `FILL_ADMISSION_WOULD_REGRESS` |
| `test_p1_t8_end_to_end_cycle.py::test_a_run_settles_nothing_while_another_run_holds_the_lease` | settlement never writes the book or the journal outside the run lease |
| `test_p1_t8_end_to_end_cycle.py::test_an_execution_over_an_unsettled_batch_is_refused_and_sends_nothing` | no new plan is sized over a batch still owed to the book |
| `test_p1_t8_end_to_end_cycle.py::test_the_runtimes_own_working_order_is_not_counted_as_foreign` | the runtime's own working orders are not unexpected orders |
| `test_p1_t8_end_to_end_cycle.py::test_a_submitted_decision_is_not_recorded_as_a_missed_execution` | an execution whose orders reached the venue is not recorded as missed |
| `test_p1_t10_settlement.py::test_fills_are_ordered_by_instant_not_by_spelling` | the admission order compares instants, not timestamp strings |

P1-T3 (added 2026-12-02, after this page was moved) pins
`PAPER_DEPLOYMENT_STAGING_V1` in `tests/integration/test_p1_t3_deployment_plan.py`.
These tests drive the real `paper-ops deployment-plan` against a bootstrapped
temporary root, a temporary score store and a scripted paper venue.

| Test | Protects |
| --- | --- |
| `test_each_staged_artefact_is_accepted_by_its_reader` | every staged artefact is read by its own `read_*` function at the manifest's fingerprint |
| `test_the_runtime_root_is_byte_identical_after_the_plan` | staging writes nothing to the operations root |
| `test_the_plan_makes_only_two_reads_and_no_mutation` | the venue sees one account read and one asset list, nothing else |
| `test_the_plans_transport_refuses_a_mutation` | the command's transport has no audit, so it cannot mutate |
| `test_an_unchanged_venue_reproduces_the_reviewed_mapping` | the mapping is deterministic over the same evidence |
| `test_a_symbol_the_venue_stopped_returning_is_shown_as_removed` | the `CCO` case appears in the review |
| `test_a_symbol_the_venue_stopped_returning_moves_both_fingerprints` | a drifted venue cannot reproduce a reviewed fingerprint |
| `test_a_reviewed_risk_policy_with_an_edited_limit_is_refused` | an edited reviewed policy is never copied |
| `test_a_reviewed_risk_policy_not_the_approved_one_is_refused` | a self-consistent policy that is not the approved one is never copied |
| `test_a_reviewed_strategy_authorization_that_was_edited_is_refused` | an edited grant is never copied |
| `test_a_grant_for_another_universe_is_flagged_in_the_review` | a grant that does not cover the staged universe is called out |
| `test_a_non_empty_out_is_refused_without_overwrite` | an earlier staging is never overwritten silently |
| `test_an_out_inside_the_operations_root_is_refused` | staging cannot land in the runtime root |
| `test_no_run_path_module_imports_the_staging_command` | no run re-derives a universe from the venue |
| `test_the_mapping_from_a_resolved_symbol_equals_the_mapping_from_its_active_row_alone`, `test_a_symbol_with_no_active_row_keeps_the_lowest_asset_id_in_either_order`, `test_a_symbol_with_two_active_rows_is_refused_naming_it` (P2-T10, added 2026-12-21) | a symbol the venue lists more than once maps to its one active row exactly as if listed alone; with none active, to the lowest asset id whatever the order; with two active rows, staging refuses `DEPLOYMENT_VENUE_UNREADABLE` naming it |

P1-T4 (added 2026-12-02) pins `PAPER_DEPLOYMENT_INSTALL_V1` in
`tests/integration/test_p1_t4_deployment_install.py`. These tests stage with
P1-T3's `stage_deployment` against a bootstrapped temporary V1 root, and drive
the real `paper-ops deployment-install`.

| Test | Protects |
| --- | --- |
| `test_without_confirm_nothing_on_disk_changes` | the plan writes nothing to the root or the staging directory |
| `test_the_plan_lists_the_risk_policy_last` | the write order: pinned artefacts, then the risk policy |
| `test_the_binding_is_v4_and_supersedes_v1_directly` | V1 to V4 in one record; no V2 or V3 in the history |
| `test_the_v4_account_binding_is_the_v1_bindings_unchanged` | the account binding digest is carried, never recomputed or widened |
| `test_the_installed_runtime_is_accepted_by_composition` | the installed runtime composes, with operator inputs complete |
| `test_the_post_install_report_is_the_verify_scripts` | the post-install report matches `scripts/verify_operator_runtime.py` line for line |
| `test_a_tampered_staged_file_is_refused_before_any_write` | a staged file changed after staging is never installed |
| `test_a_capability_for_another_universe_is_refused_before_any_write` | crossed artefacts are refused even when each matches the manifest |
| `test_a_staging_read_from_another_account_is_refused_before_any_write` | a V1 runtime is never bound to an identity read through another account |
| `test_a_grant_that_does_not_cover_the_staged_universe_is_refused_before_any_write` | the reviewed grant does not authorise a re-staged universe |
| `test_an_armed_runtime_is_refused` | a deployment never changes under a coordinator that may operate |
| `test_an_unreadable_execution_journal_is_refused_not_read_as_empty` | missing execution evidence is not a clean zero |
| `test_a_second_install_after_success_is_a_no_op_that_says_so` | the install is idempotent |
| `test_a_failure_after_step_one_leaves_v1_and_a_runtime_composition_refuses` | an interrupted install is never a mix composition accepts |
| `test_a_failure_after_step_two_leaves_v4_and_a_runtime_composition_refuses` | the same, after the binding moved |
| `test_the_same_install_run_again_finishes_from_where_it_stopped` | an interrupted install resumes to one V4 record |
| `test_a_v1_root_already_holding_a_risk_policy_is_refused_and_left_untouched` | a held policy is the owner's to decide about, even an identical one |
| `test_a_v4_runtime_holding_another_risk_policy_is_refused` | a held risk policy is never mixed with a new V4 binding |
| `test_nothing_in_the_install_can_arm_or_reach_a_host` | the command constructs no transport, adapter or arming grant |
| `test_no_run_path_module_imports_the_install_command` | no scheduled run can reach the command that rebinds the runtime |

P1-T11 (added 2026-12-03) pins `paper-ops deployment-grant` in
`tests/integration/test_p1_t11_deployment_grant.py`. These tests stage with
P1-T3's `stage_deployment` against a bootstrapped temporary V1 root, and drive
the real command.

| Test | Protects |
| --- | --- |
| `test_require_authorization_accepts_the_grant_for_the_staged_strategy_and_universe` | the drafted grant authorises exactly the staged strategy over the staged universe |
| `test_the_install_accepts_the_drafted_grant_and_binds_it` | P1-T4's install consumes the drafted grant and binds it into V4 |
| `test_the_grant_records_the_owner_the_build_the_clock_and_paper_only` | `approved_by`, `code_commit`, `created_at`, `EXTERNAL_PAPER`, `IN_FORCE` |
| `test_the_grant_notes_name_the_manifest_digest_that_was_reviewed` | the grant records which review it approves |
| `test_every_manifest_row_matches_its_file_after_the_grant` | the manifest still verifies after the write |
| `test_running_it_again_verifies_the_manifest_and_reports_already_covered` | the command's own verification accepts its output, and a re-run changes nothing |
| `test_the_review_says_the_grant_covers_the_staged_universe` | `REVIEW.md` no longer says the grant does not cover the universe |
| `test_the_superseded_grant_is_kept_byte_for_byte_under_evidence` | the replaced grant is evidence, never deleted |
| `test_the_grant_supersedes_the_one_it_replaces` | `supersedes` names the replaced grant |
| `test_without_confirm_the_staging_directory_is_byte_identical` | the plan writes nothing |
| `test_a_tampered_staging_file_is_refused_before_any_write` | changed bytes, a re-stamped digest, a blanked fingerprint and an edited instrument mapping are each refused |
| `test_a_strategy_this_build_does_not_produce_is_refused` | a grant is never drafted for a policy this code would not run |
| `test_a_missing_approved_by_is_refused_before_any_write` | no grant without an approver |
| `test_an_empty_approved_by_is_refused_before_any_write` | a blank approver is not an approver |
| `test_a_staging_directory_inside_the_operations_root_is_refused` | the command never writes into the runtime root |
| `test_a_superseded_grant_already_kept_is_never_overwritten` | kept evidence is never replaced |
| `test_nothing_outside_the_staging_directory_changes` | every write lands in the staging directory |
| `test_nothing_in_the_grant_command_can_read_the_venue_the_scores_or_the_books` | the command constructs no transport, opens no database and reads no binding or book |
| `test_no_run_path_module_imports_the_grant_command` | no scheduled run can reach the command that writes an authority |

P1-T12 (added 2026-12-03) pins the risk policy at composition in
`tests/integration/test_p1_t12_pin_the_risk_policy.py`. Its V4 runtimes are
built by the production chain: P1-T3 stages, P1-T11 grants and P1-T4 installs.
`compose_operations` then runs over a scripted HTTP client.

| Test | Protects |
| --- | --- |
| `test_a_v4_policy_edited_by_one_limit_is_refused_at_composition` | a policy differing from the bound one by any single limit sizes nothing, including the loss controls `fingerprint_of(body())` omits |
| `test_the_refusal_names_the_authored_and_the_bound_digests` | the refusal says which policy was found and which was bound |
| `test_a_refused_composition_writes_nothing_to_the_runtime` | a refused composition leaves the root untouched |
| `test_a_v4_runtime_with_the_bound_policy_composes` | the bound policy is accepted and is what sizes |
| `test_the_authority_records_the_digest_it_recorded_before` | the submission authority's recorded digest is unchanged |
| `test_the_installed_runtime_is_ready` | a P1-T4 install composes with nothing refused |
| `test_a_v1_runtime_composes_with_any_authored_policy` | V1 stays unpinned by design |
| `test_a_v1_binding_names_no_risk_policy_pin` | a binding naming no policy derives no pin |
| `test_composition_readiness_reports_the_mismatched_policy` | readiness reports the mismatch in `detail` and `operator_inputs.refused` |
| `test_operator_input_status_reports_the_mismatched_policy` | the input status reports a refused policy |
| `test_operator_input_status_reports_a_mismatched_mapping_the_same_way` | the mapping is reported the same way |
| `test_operator_input_status_reports_nothing_refused_for_the_bound_policy` | an installed runtime's status stays complete |
| `test_operator_input_status_without_a_binding_still_reports_presence_only` | existing callers see the same status as before |
| `test_the_binding_records_the_approvals_digest_not_the_files` | the binding's value is the approval's digest, so the pin must translate it |
| `test_the_pin_is_the_approved_policys_engine_digest` | the pin is the engine digest of the bound approval, and a P1-T4 install's file matches it |
| `test_a_binding_naming_a_policy_this_build_does_not_ship_is_refused` | a policy the build cannot resolve is refused, not trusted |
| `test_under_the_earlier_approval_its_declared_substitute_is_read_from_the_file` | under `paper_risk_policy()`, only the declared-unrepresentable `max_positions` follows the file |
| `test_under_the_earlier_approval_any_other_edited_limit_is_refused` | every other limit is still pinned under that approval |

P1-T5 (added 2026-12-03) pins the journal comparison in
`tests/integration/test_p1_t8_end_to_end_cycle.py`, in its own section, on
P1-T8's scripted venue and production composition.

| Test | Protects |
| --- | --- |
| `test_a_settled_execution_reports_the_journal_comparison_reconciled` | after a settled execution the report carries a verdict, and a clean one is `RECONCILED` |
| `test_a_runtime_that_has_sent_nothing_compares_no_orders_and_reconciles` | a runtime with no orders compares none and is not blocked |
| `test_a_venue_fill_beyond_the_journal_on_a_settled_order_blocks` | the venue reporting more filled than the journal blocks, with the positions agreeing |
| `test_an_acknowledged_order_the_venue_does_not_know_blocks` | an acknowledged, unfilled order the venue lacks is `REMOTE_ORDER_NOT_FOUND` |
| `test_a_filled_order_the_venue_does_not_know_blocks` | a filled order the venue lacks is `LOCAL_FILL_MISSING_REMOTE` |
| `test_a_missing_or_tampered_order_record_blocks` | an edited record, a removed tail, a removed journal and anchor, and a removed store each block by name |
| `test_a_venue_that_cannot_be_asked_about_an_order_blocks` | an order the history does not list, which the venue then refuses to answer about, is not agreement |
| `test_a_reconciliation_lists_the_history_once_and_asks_about_no_listed_order` | one history page from the bootstrap epoch, and no single-order read for an order it lists |
| `test_an_order_the_history_does_not_list_is_asked_about_by_itself` | a missing row is asked about, not read as the order not existing |
| `test_an_order_history_that_cannot_be_read_blocks_without_asking_order_by_order` | an unreadable history blocks, and is not replaced by one read per order |
| `test_a_submission_since_the_epoch_the_journal_lacks_blocks` | an intent with no journaled order means the journal is missing orders |
| `test_a_submission_from_before_the_epoch_is_not_this_runtimes` | the canary's earlier orders are not the runtime's |
| `test_between_sessions_an_unsettled_partial_fill_is_pending_in_the_journal` | a batch still settling is pending, not a break |
| `test_partial_fills_completed_the_next_session_reconcile_the_journal` | partial fills across two sessions reconcile once they settle |
| `test_an_order_that_expired_part_filled_carries_the_reviewed_warning_only` | a part-filled expiry warns as the reviewed rule says and blocks nothing |
| `test_a_cash_difference_at_the_venue_does_not_block` | P1-T5 adds no cash comparison |

The venue requests the comparison makes are pinned in
`tests/integration/test_p1_t5_order_history.py`. It covers the adapter's paging
over a scripted transport, and the comparison over a real, anchored journal of
600 orders.

| Test | Protects |
| --- | --- |
| `test_the_history_is_asked_for_oldest_first_from_the_moment_at_the_largest_page` | the first page is `status=all`, `direction=asc`, `limit=500`, `after=<epoch>` |
| `test_a_full_page_is_followed_by_the_page_after_its_last_order_and_no_timestamp` | a later page carries `after_order_id` alone, never with `after` |
| `test_a_page_shorter_than_the_limit_is_the_last` | a short page ends the listing |
| `test_a_history_filling_its_last_page_ends_on_the_empty_page_after_it` | a full last page is followed by one empty page, and nothing is lost |
| `test_an_order_two_pages_both_carry_is_returned_as_listed` | a duplicate across pages is returned, and the cursor still advances |
| `test_a_full_page_that_gives_no_new_cursor_is_refused_rather_than_read_again` | a cursor that does not advance cannot loop |
| `test_a_full_page_whose_last_order_has_no_id_is_refused` | a full page with no cursor is not taken as the end |
| `test_a_page_that_cannot_be_read_is_refused_not_taken_as_the_end` | a refused page is not a short history |
| `test_a_page_that_is_not_a_list_of_orders_is_refused` | a malformed page is refused, not skipped |
| `test_a_page_size_the_venue_does_not_serve_is_refused_before_any_request` | the page size stays within 1 to 500 |
| `test_600_journaled_orders_are_compared_in_at_most_three_requests` | 600 orders cost two pages, not 600 reads |
| `test_only_the_orders_the_history_leaves_out_are_asked_about_by_themselves` | an unlisted order costs one read, and an acknowledged one the venue lacks still blocks |
| `test_an_order_repeated_unchanged_across_a_page_boundary_is_one_answer` | an unchanged duplicate costs nothing |
| `test_an_order_repeated_with_different_content_is_asked_about_by_itself` | of two different rows for one order, neither is chosen |
| `test_a_history_page_that_cannot_be_read_blocks_and_asks_about_no_order` | a refused page blocks, and costs no read per order |

`test_the_journal_records_no_quantity_of_its_own` (P2.4I) is unchanged: the
comparison reads `ORDER_CREATED` and `ORDER_FILLED`, and `FILL_APPLIED` still
carries no quantity.

P1-T13 (added 2026-12-03) pins request pacing in
`tests/integration/test_p1_t13_request_pacing.py`. Each test there runs the real
transport over a scripted venue, with a pacer on a fake clock.

| Test | Protects |
| --- | --- |
| `test_400_reads_never_exceed_the_budget_in_any_rolling_minute` | the budget holds in every rolling minute, with nothing dropped or reordered |
| `test_a_burst_under_the_budget_is_not_slowed` | pacing costs nothing below the budget |
| `test_a_venue_at_its_floor_holds_the_next_request_until_its_reset` | `X-Ratelimit-Remaining` at the floor holds the next request until `Reset` |
| `test_a_venue_with_room_left_holds_nothing` | the venue's count holds only at the floor |
| `test_a_response_without_a_readable_count_is_paced_by_the_budget_alone` | missing or unreadable headers fall back to the budget |
| `test_a_reset_further_off_than_the_window_waits_only_the_window` | one header cannot stall a run past 60 seconds |
| `test_a_read_refused_for_volume_waits_for_the_reset_and_records_the_wait` | a 429 then a 200 succeeds after the reset, and the wait is in the evidence |
| `test_a_read_refused_with_no_reset_backs_off_and_records_the_wait` | without a reset, the read backs off |
| `test_a_read_refused_every_time_backs_off_longer_and_still_fails` | the back-off grows, the attempts stay at three, and the read still fails |
| `test_a_read_that_needed_no_wait_records_none` | no wait is recorded where there was none |
| `test_a_paced_submission_refused_for_volume_is_sent_once_and_resolved_by_asking` | a 429 on a paced submission is sent once and resolved by reads |
| `test_a_submission_waits_its_turn_under_the_budget` | a submission is paced like any other request |
| `test_a_budget_that_could_never_send_is_refused` | a pacer needs a budget of at least one |
| `test_the_transport_is_paced_at_the_configured_budget_by_default` | `ALPACA_PAPER_REQUESTS_PER_MINUTE` reaches the transport |
| `test_a_configured_budget_outside_the_accounts_limit_is_refused` | the setting stays between 1 and 200 |

`test_a_rate_limited_submission_is_not_resent` (P2.2) passes unchanged.
`test_a_batch_of_200_is_sent_and_settled_without_a_429` in
`test_p1_t8_end_to_end_cycle.py` runs the P1-T8 cycle at 200 orders against a
venue that answers 429 above 200 requests a minute. It asserts no 429, no
unresolved submission, and all 200 fills settled. It is marked `slow`.

The refusal of a batch the window cannot send sits beside it, in the same
section:

| Test | Protects |
| --- | --- |
| `test_a_batch_the_window_cannot_send_is_refused_before_any_order` | three orders at one request a minute, one minute before the close: `BATCH_EXCEEDS_EXECUTION_WINDOW`, no order sent, the book unchanged |
| `test_the_same_batch_at_the_start_of_the_window_is_sent` | the same batch and budget at 09:35 has room and is sent |

P1-T14 (added 2026-12-04) pins where `run-due` finds its slots, in
`tests/integration/test_p1_t14_run_due_calendar.py` and
`tests/unit/test_p1_t14_calendar_coverage.py`. The integration tests drive the
real `paper-ops run-due` and `runtime-status` through Typer's runner over a
temporary root and a temporary database holding only the benchmark bars each
test names. The calendar and schedule are the commands' own.

| Test | Protects |
| --- | --- |
| `test_bars_through_yesterday_the_noon_observation_runs` | the 12:00 observation runs with no bar stored for its session |
| `test_bars_through_yesterday_the_month_end_decision_runs` | the 2026-12-31 decision runs with bars through 2026-12-30 |
| `test_bars_through_yesterday_the_execution_opens_across_the_year_end` | the 2027-01-04 execution opens for the 2026-12-31 decision |
| `test_the_year_end_decision_is_executable_on_the_first_session_of_2027` | the decision's first execution session is 2027-01-04, read from the calendar |
| `test_with_todays_bar_stored_mid_month_the_close_opens_no_decision` | a stored mid-month bar opens no 16:00 decision; fails on the benchmark calendar |
| `test_the_slot_does_not_depend_on_which_bars_are_stored` | no bars, bars to yesterday and bars past today choose the same slot |
| `test_run_due_and_the_tick_agree_on_the_slot` | for every instant the P1-T6 tick's unit tests plan for, `run-due` and `plan_tick` agree |
| `test_an_instant_after_the_last_declared_session_is_refused_by_name` | after the calendar's last session (2028-03-31 since P1-T17), `STOPPED: CALENDAR_EXHAUSTED`, nothing composed |
| `test_runtime_status_lists_the_year_end_slots_with_no_bars_stored` | `runtime-status` lists the slots `run-due` will find |
| `test_a_slots_run_id_does_not_move_when_a_bar_is_stored` | a slot's run id is the same before and after the day's bar is stored |
| `test_run_due_reads_no_benchmark_bar` | `run-due` never reads the benchmark calendar |
| `test_an_instant_after_the_last_session_is_refused_as_calendar_exhausted` | the refusal is by New York date, at midnight after the last session |

P1-T15 (added 2026-12-05) pins the operator's way back to `ACTIVE`, in
`tests/integration/test_p1_t15_operator_resume.py`. The tests drive the real
`paper-ops resume`, `paper-ops incident` and `paper-ops run-due` commands over a
temporary root, with every request counted at a scripted venue.

| Test | Protects |
| --- | --- |
| `test_a_runtime_with_no_kill_switch_record_is_resumed_to_active` | a root with no record, a clean reconciliation and no incident is resumed to `ACTIVE` / `OPERATOR_RESUMED` by the operator |
| `test_after_a_resume_the_next_observe_only_run_is_not_killed` | the next `OBSERVE_ONLY` run after a resume is `COMPLETED_OBSERVE_ONLY`, not `KILLED` |
| `test_resume_is_refused_while_a_blocking_incident_is_open` | `KILL_RESUME_NOT_AUTHORIZED`, naming the incident; the switch unchanged |
| `test_resume_is_refused_when_the_venue_holds_a_position_the_book_does_not` | a blocking break refuses |
| `test_resume_is_refused_when_the_venue_cannot_be_reached` | an unreachable venue refuses, without rendering the transport's message |
| `test_resume_is_refused_when_the_book_cannot_be_read` | an unreadable ledger refuses |
| `test_resume_is_refused_while_owned_orders_are_unresolved_at_the_venue` | a kill that recorded an unresolved order refuses |
| `test_only_a_clean_reconciliation_authorises_a_resume` | `PENDING_SETTLEMENT`, a break, an unreadable book, an unreachable or unproven venue and unverified records each refuse |
| `test_without_confirm_resume_changes_nothing_on_disk` | a dry run writes nothing anywhere under the root |
| `test_a_confirmed_resume_writes_only_the_kill_switch` | the kill-switch record is the only file a resume writes |
| `test_resume_sends_no_mutating_request` | only `GET`s reach the venue, with and without `--confirm` |
| `test_resolving_without_a_note_is_refused` | an empty or blank note resolves nothing |
| `test_a_resolved_incident_records_the_operators_note_and_stops_blocking` | `RESOLVED`, the note and the operator recorded, and it no longer blocks |
| `test_no_run_path_module_resumes_acknowledges_or_resolves` | no `paper_operations` or `paper_runtime` module outside the stores, the drills and `resume.py`, and not the tick, calls `activate`, `acknowledge` or `resolve` |
| `test_a_run_due_never_reaches_the_operator_store_methods` | a `run-due` with those three methods made to fail never reaches them |

`test_a_resolved_incident_found_again_is_reopened`, in
`test_p2_3_paper_operations.py`, pins that a run re-detecting a resolved
blocking incident reopens it rather than raising `INCIDENT_AUTO_REPAIR_NOT_AUTHORIZED`.

P1-T16 (added 2026-12-05) pins that every run that did not complete is reported,
and that a kill claims only what it does, in
`tests/integration/test_p1_t16_unfinished_runs.py`. The tests drive the real
`paper-ops run-due` and `paper-ops kill`, and the real tick over that `run-due`.

| Test | Protects |
| --- | --- |
| `test_a_killed_run_exits_one_with_one_blocked_line` | a killed run exits 1, ending `BLOCKED: KILLED: KILLED: OPERATOR_KILL` |
| `test_a_paused_run_exits_one_naming_the_pause` | a paused run exits 1, naming the pause |
| `test_a_blocked_run_exits_one_naming_the_gates_that_refused` | a run its gates blocked exits 1 with one line naming them |
| `test_rerunning_a_blocked_slot_exits_one_again_and_retries_nothing` | a re-run is `RUN_ALREADY_COMPLETED`, exits 1 and sends no mutation |
| `test_a_completed_run_exits_zero_with_no_refusal_line` | `COMPLETED_*` still exits 0 |
| `test_no_slot_due_still_exits_zero` | "no slot is due" still exits 0 |
| `test_every_status_that_is_not_completed_has_one_line` | every `RunStatus` that is not `COMPLETED_*` has exactly one line |
| `test_the_tick_alerts_once_on_a_killed_run_and_does_not_retry` | the real tick over a real killed run exits 2, alerts once and runs `run-due` once |
| `test_the_kill_output_claims_no_cancellation` | the kill's output, refusal, help and default detail claim no cancellation |

`test_a_run_that_did_not_complete_alerts_once_naming_its_status`, in
`test_alphatrader_tick_run.py`, pins the same for each of the four statuses.

P1-T17 (added 2026-12-05) pins the operational calendar's second version, and
that the first is unchanged, in `tests/unit/test_p1_t17_operational_calendar.py`.
The run-due tests are in `tests/integration/test_p1_t14_run_due_calendar.py`.

| Test | Protects |
| --- | --- |
| `test_the_old_version_reproduces_its_recorded_calendar_fingerprint` | `..._2026Q4_2027Q1_V1` still digests to `582eebd1…` |
| `test_the_old_versions_sessions_are_byte_identical` | its 117 sessions, by SHA-256 of their bodies |
| `test_the_new_version_keeps_every_old_session_exactly` | the second version changes nothing before 2027-04-01 |
| `test_each_month_end_is_a_decision_session_with_a_session_after_it` | every month end 2027-03 to 2028-02 has its execution session |
| `test_each_holiday_is_not_a_session` | NYSE's 2027 and Q1 2028 closures, by name |
| `test_2027_11_26_closes_at_thirteen_hundred` | the one added early close |
| `test_2027_12_31_is_a_full_session` | New Year's Day 2028 is not observed |
| `test_no_month_end_in_range_is_an_early_close` | S1.0's 16:00 decision never meets an early close in range |
| `test_run_due_and_the_tick_agree_across_the_old_calendar_end` | `run-due` and the tick agree on every slot 2027-03-29 to 2027-04-05 |
| `test_the_march_2027_decision_is_recorded_with_its_execution_session` | the 2027-03-31 decision executes on 2027-04-01 |
| `test_the_2027_year_end_decision_is_executable_on_2028_01_03` | the year-end decision across the unobserved holiday |
| `test_a_decision_rerun_after_the_calendar_changes_recovers_the_stored_decision` | a retry across a calendar change recovers the stored decision, never decides again |

P1-T18 (added 2026-12-06) pins what the owner reads before arming. The screens
are in `tests/integration/test_p1_t18_operator_input_screens.py`, over a V4
runtime installed by the production chain and then hand-edited.

| Test | Protects |
| --- | --- |
| `test_runtime_status_reports_a_tampered_risk_policy_refused_at_its_pin` | `runtime-status` lists a risk policy that is not the bound one as `REFUSED AT PIN`, never `COMPLETE` |
| `test_runtime_status_names_the_code_composition_refuses_with` | it prints `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`, composition's own code |
| `test_the_install_summary_reports_a_tampered_risk_policy_refused_at_its_pin` | `deployment-install`'s runtime summary says the same |
| `test_the_install_summary_reports_a_tampered_mapping_the_same_way` | every pinned artefact, not only the risk policy |
| `test_runtime_status_reports_the_bound_risk_policy_complete` | the bound policy still reads `COMPLETE` |

P1-T18 also pins how a runtime refusal is recorded, in
`tests/integration/test_p1_t18_runtime_refusals.py`, through the production
composition, the real coordinator and the real `paper-ops run-due`.

| Test | Protects |
| --- | --- |
| `test_a_batch_the_window_cannot_send_is_recorded_blocked_with_its_code` | `BATCH_EXCEEDS_EXECUTION_WINDOW` ends the run `PLANNING → BLOCKED`, `status BLOCKED`, with no order sent |
| `test_the_blocked_runs_journal_names_the_code` | the `BLOCKED` transition's detail starts with the code |
| `test_run_due_reports_a_batch_the_window_cannot_send_once_and_exits_one` | `run-due` exits 1 with one `BLOCKED: BATCH_EXCEEDS_EXECUTION_WINDOW:` line |
| `test_an_execution_over_an_unsettled_batch_is_recorded_blocked_with_its_code` | `FILLS_AWAITING_SETTLEMENT` from the production planner is a recorded `BLOCKED` run and sends nothing |
| `test_run_due_reports_an_unsettled_batch_once_and_exits_one` | the same through `run-due`: exit 1, one line |
| `test_a_settlement_refusal_after_the_orders_went_out_is_not_blocked` | a settlement refusal of the batch just sent ends `PLANNING → EXECUTING → FAILED`, never `BLOCKED` |
| `test_the_failed_run_reports_the_orders_that_went_out_and_the_refusal` | the report carries the orders sent and the refusal's code |
| `test_the_orders_that_went_out_are_never_submitted_again` | a re-run of that slot is `RUN_ALREADY_COMPLETED` and sends nothing |
| `test_run_due_reports_a_refusal_after_orders_as_one_failure_line` | `run-due` exits 1 with one `FAILED: FAILED: <code>:` line |
| `test_a_gate_refusal_between_two_orders_is_not_blocked` | an `OperationsError` that would block, raised after the first order, is `FAILED` too |

P1-T18 pins the stuck-order incident in the same module, with CCC filled in
part and then rejected by the venue.

| Test | Protects |
| --- | --- |
| `test_a_stuck_order_opens_one_blocking_incident` | settlement opens exactly one `BLOCKING` `ORDER_STUCK_OUTSTANDING` incident |
| `test_the_incident_names_the_order_and_both_states` | it names the client order id, the venue's state and the journal's |
| `test_the_stuck_order_is_left_where_the_lifecycle_holds_it` | the order stays `PARTIALLY_FILLED`; nothing is forced |
| `test_the_run_that_finds_it_is_blocked_by_it` | the run that finds it is `BLOCKED` by `NO_BLOCKING_INCIDENT` |
| `test_finding_the_same_order_again_re_detects_the_same_incident` | a later run re-detects the same incident, never a second one |
| `test_incident_resolve_closes_it` | `paper-ops incident resolve` resolves it and it stops blocking |
| `test_the_order_found_stuck_after_resolution_reopens_the_same_incident` | found again after resolution, the same incident reopens |
| `test_an_order_the_lifecycle_can_close_opens_no_incident` | a part-fill that expires settles, and opens nothing |

P2-T7 (added 2026-12-12) pins the daily digest, `scripts/publish_ops_digest.py`,
in `tests/integration/test_p2_t7_daily_digest.py`, against a bootstrapped
temporary root holding real decision, execution, ledger and reconciliation
records, and a local bare repository as the push target.

| Test | Protects |
| --- | --- |
| `test_no_planted_secret_or_account_id_appears_anywhere_in_the_digest` | a settings secret and `ALPACA_PAPER_ACCOUNT_ID`, planted in the tick log, a record and a command's output, appear nowhere in the written digest |
| `test_the_real_read_commands_and_exports_leave_the_operations_root_unchanged` | the four real `paper-ops` read commands and the exports leave every file under the root byte-identical and create none |
| `test_a_held_tick_lock_makes_the_digest_wait_and_then_give_up` | a held tick lock is waited on for the whole limit, then the digest exits 3 having read nothing |
| `test_only_the_days_orders_are_exported_with_their_fills` | only orders recorded on the digest's New York date are exported, as the journal now holds them |
| `test_the_request_audit_is_never_exported` | nothing from `.operations/request_audit/` reaches the digest |
| `test_a_second_run_with_nothing_new_makes_no_commit` | a rerun with nothing new commits nothing |
| `test_a_second_run_with_something_new_replaces_the_day_and_commits` | a rerun with something new replaces the day's directory and commits |
| `test_a_failed_push_alerts_once` | a failed push calls the alert command once and exits 1 |
| `test_sha256sums_matches_every_file_written` | `SHA256SUMS` lists every other file with its digest |

P2-T9 (added 2026-12-20) pins the decision-day refresh: `run-daily
--skip-fundamentals` in `tests/integration/test_cli_scoring.py`, the tick's
scoring command (moved before the open by P2-T11) in `tests/integration/test_alphatrader_tick_run.py`, the
stored fetch time in `packages/data-access/tests/test_repositories.py`, and
the nightly refresh, `scripts/refresh_fundamentals.py`, with its units in
`tests/integration/test_p2_t9_decision_day_refresh.py`.

| Test | Protects |
| --- | --- |
| `test_run_daily_skipping_fundamentals_runs_every_other_stage_in_order` | `run-daily --skip-fundamentals` prints universe, market data, benchmark, the skipped line, scoring and enrichment, in that order, and stores no fundamentals |
| `test_run_daily_skipping_fundamentals_scores_and_ranks_exactly_as_run_daily` | over the same stored data the option changes no stored score and no printed line but the fundamentals one |
| `test_run_daily_skipping_fundamentals_names_when_the_stored_ones_were_fetched` | the skipped line names the newest stored `created_at`, in UTC |
| `test_run_daily_skipping_fundamentals_says_unknown_when_nothing_is_stored` | with no stored quarter the line says `unknown` rather than inventing a time |
| `test_restoring_an_existing_period_does_not_move_the_latest_fetch_time` | re-storing a quarter leaves the fetch time where its first store put it |
| `test_month_end_scores_before_the_open_from_stored_fundamentals_and_completed_bars` | the decision-day step runs `run-daily` with `--skip-fundamentals` |
| `test_a_failing_run_daily_before_the_open_alerts_once` | a failed decision-day `run-daily` sends exactly one alert |
| `test_a_held_tick_lock_does_not_delay_the_refresh` | the refresh takes no lock: a held tick lock neither delays nor stops it |
| `test_a_failed_command_alerts_once_and_exits_non_zero` | a non-zero `update-fundamentals` sends one alert and exits 1 |
| `test_a_sigterm_stops_the_command_alerts_once_and_exits_non_zero` | the script run as a process and sent SIGTERM, as at `RuntimeMaxSec=`, stops its child, alerts once and exits 1 |
| `test_the_alert_command_gets_the_message_as_one_argument_with_no_shell` | the alert reaches the command as one argument, through no shell |
| `test_systemd_stops_the_refresh_after_four_hours` | `RuntimeMaxSec=4h` on a `Type=exec` service, where systemd applies it |
| `test_the_refresh_ends_before_the_first_slot_of_the_day` | 02:15 plus four hours ends before the earliest tick timer |
| `test_a_refresh_missed_while_the_machine_was_off_never_fires_late` | the refresh timer has `Persistent=false` |

P2-T11 (added 2026-12-31) pins scoring the decision session before its cutoff:
the plans in `tests/unit/test_alphatrader_tick_plan.py`, the tick's handling in
`tests/integration/test_alphatrader_tick_run.py`, the timer in
`tests/integration/test_alphatrader_systemd_units.py`, and the bar bound and the
whole day's sequence, through the real commands, in
`tests/integration/test_p2_t11_pre_decision_scores.py`.

| Test | Protects |
| --- | --- |
| `test_last_session_of_the_month_before_the_open_runs_run_daily_alone`, `test_last_session_of_the_month_just_outside_the_pre_open_window_runs_nothing` | the window is 08:30 inclusive to 09:25 exclusive, New York |
| `test_a_day_that_is_not_the_last_session_of_the_month_scores_nothing_before_the_open`, `test_a_holiday_on_the_last_weekday_moves_the_pre_open_step_to_the_last_session` | the step falls on the calendar's month end, never a weekday's |
| `test_the_pre_open_step_follows_new_york_time_on_both_sides_of_a_dst_change` | the window is New York time under EST and EDT |
| `test_no_plan_scores_and_decides_and_no_runtime_slot_scores` | over seven months of days, no plan runs `run-daily` with `run-due`, and no runtime slot runs `run-daily` |
| `test_the_month_end_decision_slot_runs_run_due_alone` | the 16:00 tick never scores |
| `test_a_window_that_closes_after_planning_runs_nothing_and_alerts_once` | the tick re-checks the slot's window immediately before any `run-due`; one that has closed runs nothing |
| `test_a_held_lock_before_the_open_scores_nothing_and_exits_busy` | the step runs under the tick's lock |
| `test_the_prescore_timer_fires_at_half_past_eight_and_no_slot_does` | the timer's time, and that the runtime's schedule gained no slot |
| `test_a_decision_session_or_future_bar_the_vendor_returns_is_not_stored`, `test_the_bounded_price_stages_ask_for_nothing_past_the_previous_day` | with the bound, neither price stage requests or stores a bar dated on or after the score date, whatever the vendor returns |
| `test_under_the_bound_a_stored_partial_bar_changes_no_stored_score_column` | a partial company or benchmark bar already stored reaches no metric, in scoring or in `enrich_candidates` called with the same bound |
| `test_run_daily_with_the_option_never_asks_a_configured_profile_vendor`, `test_run_daily_with_the_option_says_enrichment_was_skipped` | with the option, `run-daily` skips enrichment whatever is configured, and says so |
| `test_run_daily_without_the_option_still_enriches` | without it, enrichment is unchanged |
| `test_without_the_bound_a_stored_partial_bar_changes_the_scores` | the control: the same bars do move the scores when nothing excludes them |
| `test_with_only_completed_bars_the_bound_changes_nothing`, `test_run_daily_without_the_option_still_stores_and_scores_todays_bar` | the bound changes no score by itself, and every caller without it behaves as before |
| `test_scored_at_half_past_eight_the_session_decides_at_the_close` | the schedule's own order, 08:30 `run-daily` then 16:00 `run-due`, produces a decision |
| `test_the_scores_carry_the_instant_they_were_computed` | `calculated_at` is when the step ran |
| `test_a_rescore_after_the_cutoff_refuses_the_decision_and_uses_no_older_row` | a re-score at 16:01 is refused with `STRATEGY_INPUT_AFTER_DECISION_TIME` |
| `test_a_missed_scoring_step_blocks_the_decision_and_uses_no_older_session` | with no scores for the session the decision blocks, though the previous session's are stored |
| `test_a_score_computed_at_the_cutoff_is_admitted`, `test_a_score_computed_one_second_after_the_cutoff_is_refused` | the admissibility boundary is unchanged |
| `test_the_bound_score_availability_profile_is_unchanged` | the profile's fingerprint, which the runtime binds |

### The gate

`make check` — lint, format check, mypy strict, pytest with coverage failing
under **80%**. It is what CI runs; run it rather than the individual tools.
`make check-web` is separate and needs Node. Touching `frontend/` means both.
