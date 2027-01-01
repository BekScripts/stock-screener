---
type: reference
title: Known limitations
---

# Known limitations

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Nothing below was edited apart from
> relative link paths. The current status is in
> [Project state](../PROJECT_STATE.md).

**The suite cannot prove anything about the operator's real runtime
(P2.3.1L).** It proves that a deployment phase *cannot reach a runtime root it
was not given* — portably, by driving the production composition against a
bystander root. It does not and now cannot assert that
`/Users/.../python-template/.operations` is still bound to V1, because a clean
checkout has no such directory and a test that fails by absence proves nothing.

This is accepted rather than fixed, and the trade is deliberate: a gate that
passes only on one machine is not a gate. The machine-specific proof moved to
`scripts/verify_operator_runtime.py`, which is read-only, takes `--root`, and is
**deliberately excluded from `make check`**. Run it before and after any
operator action and compare; it reports the active binding, the supersession
chain, which deployment artefacts exist, and a digest of every file.

The residual risk is that nobody runs it. That is a procedural gap, not a
software one, and naming it here is the mitigation.

**`deployment-install` never replaces a different risk policy, and supersedes
only V1 or V4 (P1-T4).** A V1 binding pins no artefact, so a V1 root's policy is
read unpinned. Since P1-T12 a V2, V3 or V4 binding pins the risk policy at
composition, to the approved policy it names. `OPERATOR_INPUT_FILES` still gives
the policy no binding field, because the bound value digests the owner's
approval rather than the file. The install refuses before any write in three
cases:

- a V1 root that holds any `risk_policy.json`;
- a V4 root that holds one which is not byte-identical to the staged policy;
- a V2 or V3 predecessor, whose pins its write order was not argued for.

Composition would now refuse the second case once the binding moved, rather than
size with the old policy. The install still refuses it first, so it never leaves
a runtime that refuses every run. Changing the paper risk policy on an installed
runtime is therefore not something this command does. A held file is the
owner's to decide about.

**Under the earlier paper approval, `max_positions` is not pinned (P1-T12).**
`paper_risk_policy()` declares `max_positions` unrepresentable: its engine could
not hold the owner's NO CAP, so an operator states a substitute, and no binding
records it. The composition pin reads that one field from the file and pins
every other limit. Pinning it too would need the substitute recorded, which is a
new binding version. `paper_risk_policy_v2()`, the policy `deployment-install`
binds, declares no field unrepresentable, so a runtime installed by P1-T4 is
pinned on every limit. Only a V2 or V3 binding issued with the earlier approval
carries this gap.

**The journal comparison lists the whole order history since the epoch on every
reconciliation (P1-T5).** For `n` orders submitted since the bootstrap epoch,
`n // 500 + 1` listing pages, plus one `read_order` for each journaled order the
listing does not answer for. `tests/integration/test_p1_t5_order_history.py` pins 600
journaled orders at no more than three requests. The listing still grows by one
page per 500 orders the account sends, because every terminal order is listed
again each time. Listing only orders that can still change would need a durable
record of what was last found to agree, and is not built. Since P1-T13 these
requests are paced with every other, under the account's budget.

**The request budget is counted per process (P1-T13).** Each transport's
`RequestPacer` counts the requests it sent. A second process on the same paper
account, such as an operator command run beside a scheduled run, has its own
count, and the two together can exceed the budget. What covers that is the
venue's own `X-Ratelimit-Remaining`, read from every response: at
`VENUE_REMAINING_FLOOR` or below, nothing more is sent until its reset. A burst
that exhausts the account before any response reports it is not prevented.

**The window check counts order submissions only (P1-T13).** A plan is refused
as `BATCH_EXCEEDS_EXECUTION_WINDOW` when it has more orders than the budget can
send in the minutes left in the execution window. The reads before the batch
come out of the same budget and are not subtracted. So a plan within a few
orders of the limit can pass the check and send its last orders just after the
window closes. At the default budget and a 09:35 start, the window has room for
4,500 orders, against about 183. The refusal is a `RuntimeBindingError`, like
the authority's other refusals before any order is sent, and is handled where
they are.

**Admitting a batch's fills replays the book once per fill (P1-T13 found it).**
Settlement admits each fill through the accounting store, which replays the
whole ledger and checks every invariant on each admission. So a batch's
settlement grows with the square of its size.
`test_a_batch_of_200_is_sent_and_settled_without_a_429` takes 65 seconds
unprofiled. Profiled, 97 of its 135 seconds were in the 200 `admit_fill` calls.
Pacing does not cause this, and it is not changed here.

**An order that ended part-filled warns on every reconciliation after it
(P1-T5).** The reviewed comparison reports a terminal order with quantity
outstanding as `REMOTE_ORDER_MISMATCH`, a warning, even when the journal
records the same expiry. So `journal_comparison` reads `BREAKS_WARNING` from
then on. It blocks nothing, and the top-level verdict is unaffected. Changing
what the reviewed comparison decides is out of P1-T5's scope.

**The daily digest names securities by identity and selects by file time
(P2-T7).** The digest's order summaries show `COMPANY:<id>`, not a ticker: the
execution journal deliberately does not restore one, and reading the symbol
mapping to put one back would be a second reader. A record is "the day's" when
its file was last modified on that New York date, so a record rewritten later
appears on the later day, as it then stood, and a copy of the operations root
that does not preserve modification times would misdate every record. The
digest is a review copy, not a backup. A digest holds the tick's lock while it
reads, and a tick that finds the lock held runs nothing for its slot, so a
digest started at a slot time costs that slot; the timer never fires late for
that reason, and the how-to warns against a hand run just before a slot.

**A decision uses the previous session's closing prices and that night's
fundamentals (P2-T9, P2-T11).** A decision admits only scores computed by 16:00
on its session, so the session is scored at 08:30, before the open, by
`run-daily --skip-fundamentals --bars-before-score-date`. No bar dated the
decision session is fetched, stored or scored, so that day's price moves are not
in the decision, as the bound score-availability profile already states. The
same option skips vendor enrichment whatever is configured, because a vendor's
market cap and average volume carry no date; a decision's scores are therefore
`PRELIMINARY`, never re-scored as `FINAL`. One undated figure can still be in
them: a vendor market cap stored by an earlier `enrich` or fundamentals refresh
stays on the company and is preferred to the one calculated from the previous
close. The scores use fundamentals stored by the 02:15 refresh that
night, so a filing made during the decision day is not in them; it reaches the
strategy at the next month's decision. If the night's refresh failed and could
not be rerun before the scoring, the decision uses the previous night's fundamentals. The
skipped line names when the newest stored quarter was first fetched, which a
refresh that found nothing new does not move; whether the refresh ran is in its
own log.

**A stuck order blocks until the code can record it (P1-T18).** An order the
venue reports terminal in a state the order lifecycle cannot reach from where
the execution journal holds it — rejected after a partial fill, or `filled` for
less than was ordered — stays outstanding. Since P1-T18 settlement opens one
blocking `ORDER_STUCK_OUTSTANDING` incident naming it, so the
`FILLS_AWAITING_SETTLEMENT` it causes points at its cause. Nothing clears the
order itself: the lifecycle's transitions are unchanged, and an operator who
resolves the incident while the order is still stuck sees it reopened by the
next run. Getting such an order out of the outstanding set needs a decision
about the lifecycle, which has not been made.

**On a V1 runtime, the staged account identity is tied to the books through a
digest equality (P1-T4).** A V1 binding records only `account_binding_fingerprint`,
which also digests capabilities and cannot be reproduced from an identity. The
install requires the venue binding digest the staging read the account through
(`MANIFEST.json` `evidence.venue_binding_fingerprint`) to equal it. Both
`bootstrap-runtime` and `deployment-plan` read through
`AlpacaPaperPreflightRun.from_settings` at its default whole-share capabilities,
and P2.3.1H2 recorded that the real runtime's digest was computed at that
default. So the two should agree, but that has not been run against the real
runtime here. A bootstrap made under other capabilities is refused, not
reinterpreted. The manifest itself is unsigned: it binds the files, and the
owner's review binds the manifest.

**`deployment-grant` rewrites the manifest it verified, and an interrupted
write is not resumed (P1-T11).** The grant command updates `MANIFEST.json`, so
after it runs the manifest's digest is no longer the one reviewed. The grant's
`notes` record the SHA-256 of the manifest it was drafted from. Nothing compares
that to the digest the orchestrator reviewed; the comparison is part of the
review in P2-T3, not a check in code. The write is four local file writes, and
the manifest is the last. If the write stops after the first, the superseded
grant is already kept: this command refuses to overwrite it, and the install
refuses the staged grant, which does not cover the universe. If it stops later,
the grant no longer matches the manifest and both refuse. Either way the
deployment is staged again. The refusal names what was written. Nothing is
repaired in place.

**`max_positions: NO CAP` is unrepresentable (P2.3.1F).** The owner approved it
and `PORTFOLIO_RISK_ENGINE_V1_2` has no expression for it: the field is a plain
`int` validated `>= 1`, while every other cap in the same dataclass uses `None`
for absence. `PaperRiskPolicy.engine_policy()` refuses until a caller supplies a
representable value, and no sentinel is invented. Resolving it properly means
either an owner-supplied numeric cap or an additive change making
`max_positions: int | None` — consistent with the rest of the dataclass, but a
change to the risk contract and so out of scope here.

**The real runtime has not been rebound (P2.3.1F).** The operation exists and is
tested, but the owner has authorised the architectural direction and the policy
values, not the persistent state transition. Until it is run, the recorded
`account_binding_fingerprint` still describes whole-share-only capability.

**No authorised risk policy exists (P2.3.1E, resolved in P2.3.1F).** The
candidate below was superseded by the authorised policy above; the note records
what the gap was. The candidate at
`docs/reference/deployment/paper-risk-policy-candidate.json` names 13 fields
that require owner judgment and carries no invented value for any of them.
Nothing in the repository declares `production_authorized=True`, and
`compose_operations` refuses rather than falling back to `EXAMPLE_POLICY_V1`.

**16 of 1,896 eligible identities are not routable (P2.3.1E).** 15 `UNMAPPED`
and 1 `NOT_TRADABLE`, listed in
`docs/reference/deployment/alpaca-paper-instrument-mapping.json`. Coverage is
99.16% and is reported as such; a selected identity outside the mapping has no
venue symbol and is refused.

**A mapping is evidence at an instant, not a timeless fact (P2.3.1E).** The
artefact records `evidence_at` and the provider payload's digest. An instrument
reclassified, delisted or renamed afterwards makes the fingerprint stale, and
the correct response is a new mapping fingerprint — never a silent edit of the
bound one. If that happens inside a qualifying soak, the protocol is reviewed
rather than the artefact rewritten.

**Fractional execution needs the runtime binding re-bootstrapped (P2.3.1D,
narrowed by P2.3.1E).** P2.3.1E established mechanically that neither the risk
policy nor the symbol mapping is bound by
`PAPER_OPERATIONS_RUNTIME_BINDING_V1`, and that the accounting and execution
generations are capability-independent. The single blocking field is
`account_binding_fingerprint`. The original note follows.
The strategy sizes by weight, so its quantities are fractional; the execution
planner preserves them deliberately; the adapter refuses to reshape one; and the
real runtime's recorded `account_binding_fingerprint` `a894a8da…` was produced
with the conservative whole-shares-only capability default. The composition
declares fractionability from the authored symbol mapping — the pattern the
certified canary established, since fractionability belongs to the instrument
rather than the venue — but the real runtime was bootstrapped before any mapping
existed.

So a real execution against the current binding would be refused with
`BROKER_FRACTIONAL_NOT_SUPPORTED`, which is the adapter working. Resolving it
requires `paper-ops bootstrap-runtime` against a binding whose capabilities match
the authored mapping. That is a one-way operator action: it opens a new
accounting generation and moves the fingerprint the frozen V2 soak protocol
binds. It is not taken here, and it belongs in the same reviewed phase as the
paper re-arm.

**Two operator inputs are unauthored (P2.3.1D).** `runtime/risk_policy.json` and
`runtime/symbol_mapping.json` do not exist, and `compose_operations` refuses
without them rather than supplying defaults. No risk limits in this repository
are authorised — `EXAMPLE_POLICY_V1` is `production_authorized=False` and
reserves promotion for a dedicated risk-policy phase with its own evidence — and
nothing declares which securities this runtime may route.
`paper-ops runtime-status` names whichever artefact is missing.

**The request audit now has a production writer (P2.4R3B finding, closed in
P2.3.1D).** It is rooted at `<operations root>/request_audit/` and written
before every dispatch on the production path. The note below records what the
gap was.

**The request audit had no production writer (P2.4R3B).**
`AlpacaPaperHttpTransport` accepts an audit store and nothing in `src/`
constructs one, so `request_audit/` is absent after a real run. The derivation
handles this honestly rather than reading the absence as clean: a session that
submitted orders with no audit beside them reports `EVIDENCE_MISSING` for
`live_mutations`, because nothing establishes where those orders went. A session
that submitted nothing reports a genuine zero, established from the journal.

The practical consequence is a coupling worth stating: **the moment
`paper-ops run-due` can execute, the audit must be wired too**, or every
executing session will score `C_SOAK_GATE_EVIDENCE_INCOMPLETE`. Both belong in
the same reviewed phase as the submission-authority wiring below.

**`paper-ops run-due` could not execute a decision (P2.4I, confirmed P2.4R3B,
wiring closed in P2.3.1D).** The composition now constructs the authority and
`run-due` reaches it; what remains is the operator inputs and the binding
capability above, not the wiring. The note below records what the gap was. `RuntimePlanner` is
built with no `submit` authority — `cli.py` constructs it as
`RuntimePlanner(root=…, binding=…, slot=…, calendar=…)` and
`RuntimeSubmissionAuthority` is constructed **nowhere** in `src/`. An execution
slot therefore advances the decision to `EXECUTION_BLOCKED` and raises
`RUNTIME_BINDING_INVALID`. Observation and decision slots work; execution does
not.

Recorded as `OPERATIONAL_SUBMISSION_AUTHORITY_NOT_REACHABLE_FROM_RUN_DUE`. It is
a V3 activation blocker and is independent of gate derivation: every gate is
derivable, and the thing that cannot yet happen is the execution those gates
would measure.

This is not fixed here on purpose. Wiring the submission authority into the CLI
would turn a command that currently cannot trade into one that can place paper
orders — a change in what the operational control surface *does*, not an
observability change, and the same class of action as re-arming. It needs
explicit operator authorisation and its own phase.

The authority itself is complete and exercised: every submission test in
`tests/integration/test_p2_4i_safety_sensors.py` drives the real
`RuntimeSubmissionAuthority` over the real adapter, and
`test_operational_execution_appends_to_the_execution_journal` takes three orders
and three fills through the full chain into the accounting book.

**`DUPLICATE_IGNORED` is defensive, not exercised (P2.4I).** `_ingest` records
whichever answer accounting gave, and accounting can only answer "already
present" on a re-presentation. No production path produces one: the adapter
collapses duplicate executions *within* a read, and after a successful ingest
the book has moved, so a resumed run re-plans different quantities and the
execution journal refuses the contradiction before any mutation. The branch
stays because a sensor that silently drops an unexpected answer is worse than
one that records it, but it is not claimed as evidence. The exactly-once
property is tested where it is implemented, in
`test_the_same_execution_admitted_twice_moves_the_book_once`.

**A declared fee schedule is required to book a fill (P2.4I).**
`RuntimeSubmissionAuthority.fee_schedule` defaults to `None`, and a venue
execution that states no fee is then refused with `BROKER_FILL_FEE_UNKNOWN`
rather than admitted at zero. A commission-free venue must be declared as an
explicit `Decimal(0)`. "The venue charges nothing" and "nobody checked" must not
look the same in the book.

**The external paper endpoint is implemented but not certified (P2.2C).** The
concrete HTTPS transport exists and is verified offline against
`httpx.MockTransport`, but nothing in this repository has spoken to a real
venue. Two independent blockers: no `ALPACA_PAPER_*` credential is configured,
and the `read_fills` defect below would break exactly-once fill ingestion on a
real account.

**A fake transport cannot establish provider correspondence (P2.2D).** All four
defects P2.2D closed had passed 211 fake-transport tests, because a fake answers
whatever it is told to. Offline tests confirm a protocol has the shape the code
expects; only the documented surface, or a real call, shows whether that shape
matches the provider. This is a standing limitation of the test strategy, not a
bug that was fixed.

**Operational control is not execution quality (P2.3).** The control plane can
establish that a run was permitted, reconciled and recorded. It says nothing
about whether the orders it permitted were good ones. Gating is not judgement.

**An evaluator with no evidence field is worse than no evaluator (P2.4R2).**
Fourteen of the seventeen zero-tolerance gates read attributes
`PaperShadowSessionObservationV2` does not have — `duplicate_remote_orders`,
`kill_bypasses`, `stale_data_executions` and eleven more. Each read returned the
attribute default, zero, so every one of them would have reported itself clean
for the entire soak no matter what happened at the venue. The preflight passed
it because the synthetic reachability fixtures *do* carry those fields, and a
fixture that can express what the real schema cannot proves nothing about the
real schema.

Gates now declare `evidence_fields`, and the preflight checks the declared
observation schema against them. It therefore refuses to arm today, which is the
correct state: the contracts are sound and the record cannot yet express a
breach. This is the same defect family as V2's — a declaration with nothing
behind it — one level further down, and it was found only by writing a test that
tried to record a breach through the real schema rather than a stub.

**A declared gate is not a working gate (P2.4R).** V2's failure was not a
wrong threshold or a missed edge case; it was 22 gates that existed only as
strings. The repair is structural rather than careful: `require_bijection`
refuses a protocol whose declared gates and available evaluators do not
correspond exactly **in both directions** — an undeclared known check is also
refused, because a check the scorer can perform but the protocol never mentions
is a safety check silently switched off. And the pre-arming self-check proves
all four verdicts are mechanically reachable, including `A`, because a protocol
whose success state is impossible collects evidence toward a conclusion nothing
can draw. Running that self-check against V2's own declared gates refuses it,
naming the four gates with no evaluator — which is the check whose absence
caused this.

**The six V1 drill artefacts cannot certify any future protocol (P2.4R).**
Their complete field set is `action, detail, drill_fingerprint, drill_type,
expected, external_mutations, injected_fault, observed, passed, performed_at,
post_state, pre_state, reconciliation, run_id`. Not one of those says which
control plane was exercised — no protocol fingerprint, no commit, no engine
version, no policy digest. They attest that something refused correctly
somewhere under some build, which can certify anything and therefore certifies
nothing. They are kept as historical diagnostics and deliberately **not**
retrofitted: adding fields to them would be inventing evidence about runs
nobody made.

**The operational calendar ends on 2028-03-31 (P1-T17).** Every month end
through February 2028 has its execution session. The 2028-03-31 decision will
be refused as `STRATEGY_NO_EXECUTION_SESSION` and every run from 2028-04-01 as
`CALENDAR_EXHAUSTED` unless the calendar is extended again. **The next extension
is due before 2028-02-15.** It is a new declaration beside the current one,
checked against NYSE's published schedule, and never an edit of a declared one.
The calendar knows only scheduled closures: an unscheduled one shows as an
eligible session with no run.

**S1.0 decides literally at 16:00, not at "session close" (P2.4 V2).** The
strategy's decision instant is `decision_instant(session, DecisionPoint.CLOSE)`
with `MARKET_CLOSE = time(16, 0)`. A month-end falling on an early close would
therefore have the strategy deciding at 16:00 against a market that shut at
13:00. The conflict is latent rather than resolved: the armed V2 window's only
decision session is 2026-10-30, a normal close, and every early close in the
calendar (2026-11-27, 2026-12-24 and, since P1-T17, 2027-11-26) falls outside
the window. `soak arm-v2` refuses
outright if a window's decision session closes early, so it cannot be armed into
by accident. Fixing it means teaching S1.0 "session close" instead of 16:00,
which is a strategy-contract change with its own phase — it was not done here,
because silently rewriting S1.0 to fit an operational calendar is exactly the
move these phases exist to prevent.

**The risk policy has no operator-authored store (P2.4 V2).** The policy bound
into the V2 protocol is declared in `cli._runtime_risk_policy_body` and
fingerprinted there, which is enough to stop a change taking effect silently
inside an armed soak. It is not a policy an operator wrote down and approved
separately, and that gap is recorded rather than hidden behind a default that
would look authoritative.

**No paper-versus-backtest performance attribution is authorised (P2.3.1C).**
Two timing differences from the research convention are recorded as
fingerprinted profiles, and both are conservative — they cost return rather than
manufacturing it. `OPERATIONAL_COMPOUNDER_SCORE_AVAILABILITY_V1`: a decision
admissible at the 16:00 ET close can only have read the prior session's prices.
`OPERATIONAL_EXECUTION_TIMING_V1`: execution runs at 09:35 ET, not at the
opening auction, and no order type or pre-open semantics were added to imitate
an opening print. A difference between this deployment's results and any
backtest is therefore not evidence about the strategy; an apples-to-apples
comparison needs a research run using operational timing, which is a separate
phase.

**An operationally admissible score reflects the prior session's close
(P2.3.1B).** This is forced by two frozen requirements meeting, and it is worth
stating plainly because it is a real difference from the research convention.
A decision at the month-end 16:00 ET close may only use evidence admissible by
that instant, so the score must have been computed before the close — and a
score computed before the close can only have read the previous session's
closing prices. Verified against production rows: `score_date=2026-08-26` was
computed at 07:40 UTC (03:40 ET) and the latest stored price bar was
2026-08-25.

The frozen research convention describes "signal at the last session's close".
Operationally that is unreachable without computing the score after the close,
which would make it inadmissible at the decision instant. So the operational
strategy decides on the *prior* close and executes at the next session's open.
That is strictly more conservative — it uses less information than the
convention assumes, so it cannot leak — but operational results will not be
identical to the convention's, and the difference is a one-session lag rather
than a bug.

**The strategy authority exists and makes no efficacy claim (S1.0).**
`ALPHATRADER_COMPOUNDER_MONTHLY_V1` defines who may decide, not what works. No
backtest result justified any rule in it and nothing was tuned: the decile size,
the monthly cadence and the equal weighting are the existing frozen research
convention, used because they already existed. Whether it earns anything is
unmeasured and is a separate preregistered phase.

**Admissibility rests on one timestamp (S1.0).** A `ScoreSnapshot` does not
record which filings it read, so the strategy bounds look-ahead with
`calculated_at <= decision_at`: a run that computed at `T` read the database as
it stood at `T` and cannot have used anything published later. That is sound and
coarse. It establishes that nothing postdates the decision, not that every input
was the best available at it, and it cannot distinguish a backfilled snapshot
from a prospective one. Per-filing admissibility would need the score to record
its inputs, which `COMPOUNDER_V1_2` does not and which is frozen.

**ISO-8601 timestamps must be compared as instants (S1.0).** The first draft of
this layer compared them as strings, which is wrong in both directions:
`18:00:00+00:00` is 14:00 New York and sorts after a `16:00:00-04:00` close it
precedes, while `13:00:00-08:00` is 17:00 New York and sorts before the same
close it follows. The second admits evidence from after the decision. Both
directions are now asserted.

**The strategy authority chain, for reference.** The chain an operational run
needs is
inputs → strategy → portfolio construction → risk → execution plan → broker →
accounting → reconciliation. Every link from portfolio construction onward
exists and is production-capable: `portfolio_risk.constructor.construct`,
`PORTFOLIO_RISK_ENGINE_V1_2`, `execution.planner` under
`EXECUTION_ENGINE_V1_2`, the certified `AlpacaPaperAdapter`,
`PORTFOLIO_ACCOUNTING_V2`, and the three-way reconciliation. The first link does
not exist. `StrategyIntent` is constructed in exactly one production location —
`portfolio_risk.run.load_request`, reading a JSON request — so the system
authorises, sizes, routes, fills and books a decision it has no way to *make*.
That is a deliberate boundary rather than an oversight: the screener ranks
companies and the research layer explains them, and neither was ever given
authority to size a position. Closing it is a strategy-definition phase, not
integration work, and inventing a toy strategy to unblock the soak would make
the soak evidence about the toy.

**H2 cannot be borrowed as that strategy (P2.3.1).** It is the only frozen
decision rule in the repository, and its own `PROMOTION_LADDER` records
`BROKER_PAPER` as `NOT AUTHORISED — requires its own approved phase`, with
`paper_orders: NOT AUTHORISED` in the protocol beside it. Using it for paper
operations would contradict the record that makes it evidence.

**The soak is armed and has produced no evidence yet (P2.4).** The protocol is
frozen and the recorder works, but a preregistration is a promise about how
future evidence will be judged, not evidence. Everything known about this
control plane under repetition is still inference from tests. That is the
condition P2.4 exists to end, and it ends by waiting.

**The drills are injected, not real (P2.4).** They establish the decision the
control plane makes when a provider is unreachable or a submission's fate is
unknown; they establish nothing about the provider's behaviour during a genuine
outage. The P2.2E canary remains the only evidence in this programme that came
from a real venue, and it found two defects that 211 fake-transport tests had
passed. A fake transport proves a protocol's shape and nothing about its
correspondence to reality.

**Twenty sessions is a floor chosen before the data, not a sufficiency proof
(P2.4).** It is enough to exercise every drill and to see a month of calendar
variation. It is not enough to bound the rate of a
failure mode that occurs once a quarter. A clean soak means the control plane
operated as specified over the preregistered window; it is not a live trading
authorisation, and this package has no path to one.

**The soak calendar is a declaration, not an observation (P2.4).**
`SOAK_SESSIONS` is weekdays minus four named closures and two early closes,
written down before the first of them, because a forward calendar cannot be read
from stored bars. If
the exchange closes unexpectedly, a listed session will not happen and the soak
will show it as an eligible session with no record — which blocks promotion
until a person says why, and that is the correct outcome.

**Coordinated local rollback remains undetectable (P2.3, P2.4).** The run
journal inherits the limit the execution journal and accounting ledger already
carry: a rollback of both the journal and its anchor to a mutually consistent
earlier state cannot be detected locally. The soak's observation files inherit
it too. Four records now share one unclosed gap, and an independently trusted
external anchor would close all four. Nothing on a single filesystem can
establish this about itself.

**Certification is one observation, not a guarantee (P2.2E).** It establishes
that this code, against this provider, at one moment, did what it claims. An
external run is not reproducible — the fills came from a matching engine at a
moment that will not recur — and the artefact distinguishes reproducible
code/config semantics from recorded-but-unrecreatable external observations.

**A provider's paper engine is the provider's model of itself (P2.2E).** It may
fill more readily than its live engine would, it is not bound by this project's
participation ceiling, and its queue behaviour is unobservable from here. A
paper fill is evidence the plumbing works, not evidence the trade was
achievable. Certification says nothing about execution quality.

**A canary needs an account this book fully accounts for (P2.2E).** Any
pre-existing holding reconciles as `REMOTE_POSITION_MISMATCH` (BLOCKING) and any
foreign working order as `UNEXPECTED_REMOTE_ORDER`. The preflight reports
`canary_ready` and names the blockers; clearing them is the account owner's
decision, and nothing here does it automatically.

**A canary run is not repeatable without a new run tag (P2.2E).** The client
order id is derived from the plan id, so a fixed plan id makes every run derive
the same venue-facing id — which the venue refuses as a duplicate and accounting
refuses as a past event. That is correct behaviour, and it means the plan id
must be run-scoped. Randomising it would trade away the crash-idempotency the
derivation exists for.

**Making unrelated external state non-blocking would be a semantics change.**
Reconciliation currently treats any unexplained remote holding as BLOCKING,
which is correct: it cannot tell a holding somebody else opened from a fill this
book failed to record. Distinguishing them needs a declared
acknowledged-external baseline, which is a deliberate change to P2.2's
reconciliation contract and is out of scope for a repair phase.

**An external run is not reproducible (P2.2).** Its fills came from a venue's
matching engine at a moment that will not recur. The V1.2 manifest is an audit
record of what was bound and what happened, not a claim that re-running it
reproduces it, and no test can assert an external fill's price. A V1.2 run bound
to `LOCAL_DETERMINISTIC_PAPER` reproduces normally.

**A provider's paper engine is the provider's model of itself (P2.2).** It may
fill more readily than its live engine would, it is not bound by this project's
participation ceiling, and its queue behaviour is unobservable from here. A paper
fill is evidence that the plumbing works, not evidence that the trade was
achievable.

**Proof of paper from configuration is not proof of reach (P2.2).** A host
allow-list and a key prefix establish what was configured. Only the account's own
answer adds more, and only for as long as the credential is unchanged — a
credential repointed after preflight is not detected until the next read.

**An unresolved submission needs a person (P2.2).** The protocol establishes that
a submission's state is unknown and refuses to guess; settling it is a deliberate
decision. Nothing auto-resolves it, and preflight withholds readiness until it is
settled, so an unresolved intent blocks the next run by design.

**The execution friction is declared, not measured (P2.1).** Slippage,
participation and the session horizon are policy inputs. Nothing calibrates them,
and nothing should calibrate them from a strategy's own returns — doing so would
make the cost model a free parameter of the strategy and its apparent edge partly
an artefact of the assumption chosen. Every example value is
`NOT_PRODUCTION_AUTHORIZED`, and a realistic figure needs an execution-cost study
this programme has not performed.

**No market impact, latency or queue position (P2.1).** V1.1 models quoted
spread, declared adverse slippage and share-volume participation. It does not
model impact, which is a function of an order's own size against available
liquidity — a flat haircut is not an approximation of it, and a large order will
be simulated as cheaper than it would trade. Latency, queue position, hidden
liquidity, venue routing and auction behaviour are likewise absent.

**One intraday execution opportunity per session (P2.1).** A session snapshot is
a single opportunity at its `as_of`, so an order cannot work the session's price
path. That is what keeps the timing semantics honest — using a whole session's
volume while dating a fill earlier inside it would be leakage — but it also means
intra-session timing cannot be studied here.

**A session with no snapshot stops that security's rollover (P2.1).** No child is
created for a session the request supplied no market for, because a child with
nothing to fill against would expire having never had a chance. The outcome
reports `NO_MARKET_SNAPSHOT_FOR_SESSION` rather than skipping to a later session.

**V1 execution carries the limitations P2.1 closed.** `EXECUTION_ENGINE_V1`
remains executable and reproducible, and a V1 run still models no execution cost
at all and still lets a DAY order live indefinitely. Those are properties of that
frozen version, not open defects: the fix is to run new work under V1.1.

**Coordinated local rollback of an execution journal and its anchor is not
detectable (P2.0).** The same limitation as the accounting ledger's, for the same
reason: local files cannot establish that they are the latest state of
themselves. An independently trusted external anchor would close both.

**One plan per execution journal generation (P2.0).** Running a second plan
against the same book needs a new execution store, and there is no cross-plan
order view. Adequate for a single rebalance; a continuously trading system would
need a journal that spans plans.

**Journal events must arrive in non-decreasing occurrence order (P2.0).** The
journal is ordered by occurrence, so a caller sequencing a sell's fill after a
later buy's submission is refused. That matches the sequence a no-margin book
actually requires — sells must fill before buys are funded — so it is a
constraint on callers rather than an internal one, but it is a real constraint.

**Coordinated local rollback of a ledger and its anchor is not detectable
(P1.4).** A ledger and its local head anchor rolled back *together* to a mutually
consistent earlier state validate cleanly. Anyone able to delete ledger records
is generally able to rewrite the file beside them, and local files cannot
establish that they are the latest state of themselves — this is a property of
where they live, not an implementation gap. Closing it needs an anchor held where
the ledger's writer cannot reach; `ExternalAnchorSink` is the seam and P1.4
implements no remote sink. There is a test asserting this limitation honestly
rather than one claiming otherwise.

**Per-strategy dividend income is not claimed (P1.4).** The event contract states
an aggregate cash entitlement, so a dividend is credited to the unknown-owner
pool rather than divided across today's holders — who are not necessarily the
owners who earned it, since a position sold between the ex-date and the pay date
still earns it. Global dividend income is exact; per-strategy income is not
asserted. The event contract was deliberately not widened for this.

**An imported position with several owners and one stated basis seeds every pool
at that basis (P1.4).** An opening balance states a lot's cost per share, not the
owners' separate entry prices, so each named owner's pool inherits the stated
figure. That is faithful to what the event asserts; the separate prices are not
in it and are not invented.

**No tax accounting (P1.4).** `PER_ATTRIBUTION_WEIGHTED_AVERAGE_COST_V1` is an
internal accounting basis, not a tax basis: no FIFO, LIFO or specific-lot
identification, no holding periods, no wash-sale rules and no tax character. A
test asserts no class or function in the package implements lot selection.

**No accrued interest, margin or multi-currency in the books (P1.3, still open).**
Cash is a single balance in one implied currency, and the long-only baseline has
no borrowing.

**V1 accounting carries the limitations P1.4 closed.** `PORTFOLIO_ACCOUNTING_V1`
remains executable and reproducible, and a V1 ledger still pools cost across
strategies (so its per-strategy realised P&L is exact only when co-owners entered
at the same price), still loses the owner of a fully closed position's realised
P&L, and still needs a checkpoint for truncation detection. These are properties
of that frozen version, not open defects: the fix is to open new books under V2,
or to migrate by replaying the events.

**The legacy colocated layout is still supported, and is one failure domain.**
Every corpus harvested before B2.5 — the BEK corpus included — keeps its
manifest, checkpoints and derived index beneath `SEC_EVIDENCE_DIR`, and with
`SEC_CONTROL_DIR` unset the code reads that layout unchanged. No control file
was moved; relocating an existing corpus's control files is a deliberate
operator step for a later phase, as is any remote mirror of them. `EvidenceRoot`
and the `harvest()`/`preflight()` compatibility forms remain for that layout.
Backend temporaries are hidden from artifact listing (`temporary_files` remains
zero). The local backend does not pin mount identity against concurrent
replacement. See [`EvidenceRoot` after B2.5](../storage-layout.md#evidenceroot-after-b25).

**The bucket's daily caps bound a run, and the terminal walk is one pass.**
A baseline chunk downloads its own targets twice (read-back and replay), the
terminal gate downloads the whole corpus once, and `reconcile` costs three
HEADs per artifact; Backblaze's default Caps & Alerts refused the chunk 000
replay after 2,258 GETs, and the same run completed once the caps were
removed — keep them removed. The terminal walk has no state to resume from:
a fault inside it, after its reads' own retries, means the whole pass again
(5 h 22 min over 38,146 artifacts). See
[B2.11](../storage-layout.md#b211-the-baseline-rebuild).

**Historical listing evidence is monthly and partly censored.** Free sources give
Nasdaq and NYSE from 2022-01 at month resolution only; NYSE American is not
covered at any date, and no free daily listing source exists. A 2022+ universe
built on it is survivorship-aware at monthly resolution and censored below that.
See `docs/reference/listing-evidence.md`.


Documented rather than fixed. Each is a deliberate stop, not a backlog item.

| Limitation | Consequence |
| --- | --- |
| **6-K interim statements** — an untyped envelope; most carry no financial statements and the ones that do are indistinguishable without opening them (hundreds of MB per filer) | Foreign quarterly reporters that publish interims only via 6-K become `STALE` and leave current rankings. All 191 current-rank-eligible foreign companies are annual filers. 6-K exhibit discovery is not to be implemented without being asked. |
| **us-gaap capital expenditure basis** (`KNOWN_CAPEX_BASIS_LIMITATION`) | 7 affected names, none in the Top 100, maximum score sensitivity 0.04 points. Normalisation unchanged. |
| **Filing-instance bandwidth** | 458.7 MB of 613.2 MB total traffic; median instance 5.45 MB, maximum 49.6 MB. Where it fails it fails safely — CGAU kept its 2023 history. |
| **Annual-only period semantics** | TSM, ASML, SAP and NVO remain unrankable. Currency is no longer their blocker; period semantics is. They get a correct currency, a stated exclusion reason and an indexed 20-F — not a score. |
| **No ADR ratio lookup** | Cover-page share counts on 20-F/40-F are not read; `market_cap_source` falls to `PROVIDER` or `UNKNOWN`. |
| **Single-exchange price bars** | The IEX share of consolidated volume ranged from 0.006% to 12% across 259 companies, so the $1M gate cannot be applied to stored bars. `update-eligibility-volume` reads the consolidated tape instead. |
| **No authentication on the job endpoints** | They spend money. Only reasonable because the API binds localhost. |
| **FDIC-only bank fundamentals** (historical layer) | First Republic and Signature file under §12(i) with the FDIC, so EDGAR `companyfacts` returns 404. Their prices are free via Alpaca; their fundamentals are recorded as `NO_EDGAR_FUNDAMENTALS` and left UNKNOWN, never guessed. |
| **Pre-2009 XBRL** (historical layer) | XBRL was not mandatory before 2009, so a filer that delisted earlier (Lehman) has no machine-readable fundamentals. Recorded, not reconstructed. |
| **Pre-~2021 free price history** (historical layer) | Alpaca's free IEX feed does not reach back past roughly 2021 (AAPL 2016, Sprint 2020, Sears 2018 all return no bars), so an older delisting is `NO_FREE_PRICE_HISTORY` and cannot be given a point-in-time market cap. |
| **Receivership terminal value** | No corporate-action feed files a receivership, so a failed bank's terminal equity value is UNKNOWN unless asserted from evidence outside the feed — never a guessed 0 or -100%. |
| **Fails-to-deliver silence** (identity layer) | A security whose deliveries never failed is absent from the SEC's record entirely, so its identity is unrecoverable from that source. Produces `UNRESOLVED`, and `EvidenceVerdict` has no `ABSENT` member, so no code path can turn it into a claim of non-existence. |
| **Pre-2008-09-16 threshold censoring** (identity layer) | Before that date the fails file carried only failures above a reporting minimum, so an absence over an earlier window is uninformative for a second, independent reason. Flagged as `threshold_censored`, not corrected. |
| **No corporate action in the fails record** (identity layer) | A CUSIP change within one issuer cannot be attributed to a reverse split, a re-incorporation or a class re-designation. Recorded as `CUSIP_CHANGE` at `INFERRED` confidence; `REVERSE_SPLIT` is only ever `ASSERTED` from evidence outside the feed. |
| **A re-incorporation is indistinguishable from a change of hands** (listing layer) | Because of the row above, PIT attribution reads KKR & Co. L.P. becoming KKR & Co. Inc. as two occupants, exactly as it reads Randgold becoming Barrick. Of the 75 symbols whose `ELIGIBLE` months moved in Phase 9K.11, 32 carry plainly different issuer names (`GOLD`: Randgold → Barrick → GOLD.com; `PARA`: Premara → Paramount → Banzai; `WELL`: Capsalus → Welltower) and 43 share a name stem and are likely re-incorporations or class changes (`KKR`, `CCL`). The layer takes the conservative side and reports `REUSED` for both, costing 301 `ELIGIBLE` rows — 3.3% of 9,256. Separating them needs a corporate-action source the free record does not carry. |
| **No venue on an FTD-derived interval** (identity layer) | The file carries no exchange, so `security_identifiers.venue` is NULL. "Not established", never a default. |
| ~~**No historical universe membership**~~ | **Addressed by Phase 9C**, which added a dual-identity `universe_membership` layer. 51 month-ends now reconstruct with a median of 4,953 members, 199 of them delisted. What remains is that no member verdict can be `OBSERVED` — see below. |
| **No `OBSERVED` membership is achievable** (membership layer) | Exchange, security type and sector are undated everywhere in this system, so every one of the 6,049 member intervals is `INFERRED` and names the attributes it carried back. Closing this needs a dated listing source — SEC Form 8-A/25 filings carry one — which is a separate ingestion, not a code change. |
| **A contaminated live row carries one continuous membership** (membership layer) | Where a `companies` row holds two issuers' history, its membership interval spans both: the layer separates the two *identities* correctly but cannot un-mix a row that is itself two companies. 1,486 live rows carry more than one CUSIP issuer under their ticker; 1,458 hold a single open `MEMBER` interval. Repairing this means splitting prices, filings and scores across two issuers, which is a separately-authorised data operation. |
| **Free price history begins ~2020-07** (outcome layer) | Alpaca's free IEX feed serves nothing earlier, so a security that delisted before then has an identity and a terminal event but no measurable outcome. 581 of 2,745 backfilled securities returned no bars at all. |
| **All-stock mergers state no consideration** (outcome layer) | PXD's exit into XOM records an exchange ratio and no cash, so its terminal value is `UNKNOWN`. Computing one would need the acquirer's price on the effective date, which is a second security's history and a deliberate later step. |
