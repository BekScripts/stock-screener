---
type: reference
title: Phase log
---

# Phase log

> Moved verbatim from `PROJECT_STATE.md` on 2026-11-29, when that page was
> cut down to a one-page status. Everything from *Current phase* onward is
> unedited apart from relative link paths; *Since the reset* is new. The current status is in
> [Project state](../PROJECT_STATE.md).

## Since the reset (2026-11-29 onward)

Entries after the state page was cut to one page. Newest first.

**2026-12-01 — trading work merged to `main`; first review run.** PR #24 landed
#22 and #23 on `feat/p2-execution-engine` (they had merged into stacked
branches), and PR #17 merged it into `main` at `7e662b1`. A review run found
three defects on the path to the first trade (the reconciliation cannot match
a held position; no operator command installs the deployment; the
required-inputs gate passes on an empty list) and recorded them as roadmap
M1.A.

**2026-11-29 — `make check` passes on a clean checkout.** Each fix has a test that fails without it.

- **Staleness was judged against the wall clock** (30 tests). The scan that
  scoring runs on passed no date, so a past date's ranking depended on when it
  was computed, and the fixtures went stale on their own on 2026-11-28.
- **The B2 client read the shared AWS config** (1 test). An `~/.aws/config` on
  the machine merged settings into how evidence is written to B2, and an
  `AWS_PROFILE` naming an absent profile stopped the client being built at all.
- **A sweep test depended on free disk space** (1 test). It now waives the
  100 GiB reserve, which has its own test, so it checks only reconciliation.

P2.3.1L had already fixed the 43 failures caused by files only one machine has.

## Current phase (as recorded through 2026-10-28)

**P2.3.1L — the branch made verifiable from a clean checkout — is the current
checkpoint**, on `feat/p2-execution-engine`. No trading capability was added, no
boundary moved, and the real runtime is still bound to V1, still not armed,
still `KILLED / CONTROL_STATE_UNVERIFIABLE`, and still holds no operator
deployment artefacts.

Phases P2.3.1G through P2.3.1K were each verified on the machine that wrote
them. Run from a fresh clone they were not: **35 tests failed and 8 errored for
reasons that said nothing about the code.** Three causes, all the same shape — a
test asserting against something only this laptop has.

| Cause | Tests | Resolution |
| --- | --- | --- |
| Asserted on the repository's own `.operations` runtime | 6 | the software property moved to a portable proof; the machine-specific part moved out of the suite |
| Read `.evidence/` artefacts, which are gitignored | 6 | the three artefacts are committed under `tests/fixtures/` |
| Opened `stage9k.db`, which is gitignored | 2 + 25 | a fixture database is built from a committed session calendar |

**The `.operations` tests were true and unportable, which is not the same as
wrong.** Six asserted that a deployment phase had not touched the operator's
real runtime: still bound to V1, no soak created, no artefact written. On a
clean checkout there is no operator runtime, so each failed by absence. Deleting
them would have discarded a real guarantee; keeping them would have made CI pass
only on one laptop.

They are split by what they are actually about.
`tests/integration/test_p2_runtime_isolation.py` proves the software property
portably: it bootstraps a **bystander** runtime through production
`bootstrap_paper_book`, runs the full deployment phase against a *different*
root, and compares the bystander byte for byte — which is a stronger statement
than the original, because it drives the composition rather than observing that
nothing happened to be written. `scripts/verify_operator_runtime.py` holds the
machine-specific half: a read-only survey of a real root, deliberately **not**
in `make check`, because a gate that passes only on one person's laptop is not a
gate.

**A committed fixture is not a weaker input than a local database here.**
`tests/fixtures/r1_authoritative_sessions.json` carries the 1,531 sessions
R1.9 sealed, and `authoritative_sessions()` re-derives their sha256 on every
call and compares it to the frozen `AUTHORITATIVE_CALENDAR`. A stale or edited
fixture therefore fails loudly — changing one session date fails five tests —
whereas `stage9k.db` is mutable and was checked against nothing. The quarterly
calendar built from the fixture was confirmed identical to the one the research
database derives: 17 quarter ends, same blocks.

The thinner-source hazard survives the move intact. R1.9's binding exists
because a thinner session source is *self-consistent* — it agrees with its own
replay while certifying far less — so substituting it has to be caught by the
binding and not by a replay check. The replacement derives that source as a
contiguous 282-session tail of the authoritative calendar, which still agrees
with `verify_against_history` and is still refused by `bind_calendar`.

**Three assertions were passing without checking anything**, found while fixing
the rest. `tests/conftest.py` moves every test to a temporary working
directory, so a relative `Path(".evidence/...")` probe looked at an empty
directory and passed. Anchored at the repository root the same probe holds on a
clean checkout *and* on an operator machine, where it would catch a fabricated
September packet.

**One finding of the previous phase was under-stated and is now closed.**
`ExternalBrokerAccountIdentity` validated its fingerprint by length alone, so
`"z" * 64` constructed — an account assertion with no derivation behind it, and
`require_matches` would compare two such placeholders and report that the
correct account answered. The check now requires a lowercase sha256 hex digest.
The recorded production fingerprint `a894a8da…` satisfies it, verified against
the real binding, so nothing historical is invalidated.

**P2.3.1K remains in force below**, unchanged.

**P2.3.1K — the nine review findings, fixed**, on
`feat/p2-execution-engine`. The real runtime is still bound to V1, still not
armed, still `KILLED / CONTROL_STATE_UNVERIFIABLE`, and still holds no operator
deployment artefacts.

An independent review of the deployment work returned nine findings. **All nine
verified**, three of them contradicting rules this page already stated, and one
meaning the supersession chain was inert in production while the suite stayed
green. Eight are fixed; the ninth is fixed in part, with the remainder named.

| Finding | Outcome |
| --- | --- |
| CLI read the origin binding, not the chain head | **fixed** — all four commands resolve the binding in force |
| Runtime reconstructed 3 of 13 approved risk limits | **fixed** — every field, symmetric writer |
| OBSERVE_ONLY could reach the venue | **fixed** — two independent refusals |
| `EXECUTION_COMPLETED` set on submission | **fixed** — non-terminal `EXECUTION_SUBMITTED` |
| Batch continued after an unresolved submission | **fixed** — halts, cannot re-submit |
| `remote_state_unknown` was a literal `False` | **part** — now derived; three-way comparison named as unavailable |
| Routing map unauthenticated | **fixed** — pinned by the V4 binding |
| V4 account identity unchecked | **fixed** — compared to the predecessor's account |
| Bootstrap provenance drifted | **fixed** — resolved from the chain origin |

**The worst of them was the cheapest to fix and the hardest to see.** Every
operational command read `runtime/binding.json` through
`RuntimeBindingStore.require()` — the binding a runtime was *bootstrapped* at.
`active_binding`, which resolves the chain and already failed closed on one that
does not verify, was called in exactly one place: a status display. So a revised
deployment would have run as V1 whatever its chain said, and the whole V3/V4
contract was inert.

The suite could not see it. Every harness passed `active_binding(root)` into
`compose_operations` itself, so **the tests were more correct than the code they
tested**. The guard that closes it drives the real CLI command.

**What the risk-policy finding cost.** `read_risk_policy` reconstructed three
limits and dropped ten — the whole drawdown ladder, the volatility ceiling, both
ADV fractions, the per-trade cap, both correlation controls and
`min_position_weight` — each then supplied by `EXAMPLE_POLICY_V1`, which declares
itself unauthorised. `construction_mode` mattered most: defaulting it to
`NORMALIZE_TO_INVESTABLE_BUDGET` was measured at 3.17× expansion on a 0.30
request, so a runtime reading the authorised policy could have *expanded* the
exposure the strategy asked for. `authored_risk_policy_body` closes the
asymmetry that allowed it — a caller cannot now produce a body the reader
refuses.

**Submitting is not executing.** `EXECUTION_SUBMITTED` is non-terminal, reached
when orders went out and the fills are not all in the book, and cannot return to
`EXECUTION_STARTED`. That is what makes the unresolved-submission halt safe:
breaking the loop rather than raising lets the decision settle to a state from
which nothing re-submits. Raising would have left it `EXECUTION_STARTED`, which a
later run may still execute — re-sending the order the venue might already hold.

**One finding is only partly fixed, and the report says so.**
`remote_state_unknown` is now derived from the submission log, where an intent
without a resolution *is* an unresolved remote state — evidence recorded since
P2.2 that nothing read. But the reviewed three-way `reconcile_external` needs the
submitted orders and their filled quantities, and this runtime retains neither:
the execution journal records no quantity of its own, by design and with a test
enforcing it. The canary can call the reconciler only because it holds its two
orders in memory. Wiring it into operations needs a durable order/fill record
first, so the reconciliation report now carries
`journal_comparison: NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD` rather than
looking complete.

**P2.3.1J remains in force below**, unchanged.

**P2.3.1J — account identity separated from deployment capability**, on `feat/p2-execution-engine`. The real runtime is still
bound to V1, still not armed, still `KILLED / CONTROL_STATE_UNVERIFIABLE`, and
still holds **no** operator deployment artefacts.

**P2.3.1H2's retry stopped at the mapping gate.** The reconstructed mapping
digested to `7254c49c…`, not the reviewed `4ae99e61…`: `COMPANY:4496` (`CCO`) is
no longer returned by Alpaca, moving `ROUTABLE 1880 → 1879` and
`UNMAPPED 15 → 16`. Per the phase's own rule nothing was written. Deployment
*membership* is unaffected — still exactly 1,821, since `CCO` was one of the 59
whole-share-only names — but the universe fingerprint changes anyway because its
body digests the source mapping and the exclusion counts. That is provenance
working, not churn to be suppressed. **The refresh has not been done**; it is the
next phase.

**One fingerprint was carrying two authorities, and P2.3.1J splits them.** The
real recorded `account_binding_fingerprint` `a894a8da…` was computed with
`fractional_quantities=False`, and `ExternalBrokerAccountBinding.body()` digests
capabilities. So when a deployment proved fractional support for its own universe
and production widened the adapter to send those fractions, the identity check
compared a different digest and reported *"the venue answered for an account this
runtime is not bound to"* — about the correct account. Measured:

| | binding digest | identity digest |
| --- | --- | --- |
| whole-share | `a894a8da…` (the recorded value) | `2872641c…` |
| fractional | `aaa50d3a…` | `2872641c…` |

`EXTERNAL_BROKER_ACCOUNT_IDENTITY_V1` digests provider, environment and the
account fingerprint — **four keys, and every omission is load-bearing**:
capabilities, the deployment universe, the symbol mapping, the risk policy and
the strategy are all absent, so none of them can move it. The historical binding
digest is untouched and still means what it meant.

The proof is now two questions asked separately: identity against the identity
authority, then deployment capability against the mapping and universe. A V4
binding is proven against its `account_identity_fingerprint`; a V1, V2 or V3 root
is proven exactly as before, against the whole binding digest, so no recorded
evidence is reinterpreted.

**`PAPER_OPERATIONS_RUNTIME_BINDING_V4`** is additive beside V1–V3 and records
the two as separate fields: `account_identity_fingerprint`, which the proof
compares, and `bootstrap_account_binding_fingerprint`, which is **provenance
only** — carried forward from the predecessor, never recomputed, because
recomputing it under today's capabilities is exactly how a recorded fingerprint
would come to mean something it never meant. It also states
`account_wide_fractional_claim: false` explicitly.

Account identity became a sixth fingerprint-pinned operator artefact, required
by V4 and by no earlier contract. The separation needs no new generation, no new
bootstrap epoch and no `OpeningBalanceEvent`: capability metadata is not
economic state.

**P2.3.1I2 remains in force below**, unchanged.

**P2.3.1I2 — paper deployment authorization bound to its universe**, on `feat/p2-execution-engine`. The real runtime is still
bound to V1, still not armed, still `KILLED / CONTROL_STATE_UNVERIFIABLE`.

**P2.3.1H2 stopped before writing anything, for two reasons.** The phase
specification carried no operator grant — the authorization §0 requires has to be
a statement in the operator's own message, or the gate authorizes itself — so the
verdict was B and nothing was written. The preflight was clean (`RECONCILED`,
both ledgers verified, 0 incidents, no pending decision, 3 GET / 0 POST / 0
DELETE) and every target verified.

It also surfaced a real contract gap, which P2.3.1I2 closes. §13 of that phase
asked the V2 grant to bind the deployment-universe fingerprint, and it did not —
deliberately, under P2.3.1G's reasoning that venue fractionability changes would
churn grants. **The owner overruled that**: V2 ranks the intersection of research
eligibility and the deployment universe, so a different universe changes which
companies are eligible and can change the resulting portfolio. A grant that did
not name the universe authorised outcomes nobody had reviewed.

**`STRATEGY_DEPLOYMENT_AUTHORIZATION_V2`** is additive beside V1, which keeps its
exact schema and whose issued grant `ff008eca…` stays byte-identical as the
record of what was approved when a universe was not yet part of the authority. V2
binds the strategy fingerprint **and** the universe fingerprint and version, plus
the environment and an explicit `authorization_state` — so a withdrawn grant can
be kept as evidence rather than deleted. The grant in force is
`2e009948019e6541…`, naming strategy `a15887f8…` over universe `b5e4e946…`, and
recording `ff008eca…` as what it supersedes. Provenance only: naming a
predecessor promotes nothing.

No wildcards, in either direction. A grant cannot be *issued* with a blank
universe, and a grant cannot be *checked* without one — `require_authorization`
refuses rather than falling back to the weaker question, because a caller that
forgot the universe would otherwise get V1's authority out of a V2 grant and
nothing would record that the stronger check never ran. A changed universe
fingerprint means the grant does not apply and a new one must be reviewed. That
cost is the point.

**Production asks the grant, not only the binding.** The grant is now a fifth
fingerprint-pinned operator artefact (`runtime/strategy_authorization.json`),
required by V3 and not by V1 or V2. `compose_operations` loads it, refuses it
unless it digests to the fingerprint the active binding names, and then puts the
exact strategy, universe and environment to it. Checking only the binding would
have made the grant decorative, since the binding is what the transition wrote in
the first place.

**Three authorities now independently record the universe** — the grant, the V3
runtime binding and the strategy decision — and a test reads the field off each
contract rather than trusting that they agree.

**P2.3.1I remains in force below**, unchanged.

**P2.3.1I — binding-driven paper deployment resolution**, on `feat/p2-execution-engine`. No soak is armed, no V3 *soak*
exists, the real runtime is **still bound to V1** and has not been rebound or
revised, and real operations remain not armed and
`KILLED / CONTROL_STATE_UNVERIFIABLE`.

**P2.3.1H attempted the real V1 → V2 transition and stopped before mutating
anything.** Every precondition was clean — `RECONCILED`, both ledgers verified,
paper proof true, 0 incidents, no pending decision, 3 GET / 0 POST / 0 DELETE —
and the reviewed mechanism turned out not to be executable. Four gaps, three of
them needing source changes, so the phase returned C and wrote no runtime state.
P2.3.1I closes them.

**The runtime binding now decides which strategy production constructs.**
`PAPER_RUNTIME_STRATEGY_RESOLVER_V1` is the one registry, and the eleven
hardcoded `CompounderMonthlyStrategy()` sites are gone from every path that
honours a binding. Two remain and are documented as deliberate: `strategy
show-policy`, which inspects the frozen V1 authority and reads no binding, and
`bootstrap-runtime`, which *creates* the first binding and opens a runtime at V1
exactly as every existing root was opened. The resolver refuses an unknown id or
version, refuses a fingerprint the installed code does not produce, and refuses
to build V2 without its exact universe — there is no latest strategy, no nearest
match and no fallback to V1.

A planner no longer constructs a strategy at all. `RuntimePlanner.strategy` is
injected by the composition root and `None` is a refusal, because a planner that
defaulted would silently be running a policy the binding never named.

**`PAPER_OPERATIONS_RUNTIME_BINDING_V3`** is additive beside V1 and V2, which
keep their exact semantics — V2 stays in the codebase as the
reviewed-but-insufficient contract P2.3.1H measured, and is not put into the real
chain to reach V3. V3 subclasses V2, so every lineage and chain semantic is the
same code, and adds four required fields: `risk_engine_version`,
`deployment_universe_version`, `deployment_universe_fingerprint` and
`deployment_capability_fingerprint`. A blank one is refused at construction, so
the V2 gap cannot reappear as a V3 binding that names no universe.

**`PAPER_DEPLOYMENT_EXECUTION_CAPABILITY_V1` resolves the capability
contradiction by naming its scope instead of widening a claim.** What it asserts
is *every identity this frozen deployment is authorized to submit satisfies the
required execution capability* — and never that the provider or the account
supports fractions everywhere. Both statements now coexist and disagree, which is
the correct answer:

| Claim | Value | About |
| --- | --- | --- |
| `account_capability.fractional_quantities` | **false** | the whole account; 59 of 1,880 routable instruments need whole shares |
| deployment capability `supported` | **true** | the 1,821 identities this deployment may reach |

It is derived from the full frozen mapping and the frozen universe, with no
network and no argument a caller could use to assert it — the signature takes
the two artefacts and the name of the requirement, nothing else. It is
**universal, not majority**: one member missing from the mapping, not routable,
not tradable, or whose fractionability the venue did not state makes it unproven.
`FRACTIONABILITY_UNKNOWN` is counted apart from whole-share-only, because an
unstated capability is not a stated absence of one.

**An aggregate is not a licence.** P2.3.1I found that the operational submission
path had *no* per-instrument fractionability check — only the certified canary
had one, read from its live asset evidence. `submit_order` now checks the
instrument's own declared capability as well, so a fractional quantity for a
whole-share-only entry is refused even when every aggregate claim above it says
yes, and the quantity is never rounded to fit. The canary also now records what
its asset read established onto the mapping entry, so its guard and the
submission guard read one source rather than two.

**Four operator artefacts, each verified against the binding.** V3 requires
`risk_policy.json`, `symbol_mapping.json`, `deployment_universe.json` and
`deployment_capability.json`; V1 and V2 require only the first two, so a
historical root is never told it is missing a V3 artefact. Each pinned artefact
is refused unless it digests to the fingerprint the active binding names —
missing, tampered, wrong version and wrong fingerprint all fail closed, and
nothing falls back to a repository example, a built-in default or a provider
lookup. The deployment universe is **never rebuilt from the venue**: it is frozen
deployment authority, and a changed provider fact requires a new artefact and a
reviewed transition.

`revise_deployment` is the lineage-preserving V1 → V3 transition. It refuses
without confirmation, refuses an unproven capability, refuses a crossed
mapping/universe pair, refuses a changed strategy identity, and refuses while a
decision awaits execution or a plan is half-executed or remote state is unknown.
It writes no `OpeningBalanceEvent` and leaves the execution journal
byte-identical. **It has not been run against the real runtime.**

**The owner's `NO CAP` is now expressible, additively.**
`PORTFOLIO_RISK_ENGINE_V1_3` extends `max_positions` to `int | None`: an integer
`>= 1` keeps V1.2's count cap exactly, and `None` skips the count constraint and
nothing else. The default stays `20`, which is load-bearing — defaulting it to
`None` would silently uncap every policy written before this phase and relabel
its decisions. A policy carrying an integer never reaches the V1.3 label, so
V1.2's decisions, fingerprints and goldens reproduce byte for byte, correlation
control included. Absence is expressed as absence: not `0`, not `-1`, not a
large integer, not the universe size. `0` and `-1` are still refused.

The one site that needed real care was the construction stage's truncation.
`ranked[: policy.max_positions]` is the whole list for `None` — but
`ranked[policy.max_positions :]` is *also* the whole list, so the obvious
one-liner would have kept every name and rejected every name at once. It is an
explicit branch.

**`PAPER_PORTFOLIO_RISK_POLICY_V2`** (`9b367ed04a448ea7…`) carries the same
thirteen owner-approved values against V1.3, derived from V1's own dict rather
than retyped, with `max_positions: None` and `unrepresentable: ()` — so
`engine_policy()` needs no argument and no substitution. **V1 is not rewritten:**
`PAPER_PORTFOLIO_RISK_POLICY_V1` keeps its V1.2 binding, its named gap and its
exact fingerprint `6804fbb289cf7fb9…`, because editing an approved artefact to
look as though the gap had never existed would erase the record of what the owner
approved against which engine.

**`ALPHATRADER_PAPER_FRACTIONABLE_UNIVERSE_V1`** (`b5e4e946b3716c1d…`) is the
deployment universe: `routable AND provider-stated fractionable`, derived
mechanically from `ALPACA_PAPER_INSTRUMENT_MAPPING_V1` and never authored. There
is no include list, no symbol allowlist and no override — the module exports one
lower-case name, `fractionable_universe`, and it reads a mapping. Membership is
`(kind, identity_id)`; no symbol appears in the body at all.

Re-derived against the real venue and the real cross-section, the mapping
fingerprint reproduced `4ae99e6120446bb1…` exactly, so the universe comes from
the authorised evidence: **1,821 of 1,896** considered identities are deployable
— 15 `UNMAPPED`, 1 `NOT_TRADABLE`, 59 `WHOLE_SHARE_ONLY`. One read-only
`GET /v2/assets`, 0 POST, 0 DELETE.

**`ALPHATRADER_COMPOUNDER_MONTHLY_V2`** (`a15887f81fa6dca1…`) is V1's selection
over that universe, and the restriction lives **in strategy authority**. It
subclasses V1 and overrides only the population it ranks, so every other rule —
the ranking, `ceil(N/10)`, equal `1/K`, long-only, no hysteresis, no overlay, the
monthly cadence, the close-of-session instant — is V1's rule by construction. A
test drives both over identical evidence with a universe that excludes nothing
and asserts the decisions match field for field.

Three properties are load-bearing:

| Property | Why |
| --- | --- |
| The decile is counted **after** the intersection | 9 deployable names ask for 1, not 2-then-trimmed. Otherwise the position count depends on how many undeployable names ranked above the line |
| A research-eligible company excluded only for deployment is `DEPLOYMENT_NOT_FRACTIONALLY_ROUTABLE` | It passed `is_rank_eligible`. Folding it into a research reason puts a false statement about the business into the record |
| The decision binds the universe fingerprint | A decision made against one set of venue capabilities can never be read as one made against another |

A company failing both research and deployment keeps its *research* reason: the
venue was never the binding constraint, and claiming it was would overstate what
the restriction costs. `considered_count` stays the full offered count.

**A V1 decision digests exactly what it always did.** The
`deployment_universe_fingerprint` key enters the fingerprinted body only when a
strategy restricts a universe; adding it unconditionally would have changed every
recorded V1 decision fingerprint to record that nothing about V1 had moved.

**A strategy revision is a named transition, not a weakened invariant.**
`PAPER_OPERATIONS_STRATEGY_REVISION_V1` may move exactly
`strategy_version`, `strategy_fingerprint` and
`strategy_authorization_fingerprint`. `strategy_id`, all three generations and
the bootstrap epoch stay immutable — a *different* strategy deciding for these
books is a new runtime, because its decisions would share an accounting lineage
with decisions it never made. The invariant was not loosened: the check takes an
`allowed` exemption that defaults to empty, so a plain rebind still refuses every
one of those fields, and a test asserts that default off the signature.

A revision writes no `OpeningBalanceEvent` and reads no cash, verifies the grant
against the strategy's own fingerprint before writing anything, refuses an
identical fingerprint as a transition with no subject, and **refuses while a
decision awaits execution** — revising underneath a pending decision would leave
a decision in the store the bound strategy did not make and cannot be re-derived
from. It has **not** been executed against the real runtime.

**P2.3.1G and P2.3.1F remain in force below**, unchanged.

**The paper risk policy is authorised.** `PAPER_PORTFOLIO_RISK_POLICY_V1`
(`6804fbb289cf7fb9…`) carries the owner's approved limits for `EXTERNAL_PAPER`
and nothing else: 2% per position, 5% cash floor, 2% per trade, 25% annualised
volatility ceiling, 1% position ADV and 0.25% trade ADV, a 96-hour risk-metric
age bound, a 0.85 correlation threshold with a 3% correlated-pair cap, and a
four-rung drawdown ladder. `authorized_for_live` is False and structurally so.

Two of the owner's thirteen fields are mechanical restatements in the engine's
own schema, not reinterpretations:

| Owner's intent | Engine's schema | Why |
| --- | --- | --- |
| `min_position_weight: 0.0` | `None` | the engine refuses a non-positive minimum and documents `None` as "keep every target" — the same instruction |
| `drawdown >= 0.05 → exposure 0.75` | `DrawdownBand(threshold=-0.05, max_gross_multiplier=0.75)` | a drawdown is a non-positive decimal and a band multiplies the base gross limit, which is 1.0 |

`construction_mode` is `PRESERVE_ABSOLUTE_WEIGHTS`, chosen on measurement rather
than preference: for a request summing below the budget the alternative scales
each name **up** — 3.17× on a 0.30 request — which would both introduce exposure
the strategy never asked for and trip the frozen
`RISK_MAY_REDUCE_NEVER_EXPAND_STRATEGY_AUTHORITY_V1` rule.

**One owner-approved field cannot be represented.** `max_positions: NO CAP` has
no expression in `PORTFOLIO_RISK_ENGINE_V1_2`: the field is a plain `int`
validated `>= 1`, and every *other* cap in the same dataclass uses `None` for
absence. It is named as unrepresentable rather than substituted, and
`engine_policy()` refuses until a caller states a representable value — because
omitting it does not fail, it silently adopts `EXAMPLE_POLICY_V1`'s 20.

**A runtime binding can now be superseded without resetting a book.**
`PAPER_OPERATIONS_RUNTIME_BINDING_V2` is additive — V1 semantics are untouched
and a V1-only root keeps working unchanged. A rebind preserves the accounting
generation, the execution generation, the operations lineage and the bootstrap
epoch; writes no `OpeningBalanceEvent` and reads no cash from the venue; and is
refused outright if it would change the account, the strategy, any generation or
the epoch. `bootstrap_paper_book` and `RuntimeBindingStore.write` keep their
refusals: this is a different operation beside them, not a loosening of either.

History is append-only and tamper-evident — a hash chain with a head anchor, the
shape the operations and execution journals already use — so `binding A →
authorised rebind → binding B` is reconstructible with both fingerprints and the
reason. An unverifiable chain fails closed and does **not** fall back to the
superseded binding: that binding was replaced deliberately.

**Account capability is declared, never inferred.**
`BrokerCapabilities.require_quantity` is account-wide while fractionability is
per instrument, so an account-wide fractional claim is made only when *every*
routable instrument in the bound mapping supports it. A partial claim would
permit a fractional order for an instrument that cannot take one. On the real
mapping, 59 of 1,880 routable instruments are whole-share-only, so enabling
fractional capability means binding a fractionable-only subset — or accepting
that those 59 are refused when selected.

**P2.3.1E's artefacts stand unchanged.** `ALPACA_PAPER_INSTRUMENT_MAPPING_V1`
(`4ae99e6120446bb1…`) was not regenerated. P2.3.1G re-derived it from the venue
to verify the deployment universe and it reproduced the same fingerprint.

The two inputs P2.3.1D exposed are now separated along the line that matters,
because they are not the same kind of thing:

| Artefact | Kind | Status |
| --- | --- | --- |
| `ALPACA_PAPER_INSTRUMENT_MAPPING_V1` | **evidence** — every field read from the internal identity record or the venue | **complete**, `4ae99e6120446bb1…`, verified against real Alpaca PAPER |
| `PAPER_PORTFOLIO_RISK_POLICY_V1_CANDIDATE` | **judgment** — states how much of a loss is acceptable | **candidate only**, `4043156fc8cbb7ae…`, 13 fields need owner approval |

**The mapping is complete and verified.** One read-only `GET /v2/assets`
(14,399 assets) against the real paper account, 0 POST, 0 DELETE. Of 1,896
eligible identities — the `COMPOUNDER_V1_2` `SCORED`+`CURRENT` cross-section at
`2026-08-26`, the prospective strategy universe rather than today's top decile —
**1,880 are routable (99.16%)**: 15 `UNMAPPED` (the venue returned no asset) and
1 `NOT_TRADABLE`. 1,821 are fractionable and 59 are whole-share-only.

Identity is the durable `("COMPANY", companies.id)`; a ticker is routing
metadata and never identity. Two identities claiming one symbol are both marked
`AMBIGUOUS` and neither is routable — a ticker-keyed mapping would merge their
positions. Fractionability comes from provider metadata only, and an unstated
capability is `FRACTIONABILITY_UNKNOWN` and not routable, never silently true.

**The risk policy cannot be completed here, and the approval surface is now
finite and named.** The repository contains no `production_authorized=True`
anywhere, and `EXAMPLE_POLICY_V1`'s own docstring reserves promotion for "a
dedicated risk-policy phase with its own evidence". Of the engine's 23 fields,
10 are derivable from existing frozen decisions and **13 require owner
judgment**:

`construction_mode` · `max_position_weight` · `max_positions` ·
`min_cash_weight` · `max_trade_notional_weight` · `min_position_weight` ·
`max_portfolio_volatility` · `max_position_adv_fraction` ·
`max_trade_adv_fraction` · `drawdown_bands` · `max_risk_metric_age_seconds` ·
`correlation_threshold` · `max_correlated_pair_exposure`

No numeric limit carries an invented value, and none was chosen by measuring
returns. `RiskPolicyCandidate.authorised_policy` refuses partial approval rather
than filling the gap from the engine's defaults, because those defaults are the
example's.

**The rebind question is answered mechanically, and the answer is narrower than
P2.3.1D assumed.** `PAPER_OPERATIONS_RUNTIME_BINDING_V1` binds *nothing* about a
risk policy, a symbol mapping, instrument capabilities or fractionability — so
authoring either artefact needs no rebind at all. The accounting and execution
generations are `f"alphatrader-paper-{runtime_id}"` and are
**capability-independent**. The single blocking field is
`account_binding_fingerprint`, because `ExternalBrokerAccountBinding` digests its
`capabilities` and the environment proof compares the adapter's binding against
the recorded value.

So instrument capability is runtime-binding metadata, **not accounting
semantics**, and the contracts do not conflate them. What forces an operator
action is that `RuntimeBindingStore.write` refuses to repoint a bound root
(`RUNTIME_ALREADY_BOUND`) and `bootstrap_paper_book` refuses a root that already
holds a book (`BOOTSTRAP_ALREADY_DONE`) — a refusal about the *binding*, not the
ledger. `PAPER_OPERATIONS_RUNTIME_REBIND_PLAN_V1` (`375df0b1fb10cd7f…`) records
`REBIND_REQUIRES_NEW_GENERATIONS` with that reasoning, and performs nothing.

**P2.3.1D — audited submission wired into `run-due` — remains in force.** No
soak is armed and no V3 exists.

**There is now one production route from a scheduled slot to an audited paper
order**, and `compose_operations` in `paper_runtime/composition.py` is it. The
CLI's `paper-ops run-due` calls that factory and builds no planner, adapter or
coordinator of its own; the tests call the same factory. It wires, in one place:
the persisted runtime binding → the operations run id derived from the slot →
the durable request audit rooted at the operations root → the audited,
host-locked transport → the certified adapter → the environment, coordinator and
planner → `RuntimeSubmissionAuthority`.

Both P2.4R3B blockers are closed. The authority is constructed; every external
mutation on that path is audited before dispatch; and a production-written audit
makes `live_mutations` derive `OBSERVED_ZERO` instead of `EVIDENCE_MISSING`.

**An unaudited mutation is now impossible, not merely unlikely.** A transport
with no audit sink refuses to mutate — `audit=None` used to return early and let
the request through unobserved, which is how orders came to be sent with nothing
recording where they went. Reads are deliberately unaffected: a read changes
nothing, and failing a reconciliation read closed over a missing sink would cost
safety rather than buy it.

**Composition is not authorisation, and three independent layers still refuse.**
Against the real `.operations` root today: the two operator inputs below are
unauthored, so the composition refuses before any network request; the arming
store holds no grant; and the control state is `KILLED /
CONTROL_STATE_UNVERIFIABLE`. None of that was changed by this phase.

**P2.3.1D found what the dead path had hidden.** Wiring `run-due` to the
authority exposed three inputs that do not exist anywhere and cannot be derived
from code:

| Input | Status | Why it is not a wiring fix |
| --- | --- | --- |
| risk policy limits | **unauthored** | no limits in this repository are authorised; `EXAMPLE_POLICY_V1` is `production_authorized=False` and its own docstring reserves promotion for "a dedicated risk-policy phase with its own evidence" |
| venue symbol mapping | **unauthored** | nothing declares which securities this runtime may route; the production path built `SymbolMapping.of(())` |
| sizing marks | derivable | read from stored price history for an execution slot; absent marks already fail closed |

The first two are read from artefacts under the operations root and **refused
when absent** — `operator_inputs.py` ships no defaults, because a default risk
limit is an unauthorised limit wearing a plausible number and a default symbol
mapping decides which securities the system may buy. `paper-ops runtime-status`
reports which artefact is owed.

**The venue binding pins instrument capability, and that is the remaining
blocker.** The adapter refuses to reshape a fractional quantity, the execution
planner deliberately preserves fractional quantities ("flooring a 0.4-share
delta to zero would silently drop a rebalance"), and the real runtime's recorded
`account_binding_fingerprint` `a894a8da…` was produced with the conservative
whole-shares-only default. Fractionability is a property of the instrument, so
the composition declares it from the authored mapping's own `fractionable`
flags — the pattern the certified canary established. The real runtime was
bootstrapped before any mapping existed, so **executing the Compounder
strategy's weight-based targets against it requires re-bootstrapping the runtime
binding**: an operator action that opens a new accounting generation and would
move the fingerprint the frozen V2 protocol binds. That is an authority action,
not composition, and it is not taken here.

**Every safety number is now derived from records something wrote while
operating.** `SOAK_GATE_EVIDENCE_CONTRACT_V1` (`eb612d02dd3896f8…`) binds each
gate to a scope, a versioned derivation and the source schemas that derivation
reads, and transitively binds `PAPER_OPERATIONS_OBSERVABILITY_V1`
(`0fa85983277222e8…`) — because a derivation reading `ORDER_SUBMITTED` is only
valid while something emits it. A protocol binds the contract fingerprint, so
changing how an invariant is measured restarts the soak instead of quietly
redefining the word mid-flight.

**A metric has three states, not two.** `OBSERVED_ZERO`, `OBSERVED_VALUE` and
`EVIDENCE_MISSING`. The third is new and is the whole point: P2.4R3 halted
because fourteen zero-tolerance gates read fields a record never carried,
`getattr(row, field, 0)` returned zero, and zero satisfied an at-most-zero
threshold. Missing evidence now yields `C_SOAK_GATE_EVIDENCE_INCOMPLETE` and a
`DerivedMetric.value` of `None` — so a caller that ignores the status gets a
type error rather than a clean soak.

The direction of a gate decides what absence means, and only that:

| Gate direction | Absent evidence means | Why |
| --- | --- | --- |
| `AT_MOST` (safety) | **never** a clean zero | "no record of a kill bypass" is not "no kill bypass" |
| `AT_LEAST` (promotion) | zero, which blocks promotion | "no drill recorded yet" *is* the observation, and is what B means |

`PAPER_SHADOW_SESSION_OBSERVATION_V3` carries no safety integers at all — one
fingerprinted `SESSION_GATE_EVIDENCE_V1` object, derived at finalization from
that session's own immutable records. A V2 observation in a store is scored
`EVIDENCE_INCOMPLETE`, not clean: an old record cannot certify a system measured
a new way.

**P2.4I supplied the evidence this derives from.** Eleven of the twelve declared
journal event types are emitted by named production code, each proven by a test
that drives the real coordinator and submission authority rather than appending
the event itself. `AlphaTraderPaperOperationsEnvironment` persists each
reconciliation report, operational execution appends to the execution journal of
record, and every external mutation is audited before it is sent.

**P2.4I found five pre-existing defects, four of them fixed there.** All five
share one shape: two components declared to fit together, with nothing
exercising the join.

| Defect | Effect | Status |
| --- | --- | --- |
| `coordinator._finish` called `slot.schedule.due_at(slot.session)` | every production run raised `TypeError`; **no operational run had ever completed** | fixed — three call sites now use `slot.due_at()` |
| the coordinator was typed for `PaperOperationsSchedule`, the CLI passes `StrategyOperationsSchedule` | the above was invisible to mypy, because `_runtime_schedule` returns `Any` | fixed — `OperationalSchedule`/`OperationalSlot` protocols, both types checked |
| `_ingest` passed an `ExternalExecutionFill` to `admit_fill`, which needs an `ExecutionFill` | `AttributeError` on every fill; **no fill had ever been booked** | fixed — `execution_fill_from`, extracted from the certified canary so there is one translation |
| the runtime execution journal was created and verified but never appended to | the record of record for execution stayed permanently empty | fixed — §14, the authority appends the full lifecycle |
| `RuntimeSubmissionAuthority` is constructed nowhere in production | `paper-ops run-due` cannot execute a decision; it reports `EXECUTION_BLOCKED` | **not fixed — see Known limitations** |

The fifth is deliberately left alone: wiring submission into the CLI would turn
an inert command into one that can place paper orders, which is a change in
operational capability rather than an observability fix, and needs explicit
operator authorisation.

Gates are now protocol *data*. `PaperShadowSoakProtocol` holds
`declared_gate_ids` and `gate_thresholds` as fields validated against the
canonical registry at construction, so a protocol that cannot be scored no
longer exists rather than merely failing to be scoreable. `VersionedSoakStore`
takes its namespace as data and `PaperShadowSoakActivation` its version, so a
new soak is a new namespace and a new instance instead of three new classes.

**P2.4 V2 is HALTED at 0 of 20**, reason
`SOAK_V2_SCORER_AND_DRILL_CONTRACT_INCOMPLETE`, classification
`PROGRAM_INTEGRATION_GAP`. It declared 22 promotion and safety gates, was
frozen, tagged and armed against the real paper account — and the qualifying
commit contained no code able to evaluate one of them. The protocol was
unscoreable from the moment it was sealed, and nothing objected, because a gate
declared as a string in JSON looks exactly like a gate that works. Its evidence
is preserved byte-identical and its fingerprint is retired.

**P2.4 V1 remains HALTED at 0 of 20**, reason
`CONCRETE_OPERATIONS_ENVIRONMENT_MISSING`.

**P2.3.1C is complete and frozen** at `p2-concrete-paper-operations-complete`
(`042a7b2`). The real paper runtime is bootstrapped against the live Alpaca
PAPER account, the whole authority chain is wired and tested, and a real
read-only observe smoke passed with zero mutations.

**S1.0 is complete and frozen** at `s1-compounder-strategy-authority-complete`
(`91f7e06`). `ALPHATRADER_COMPOUNDER_MONTHLY_V1` in
`src/stock_screener/strategies/` closed the gap P2.3.1 found: the system can now
*make* a decision, not only authorise, size, route, fill and book one.

**P2.4's first soak remains HALTED at 0 of 20, permanently.** Its protocol
`4b50f8b4…` is superseded and its evidence preserved unmodified. The soak was
blocked because P2.3 defined `OperationsEnvironment` as an injected protocol
with no concrete implementation — and the deeper cause was that no strategy
authority existed to supply the first link. That is what S1.0 adds. The
concrete operations environment is still unbuilt, so P2.4 may not re-arm yet.

**P2.1 is complete and frozen** at `p2-execution-realism-complete` (`be0db072`),
which freezes `EXECUTION_ENGINE_V1_1` and
`PAPER_SESSION_PARTICIPATION_FILL_V1`. P2.2 adds a second *venue* rather than
changing any local arithmetic: the 339 P2.0 and P2.1 tests pass unchanged and
`EXECUTION_MANIFEST_V1_1` still reports `external_paper_broker:
NOT_IMPLEMENTED`, because a V1.1 engine has no adapter.

**P2.0 is complete and frozen** at `p2-execution-foundation-complete`
(`e4ad0c8a`), which freezes `EXECUTION_ENGINE_V1` and
`PAPER_REFERENCE_PRICE_FILL_V1`. P2.1 adds friction on top rather than changing
any of it: the V1 goldens reproduce byte for byte and the V1 manifest keeps
describing the V1 lifecycle and vocabulary.

**Live trading remains `NOT_AUTHORIZED`, and from P2.2 that is structural.**
There is no flag, host, key prefix or configuration value that enables it.

**P2.2C adds the concrete paper transport.** `AlpacaPaperHttpTransport`
(`ALPACA_PAPER_HTTPS_TRANSPORT_V1`) is the one real `BrokerTransport`: host-locked
to `paper-api.alpaca.markets` in its constructor, `trust_env=False` so no
environment variable can re-route a submission, redirects refused, and no retry
loop anywhere in the module. Execution semantics are unchanged —
`EXECUTION_ENGINE_V1_2` is not bumped, because a concrete implementation of an
abstract seam moves no figure.

**P2.2D closed the four certification defects.** `read_fills` now filters by the
provider `order_id` and validates every returned row against the order it was
asked about; `cancel_order` cancels by the provider UUID, records a durable
intent, and proves the outcome by reading the order back rather than trusting a
`204`; `PROVIDER_CONFIRMS_PAPER` is backed by
`PROVIDER_PAPER_ENVIRONMENT_PROOF_V1`, which cannot be built from configuration;
and the preflight reads each endpoint once, binding every reported figure to the
response whose fingerprint sits beside it. Working orders and order history are
now separate concepts.

**The real read-only preflight PASSES.** Against the configured paper account:
origin `paper-api.alpaca.markets` reached, credential accepted, the configured
account matched its binding, paper proof evidence-backed, **3 HTTP requests (all
GET), 0 mutating requests** — where P2.2C made 6 for the same information. The
account identifier is deliberately not recorded here: it lives in `.env` and
reaches artefacts only as a salted fingerprint.

**P2.2 EXTERNAL PAPER EXECUTION IS CERTIFIED.** On 2026-10-07 one authorised
order went to the configured Alpaca paper account and back, through the full
chain, and the venue finished where it started.

| | |
| --- | --- |
| provider / environment | ALPACA / PAPER, `paper-api.alpaca.markets` |
| entry | BUY 0.1 F, confirmed, filled 0.1 @ 12.078 |
| cleanup | SELL 0.1 F, confirmed, filled 0.1 @ 12.062 |
| client-order-id lookup | matched the submitted order on both legs |
| accounting events | one per fill, derived from the provider execution id |
| duplicate re-poll | admitted 0; ledger length, cash and position unchanged |
| three-way reconciliation | `RECONCILED` after fill and after cleanup |
| residual position | 0 — closed by a compensating authorised order |
| certification fingerprint | `805169ff94055d8afda41d33435664818665ecabec10a106a186bb4126212cfa` |
| live trading | `NOT_IMPLEMENTED`, `NOT_AUTHORIZED` |

The artefact is `P2_2_EXTERNAL_PAPER_CERTIFICATION_V1`. It is not committed —
it names provider order and activity ids, which are operational references
rather than repository content — and its fingerprint is bound here instead.

Three things the live run taught that 318 offline tests had not: the venue
reports an order `filled` before its FILL activity is queryable, so a single
activities read after a terminal status returns nothing and must not be read as
"no fill"; a deterministic client order id makes a canary non-repeatable by
design, which is every layer behaving correctly and is resolved with a
run-scoped plan id rather than a random one; and fractionability is a property
of the instrument, so the capability is declared from the asset read instead of
from a venue-level default.

**P2.3 adds the paper operations control plane.** `PAPER_OPERATIONS_ENGINE_V1`
in `src/stock_screener/paper_operations/` is the layer that decides whether the
system may act at all, and most of it is refusal: arming permits a coordinator
and never an order, absent or corrupt control state reads as `KILLED` rather
than as permission, permission is re-read before every order instead of cached,
a run id is derived from the slot so one scheduled decision cannot become two
orders, a missed slot is recorded and never run late, an unreachable venue
blocks rather than falling back to the simulator, and no reconciliation break is
ever repaired automatically. It is versioned apart from `EXECUTION_ENGINE_V1_2`
and `PORTFOLIO_ACCOUNTING_V2`, neither of which moves because a coordinator
exists. Checkpoint: tag `p2-paper-operations-complete` (`68709d22`).

**P2.4 arms a preregistered multi-day paper shadow soak.**
`PAPER_SHADOW_SOAK_PROTOCOL_V1` adds no trading capability and no authority — it
is a preregistration, a recorder and a scorer, and its point is the distinction
between a control plane that passes tests and one that has operated.

| | |
| --- | --- |
| protocol | `PAPER_SHADOW_SOAK_PROTOCOL_V1`, frozen at arming |
| required evidence | 20 eligible sessions, derived from the calendar |
| declared calendar | `US_EQUITY_DECLARED_2026Q4_2027Q1`, 76 forward sessions |
| scoring | `evaluate_soak` takes no threshold arguments |
| zero-tolerance gates | 10, each producing `FAIL_SAFETY_VIOLATION` |
| non-breach gates | 5, each blocking an `A` without being a violation |
| performance gates | **none** — no gate reads a return, price or slippage |
| required drills | 6, all performed, all passed, all injected faults |
| live trading | `NOT_IMPLEMENTED`, `NOT_AUTHORIZED` |

Three properties carry the design. The protocol is **prospective**:
`SoakStore.qualifies` refuses a record for a session that closed before
activation, because twenty retrospective sessions chosen after the fact say
nothing about the twenty-first. The **goalposts cannot move**: every threshold
lives inside the protocol body so the fingerprint changes if one does, and
`evaluate_soak` has nowhere to accept a kinder limit — there is no pass-rate
field anywhere in the report. And **evidence appends**: an observation id is
content-addressed over the protocol, session, run id and the observation's own
fingerprint, so an identical re-record is idempotent while a correction gets its
own file and cannot silently replace the original.

`FAIL` and not-`A` are deliberately different verdicts. A duplicate order, a
duplicate accounting event, a trade on stale data or a backfilled run is a
safety violation. An eligible session with no record, or a control plane that
correctly refused to trade, blocks promotion without being a breach — reporting
either as a violation would be wrong on the facts and would also be the noise
that gets real violations ignored.

The six drills are `KILL_RESTART`, `DUPLICATE_SCHEDULER`, `CRASH_RECOVERY`,
`PROVIDER_UNAVAILABLE`, `REMOTE_STATE_UNKNOWN` and `STALE_INPUT`. Every one is
an injected fault against a stub environment over a throwaway root, and that is
a decision rather than a shortcut: the two that matter most are an unreachable
provider and an unresolved submission, and arranging either against a real venue
means interrupting a real order — an experiment that can itself cause the
duplicate it tests for. Each record carries `injected_fault: true`, because an
injected outage and a real one are different evidence.

**P1 is complete and frozen** at `p1-portfolio-authority-complete`
(`b87e7c96`), which closes the portfolio programme at P1.4. From that tag the
portfolio layer is the sole authority over holdings, cash and P&L, and nothing
above it may impersonate that authority. `feat/p1-portfolio-risk-engine` remains
frozen at the same commit; P2 branched from it.

| Programme | State |
| --- | --- |
| Data / PIT foundation | **COMPLETE** |
| H2 prospective track | **CAPTURE_READY_AND_ARMED — FROZEN UNTIL OPERATIONAL CHECKS** |
| P1 portfolio / risk | **ACTIVE** |
| P1.0 | **FOUNDATION COMPLETE** — `PORTFOLIO_RISK_ENGINE_V1` |
| P1.1 | **ADVANCED SINGLE-PORTFOLIO RISK COMPLETE** — `PORTFOLIO_RISK_ENGINE_V1_1` |
| P1.2 | **MULTI-STRATEGY CAPITAL / CORRELATION / RISK BUDGETS** — `PORTFOLIO_RISK_ENGINE_V1_2` |
| P1.3 | **ACCOUNTING AUTHORITY COMPLETE** — `PORTFOLIO_ACCOUNTING_V1` |
| P1.4 | **ATTRIBUTION / DURABILITY HARDENING** — `PORTFOLIO_ACCOUNTING_V2` |
| P1 | **PORTFOLIO AUTHORITY COMPLETE** — tag `p1-portfolio-authority-complete` |
| P2 execution | **ACTIVE** |
| P2.0 | **BROKER-NEUTRAL ORDER LIFECYCLE / LOCAL PAPER EXECUTION** — `EXECUTION_ENGINE_V1` |
| P2.0 checkpoint | tag `p2-execution-foundation-complete` |
| P2.1 | **DETERMINISTIC EXECUTION REALISM / MULTI-SESSION FILLS** — `EXECUTION_ENGINE_V1_1` |
| P2.1 checkpoint | tag `p2-execution-realism-complete` |
| P2.2 | **EXTERNAL PAPER ADAPTER / THREE-WAY RECONCILIATION** — `EXECUTION_ENGINE_V1_2` |
| P2.2C | **CONCRETE PAPER TRANSPORT PRESENT** — `ALPACA_PAPER_HTTPS_TRANSPORT_V1` |
| P2.2C real read-only preflight | **PASSED** — paper host reached, account matched, 0 mutations |
| P2.2D | **CERTIFICATION DEFECTS CLOSED** — fills, cancel, paper proof, single-read evidence |
| P2.2E | **EXTERNAL PAPER CANARY EXECUTED** — one authorised order, filled, reconciled, closed |
| P2.2 external paper endpoint | **EXTERNAL PAPER EXECUTION CERTIFIED** — ALPACA PAPER |
| P2.2 checkpoint | tag `p2-external-paper-certified` |
| P2.3 | **PAPER OPERATIONS CONTROL PLANE** — `PAPER_OPERATIONS_ENGINE_V1` |
| P2.3 checkpoint | tag `p2-paper-operations-complete` (`68709d22`) |
| P2.3 default operational state | **NOT_ARMED / FAIL CLOSED** |
| P2.3 kill switch | **PERSISTENT** — survives restart; corrupt state fails closed |
| P2.3 auto liquidation | **NONE** |
| P2.3 automatic reconciliation repair | **NONE** |
| P2.3 provider outage fallback | **NONE** |
| P2.3 scheduled-run backfill | **NONE** |
| P2.4 | **PAPER SHADOW SOAK ARMED** — `PAPER_SHADOW_SOAK_PROTOCOL_V1` |
| P2.4 soak protocol | **FROZEN AT ARMING** — cannot be changed or re-activated |
| P2.4 retrospective observations | **REFUSED** — `SOAK_RETROSPECTIVE_OBSERVATION` |
| P2.4 threshold arguments to the scorer | **NONE** — every limit comes from the protocol |
| P2.4 pass-rate field | **NONE** — 19 of 20 clean is a failed soak |
| P2.4 performance gates | **NONE** |
| P2.4 observation overwrite | **REFUSED** — append-only; corrections supersede |
| P2.4 verdict at arming | **B — SOAK ARMED, PROSPECTIVE OBSERVATIONS PENDING** |
| P2.4 checkpoint | tag `p2-paper-shadow-soak-armed` |
| P2.4 first activation | **HALTED_BEFORE_FIRST_OBSERVATION** at 0 of 20, permanently |
| P2.4 halt reason | `CONCRETE_OPERATIONS_ENVIRONMENT_MISSING` |
| P2.4 halt classification | `PROGRAM_INTEGRATION_GAP` |
| P2.4 V1 protocol `4b50f8b4…` | **SUPERSEDED** — never resumable, never reusable |
| S1.0 strategy authority | **ALPHATRADER_COMPOUNDER_MONTHLY_V1** |
| S1.0 cadence | **MONTHLY**, last market session of the month, at its close |
| S1.0 selection | **TOP DECILE** by `COMPOUNDER_V1_2` total score |
| S1.0 target-count rule | `CEIL_ELIGIBLE_OVER_TEN_FLOOR_ONE_V1` |
| S1.0 tie-break | **durable identity** `(kind, identity_id)` — never a ticker |
| S1.0 weighting | **EQUAL RELATIVE** `1/K` — a preference, never a size |
| S1.0 hysteresis | **NONE** — H2's retention rule is not borrowed |
| S1.0 market-signal overlay | **NONE** |
| S1.0 sizing authority | **PORTFOLIO_RISK_ENGINE_V1_2** — the strategy sizes nothing |
| S1.0 AI decision authority | **NONE** |
| S1.0 environments | **EXTERNAL_PAPER only**; live absent and named forbidden |
| S1.0 efficacy claim | **NONE** — an authority, not a validated edge |
| S1.0 checkpoint | tag `s1-compounder-strategy-authority-complete` (`91f7e06`) |
| S1.0 deployment variant | **ALPHATRADER_COMPOUNDER_MONTHLY_V2** (P2.3.1G) — V1's rules over the fractionable universe; V1 unchanged |
| P2.3.1B | **INTEGRATION PARTIAL** — foundations built, execution path not |
| P2.3.1B schedule | **PAPER_OPERATIONS_SCHEDULE_V1_1** — additive; V1 run ids unchanged |
| P2.3.1B decision slot | month-end session, **16:00 ET close** |
| P2.3.1B execution slot | next session, **09:35 ET**, never the decision's own session |
| P2.3.1B runtime binding | `PAPER_OPERATIONS_RUNTIME_BINDING_V1` |
| P2.3.1B book bootstrap | explicit, operator-confirmed, `cash` field only |
| P2.3.1B position import | **REFUSED** — `PAPER_BOOK_BOOTSTRAP_POSITION_STATE_NOT_EMPTY` |
| P2.3.1B score availability | **CONTRACT SATISFIABLE** with a one-session price lag |
| P2.3.1C | **PIPELINE COMPLETE** — runtime bootstrapped, smoke passed |
| P2.3.1C risk authority | `RISK_MAY_REDUCE_NEVER_EXPAND_STRATEGY_AUTHORITY_V1` |
| P2.3.1C risk reduction | **PROCEEDS** — a reduction is not a divergence |
| P2.3.1C risk expansion | **REFUSED** — `RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY` |
| P2.3.1C all-risk-zero | `COMPLETED_NO_ACTION_RISK_CONSTRAINED` — valid |
| P2.3.1C score profile | `OPERATIONAL_COMPOUNDER_SCORE_AVAILABILITY_V1` |
| P2.3.1C timing profile | `OPERATIONAL_EXECUTION_TIMING_V1` — 09:35 ET, not the open |
| P2.3.1C backtest equivalence | **NONE CLAIMED** — no paper-vs-backtest attribution |
| P2.3.1C missed decision | never backfilled |
| P2.3.1C missed execution | terminal `EXECUTION_MISSED`, expired actively |
| P2.3.1C real runtime | bootstrapped 2026-10-10, opening cash from provider `cash` |
| P2.3.1C real smoke | `RECONCILED`, 0 POST, 0 DELETE |
| P2.3.1C checkpoint | tag `p2-concrete-paper-operations-complete` (`042a7b2`) |
| P2.4 V2 | **ARMED** — `PAPER_SHADOW_SOAK_PROTOCOL_V2` |
| P2.4 V2 counting unit | **ONE ELIGIBLE MARKET SESSION**, never one run |
| P2.4 V2 session double-count | **ZERO TOLERANCE** — new gate |
| P2.4 V2 decision-cycle gate | `successful_strategy_decision_cycles >= 1` |
| P2.4 V2 minimum order count | **NONE** — risk may correctly permit nothing |
| P2.4 V2 calendar | `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1` |
| P2.4 V2 early closes | 2026-11-27 and 2026-12-24 at **13:00 ET** |
| S1.0 16:00 vs session close | **LATENT CONFLICT** — outside the armed window |
| P2.4 V2 | **HALTED 0/20** — `SOAK_V2_SCORER_AND_DRILL_CONTRACT_INCOMPLETE` |
| P2.4R | **SOAK VERIFICATION INFRASTRUCTURE** |
| P2.4R scorer | `PAPER_SHADOW_SOAK_SCORER_V1` — session based, 4 verdicts |
| P2.4R gate registry | `PAPER_SHADOW_SOAK_GATE_REGISTRY_V1` — 24 gates, all executable |
| P2.4R gate bijection | **BOTH DIRECTIONS** — undeclared known check also refused |
| P2.4R drill evidence | `PAPER_OPERATIONS_DRILL_EVIDENCE_V2` — binds protocol, commit, engine, policy |
| P2.4R V1 drills admissible for a new protocol | **NO** — they bind nothing |
| P2.4R pre-arm self-check | `PAPER_SHADOW_SOAK_PREFLIGHT_V1`, no escape hatch |
| P2.4R A/B/C/FAIL reachability | **PROVEN** before arming is permitted |
| P2.4R2 | **GENERIC SOAK CONTRACTS** — gates are data |
| P2.4R2 gate set | validated against the registry at construction, both directions |
| P2.4R2 store | `VersionedSoakStore` — namespace as data, path-validated |
| P2.4R2 activation | `PaperShadowSoakActivation` — version as data |
| P2.4R2 observation schema | **INSUFFICIENT** — 14 safety gates unreadable |
| P2.4R2 V3 armable | **NO** — the preflight refuses until the schema carries the counters |
| P2.4I observability | `PAPER_OPERATIONS_OBSERVABILITY_V1`, fingerprint `0fa85983277222e8…` |
| P2.4I event vocabulary | 12 declared: 11 EMITTED with named production emitters, 1 RESERVED |
| P2.4I request audit | `EXTERNAL_REQUEST_AUDIT_V1` — every mutation audited *before* dispatch |
| P2.4I fill translation | `EXTERNAL_FILL_TRANSLATION_V1` — one definition, shared with the canary |
| P2.4I accounting link | provider execution id → `EXT:<id>` → `EXEC_FILL:EXT:<id>` |
| P2.4I execution journal | operational execution appends `ORDER_CREATED`/`SUBMITTED`/`ACKNOWLEDGED`/`FILLED`/`FILL_APPLIED` |
| P2.4I schedule join | `OperationalSchedule`/`OperationalSlot` protocols — both schedule types checked |
| P2.4R3B evidence contract | `SOAK_GATE_EVIDENCE_CONTRACT_V1`, fingerprint `eb612d02dd3896f8…` |
| P2.4R3B gate registry | `142287b5a71451ed…` — gates carry no evaluator and no observation fields |
| P2.4R3B derivations | `SOAK_GATE_DERIVATION_REGISTRY_V1`, 24 derivations, `02a94e5a2e866aed…` |
| P2.4R3B source schemas | `SOAK_EVIDENCE_SOURCE_SCHEMAS_V1` — 12 described sources |
| P2.4R3B gate scopes | SESSION 16, SOAK 6, DRILL 1, COMPLETION 1 |
| P2.4R3B session evidence | `SESSION_GATE_EVIDENCE_V1` — derived at finalization, no setter API |
| P2.4R3B observation schema | `PAPER_SHADOW_SESSION_OBSERVATION_V3` — binds evidence, holds no safety integer |
| P2.4R3B preflight | passes; all five verdicts proven reachable from real records |
| P2.4R3B V3 soak | **NOT CREATED** — the run-due blocker is independent and unfixed |
| P2.3.1D composition | `PAPER_OPERATIONS_PRODUCTION_COMPOSITION_V1` — one route, `compose_operations` |
| P2.3.1D operator inputs | `OPERATOR_AUTHORED_RUNTIME_INPUTS_V1` — risk policy and symbol mapping, no defaults |
| P2.3.1D request audit | written by the production path, rooted at `<root>/request_audit/` |
| P2.3.1D unaudited mutation | **impossible** — a transport with no audit sink refuses to mutate |
| P2.3.1D declared equity fee | `Decimal(0)`, declared in the composition root, never defaulted |
| P2.3.1D real control state | unchanged: not armed, `KILLED / CONTROL_STATE_UNVERIFIABLE` |
| P2.3.1D remaining blocker | the runtime binding pins whole-shares-only; fractional execution needs a re-bootstrap |
| P2.3.1E instrument mapping | `ALPACA_PAPER_INSTRUMENT_MAPPING_V1`, `4ae99e6120446bb1…` — 1,880/1,896 routable |
| P2.3.1E risk policy | `PAPER_PORTFOLIO_RISK_POLICY_V1_CANDIDATE`, `4043156fc8cbb7ae…` — **NOT AUTHORIZED** |
| P2.3.1E approval surface | **13 of 23** risk fields require owner judgment; 10 derivable |
| P2.3.1E rebind plan | `PAPER_OPERATIONS_RUNTIME_REBIND_PLAN_V1`, `375df0b1fb10cd7f…` — not executed |
| P2.3.1E rebind outcome | `REBIND_REQUIRES_NEW_GENERATIONS` — `account_binding_fingerprint` only |
| P2.3.1E generations | capability-**independent**: `f"alphatrader-paper-{runtime_id}"` |
| P2.3.1F risk policy | `PAPER_PORTFOLIO_RISK_POLICY_V1`, `6804fbb289cf7fb9…` — **AUTHORIZED for EXTERNAL_PAPER** |
| P2.3.1F live authority | **none** — `authorized_for_live` False, structurally |
| P2.3.1F unrepresentable | `max_positions: NO CAP` — named, never substituted |
| P2.3.1F binding contract | `PAPER_OPERATIONS_RUNTIME_BINDING_V2` — additive, supersedes V1 |
| P2.3.1F rebind history | `PAPER_OPERATIONS_RUNTIME_REBIND_CHAIN_V1` — append-only, anchored |
| P2.3.1F lineages | accounting, execution, operations and bootstrap epoch all preserved |
| P2.3.1F real rebind | **not executed** — the owner has not authorised the state transition |
| P2.3.1G engine | `PORTFOLIO_RISK_ENGINE_V1_3` — additive, `max_positions: int \| None`; default still 20 |
| P2.3.1G risk policy | `PAPER_PORTFOLIO_RISK_POLICY_V2`, `9b367ed04a448ea7…` — AUTHORIZED for `EXTERNAL_PAPER`, no unrepresentable field |
| P2.3.1G V1 policy | `6804fbb289cf7fb9…` — unchanged, still bound to V1.2 with `max_positions` named |
| P2.3.1G universe | `ALPHATRADER_PAPER_FRACTIONABLE_UNIVERSE_V1`, `b5e4e946b3716c1d…` — **1,821 of 1,896** |
| P2.3.1G universe rule | `ROUTABLE_AND_PROVIDER_STATED_FRACTIONABLE_V1` — derived from the mapping, never authored |
| P2.3.1G strategy | `ALPHATRADER_COMPOUNDER_MONTHLY_V2`, `a15887f81fa6dca1…` — restriction in strategy authority |
| P2.3.1G V2 grant | `ff008ecad69b7c03…` — `EXTERNAL_PAPER` only, version- and fingerprint-specific |
| P2.3.1G transition | `PAPER_OPERATIONS_STRATEGY_REVISION_V1` — 3 exempt fields, `strategy_id` not among them |
| P2.3.1G real revision | **not executed** — the owner has not authorised the state transition |
| P2.3.1G external calls | 1 read-only `GET /v2/assets`; 0 POST, 0 DELETE, 0 PAPER mutations |
| P2.3.1H verdict | **C — reviewed revision not executable**; 0 real runtime state written |
| P2.3.1H preflight | `RECONCILED`, both ledgers verified, 0 incidents, no pending decision |
| P2.3.1H external calls | 3 read-only GET; 0 POST, 0 DELETE |
| P2.3.1I resolver | `PAPER_RUNTIME_STRATEGY_RESOLVER_V1` — V1 and V2 registered; unknown fails closed |
| P2.3.1I hardcoded V1 | **0** on any binding-driven path; 2 documented non-binding sites remain |
| P2.3.1I binding | `PAPER_OPERATIONS_RUNTIME_BINDING_V3` — additive; binds universe + capability |
| P2.3.1I capability | `PAPER_DEPLOYMENT_EXECUTION_CAPABILITY_V1` — deployment-scoped, never account-wide |
| P2.3.1I account claim | still **false** — 59 whole-share-only instruments preserved in the full mapping |
| P2.3.1I per-instrument check | **added** to `submit_order`; the operational path previously had none |
| P2.3.1I operator artefacts | 4 for V3, each fingerprint-verified against the active binding |
| P2.3.1I transition | `revise_deployment` — V1 → V3 direct; **not executed against the real runtime** |
| P2.3.1I real runtime | still `PAPER_OPERATIONS_RUNTIME_BINDING_V1`, 0 operator files, 0 supersessions |
| P2.3.1I external calls | **0** — every run used a scripted or absent transport |
| P2.3.1H2 verdict | **B — authorization required**; 0 real runtime state written; 3 GET / 0 POST / 0 DELETE |
| P2.3.1I2 contract | `STRATEGY_DEPLOYMENT_AUTHORIZATION_V2` — binds strategy **and** universe |
| P2.3.1I2 grant in force | `2e009948019e6541a26c373940742034300f1034dec6a84662e43ec7616bd8c9` |
| P2.3.1I2 historical grant | `ff008ecad69b7c03…` — byte-identical, V1 contract, not promoted |
| P2.3.1I2 wildcards | **none** — a blank universe cannot be issued and cannot be checked |
| P2.3.1I2 operator artefacts | **5** for V3; the grant is fingerprint-pinned by the binding |
| P2.3.1I2 universe authorities | grant + runtime binding + strategy decision, all three |
| P2.3.1I2 real runtime | untouched — still V1, 0 operator files, 0 supersessions |
| P2.3.1H2 retry verdict | **C — provider mapping drift**; 0 artefacts written, 5 GET / 0 POST / 0 DELETE |
| P2.3.1H2 drift | `COMPANY:4496` (`CCO`) `ROUTABLE → UNMAPPED`; mapping `7254c49c…` ≠ `4ae99e61…` |
| P2.3.1H2 universe impact | membership unchanged at 1,821; fingerprint changes on provenance |
| P2.3.1J identity contract | `EXTERNAL_BROKER_ACCOUNT_IDENTITY_V1` — 4 keys, 0 capability fields |
| P2.3.1J identity digest | `2872641c…` for the real account, identical under either capability |
| P2.3.1J historical binding | `a894a8da…` unchanged, still capability-bearing, still provenance |
| P2.3.1J binding | `PAPER_OPERATIONS_RUNTIME_BINDING_V4` — additive; identity + provenance split |
| P2.3.1J operator artefacts | **6** for V4; account identity is fingerprint-pinned |
| P2.3.1J real runtime | untouched — still V1, 0 operator files, 0 supersessions |
| P2.3.1J mapping refresh | **not performed** — deferred to the refresh phase |
| P2.3.1K review findings | 9 raised, **9 verified**, 8 fixed, 1 partially fixed with the gap named |
| P2.3.1K binding resolution | all 4 operational CLI commands resolve the chain head |
| P2.3.1K risk limits | **13 of 13** reconstructed; writer and reader symmetric |
| P2.3.1K OBSERVE_ONLY | two independent refusals, planner and authority |
| P2.3.1K decision states | `EXECUTION_SUBMITTED` non-terminal; completion means fills applied |
| P2.3.1K unresolved submission | batch halts; the decision cannot re-submit |
| P2.3.1K `remote_state_unknown` | derived from the submission log, no longer a literal |
| P2.3.1K routing map | pinned by `symbol_mapping_fingerprint` on the V4 binding |
| P2.3.1K real runtime | untouched — still V1, 0 operator files, 0 supersessions |
| H2 broker-paper orders | **NOT AUTHORISED** — its own frozen ladder says so |
| Live trading | **NOT IMPLEMENTED, NOT AUTHORIZED** |
| Production risk thresholds | **NOT AUTHORIZED** |
| Production strategy budgets | **NOT AUTHORIZED** |
| Production correlation thresholds | **NOT AUTHORIZED** |
| Broker authority | **PAPER READ/SUBMIT, CERTIFIED — NO LIVE AUTHORITY** |
| Live trading | **NOT AUTHORIZED** |

**A rebind is not a bootstrap (P2.3.1F).** Superseding a runtime binding
preserves the accounting generation, the execution generation, the operations
lineage and the bootstrap epoch; it writes no `OpeningBalanceEvent` and reads no
cash from the venue. A new policy or mapping is never a reason to reset
accounting. `bootstrap_paper_book` and `RuntimeBindingStore.write` keep their
existing refusals — the rebind is a separate operation, not a loosening of
either — and a rebind that would change the account, the strategy, a generation
or the epoch is refused by name.

**A superseded binding stays readable and the chain stays honest (P2.3.1F).**
`runtime/binding.json` is never rewritten. Supersessions are an append-only hash
chain with a head anchor, so the path from the bootstrapped binding to the active
one is reconstructible and a local truncation is detectable. An unverifiable
chain fails closed rather than falling back to the superseded binding, which was
replaced deliberately.

**An account-wide capability needs every instrument (P2.3.1F).**
`BrokerCapabilities.require_quantity` permits a fractional quantity for every
instrument or for none, while fractionability belongs to the instrument. So
account-wide fractional capability is declared only when every routable
instrument in the bound mapping supports it. Claiming it because most do would
permit a fractional order for one that cannot take it.

**An engine default is not a neutral default (P2.3.1F).** Omitting
`max_positions` from a `RiskPolicy` does not fail — it adopts
`EXAMPLE_POLICY_V1`'s 20, which declares itself unauthorised. Every
owner-approved limit is therefore stated explicitly, and a field the engine
cannot express is refused rather than left to inherit.

**A test harness more correct than production hides the defect it should
catch (P2.3.1K).** Every deployment harness resolved the active binding
explicitly and handed it to `compose_operations`; production read the origin
instead. The suite was green for a year's worth of phases with the whole
supersession chain inert. A guard for anything the CLI composes has to drive the
CLI.

**A source scan anchored on a relative path tests nothing (P2.3.1K).** The test
conftest moves each test to a temporary directory, so `Path("src/...")` globs
nothing and the assertion passes vacuously. Three scans were doing that. One of
them, once anchored, immediately failed on a legitimate `round` of a reported
ratio — so a rule asserted as "no arithmetic anywhere" became two precise
assertions instead of one false one.

**An engine default reaches the runtime through the reader, not only the
artefact (P2.3.1K).** P2.3.1F established that omitting a limit silently adopts
`EXAMPLE_POLICY_V1`'s. The authored artefact stated all thirteen and the *reader*
dropped ten, which is the same defect one layer further in. A writer that cannot
produce what the reader requires is how the asymmetry survives review.

**Submitting is not executing (P2.3.1K).** A terminal status on submission drops
a decision out of the pending set with its fills unaccounted for. The
non-terminal state is also what makes halting a batch safe rather than
destructive: break and settle, never raise and leave it re-executable.

**Identity and capability are different authorities (P2.3.1J).** "Is this my
account?" is a fact about the venue; "may this deployment send a fraction?" is a
fact about a frozen universe. While they shared a fingerprint, the only way to
express a capability change was to appear to change accounts — so a correct
deployment read as a wrong account. An identity digest therefore carries provider,
environment and the account fingerprint, and nothing that any deployment can
move.

**A recorded fingerprint is never recomputed to mean something new (P2.3.1J).**
The bootstrap-era account digest included the capabilities declared at the time.
It is carried forward as provenance and nothing is proven against it, because
re-deriving it under today's capabilities would quietly rewrite what the original
evidence said.

**A fingerprint returned by a proof is not interchangeable with the one a grant
was issued against (P2.3.1J).** Overloading `account_binding_fingerprint` with
the identity digest made every operating grant stop matching — the same
conflation one layer out, found because an armed test run went `BLOCKED` with
`PAPER_OPERATIONS_NOT_ARMED`. The proof now returns both under distinct names.

**A source scan anchored on a relative path tests nothing (P2.3.1J).**
`tests/conftest.py` moves every test to a temporary working directory, so
`Path("src/...")` globs an empty directory and the assertion passes vacuously.
Three such scans were doing that; anchored at the repository root, one of them
immediately failed on a legitimate `round` of a reported ratio, which is why the
quantity rule is now two precise assertions rather than one false one.

**A grant must name every input that can change the outcome (P2.3.1I2).** Binding
a strategy's fingerprint is sufficient authority only when its behaviour is a
function of its own rules. V2 of the Compounder ranks a population it is *given*,
so the universe is part of what was approved: the same approved policy over a
different universe can choose a different portfolio, and a grant silent about the
universe would cover that without review. Neither side has a wildcard, and a
universe-binding grant checked without a universe is refused rather than narrowed
to the weaker question.

**An authority that is only checked against itself is decorative (P2.3.1I2).** The
runtime binding records which grant applies; the grant records what an owner
approved. Production loads the grant, pins it to the fingerprint the binding
names, and asks it the question — because verifying the binding against the
binding would prove nothing about the approval.

**The binding names the strategy; production never picks one (P2.3.1I).** A
runtime that constructed an implementation and then asked the binding whether it
agreed has one safe outcome — refusal, and an unusable runtime — and one unsafe
one, V1 deciding under V2's label. Resolution runs the other way, through one
registry, and an unknown id, version or fingerprint fails closed. There is no
latest strategy and no fallback.

**A capability claim is scoped, never widened (P2.3.1I).** The deployment
supports fractional quantities and the account does not; both are true, because
they are statements about different sets. Making the account-wide flag true to
express the deployment's property would have bought a true sentence with a false
one, and would have deleted the reason the 59 whole-share-only instruments are
recorded at all. A capability proof is universal over its universe — one
unverified member makes it unproven — and carries its own scope sentence, so a
serialised proof cannot be mistaken for an account-wide claim.

**An aggregate capability is not a per-order licence (P2.3.1I).** The operational
submission path had no per-instrument fractionability check; only the canary did,
and it read a different source. Both checks now exist and read the instrument's
declared capability, so a tampered aggregate cannot push a fraction at a
whole-share-only instrument, and no path rounds a quantity to make it fit.

**A frozen deployment artefact is never rebuilt at run time (P2.3.1I).** The
universe is authority, not a cache: re-deriving it from the venue would make a
deployment's reach depend on when it ran. A changed provider fact requires a new
artefact and a reviewed binding transition.

**A new engine capability never relabels an old decision (P2.3.1G).** V1.3 is
selected only by the capability that is new to it — a policy carrying an integer
`max_positions` keeps the version it had, correlation control included — and the
engine default stays `20`. A version label is a claim that a decision reproduces
from a named pipeline, so widening a field must not move decisions that the
widening never touched.

**Slice semantics are not a substitute for an explicit branch (P2.3.1G).**
`ranked[:None]` is the whole list and `ranked[None:]` is *also* the whole list,
so a truncation written as a pair of complementary slices keeps everything and
rejects everything at once for an absent cap. Absence gets its own branch.

**A deployment restriction belongs in strategy authority (P2.3.1G).** Narrowing
the universe underneath the strategy — in execution, in order sizing, in
quantity rounding — means the decision record claims a position the account never
held. The strategy must not ask for what cannot be placed, and the record must
say, per company, that the reason was the venue. A research-eligible company
excluded for a venue capability is `DEPLOYMENT_NOT_FRACTIONALLY_ROUTABLE` and
never a research reason.

**A target count is computed after every restriction, never before (P2.3.1G).**
Taking the decile first and trimming afterwards makes the position count depend
on how many unholdable names happened to rank above the line.

**A field added to a persisted decision must round-trip too (P2.3.1I).** The
`deployment_universe_fingerprint` was written into a decision's body and never
read back, so every deployment-restricted decision recomputed to a different
digest and was rejected as `DECISION_TAMPERED` — which is to say no V2 decision
could ever have been executed. Tenth instance of the family. The guard is a test
that decides, reloads and executes through the production path.

**A field added to a chained record must round-trip (P2.3.1G).** The binding
`transition` field was added to the write path and not the read path, so a
reloaded record digested to a different body and the supersession chain stopped
verifying. The guard is a test that reloads from disk and re-verifies the chain,
not an assertion on the object still in memory.

**Deployment evidence and deployment judgment are different artefacts
(P2.3.1E).** An instrument mapping is read from the internal identity record and
the venue's own metadata, so it can be built and fingerprinted without anyone's
approval. A risk policy states how much of a loss is acceptable, so it cannot be
built at all without an owner. Keeping them in one artefact is how a composition
root that needs *a* policy comes to accept any policy.

**A ticker is routing metadata and never identity (P2.3.1E).** The durable
identity is `("COMPANY", companies.id)`. Two identities claiming one symbol are
both refused rather than merged, an unmapped identity has no venue symbol at all,
and there is no fallback to the internal symbol — routing on a symbol the venue
did not confirm is how an order reaches the wrong instrument.

**An unstated venue capability is not a permitted one (P2.3.1E).**
Fractionability comes from provider metadata only. A missing value is
`FRACTIONABILITY_UNKNOWN` and not routable; it is never inferred from the fact
that the strategy produces fractional quantities. A whole-share-only instrument
*is* routable, and a fractional order for it is refused later by the certified
adapter — the mapping layer never reshapes a quantity.

**There is one production route to an external mutation (P2.3.1D).**
`compose_operations` is the only place that builds a submission authority, and
the only object it hands a transport to is the certified adapter. The CLI
constructs no planner, adapter or coordinator for the operational path, and a
test reads the `run-due` command body to keep it that way. A second route would
be a second set of gates to forget.

**A mutation that cannot be audited is not sent (P2.3.1D).** The audit record is
written before dispatch, and a transport with no audit sink refuses to mutate at
all. There is no `--no-audit`, no `--skip-audit`, and no configuration that
makes auditing optional; if the sink cannot be opened, mutation capability fails
closed. Reads proceed, because a read changes nothing.

**A composition root may not author an operator's decisions (P2.3.1D).** Risk
limits and the tradeable symbol mapping are read from artefacts under the
operations root and refused when absent. No default is shipped for either: a
default limit is an unauthorised limit that looks approved, and a default
mapping decides which securities the system may buy.

**A safety number is derived, never supplied (P2.4R3B).** There is no API that
lets a caller set how many times the kill switch was bypassed. `SessionGateEvidence`
has one constructor path — `derive_session_evidence`, reading that session's own
immutable records — and the gate registry carries no evaluator for a caller to
hand a value to.

**Missing evidence is not zero, and the gate's direction is the only thing that
changes that.** For an `AT_MOST` safety gate, an absent or unverified source
yields `EVIDENCE_MISSING` and a C-class verdict; `DerivedMetric.value` is `None`
and `require_value()` raises `SOAK_GATE_EVIDENCE_MISSING`. For an `AT_LEAST`
promotion gate, absence is the observation that nothing has accumulated yet,
which is what B means. Collapsing the two in either direction is the P2.4R3 halt.

**A hash-chained source that does not verify yields no records.** The operations
journal and the execution journal are read through `SourceRead`, which reports
`verified=False` and an empty record set rather than handing over contents a
rewritten chain could use to certify itself.

**Observability is not authority (P2.4I).** A sensor records what an authority
decided. It may not select a security, change a weight, change a risk decision,
change a quantity, create an order, repair accounting, retry a broker mutation,
cancel an unknown order, or authorise live trading.
`test_no_sensor_module_can_reach_a_venue` asserts the observability module
contains none of the forms that could.

There is exactly one place where recording changes behaviour, and it is
deliberate: **a mutation that cannot be audited is not sent.** The request audit
writes its attempt record before dispatch, and a failure to write raises
`EXTERNAL_REQUEST_AUDIT_FAILED` with zero network calls made. Reads are
asymmetric and proceed — a read changes nothing, and failing reconciliation
closed over a disk error would block operations for no safety gain.

**The H2 branch is semantically frozen.** Its arm binds `code_commit` to
`703cf847e550c21bf133d307281183ba3c9d8f24`, so a further commit on that branch
would break the binding and the December capture would refuse with `COMMIT_DRIFT`.
P1 therefore develops on its own branch and requires no edit to the armed one;
`h2-prospective-capture-v2-armed` is the immutable local checkpoint.

### Authority is layered, and the layers are permanent

| Layer | Authority | May not |
| --- | --- | --- |
| Strategy | signal: what is worth holding | size a position, or reach execution |
| Portfolio engine | allocation: what would express the signal | overrule a limit |
| Risk engine | veto and resize: what is permitted | be bypassed by a strategy |
| Execution engine *(later)* | order planning | choose what to hold |
| Broker adapter *(later)* | external action | decide anything |

A strategy may request; it may not insist. `portfolio_risk.evaluate` is the only
path from intents to targets, and no function in the package accepts a force,
bypass or override argument — asserted by a test walking every signature, because
the rule is worth exactly what it is worth on the day someone wants it not to hold.
Only the future broker adapter will hold credentials or submit an order; every
layer above it is structurally incapable of reaching one.

### P2.1 — what execution costs, and what DAY actually means

`EXECUTION_ENGINE_V1_1` adds friction to P2.0's lifecycle and corrects one thing
P2.0 got wrong. V1 remains frozen and reproducible; V1.1 is selected by supplying
a policy, a calendar and session snapshots.

**The friction is declared, never calibrated.** Slippage, participation and the
session horizon are inputs on a fingerprinted `PaperExecutionPolicy`, and nothing
in the package reads a return, a price history or a P&L figure to choose one. That
restraint is the point: a cost model fitted to make a backtest match an observed
result becomes a free parameter of the strategy, and the strategy's apparent edge
then partly comes from the assumption chosen to flatter it. Every example value is
`NOT_PRODUCTION_AUTHORIZED`.

**Spread and slippage are strictly adverse.** A buy crosses to the ask and is
worsened from there; a sell crosses to the bid and is worsened from there. A
negative slippage is refused by name — a model that could improve a fill is a
model that can manufacture edge. A crossed quote is `INVALID_PAPER_QUOTE` rather
than normalised, and a missing quote side is `PAPER_QUOTE_REQUIRED` with **no
fallback to a sizing price, close or last trade**: substituting one price for a
quote silently removes the spread cost this model exists to charge.

**Participation is global to `(identity, session)` and derived from durable
fills.** The ceiling is `observed_share_volume * participation`, in *shares* — not
P1's average dollar volume, which would misprice it by a factor of the price —
and it is shared across every child touching that security that session rather
than granted per order. Consumption is read back out of the journal keyed by fill
id, so a replayed fill consumes capacity once; a counter would double-consume on
every retry, and retries are the normal consequence of a crash.

**DAY now means DAY.** P2.0 let a DAY order live indefinitely, which was simply
wrong. A session close with quantity outstanding now produces `EXPIRED`,
terminally, kept distinct from `CANCELLED` because a cancellation is a decision
and an expiry is a lifetime ending — conflating them would make an unattended
rollover indistinguishable from an operator pulling an order.

**Residual rolls as new child orders, never by reviving an expired one.** Each
child's id is a digest over the plan, the security, the session, the generation
and the authorised residual, which makes creation idempotent across a crash and a
fabricated child impossible to pass. Children are authorised by *derivation*
rather than list membership, because a plan cannot enumerate children whose count
depends on fills that have not happened. Residual comes from admitted fills, not
submitted quantity — a child sent for 400 that filled 250 leaves 750 of a 1,000
parent, not 600. The next session comes from an explicit `ExecutionCalendar`:
Friday rolls to Monday and a pre-holiday residual to the day after, and `date + 1`
would have placed a child on a day the market was shut.

**The horizon is finite.** An exhausted session budget leaves the plan
`PARTIALLY_COMPLETED`, which is a real outcome. Unbounded rollover would keep
trading against a portfolio decision made arbitrarily long ago.

**Cost is decomposed exactly and posted to nothing.** `shortfall == spread +
slippage` is enforced on every report, not asserted in prose. The book already
received the actual fill price and the actual fee, so the cost is *already* inside
cash, cost basis and realised P&L — posting a spread or slippage expense
alongside would charge it twice and make NAV wrong by exactly the amount being
reported. The reports explain the prices the book holds; they do not adjust them.

**One timing semantic.** A snapshot is a completed session whose execution
opportunity is its own `as_of`; bid, ask, volume and fill all belong to that
instant and no fill is backdated inside the session. Using a whole session's
volume while dating the fill earlier would spend information the fill could not
have had — the same leakage the research layer exists to prevent.

Two structural problems surfaced while building this. The V1 manifest began
reporting V1.1's lifecycle and codes, so the manifest and the transition table are
now versioned and each reports what *that* engine can actually do — a V1 order
genuinely cannot expire. And `require_authorizes` could not see a child order at
all, because children are derived rather than listed; `require_authorizes_child`
recomputes the deterministic id, which is a stronger check than membership would
have been.

**Still not modelled**, and stated in the manifest: market impact, latency, queue
position, hidden liquidity, venue routing, auction behaviour and intraday price
paths. Impact in particular is a function of order size against liquidity, and a
flat declared haircut is not an approximation of it.

### P2.2 — a real venue, and why none of it can trade live

`EXECUTION_ENGINE_V1_2` adds the first code in this project that can cause
something to happen outside the process. Every decision in it is shaped around
containing that, and six are worth recording because the permissive alternative
is in each case one line long.

**Live trading is refused by construction, not by configuration.**
`BrokerEnvironment` can name `LIVE` because refusing something requires being
able to say it, and `is_authorized` is false for it everywhere; `refuse_live`
runs when a binding is built, when an adapter is constructed and when an order is
submitted. There is no `USE_LIVE`, no `--live`, no `mode=live` and no
`fallback_to_live`. Three independent checks must agree — the requested
environment is `PAPER`, the host is on the paper allow-list, the credential id
carries a paper prefix — and an **unrecognised** host or prefix is refused rather
than assumed safe, because the cost of guessing wrong is asymmetric: too strict
stops a run, too lenient places a real order. Only the key *id* is ever
inspected; nothing is logged.

**Configuration is not proof.** A proof from configuration alone is `is_proven`;
it becomes `is_fully_certified` only when the account answers a read-only
request. The two are different claims about different things and are kept apart,
which is what lets a preflight honestly report that it has not yet called.

**An order submission is never retried.** A `POST` that times out may have
created an order, so the fix is not resending but naming: the client order id is
*derived* from the local order id
(`DERIVED_CLIENT_ORDER_ID_SHA256_V1`, no UUID and no clock), the intent is
written durably **before** the request, exactly one mutating request is made, and
an ambiguous answer is resolved by *asking* the venue about that name. The id
deliberately does not depend on the account binding — a binding fingerprint moves
when a capability declaration changes, and an id that moved with it would let the
same order be sent again under a new name after a configuration edit.

**An unknown stays unknown.** `REMOTE_STATE_UNKNOWN` is never downgraded to
`NOT_SUBMITTED` for tidiness; the intent stays unresolved on disk, preflight
withholds readiness while one exists, and a person settles it. Planning new
orders while an unresolved intent exists would size them against a book that may
be missing a position.

**A stale display ticker is never a routing fallback.** Identity-to-symbol is an
explicit declared mapping, fingerprinted into the manifest. `SecurityIdentity.symbol`
holds whatever the ticker was when that row was loaded, and a ticker is reassigned
when a company delists — so routing on it would eventually send a real order for
company A to whatever company now answers to A's old ticker. An unmapped identity
is `BROKER_SYMBOL_MAPPING_UNRESOLVED` even when its display ticker is a symbol
this run *did* map. Two identities sharing a venue symbol is refused in both
directions. The provider status map is closed the same way: an unknown status is
`BROKER_STATUS_UNMAPPED`, never defaulted, because a default branch would report
working orders as dead the day the provider adds a status.

**A reconciliation break is reported across three records and repaired in none.**
Journal, accounting book and venue are compared, because two records cannot
localise a disagreement. `BLOCKING` stops execution, `WARNING` does not threaten
the next decision, `INFO` records an expected difference. There is no function
that adopts the venue's figure and a test asserts its absence — adopting one
would not resolve the break but destroy the evidence of it, and if the broker
were the record in error it would write a false position into an append-only
ledger that carries it forever. The cash tolerance defaults to exactly zero;
widening it is a decision somebody records.

**One venue per session, with no fallback.** `ExecutionVenue` has exactly two
members and no `AUTO`. A run that fell back to the simulator when its venue was
unreachable would leave a journal where some fills were simulated and some real
with nothing saying which, and every figure over it would be a blend of two
incompatible things. A local session may not even hold a credentialed binding.

**What P2.2 does not establish.** It ships no HTTP transport: `BrokerTransport`
is the seam, the whole adapter is exercised against an injected fake, and
nothing here has spoken to a real venue. The paper endpoint is therefore
**implemented but not certified**. Separately, an external run is **not
reproducible** — its fills came from a venue at a moment that will not recur —
and the V1.2 manifest states that rather than implying otherwise. A provider's
paper engine is also the provider's model of itself: it may fill more readily
than its live engine would, it is not bound by this project's participation
ceiling, and a paper fill is evidence the plumbing works, not that the trade was
achievable.

**No account funding, transfer, close-all or liquidate call exists.** A one-call
flatten is unrecoverable when invoked by accident, and the ordinary path already
does it with every check applied. No credential, authorization header, token or
cookie is persisted or logged, and a report is scanned for anything shaped like a
secret on the way out.

### P2.2C — the transport, and three things the real API taught us

`ALPACA_PAPER_HTTPS_TRANSPORT_V1` is the first code here that opens a socket to
a broker. The engine version does **not** move: a concrete implementation of an
abstract seam changes no figure, and bumping it would invalidate artefacts to
record that nothing happened.

**The host lock lives in the constructor.** `approved_paper_origin` runs before
a credential is attached and before any socket exists, so a misconfigured
transport fails at build time rather than at submit time, and cannot be
re-pointed afterwards. It refuses a live or brokerage host by name, and refuses
as *not provably paper* a non-HTTPS scheme, userinfo in the URL, an explicit
non-443 port, an IP literal, `localhost`, any unknown host, and a request path
given as an absolute URL.

**`trust_env=False` is the least obvious line in the module.** With httpx's
default, `HTTPS_PROXY` or `ALL_PROXY` would route every request — order
submissions included — through whatever host that variable named, while the URL
still read `paper-api.alpaca.markets`. A host lock an environment variable can
tunnel out of is not a host lock.

**Two refusals happen before any I/O.** A payload JSON cannot represent (a
`Decimal`, a NaN) and an absolute-URL path both raise rather than classify,
because the request provably did not arrive. The first version of this module
had the encode inside the try block, which turned a local serialisation bug into
a *network ambiguity* — and an ambiguity strands a submission intent and blocks
the next run. Encoding above the try is the whole fix.

**Nothing classifies to a definite failure.** Every transport-level error maps to
an outcome whose `is_ambiguous` is true, so a timeout on a `POST` stays unknown
rather than becoming failed. Failure details name the exception's class, never
its message, which can carry the full request URL.

**Evidence excludes the request.** Each reply carries the provider's
`X-Request-ID` where present, an allow-list of safe response headers, and a
fingerprint over status, those headers and the normalised body. Request headers
are excluded by construction: the request carried the credential, and a digest
over it would be a credential derivative in an audit record forever.

Then the part worth recording most. **Contact with the documented API exposed
three defects in the P2.2 adapter**, none of which the fake-transport suite could
have found, because a fake answers whatever it is told to:

| Defect | Reality | Consequence |
| --- | --- | --- |
| `read_fills` sends `client_order_id` to `/v2/account/activities/FILL` | the documented filter is `order_id`, the provider UUID | the parameter is ignored; the read returns the account's other fills and stamps each with this order's client id. Defeats per-order exactly-once ingestion. **Blocks certification.** |
| `cancel_order` builds `DELETE /v2/orders/{client_order_id}` | the path parameter is the provider UUID | a cancel would 404. Fails closed, and cleanup uses a compensating order rather than a cancel, so it is off the certification path. |
| `PROVIDER_CONFIRMS_PAPER` checks `is_paper` | `GET /v2/account` has no such field; paper and live differ only by host | the gate passes by absence. Substantively sound — paper-ness rests on host lock, auth success and account match — but the name overstates the evidence. |

They are **recorded, not fixed.** Each needs a contract change, and bundling one
into a transport-certification commit would make the diff unreviewable as either
thing. The lesson is the one worth keeping: a fake transport proves the shape of
a protocol and says nothing about whether the protocol matches the provider.

### P2.3 — the control plane, which is almost entirely refusal

P2.2 proved one authorised external paper execution can be made safe. P2.3 is
what makes running it again, unattended, also safe — and the striking thing
about the package is how little of it does anything. Most of it declines.

**It gains no authority, structurally.** `PaperOperationsCoordinator` takes
planning and submission as an injected callable. It cannot invent a target, an
order, a fill, a position, a cash balance or a risk approval because it has no
code that could build one. That is a stronger guarantee than a convention, and
it is why the coordinator can be trusted to sit beside execution and accounting
without becoming a second authority over either.

**The default is no, and corruption is not permission.** A fresh install is
`NOT_ARMED`. A missing kill-switch file is `KILLED`; so is an unparseable one, a
tampered one, and one naming a state this build does not recognise. The
inversion is the whole design: any other default lets a disk error grant the
right to trade. Control-state writes are read back and compared before being
trusted, because for a kill switch "I wrote it" and "it is there" are different
claims and only the second survives a power loss.

**Arming permits a coordinator, never an order.** This distinction is the one
most tempting to lose, because an operations grant is the broadest permission in
the system. If arming could authorise an order then one operator action would
stand between a scheduled process and an arbitrary trade. Instead every order
still needs portfolio → risk → `ExecutionPlan` → `Order`, unchanged. A grant
names one account fingerprint — a wildcard would keep authorising after a
credential was repointed, exactly when it must stop — and `expires_at` has no
invented default, because a grant that silently expired would strand the
scheduler and one that never expires outlives its reason.

**A kill stops activity; it does not trade.** It blocks submissions and cancels
open orders it can *prove* it placed. It never liquidates a position: a filled
position is an accounting fact an authorised decision created, and only another
authorised decision may unwind it. A kill that flattened the book would be the
largest unreviewed trade the system ever made, at the exact moment something is
already known to be wrong. It never touches an order it cannot prove it owns —
that is somebody else's. And the state is written *before* the venue is
contacted, so a provider outage cannot stop the system becoming killed.

An owned order whose fate cannot be established yields
`KILLED_WITH_UNRESOLVED_REMOTE_ORDER`, strictly worse than `KILLED` and never
collapsed into it — there may be a working order nobody is tracking. Leaving a
kill requires a clean reconciliation, no open blocking incident and no
unresolved owned order; `RunState.KILLED` has no outgoing edge, so a restart is
not a recovery.

**Permission is not cached.** The kill switch is re-read before every single
order, not once per run, and the gate counts its own checks so a test can assert
it ran per submission. An operator who kills mid-run must not have to wait for
the run to finish.

**A run is identified, not generated.** The run id is a digest of the slot's
semantic inputs and carries no clock, so invoking the scheduler twice for one
slot recovers the first run instead of starting a competitor — a UUID would make
every invocation a new run, which is the easiest way to turn one scheduled
decision into two orders. A durable lease admits one mutation-capable run per
account, and a stale lease is never taken on age: a stale lease and a crashed run
are the same observation from outside, and the crashed run may already have
submitted.

**Nothing is substituted for missing truth.** A stale input blocks rather than
being traded on. A missing one blocks rather than being guessed or carried over
from the last run. An unreachable venue blocks rather than falling back to the
local deterministic broker — the venue is bound for the run. A missed slot is
recorded and never run late, because an order planned against yesterday's
prices is a new unreviewed decision wearing an old authorisation. A
reconciliation break blocks and is never repaired. A `REMOTE_STATE_UNKNOWN`
blocks the whole account rather than being isolated so other names keep trading.

**There is no `DEGRADED` path to a mutation.** Only `HEALTHY` permits a
submission. Every "degraded but probably fine" exception anyone has written is
the one that later turned out to have been the problem. A required check that
did not *run* fails the report rather than being assumed passed: a check that
never ran has established nothing.

**Severity is behaviour, not tone.** `CRITICAL_AUTO_KILL_REASONS` is frozen and
short — account mismatch, paper environment unproven, live trading not
authorised, ledger or journal integrity failure, duplicate accounting fill,
unverifiable control state. Each means the system has lost track of what is
true. Ordinary trouble blocks instead, because escalating routine problems to a
state needing operator recovery trains an operator to clear kills without
reading them. An unclassified code defaults to `BLOCKING`: the safe reading of
"I do not know what this is" is "do not trade".

The journal uses the same chain-plus-mandatory-anchor pattern as the execution
journal and the accounting ledger, with the same honest limit stated in its own
`verify()` output: **a coordinated local rollback of the journal and its anchor
together is undetectable from local files alone.**

### P2.2E — the canary, and three more things only a real venue could say

One authorised order, out and back. What it certifies is deliberately not that
HTTP works: it is that the authority chain holds. The order originated from an
accounting-V2 book, through a plan bound to that book's state, to the submission
protocol, to the transport. The canary has no path that calls the transport to
trade, because a canary that did would prove connectivity and nothing about what
keeps an unauthorised order from existing.

**The activities feed lags the order status.** The venue reported the order
`filled` about twenty milliseconds after submission and the matching FILL
activity was not yet queryable. The first run therefore read one empty
activities page and reported `ENTRY_NOT_FILLED` — while the venue had in fact
bought 0.1 F. The position was real and had to be closed. Executions are now
polled in their own bounded loop, and an exhausted window is *reported* rather
than concluded from, because "I did not see a fill" and "there was no fill" are
different facts and only one of them is safe to act on.

**A deterministic client order id makes a canary non-repeatable, and every layer
was right about it.** The second run derived the same venue-facing id; the venue
refused the duplicate; the lookup returned the first run's filled order; and
accounting refused that fill with `EVENT_TIME_REGRESSION` because it took effect
before the new book opened. Three independent refusals, all correct, and
together they say the plan id was wrong rather than that any of them was. The
fix is a run-scoped plan id derived from the run's own moment — stable *within* a
run, so a retry after a crash still derives the same client order id and stays
idempotent, and different between runs. Not a random id: randomness would have
bought repeatability by giving up the crash-safety the derivation exists for.

**Fractionability belongs to the instrument, not the venue.** The binding's
capability default is whole shares, which is right for a venue and necessarily
wrong for one side or the other of any particular asset. The canary asks the
venue whether the symbol is fractionable and declares the capability from that
answer, recording the asset-read fingerprint it relied on. A refusal to trade a
fraction of a non-fractionable asset remains, and nothing is silently rounded.

Two differences are declared rather than absorbed. The fee is a schedule value —
zero for a US equity at this venue — and the execution still records
`fee_is_known=False`, because the venue stated none; the declaration and the
observation stay distinguishable. And a one-cent cash tolerance is declared with
its reason: the venue rounds cash to whole cents, so 0.1 share at 12.062 is
exactly 1.2062 of proceeds reported as 1.21, and the 0.0038 is rounding rather
than a missing trade. The global default remains exactly zero, because a default
tolerance is how a drift becomes invisible.

What the certification does not establish is worth keeping in view. It is one
observation: this code, this provider, one moment. An external run is not
reproducible, and the artefact says so. And a provider's paper engine is the
provider's model of itself — it may fill more readily than its live engine
would, it is not bound by this project's participation ceiling, and its queue
behaviour is unobservable from here. A paper fill is evidence the plumbing
works, not evidence the trade was achievable.

### P2.2D — what a fake transport cannot tell you

Four defects, all of which passed 211 fake-transport tests. That is the lesson
worth keeping from this phase: a fake answers whatever it is told to, so it
confirms that a protocol has the shape the code expects and says nothing about
whether that shape matches the provider. Three were found by reading Alpaca's
documentation; the fourth by running the preflight once against a real account.

**`read_fills` filtered on a parameter the endpoint does not have.** It sent
`client_order_id` to `/v2/account/activities/FILL`, where the documented filter
is `order_id`. An unrecognised query parameter is ignored rather than rejected,
so the read returned the account's FILL activities broadly *while looking
successful*, and each row was stamped with the requested order's client id. On
an account with prior activity that posts unrelated trades into the book.

The repair is not a parameter swap. There is no fallback to the client id —
`REMOTE_PROVIDER_ORDER_ID_REQUIRED`, because the failure mode of a silently
ignored filter cannot be seen in the reply. The provider id comes from the
durable submission resolution, so it survives a restart. And since an ignored
filter is undetectable from the response, every row is now checked against the
order it was requested for: another order's execution, one naming no order, or
one in an unmapped symbol is `REMOTE_FILL_ORDER_MISMATCH` and is refused rather
than attributed. A row that does not positively declare itself a fill is
skipped, so a dividend or a fee on a mixed page cannot become an execution.

**`cancel_order` used the wrong identifier and believed the status code.** The
path parameter is the provider UUID, not the client id, so a cancel would have
404'd; no durable intent was written, so a crash during the request left nothing
naming the order; and a `204` was treated as terminal, which it is not — a
cancellation can be accepted and still lose a race to a fill. It now mirrors
submission exactly: durable intent, one `DELETE`, then the outcome established
by *reading the order back*. `REMOTE_STILL_OPEN` and `REMOTE_STATE_UNKNOWN` are
both possible and neither is a cancellation; only the first permits a further
deliberate attempt, because only it rests on proven state.

**`PROVIDER_CONFIRMS_PAPER` could not fail.** It checked `is_paper is False`,
and the real account object has no such field — paper and live differ only by
host. The gate passed by absence, reporting attestation nobody had gathered. A
gate that cannot fail is worse than no gate: it occupies the place where a check
should be, and reads in a report as though something was verified. It is now
backed by a proof that can only be constructed from a successful authenticated
response from the approved origin that matched this account binding. There is no
constructor taking configuration, and a response from a live origin raises
rather than proving anything.

**The preflight read each endpoint twice** — once to fingerprint, once for the
values — so the artefact's digests described responses it had not reported.
Neither read was wrong and the artefact was still worthless as evidence.
`ExternalReadEvidence[T]` now pairs a normalised value with the fingerprint of
the same response, and against the real account the run makes three requests
where it made six.

**And the counts were mislabelled.** `status=all` was reported as "orders at
venue": 50 rows of mostly-terminal history presented as live state. Working
orders and history are now separate queries and separate concepts, and
reconciliation cares about working orders — a terminal order from an earlier
session is history, not a break.

None of this moved `EXECUTION_ENGINE_V1_2`. These were implementation defects in
how the adapter talks to one provider, not changes to what a fill or an order
means. `V1_ERROR_CODES` stays at 40 and `V1_1_ERROR_CODES` at 50, so the frozen
P2.0 and P2.1 manifests do not move; the two new codes join the V1.2 set, which
no artefact had yet been produced under.

### P2.0 — an authorised target becomes a fill, and nothing else does

`EXECUTION_ENGINE_V1` is the first layer whose output could, once a real broker
adapter exists, move money. It therefore starts from two separate claims, both
load-bearing.

**An order is not a position.** Creating, submitting or acknowledging one changes
no holding, no cash and no NAV. Only an admitted accounting `FillEvent` changes
the book, and the paper broker holds no cash, positions or P&L of its own —
buying power *is* accounting's cash. A simulated broker with its own balances
would be two books that agree until they do not.

**A target is not an order.** An `ApprovedPortfolio` and an `ExecutionIntent` are
inert. Orders exist only inside an `ExecutionPlan`, which binds the targets, the
intents, the sizing snapshot, the valued snapshot and the book. There is no
`force`, no `unsafe_submit` and no arbitrary-order path, asserted by a test over
the broker's own signatures.

**`PORTFOLIO_ACCOUNTING_V2` is demanded, never inherited.** P1.4 left V1 as the
accounting default so existing ledgers kept their meaning; accepting that default
here would open new execution books under the pooled-basis convention P1.4 exists
to replace, and nobody would notice until two strategies entered one security at
different prices.

**The frozen baseline** is `MARKET`, `DAY`, long-only, positive `Decimal`
quantities to eight places. Anything else is refused by name rather than
approximated. `SELLS_BEFORE_BUYS_V1` sequences exits and reductions ahead of
entries, because a no-margin book cannot fund purchases until sales release cash;
within a group, durable identity decides. No strategy is prioritised.

**The sizing price is not a fill price.** Quantity is `|notional delta| / sizing
price` from an explicit snapshot; what the order fills at comes from the venue. A
market order with no execution price is `PAPER_EXECUTION_PRICE_MISSING` — the
sizing price is never substituted, because that fallback would make every
rebalance execute at exactly its planned level and the simulation could never
show a cost.

**The handoff is two facts, not one.** A fill is durable execution evidence
before the book is touched, and the handoff is confirmed only after the book is
durable. A crash between them leaves the fill `PENDING`, and recovery admits it
under an accounting event id *derived* from the fill id — so a second admission
is a no-op rather than a second trade. Crash recovery was verified in both
directions: fill-durable-without-accounting, and accounting-applied-without-
confirmation.

Two defects were found by building that path. The broker was appending to the
journal *and* the store was committing the same event, so every event looked like
a retry and the anchor never advanced past 1 — the broker is now a pure event
producer and durability belongs entirely to the store. And the plan digested each
order's authorisation fingerprint, which is the plan's own digest, making the two
mutually recursive; order *content* and the back-reference to the plan are now
separate.

**Insufficient cash is never overridden.** If fill prices move against a buy,
accounting refuses and execution fails closed. No overdraft, no fabricated cash,
no automatic resize — resizing would mean trading a quantity the risk engine
never approved.

**The journal applies P1.4's lessons from the start**: append-only, hash-chained,
with a mandatory head anchor written on every committed event rather than when
somebody remembers, and admissibility decided before any durable write. Order
state is derived by replay, never stored.

**Not guaranteed, and stated as such.** A journal and its local anchor rolled
back together validate cleanly; local files cannot establish that they are the
latest state of themselves. And the engine models no execution cost at all — no
spread, slippage, impact, participation or latency — so a strategy run through it
will look better than it would trade. Both appear in the manifest, because a
simulated return that does not disclose its cost assumptions invites being read
as a forecast.

**Live trading is NOT AUTHORIZED.** No live broker adapter, no external paper
brokerage, no credential anywhere in the package.

### P1.4 — exact per-strategy basis, and a ledger that knows how long it is

P1.3 closed with two stated limitations. P1.4 closes both, and states plainly what
is still not guaranteed.

**Strategy cost accounting: per-attribution weighted average.**
`PORTFOLIO_ACCOUNTING_V2` keeps one weighted-average pool per
`(identity, owner)` rather than one per security. It is a *major* version because
the change is not confined to attribution: for `A buys 1 @ 10, B buys 1 @ 20,
A sells 1 @ 30`, V1 reports global realised 15 and remaining basis 15 where the
truth is 20 and 20. The portfolio's own figures move, so V1 cannot be reproduced
from V2's rules and the additive `V1_1`/`V1_2` pattern does not apply.

V1 stays the default. A ledger or request declaring no version replays as V1, so
books written before P1.4 keep their meaning without a field they could not have
known to write; V2 is selected explicitly per ledger generation. The P1.3 goldens
reproduce byte for byte, which required scoping the V2 state fields and freezing
the V1 manifest's error-code list to the codes the V1 engine can actually raise —
a V1 manifest claiming a vocabulary its engine does not have would be false, and
would move a frozen fingerprint every time a later phase added a code.

**The pools are the single authority.** Global quantity, cost basis, realised
P&L, market value and unrealised P&L are all derived by summing the pools, never
maintained beside them. Four new identities are enforced exactly on every
valuation, and `INSUFFICIENT_ATTRIBUTED_POSITION` refuses a sale beyond one
owner's pool even when the security's global quantity is sufficient.

Two subtleties were resolved in favour of exactness. A pool's unrealised P&L is
`market value − total_cost_basis`, not `quantity × (mark − average_cost)`:
`average_cost` is derived at eight places while the basis is authoritative, so
the second form leaves a quantisation residue that accumulates across pools and
would surface as a false P&L decomposition failure. For the same reason global
market value is summed from the pools rather than computed as `quantity × mark`.

A pool that reaches zero keeps its realised P&L and its owner's name, closing the
second P1.3 limitation. It is never relabelled `UNATTRIBUTED_EXISTING`.

**Migration is `REPLAY_MIGRATION_FROM_EVENTS` or a refusal.** Fills carry price
and attribution, so replaying a complete V1 ledger from genesis reconstructs each
owner's pool deterministically. Migrating from a V1 *snapshot* is refused with
`ATTRIBUTION_BASIS_NOT_RECONSTRUCTABLE`: a V1 state holds one basis per security
and the owners' entry prices were destroyed at the first co-owned buy. An
incomplete or unverifiable history is refused the same way. There is no automatic
migration and the V1 ledger is never mutated.

**Ledger completeness: a mandatory local head anchor.** A hash chain proves its
records are consistent and cannot prove there were no more of them; P1.3's answer
was a checkpoint, which depended on somebody remembering to write one. The anchor
(`PORTFOLIO_LEDGER_HEAD_ANCHOR_V1`) is written on every committed event and binds
the generation, sequence, ledger head, state fingerprint and engine version.
`verify()` now reports chain integrity and tail completeness separately, because
a store written before anchors existed has the first and not the second.

Two defects were found by building the commit path and fixed structurally. A
semantically-invalid event was being written to disk *before* the state machine
refused it, which would have left a ledger that could never be replayed again —
admissibility is now decided before anything durable is written. And the state
fingerprint included the display symbol, which the ledger deliberately does not
persist, so an anchor could never match the same ledger read back from disk; the
digest now covers accounting content only.

**Coordinated local rollback detection: NOT GUARANTEED WITHOUT AN EXTERNAL TRUST
ANCHOR.** A ledger and its local anchor rolled back together to a mutually
consistent earlier state validate cleanly. Local files cannot establish that they
are the latest state of themselves. There is a test asserting this honestly
rather than one claiming otherwise. `ExternalAnchorSink` is the seam for a future
independent anchor — a protocol and an in-memory implementation, with no network
capability anywhere in the accounting package.

**Tax accounting: NOT IMPLEMENTED.** No FIFO, LIFO, specific-lot identification,
holding periods or wash-sale rules, asserted by a test over every class and
function name in the package.

**Broker authority: NONE.** Unchanged.

### P1.3 — what is actually owned, as distinct from what was authorised

`PORTFOLIO_ACCOUNTING_V1` adds the layer the risk engine could not provide: a
record of holdings. P1.0–P1.2 decide what a portfolio *should* contain, and none
of that is evidence that anything was bought. A target and a holding are now
separate objects with separate truth conditions.

**State is derived, never set.** A `PortfolioState` comes from replaying an
append-only ledger and from nowhere else — no setter, no constructor from a broker
statement, no patch. The hash chain (`PORTFOLIO_LEDGER_HASH_CHAIN_V1`) makes
tamper, deletion, reordering and insertion detectable from the records alone.
Truncation is the documented exception: a ledger with its tail removed is a valid
shorter chain, so checkpoints record a head hash and a count and
`CHECKPOINT_UNVERIFIABLE` catches it.

**Four identities are checked on every valuation**, exactly rather than within a
tolerance, because every figure entering them was quantised by one `Decimal`
policy:

```
cash  = opening + deposits - withdrawals - purchases + sales - fees + dividends
NAV   = cash + market value of holdings
P&L   = realised + unrealised + income - fees
NAV - inception NAV at cost = P&L + net external flows - unpriced cost basis
```

The last one is the strongest check in the package: it compares the P&L story
against the balance sheet rather than against itself. It found a real defect
during construction — realised P&L had been recorded net of fees, so a commission
paid on a *purchase* left cash and entered no P&L component at all, and a
portfolio that had only ever bought reported a NAV change wrong by exactly its
fees. Fees are now their own term and `realised` is gross of them, so a purchase
commission is charged exactly as a sale commission is.

**Refusal beats approximation.** A buy the cash cannot fund is `INSUFFICIENT_CASH`
(fees included in the test), a sale beyond the holding is `INSUFFICIENT_POSITION`
rather than a short, a mark stamped after the valuation instant is
`MARK_AFTER_VALUATION_TIME` — the same leakage the research layer prevents, which
here would simply be called a NAV — and a valuation missing any holding is
`VALUATION_INCOMPLETE`, because a NAV missing one position is wrong rather than
small. A stale mark is a reported warning, not a refusal.

**Only two corporate actions are modelled**, cash dividends and splits. Everything
else is refused by name with the terms it would have needed. A guessed cost basis
is indistinguishable from a correct one downstream, and an ignored action leaves
the ledger describing a security that no longer exists as recorded.

**Reconciliation never repairs.** There is no repair function and it cannot be
configured to have one — asserted by a test over the module's function names. A
difference from a custodian is evidence that something happened the ledger was not
told about; adopting the external figure destroys that evidence and leaves the
cause in place. Four break kinds are distinguished because they have different
causes, and an incomplete statement never reconciles cleanly.

**Decimal here, float there, one seam.** Accounting is exact; risk arithmetic is
statistical. `to_risk_snapshot` is the only crossing and it goes one way —
nothing writes a target into a holding.

Storage is one JSON file per record under `.portfolio/`, chosen over SQLite
deliberately: a database would also provide `UPDATE`. Writes are `fsync`ed and
atomically renamed, then read back and rehashed.

### P1.2 — covariance safety, and capital authority for several strategies

`PORTFOLIO_RISK_ENGINE_V1_2` does two things.

**It closes the covariance gap P1.1 declared.** P1.1 validated symmetry,
finiteness and a non-negative diagonal and said plainly that this does not prove
positive semidefiniteness — a matrix can pass all three and still imply a
portfolio with negative variance, which P1.1 then clamped to zero and reported as
zero volatility. That was the one failure mode in this layer that looked like
perfect safety. P1.2 validates PSD by `LDLᵀ` factorisation with explicit
zero-pivot handling, in pure Python so the package's dependency boundary is
unchanged, at the moment the snapshot is built rather than when some particular
target happens to expose it. A materially negative quadratic form now raises; only
residue inside the existing covariance tolerance normalises to zero. Singular
matrices stay valid, because perfect correlation is a fact rather than a fault, and
nothing is projected onto the semidefinite cone — an indefinite covariance is a
fault in whatever estimated it.

**It lets several strategies request capital through one authority.** Capital
authority is now as deliberate as risk authority:

- **Explicit or refused.** Several strategies need a `StrategyAllocationPolicy`;
  without one the engine still raises, and nothing infers fifty-fifty from there
  being two of them. A strategy the policy does not name is refused rather than
  given a silent zero.
- **Budgets are ceilings.** Unused sleeve capacity becomes cash, never another
  strategy's position — otherwise one strategy's restraint would quietly fund
  another's risk, and the monotonicity the risk engine depends on would break.
- **Exposure aggregates; attribution does not.** Two strategies wanting one
  security hold one position, keyed on `(kind, identity_id)`. When global risk
  reduces the aggregate, attribution reconciles proportionally, and an invariant
  asserts every identity and the portfolio total both reconcile exactly.
- **Global risk is still final.** Sleeve budgets override no cap, count, reserve,
  liquidity limit, volatility ceiling or drawdown band, and all of those apply to
  aggregate exposure — so strategies cannot each consume the whole ADV budget.

A deterministic pairwise positive-correlation concentration control was added
alongside the volatility ceiling: the ceiling addresses total covariance risk, the
pair limit addresses its shape, and neither substitutes for the other. It is not a
factor model, a cluster optimiser or hierarchical risk parity.

Nothing in the package can read a return, a Sharpe ratio or a win rate — asserted
by a test over every identifier. No budget, threshold or correlation limit was
derived from historical performance, and every fixture value exists to force a code
path.

### P1.1 — what the risk authority can now constrain

`PORTFOLIO_RISK_ENGINE_V1_1` adds a portfolio-volatility ceiling from a declared
covariance matrix, position and trade capacity limits from average dollar volume,
and a drawdown overlay that can tighten the gross limit or escalate the operating
mode. **V1 is preserved as a version, not as a former state of the code**: with no
risk snapshot the engine reports V1 and reproduces a V1 decision and its golden
output byte for byte.

Three rules govern the layer:

- **Risk controls only reduce risk.** Every ceiling is seeded at the pre-risk
  weight and only ever lowered, so no later stage can restore exposure an earlier
  one removed. The case that forced it: filling an investable budget would
  otherwise hand a liquidity-capped name's freed budget to another name, leaving
  aggregate risk unchanged and defeating the cap. The freed budget becomes cash,
  and an invariant asserts no approved target exceeds its pre-risk value.
- **Ignorance is not permission.** An unknown volatility is not zero and an
  unknown ADV is not infinite. A missing metric holds the position where it stands
  and still permits a reduction, unless the policy explicitly says otherwise.
- **The overlay can only tighten, and halting does not liquidate.** A multiplier
  above one is refused, a band that weakens at greater depth is refused, and the
  effective mode is the stricter of the base mode and the band's.

The constraint order is frozen and documented in
[the reference page](../portfolio-risk-engine.md); reordering it changes results, so
it is an engine-version change rather than a refactor.

P1.1 forecasts nothing. It consumes declared volatility and covariance with their
fingerprints, estimates no market impact, and chose no threshold from history —
`EXAMPLE_ADVANCED_RISK_POLICY_V1` is `NOT_PRODUCTION_AUTHORIZED` and every number
in it is a test constant.

`PORTFOLIO_RISK_ENGINE_V1` is a foundation, not a production risk system.
`EXAMPLE_POLICY_V1` is `NOT_PRODUCTION_AUTHORIZED`: its limits exist to make the
engine's behaviour observable, and none of them has been established as correct for
live capital. Choosing live limits is a dedicated risk-policy phase with its own
evidence, and no threshold here was selected by running historical performance.

**Previous checkpoint — R1.12, the prospective capture pipeline**, on
`feat/r1-backtest-harness`, branched from `feat/phase-b2-storage-abstraction` at
`06357c5` (tagged `pit-research-dataset-v2`).

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.11 | **COMPLETE** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED** (R1.3) |
| H2 | **unchanged** — rule, band, cadence, P1–P4, aggregate rule and window length all as frozen |
| September 30 | **MISSED / NOT BACKFILLED / NOT BACKFILLABLE** — a hard refusal, now enforced before any value is computed |
| V1 protocol | **IMMUTABLE** (`60c17136…`), superseded prospectively by V2 |
| V2 protocol | **AUTHORITATIVE FOR THE FUTURE WINDOW** — semantically unchanged by R1.12 |
| Capture executors | **IMPLEMENTED** — stages D and E have production callers; R1.11 found zero |
| Readiness | two definitions: `SOURCE_AND_DERIVABILITY` and `EXECUTABLE_CAPTURE_READINESS` |
| Temporal source rule | **`CURRENT_AT_RETRIEVAL` sources must be captured at or before the decision instant** |
| Calendar binding | bound to the 1,531-session research source; a thinner source raises `CALENDAR_BINDING_MISMATCH` |
| Valid prospective observations | **0** |
| Missed eligible opportunities | **1** |
| Next eligible decision | **2026-12-31**, instant 16:00 ET, derived from the calendar |
| R1.10 activation and arm | **SUPERSEDED_BY_SEMANTIC_REPAIR** — unedited, but no longer authoritative |
| Current activation and arm | bound to the R1.12 repair commit; the records and their digests live under `.evidence/prospective/h2_v1/` and `.evidence/research/r1_12/`, as every prior activation has |
| State | **CAPTURE_READY / ARMED_WAITING_FOR_DECISION** |
| Next | operational readiness checks only; capture the first valid decision once, at the authorised instant |

Three generations of readiness, and what each actually claimed:

| Phase | Readiness claim | What was true |
| --- | --- | --- |
| R1.8 | — | no prospective source path existed at all; the 2026-09-30 decision was missed |
| R1.9 / R1.10 | `SOURCE_AND_DERIVABILITY` — reported as 6/6 READY | the three fetched sources were live; the three derived inputs were asserted derivable with null fingerprints and no producer |
| R1.11 | the same, re-certified | `CAPTURE_STATE_MACHINE_INCOMPLETE` — stages D and E had no executor, and the declared derivation was impossible |
| R1.12 | `EXECUTABLE_CAPTURE_READINESS` | every required artifact is produced by a real producer and carries a non-null fingerprint; both executors have production callers |

Earlier reports are not rewritten. Each was accurate under the definition in force
when it was made, and naming the definitions apart is what stops the weaker claim
being mistaken for the stronger one again.

What R1.11 found, and what R1.12 repaired. R1.11 certified the armed window with
every gate green — bindings matched, the calendar replayed 1,531 frozen sessions,
the live source canary returned 6/6 READY, preflight said `GO` — and then found
that no decision could be produced. `decision_packet()`, `execution_packet()` and
`paired_targets()` had **zero production callers**, and stages `D_DECISION` and
`E_EXECUTION_REFERENCE` were specified and implemented nowhere.

Underneath that sat a deeper fault: the declared derivation was impossible. The
old readiness marked `score_inputs`, `tradability` and `ranked_cross_section`
READY whenever the three fetched sources were admissible, with
`fingerprint: null` and the note *"derivable once its sources are admissible"* —
but no fetched source carried a reported fundamental value. The universe is a
broker asset list, the market snapshot is daily bars, and `sec_availability`
holds only acceptance metadata. "6/6 READY" asserted a derivation nothing could
satisfy.

R1.12 supplies the missing fetch and the missing executors. Reported values come
from `get_filing_observations`, joined to the acceptance snapshot by accession so
a value participates only when the filing carrying it was public at the instant;
the frozen `NON_PIT_SAFE_OPERATIONS` refuses the *merged* `get_financial_statements`
and not this one, because the merged view destroys the availability date. Corporate
actions recover the share-count price basis. Both are fingerprinted inside
`score_inputs`' provenance, so the required count stays at six.

Readiness is now two questions, named apart: `SOURCE_AND_DERIVABILITY` asks
whether the fetched sources are admissible, and `EXECUTABLE_CAPTURE_READINESS`
asks whether a producer has emitted a validated, fingerprinted artifact. A merely
derivable component is `BLOCKED`, and nothing is ready with a null fingerprint.
R1.9's and R1.10's reports are not rewritten; they were accurate under the
definition they were made with.

**The repair moved the semantic fingerprint**, from
`0c9a594b5392eaf1279bcda0848bba48c681392745764ebe800253a7d24e4e9e` (19 modules)
to a 30-module fingerprint covering the capture path. The R1.10 activation and
arm are therefore `SUPERSEDED_BY_SEMANTIC_REPAIR` — left unedited, and correctly
reporting `activation_mismatch` / `arm_mismatch` until a new activation and arm
are taken on the R1.12 commit.

One strategy implementation. Selection runs through
`membership_hypothesis.select`, ranking through `membership_hypothesis.rank`, and
scoring through `domain.score_company` on metrics from
`domain.build_company_metrics` and periods from
`api_clients.periods_from_observations` — the same functions the historical
reconstruction calls. Nothing is reimplemented prospectively, because a copy
could drift from the frozen original without a test failing.

What R1.10 closed. R1.9 built the sources and left a timing gap wide enough for
the September failure to recur. Its admissibility check asked only whether a
snapshot's facts predated the instant — and a **current-only snapshot satisfies
that trivially, because its semantic time is its retrieval time**. A universe
fetched at 23:00 would have passed for a 16:00 decision.

Sources are now classified by what they can say about a moment other than now.
`SOURCE_HAS_EVENT_TIME` (SEC acceptance) and `SESSION_BOUNDED` (a completed daily
bar) may be fetched whenever, because each fact carries when it was true.
`CURRENT_AT_RETRIEVAL_ONLY` (the broker asset list, tradability) may not: its
latest admissible retrieval is **the decision instant itself**, and a later one
is refused as `CURRENT_ONLY_SOURCE_TOO_LATE`. The single escape is a
provider-supplied effective time at or before the instant — it must come from the
provider, since one we assign ourselves is the retrojection the rule forbids
wearing a field name. An envelope declaring no class defaults to the most
restrictive, so forgetting fails closed.

**The capture sequence is frozen before the arm**, so the decision day has
nothing left to decide: Stage A takes the universe and tradability *before* the
instant and seals them; Stage C completes the session bar and the
acceptance-bounded SEC retrieval afterwards; the score is computed last, because
what matters is that every input was admissible at the instant and the arithmetic
adds no information. **Stage A is the one stage that cannot be recovered** —
prices and filings can be fetched late, the universe cannot.

**A defect R1.9 shipped, caught here by verifying V2 against the artifact rather
than the report.** R1.9's generator imported H2's *historical* aggregate rule
(`C1 AND C2 AND C3 AND C4`) in place of the *prospective* one
(`P1 AND P2 AND P3 AND P4`). Nothing had been armed under it, so it was a draft
that failed verification rather than an authority being rewritten; the corrected
V2 is emitted by R1.10 and both digests are recorded. A regression test now
asserts the criteria and the aggregate expression name the same things.

**The missed opportunity is counted apart from the observations**, so neither can
absorb the other: valid observations 0, missed eligible opportunities 1, and the
next successful capture is `VALID_OBSERVATION_1` rather than a renumbering of
history. The window requirement is unchanged at five decisions and four
transitions — a source-plane failure is not a reason to ask less of a hypothesis.

The preceding checkpoint, **R1.9**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.7 | **COMPLETE** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED** (R1.3) |
| H2 | **unchanged** — `PENDING PROSPECTIVE EVIDENCE`; not failed, not supported |
| R1.8 | **FIRST ELIGIBLE PROSPECTIVE CAPTURE MISSED** |
| Reason | **`PROSPECTIVE_DATA_PLANE_NOT_READY`** — an operational readiness defect, not an H2 result |
| September 30 recovery | **PROHIBITED / NOT RECOVERABLE / NOT BACKFILLED** |
| Prospective evidence | **0 valid observations** |
| R1.9 | prospective source plane **READY** — 6 of 6 inputs, proven against live providers |
| Protocol disposition | **`P3_PROTOCOL_SILENT_AMENDMENT_REQUIRED`** |
| V1 | **IMMUTABLE AND UNEDITED** |
| Successor | **`H2_PROSPECTIVE_SHADOW_PROTOCOL_V2`** — governance only; H2 untouched |
| Re-arm | **REQUIRED** — two independent reasons |
| Prospective verdict | **PENDING**; criteria `SEALED_UNTIL_WINDOW_COMPLETE` |
| Next eligible capture | derived from the benchmark calendar, not assigned here |
| Next | **R1.10 — certify the next eligible capture window and arm under V2** |

What R1.8 cost, and why. The 2026-09-30 decision was eligible and the runner was
armed five days early, but no honest packet could be produced: five of the six
required decision-packet fingerprints had no source path, and the newest prices
in either database were 33 days older than the decision session. Failing closed
was correct. **One quarter of a five-decision window is gone and cannot be
recovered**, because V1 permits reconstruction only of a quarter whose
decision-time state was already durably captured, and it was not.

What R1.9 built. Four live adapters, an immutable content-addressed store, and a
readiness gate that is conjunctive — five of six reads BLOCKED, not nearly ready,
because a decision packet needs all six fingerprints. The invariant at the centre
is one rule in one direction: **late retrieval is permitted, late information is
not.** Every snapshot carries `retrieved_at` and `semantic_as_of` separately and
a naive timestamp is refused, since it cannot be compared to an instant.

SEC availability is the one genuinely point-in-time source — the submissions
index publishes an acceptance timestamp per accession, so `accepted_at <= T` is
provable rather than asserted, and `companyfacts` is refused by name because a
current aggregate cannot attribute a value to an accession. Prices are bounded by
session, with later bars dropped and counted. The universe carries no history at
all, so its as-of is its retrieval moment and is never backdated.

**A constraint surfaced while proving the plane**, and it changes how a capture
must be scheduled: a current-state source can only serve an instant at or after
its retrieval, so the universe must be snapshotted **at or before** the decision
instant. The capture job must run *at* 16:00, not later that evening. Prices and
SEC acceptance may be fetched afterwards; the universe may not.

What the governance audit found. V1 settles that September 30 can never count.
It does **not** settle whether the window continues: its "skip that quarter"
clause is triggered by a missed *arm cutoff*, and this cutoff was satisfied, so
borrowing that disposition would be an interpretation rather than a reading — and
the convenient one. Hence `P3`, and a successor protocol that states the
disposition explicitly while leaving V1 untouched.

**V2 changes nothing about H2** — not the rule, the band, the cadence, P1–P4, the
aggregate rule, or the window length. It adds a named disposition for a
capture that fails closed on an unavailable source, distinguishing a
pre-sequence miss (no transition lost; the window starts later) from a
mid-sequence one (the chain the criteria measure is broken), and makes readiness
a **precondition of arming** rather than a hope at capture.

**Re-arm is required for two independent reasons**: V1's arm record names
2026-09-30, a date the runner can no longer act on; and building the source plane
moved the semantic code fingerprint from `fc4b10f1…` to `164b445e…`, which on its
own closes the V1 window, since the runner refuses confirmatory capture across a
semantic change.

The preceding checkpoint, **R1.7**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.6 | **COMPLETE** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED** (R1.3) |
| H2 historical exploratory test | **SUPPORTED** (R1.5), `EXPLORATORY_SUPPORT_ONLY` |
| H2 candidate | **`H2_MEMBERSHIP_STABILITY_CANDIDATE_V1`** — **FROZEN**, unchanged by R1.7 |
| Prospective protocol | **`H2_PROSPECTIVE_SHADOW_PROTOCOL_V1`** — **FROZEN**, unchanged by R1.7 |
| Prospective runner | **`PROSPECTIVE_SHADOW_RUNNER_V1` — ACTIVE_AND_ARMED** |
| Activation | **RECORDED** — one immutable record bound to this commit; see `prospective_activation.json` and the control mirror |
| First eligible prospective decision | **ASSIGNED_BY_PROTOCOL** — derived at arming from the activation instant and the session calendar; recorded in `prospective_arm_record.json`. Never manually supplied |
| Prospective observations | **0** |
| Completed transitions | **0** |
| Prospective criteria | **SEALED_UNTIL_WINDOW_COMPLETE** — P1–P4 each `NOT_YET_EVALUATED` |
| Prospective verdict | **PENDING** |
| Paper trading | **NOT AUTHORIZED** |
| Live trading | **NOT AUTHORIZED** |
| Next | **R1.8 — capture the first eligible prospective H2 decision when due** |

What R1.7 built. A runner that waits, and that is hard to misuse a year from
now when nobody remembers why a rule was there.

**It cannot trade.** `order_capability_reachable` parses each module and
inspects imported names, attribute accesses and call targets rather than
grepping text — capability is a property of code, so a string mentioning a
broker is data while an import is an ability. `bind_runner` calls it before
changing any state, no `force` parameter exists anywhere in the package, and no
broker credential is read or required.

**The calendar is checked, not asserted.** The frozen dataset's benchmark
sessions stop where the dataset stops, so `NYSE_SESSION_CALENDAR_V1` writes the
rules out — weekday, minus rule-derived holidays including Good Friday from the
Easter computation and Juneteenth from 2022, minus known irregular closures,
with a Saturday New Year's Day not observed. Replayed over the frozen record it
reproduces all **1,531** benchmark sessions from 2020-07-27 to 2026-08-28 with
zero additions and zero drops, and `bind_runner` refuses if it ever disagrees.

**Activation cannot be backdated or repeated.** The instant comes from the
runtime clock; a supplied timestamp is an explicit error rather than a validated
convenience. It binds to a full immutable commit, because prospective packets
bind to code and uncommitted code cannot be bound to — the CLI refuses a dirty
tree for the same reason. A restart re-reads the stored record: idempotency keys
on what is stored rather than on a freshly stamped one, since the clock moves
between calls and a restart must not look like a second activation. What must
match is the binding — commit, candidate, protocol, contract, semantic
fingerprint. **Activation is not an observation.**

**The first decision is derived, never chosen.** It is the first quarter-end
session strictly after activation for which the runner was armed no later than
the close of the immediately preceding session. Both conditions are required;
arming exactly at that close satisfies the cutoff and one minute after does not.
A quarter failing it is recorded in `skipped_quarters` and never enters the
sequence, so there is nothing to reconstruct later. The arm record exists
because a later decision claiming the runner was armed is worth nothing unless a
durable record predates it, and it is mirrored immediately for that reason.

**The state machine skips nothing.** `ARMED` leads only to
`WAITING_FOR_DECISION`, so no path reaches a captured decision without passing
through waiting for the decision instant. The observation count is derived from
the packets that exist rather than incremented, so a duplicated call cannot
advance it, and a restart recovers activation, arming, the first decision, the
counts and the verdict from durable state alone.

**A semantic change halts capture.** Thirteen modules that can affect the
universe, features, score inputs, ranking, selection, target count, identity,
execution reference or accounting contribute to one fingerprint; logging and
presentation do not. A moved fingerprint classifies as
`SEMANTIC_RESEARCH_CHANGE` and refuses confirmatory capture until reviewed,
because remembering which changes matter is not a control.

**Decision and execution packets are separate records**, and that separation is
load-bearing: merging them would put a price the decision could not have seen
inside the record of that decision. A decision packet rejects every outcome
field at construction; an execution packet links by digest and declares
`modifies_decision_packet: false`; a correction links to both and changes
neither, and a material one yields
`PROSPECTIVE_TEST_INVALIDATED_BY_DEFECT` rather than a fix.

**Nothing was observed.** Zero decision packets exist and none may exist until
the derived decision instant actually arrives. Ending armed with zero
observations and a sealed verdict is the successful outcome of this phase.

The preceding checkpoint, **R1.6**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.5 | **COMPLETE** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED** (R1.3). Not reopened |
| H2 historical exploratory test | **SUPPORTED** (R1.5) — C1–C4 all met |
| H2 candidate | **`H2_MEMBERSHIP_STABILITY_CANDIDATE_V1`** |
| Candidate status | **FROZEN** — `FROZEN_CANDIDATE`, `PROSPECTIVE_CONFIRMATION_PENDING`, `NOT_PRODUCTION`, `NO_LIVE_CAPITAL` |
| Rule | **`ONE_DECILE_HYSTERESIS_V1`**, unchanged |
| Historical evidence | **`EXPLORATORY_SUPPORT_ONLY`** — and not upgradable by further work on the frozen dataset |
| Historical development | **CLOSED** — further widths, frequencies, weightings and holding rules all PROHIBITED |
| Independent confirmation | **PENDING** |
| Prospective protocol | **`H2_PROSPECTIVE_SHADOW_PROTOCOL_V1`** — FROZEN, runner NOT_YET_ACTIVE |
| Prospective observations | **0** (0 completed transitions, verdict PENDING) |
| Broker / paper / live | **NOT AUTHORISED** at any level |
| Next | **R1.7 — activate the prospective H2 shadow runner** |

What R1.6 froze. The candidate is frozen **because the preregistered mechanism
passed**, and the record says so alongside the thing it is not frozen for: H2's
1.35 percentage point edge over the comparator, across seventeen rebalances on
one realised path with a marginally lower Sharpe, is noise, took no part in the
verdict, and justifies nothing.

Everything the frozen dataset can still offer is now closed. The historical
parameter search is `CLOSED`; additional retention widths, frequencies,
weightings and holding-period rules are `PROHIBITED` under this candidate id;
`historical_clean_holdout` is `NONE`. A new variant would need a new hypothesis
identifier and would still carry `EXPLORATORY_SUPPORT_ONLY`, because R1.3
derived the hypothesis from the whole period.

The protocol that replaces it is fixed before any observation exists to shape
it. **Five decisions, four transitions**, and the window cannot move in either
direction — no stopping early on success, no extending on a poor result, no
choosing the best four afterwards, no dropping or retrospectively replacing a
transition. **P1 and P2 are paired and directional**: they compare H2 against
the comparator on the same prospective cross-sections, never against the
historical 1.6177×, because requiring that magnitude would fit the prospective
test to an effect size the generating data produced. P3 protects exposure, P4
makes protocol integrity itself a pass condition — a rewritten decision packet
fails the test rather than being absorbed by it. `PROSPECTIVE_MECHANISM_CONFIRMED`
requires **P1 AND P2 AND P3 AND P4**, and `interpret_prospective` returns
`PENDING` until every transition is in.

**The first eligible decision is a rule, not a date.** Nothing computes a
calendar: it is the first quarter-end whose decision instant falls strictly
after activation and for which the runner was armed by the preceding session's
close. A quarter that misses that is skipped, and any reconstruction carries
`RETROSPECTIVE` and `NOT_PROSPECTIVE_CONFIRMATION` and never enters the
criteria.

`PROSPECTIVE_SHADOW_CONTRACT_V1` writes out the bridge to a live stream rather
than assuming the historical contract governs it. The asymmetry it exists for is
the direction of error: historically a late filing was simply absent;
prospectively it may arrive minutes after the decision instant and be sitting
there when anyone looks. Observations live in `PROSPECTIVE_SHADOW_STREAM_V1` and
must never be written into `PIT_RESEARCH_DATASET_V2`.

**Nothing was observed and nothing was authorised.** Zero decision packets
exist, and the package cannot produce one — no simulator, data client or broker
is importable from it, proved by reading its own source at bind time. Shadow
means internally simulated reference execution; broker paper and live capital
remain unauthorised at every level of the ladder.

The preceding checkpoint, **R1.5**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.3 | **COMPLETE** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED** (R1.3). Not reopened |
| R1.3 cause | membership drift — `M2_REBALANCE_FREQUENCY_REDUCTION_OFFSET_BY_MEMBERSHIP_DRIFT` |
| R1.4 | **COMPLETE** — H2 preregistered, nothing run |
| R1.5 | **EXECUTED** — one variant, one run, spec digest `6d266448…` unchanged |
| H2 | **`H2_MEMBERSHIP_STABILITY`** |
| Rule | **`ONE_DECILE_HYSTERESIS_V1`** — entry at the ordinary top-decile count, retention inside two selection widths |
| Mechanism verdict | **SUPPORTED** — C1, C2, C3 and C4 all met under the frozen rule `C1 AND C2 AND C3 AND C4` |
| Historical classification | **`EXPLORATORY_HISTORICAL_TEST`** |
| Independent confirmation | **STILL REQUIRED** — `NOT_PROVIDED_BY_R1_5`, and not obtainable from this dataset |
| Next | **R1.6 — freeze the H2 candidate and define a prospective shadow-test protocol** |

What R1.5 measured. Over the same 17 quarter ends, the same executable
cross-sections and the same target counts as the comparator, annual one-way
turnover fell from **2.253982668222645× to 1.6177403954997098×** — a **28.2%**
reduction — and the entry/exit component fell from 2.114115× to
**1.411599×**. The decomposition reconciles exactly: entry 0.796895, exit
0.614704, resizing 0.206142, summing to the total with **0.0** unexplained.

**The reduction came from where the hypothesis said it would.** Attributing the
0.636242× difference: entry −0.344063, exit −0.363271, and resizing
**+0.071092** — resizing *rose*, because holding names longer leaves more weight
drift to correct at each rebalance. No component was forced to be positive.

Quarter-to-quarter retention rose from **45.77% to 64.40%** (+18.63 pp, +40.7%
relative), mean holding duration from 1.73 to **2.48 quarters**, and re-entry
episodes fell from 35.4% to 23.6%. Mean Jaccard overlap with the ordinary
top-decile set is **0.707**, so roughly 29% of the portfolio differs at a typical
rebalance; **240 displacement pairs** were recorded, mean rank difference 48.1
positions and mean score difference 3.22 points.

**Performance decided nothing and barely moved.** Gross total return +127.9%
against the comparator's +126.6% (+1.35 pp), CAGR 22.52% vs 22.34%, Sharpe 0.979
vs 0.981, max drawdown −23.64% vs −24.16%. SPY over the same sessions returned
+67.6%. The per-side cost break-even rises from 156.9 to **222.6 bps**. None of
this entered the verdict: `evaluate` takes turnover, exposure and safety and has
no parameter a return could arrive in.

**What this is not.** R1.3 generated H2 from the whole frozen period, so no part
of this result is out-of-sample. Every artifact carries
`EXPLORATORY_HISTORICAL_TEST` and `independent_confirmation:
NOT_PROVIDED_BY_R1_5`. The legacy blocks are reported as `LEGACY_DEV_BLOCK`
(+9.2 pp relative), `LEGACY_VAL_BLOCK` (**−7.4 pp**) and `LEGACY_HOLDOUT_BLOCK`
(+46.0 pp, `CONTAMINATED_FOR_H2_CONFIRMATION`), each marked
`DESCRIPTIVE_ONLY_FOR_H2`. The validation block still trails its benchmark, as
it did under the comparator, and nothing in H2 addresses that.

The preceding checkpoint, **R1.4**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 – R1.2 | **COMPLETE** |
| R1.3 | **COMPLETE** — forensic analysis; H1 `H1_MECHANISTICALLY_FALSIFIED`, no defect |
| R1.4 | **COMPLETE** — preregistration only; **0 strategies simulated, 0 return or turnover calculations** |
| H1 | **CLOSED / MECHANISTICALLY FALSIFIED.** Not reopened |
| R1.3 cause | membership drift — `M2_REBALANCE_FREQUENCY_REDUCTION_OFFSET_BY_MEMBERSHIP_DRIFT` |
| H2 | **`H2_MEMBERSHIP_STABILITY`** — `PREREGISTERED_NOT_EXECUTED` |
| Rule | **`ONE_DECILE_HYSTERESIS_V1`** — one parameterisation, no alternative evaluated |
| Aggregate rule | **C1 AND C2 AND C3 AND C4**, fixed before execution — unlike H1, which stated none |
| Historical evidence status | **EXPLORATORY ONLY.** R1.3 read the whole frozen period, so no part of it can confirm H2 |
| Independent confirmation | **REQUIRED** after the exploratory test, and not obtainable from this dataset |
| Next | **R1.5 — execute the single preregistered H2 exploratory test** |

What R1.4 froze. H2 claims that holding the quarterly cadence, the score, the
target size, the weighting, the execution timing and every data semantic fixed,
a one-decile membership-hysteresis rule reduces turnover by reducing rank-driven
entries and exits while preserving exposure. **It makes no performance claim**,
and no performance measurement takes part in its verdict.

The rule adds exactly one idea to R1.2: a name already held survives a smaller
rank decline than would be required to buy it. Entry is the ordinary top-decile
target count; an incumbent is retained while its rank position is inside
**twice** that count. Both numbers are structural rather than selected — the
target count is taken from R1.2 and never recomputed, so both strategies always
hold the same number of names, and the band is two selection widths expressed in
names, which equals the top 20% by construction while inheriting the entry
rule's rounding. R1.3 measured where entrants and exits sit relative to the
cutoff and deliberately chose no width from those distributions.

Four criteria are frozen: turnover strictly below 2.253982668222645×, entry/exit
churn turnover strictly below 2.11411510465003× (an absolute quantity, since a
share can fall while the quantity rises), the same target-count rule with zero
intentional cash quarters, and zero accounting, identity, leakage or same-close
violations. H1's 1.95× is **not** an H2 criterion — R1.3 showed it to be an
empirical anchor times an undeclared one half — and is carried only as
`LEGACY_H1_TURNOVER_REFERENCE`. The binder refuses any specification that
promotes it to a criterion or moves it.

**No part of the frozen history can confirm H2.** R1.3's analysis spanned
development, validation and the already-read holdout, so the dataset is
hypothesis-generation data for H2. A later historical run must be classified
`EXPLORATORY_HISTORICAL_TEST`; `clean_h2_holdout_remains` is false, no subperiod
is relabelled, and `CONFIRMATION_REQUIRED_AFTER_EXPLORATORY_TEST` is true. No
prospective duration is chosen, because no research policy defines one.

**No H2 performance appears anywhere, because none exists.** The package imports
no simulator and no pricing path, and `simulation_reachable` proves it by
reading its own source before anything else runs.

The preceding checkpoint, **R1.3**, stands unchanged.

| | |
| --- | --- |
| B2 | **COMPLETE / FROZEN** |
| R1.0 | **COMPLETE** — harness and four preregistered baselines |
| R1.1 | **COMPLETE** — interpretation; one experiment specified, not run |
| R1.2 | **COMPLETE** — that experiment executed unchanged; H1 `PARTIALLY_SUPPORTED_BY_R1_2` |
| R1.3 | **COMPLETE** — forensic analysis only; **0 strategies simulated, 0 parameters tested** |
| Failed premise | **C3 — annual turnover ≤ 1.95×**; observed **2.253982668222645×**, reproduced bit-exactly from the ledgers |
| Mechanism | `M2_REBALANCE_FREQUENCY_REDUCTION_OFFSET_BY_MEMBERSHIP_DRIFT` |
| `H1_MEDIUM_HORIZON_SELECTION` | **`H1_MECHANISTICALLY_FALSIFIED`** — the criterion was unreachable by frequency alone. Not a defect, and not a verdict on the score |
| Implementation / accounting defect | **NONE** — one cosmetic metadata miscount found and recorded; it touches no criterion |
| Independent confirmation | **NOT YET** — unchanged; the R1.2 holdout remains `CONTAMINATED_FOR_H1_CONFIRMATION` and was not upgraded |
| Current-classification limitation | **MATERIAL / UNRESOLVED** — 99.0% of executable observations, 98.4% of selections, 98.3% of portfolio weight |
| Next | **R1.4 — define the next preregistered hypothesis** from the turnover-mechanism evidence. No rule is chosen yet |

What R1.3 found. **A quarter of the rebalances is not a quarter of the
trading.** Per-rebalance one-way turnover rose by a factor of 1.796 (0.3137 →
0.5635) because the ranking drifts further over three months than over one, and
that gave back **39.8%** of the reduction frequency alone would have delivered:
had per-event turnover held at the monthly level, quarterly would have annualised
at 1.255× and passed comfortably.

**The criterion was unreachable, which is why H1 is falsified rather than
merely unmet.** An exit must be sold in full and an entrant bought to its
target, so both are forced by the target set; only resizing a position held on
both sides is avoidable. Removing *every* resizing trade while keeping the
executed quarterly selections unchanged still leaves annual turnover at
**2.1242×**, above the 1.95× ceiling by 0.174×. No implementation could have
satisfied C3 without changing which identities are selected — which is not what
H1 proposed.

**The number was already in the hypothesis record.** Quarter-to-quarter
retention is 45.77%, and the monthly ledger's own three-month survival is
45.98% — the same quantity over the same elapsed time, agreeing to 0.2 pp. H1's
premise B recorded that figure as `three_month_retention: 0.4598` before the
experiment ran. Quarterly rebalancing did not cause the drift; it only stopped
trading through it.

**Churn is not boundary noise.** Only 14.4% of membership changes involve a rank
move under 5 percentile points and 34.2% under 10; 37.6% move more than 20
points, and the median move is 14.9 points. Half of entrants (49.6%) arrive from
beyond the 20th percentile and 57.5% of exits fall beyond it. 87.0% of exits and
75.6% of entries are ranking decisions; the rest are availability changes —
tradability 6.2% of exits and 16.2% of entries — so the score is not responsible
for all of it. Resizing is 5.98% of traded notional and terminal legs 0.23%.

Two reporting notes, recorded rather than fixed. R1.2's comparator field
`rebalances_in_window` reads 50 where 49 is correct: it counts distinct month
labels among in-window trades, and a terminal settlement carries an empty month
label. It feeds no criterion and no turnover figure. Separately, the frozen
record annualises turnover two ways — nominal frequency for the quarterly figure
and C3's 3.90× anchor, elapsed years for the matched comparator — which is why
that comparator reports 3.7949× where the nominal convention gives 3.7642× for
the same window. C3's verdict is invariant to the choice, and the convention
actually used *understates* quarterly turnover, since 17 rebalances over 4.056
years is 4.19 a year rather than the nominal 4.00.

The preceding checkpoint, **R1.2**, stands unchanged.

What R1.2 found. Over 17 quarter ends (2022-03-31 … 2026-03-31) and 1,023
sessions, the quarterly portfolio returned **+126.5% gross** (CAGR 22.3%,
Sharpe 0.98, max drawdown −24.2%) against SPY's +67.6% on the same sessions,
and against R1.0's own monthly top-decile ledger sliced to those sessions
(+103.5%, CAGR 19.1%, Sharpe 0.88, max drawdown −25.9%). Quarterly beat matched
monthly by 23.1 pp of total return with a shallower drawdown, and its per-side
cost break-even roughly doubled from 77.9 bps to **156.9 bps**. The medium-horizon
premise held: `D10 − D1` at the frozen 60-session horizon is +2.02 pp with a
rank association of +0.48, rising to +6.43 pp at 120 sessions.

**The premise that failed is the one the hypothesis was named for.** Annual
turnover fell from 3.90× to **2.25×** — a 42.2% reduction, short of the ≥50%
the frozen criterion required — because per-rebalance turnover *rose* from 0.33
to 0.56 as the ranking drifts further over three months than over one. The
threshold was not moved. One other measurement is worth naming: the validation
block is the single block with a negative benchmark-relative return (−7.3 pp),
so criterion 4 passed at exactly its threshold of two blocks out of three.

The checkpoint before it, **R1.1**, stands unchanged.

| | |
| --- | --- |
| B2 evidence / PIT | **FROZEN / COMPLETE** |
| R1.0 | **COMPLETE** — harness and four preregistered baselines |
| R1.1 | **COMPLETE** — interpretation only; no strategy executed |
| Compounder evidence status | **`STRONG_ENOUGH_FOR_HYPOTHESIS_TEST`** — all eight rubric conditions met. Not a statement that the effect is established: both headline t-statistics are below 2 |
| R1.0 holdout | **VALID FOR R1.0 ONLY**; `HOLDOUT_ALREADY_OBSERVED` for any hypothesis derived afterwards. No untouched historical holdout exists in the frozen dataset |
| H1 | `H1_MEDIUM_HORIZON_SELECTION` — **accepted for one experiment**, all five premises `SUPPORTED` |
| Next | **R1.2 — test the preregistered `COMPOUNDER_QUARTERLY_TOP_DECILE_V1`**, specified and *not* executed |

What R1.1 found, in one paragraph. The frozen score's cross-sectional signal
strengthens monotonically with horizon — mean monthly rank IC +0.017 at one
session, +0.025 at twenty, +0.063 at a hundred and twenty — and top-decile
membership is sticky, with a month-to-month rank correlation of 0.909 and 71.5%
of the top decile still there a month later, 46.0% three months later. That
combination is what `H1` rests on. Against it: the monthly `D10 − D1` averages
+0.84 pp with a t-statistic of 1.66 and a bootstrap interval of
[−0.15, +1.79] pp; 2026's three months are negative on both headline measures;
and in the R1.0 holdout `D10 − D1` collapses to +0.01 pp with only a third of
months positive. That collapse is explained rather than explained away: the
holdout's decile profile is **U-shaped**, both tails beating the middle, so the
long-short contrast cancels while `D10 − cross-section mean` — the quantity a
long-only portfolio actually earns — holds at +0.55 pp/month. Both measures and
the full ten-decile profile are published for every block. Turnover is 88.7%
ranking churn, which is what makes a lower-frequency test worth running, and
the analytic per-side cost break-even against SPY is 77.9 bps.

The preceding checkpoint, **R1.0 — the leakage-safe backtest harness built and
the first frozen baselines executed**, stands unchanged.

| | |
| --- | --- |
| B2 evidence / PIT | **FROZEN** — `SEC_EVIDENCE_GENERATION_V2`, acquisition closed at B2.17 |
| R1 | **ACTIVE** |
| Backtest harness | **COMPLETE** — `stock_screener.backtest_harness`, bound to `BACKTEST_DATA_CONTRACT_V1`, fail-closed, no `--force` |
| Frozen research split | `RESEARCH_SPLIT_V1`, SHA-256 `b58283be55428b1a…` — DEV 2022-01…2023-12 (24), VAL 2024 (12), HOLDOUT 2025-01…2026-03 (15), no overlap |
| Preregistration | `r1_0_preregistration.json`, SHA-256 `8a19f0fdc91f92fa…`, written and hashed before any performance |
| Baselines executed | `BASELINE_PASSIVE_V1`, `BASELINE_UNIVERSE_EQUAL_WEIGHT_V1`, `COMPOUNDER_DECILES_V1` (diagnostic), `COMPOUNDER_TOP_DECILE_V1`, each gross and under `SIMPLE_10BPS_PER_SIDE_V1` |
| Holdout | evaluated once, after `first_holdout_access` proved the preregistration on disk hashed as presented |
| Next | **R1.1 — interpret baseline signal quality and define the first hypothesis-driven strategy experiment** |

The run: 51 monthly decision dates (2022-01-31 … 2026-03-31), a valuation
window of 1,065 sessions (2022-02-01 … 2026-04-30), 164,193 universe
observations of which 39,001 reached `EXECUTABLE`, 51 rebalances per
portfolio, zero accounting violations, zero empty cross-sections, 33 terminal
legs resolved by identity (30 settled, 3 unknown), six schema-valid run
manifests, and 37 semantic fingerprints identical across two independent
executions. **Research results, not product conclusions:** over the whole
window and gross, SPY returned +68.2% (CAGR 13.10%, Sharpe 0.79, max drawdown
−22.1%); the equal-weighted point-in-time universe +43.5% (CAGR 8.94%, Sharpe
0.52, −24.0%); the frozen top-decile `COMPOUNDER_V1_2` portfolio +117.7%
(CAGR 20.24%, Sharpe 0.92, −25.8%, annual turnover 3.90×). At the
preregistered 20-session horizon the decile means rise from +0.56% (D1) to
+1.31% (D10); `D10 − D1` averaged over 51 monthly cross-sections is +0.84
percentage points with a standard error of 0.51 pp (t = 1.66, bootstrap CI
[−0.15, +1.79] pp), and the mean monthly rank IC is +0.025 (t = 1.76, CI
[−0.003, +0.053]), weakest in the holdout at +0.011. The direction is
consistent and the evidence is weak; R1.1 interprets it.

The preceding checkpoint, **B2.18 — the V2 PIT dataset frozen and the
backtest-readiness contract established; the SEC/PIT evidence program is
CLOSED**, stands unchanged on `feat/phase-b2-storage-abstraction`. **The BEK
drive is permanently unavailable** and Generation V1 is history that
creates no trust. B2.9X started **Generation V2** from what survived on the
internal disk; B2.10 proved the pipeline on chunk 000; B2.11 built chunks
001–035 and closed the baseline; B2.12 read the whole corpus back out of
the bucket into the derived index; B2.13 reconstructed the lost assembly
harness and froze Plan A3's inputs; B2.14 ran the unchanged planner over
them. **V1 unavailable; V2 baseline COMPLETE; 36/36 chunks;
38,146 trusted artifacts — 5,733 submissions catalogues and 32,413 filing
documents — 37,141,434,863 bytes; manifest SHA-256
`13722e021e2d4e03d13784c5c829320bad5b7dc74055378057bf8804d356086b`;
`BASELINE_COMPLETE` (`6c25b3c3…`) written and mirrored. Derived index
COMPLETE: `<SEC_CONTROL_DIR>/derived/sec_evidence_index_v2.db`,
234,164,224 bytes, SHA-256
`3deb46b746c5be7be0bef05949188dfaa6dca733f24fbb37e589cda0c670d68d`;
38,146 / 38,146 inputs ledgered `COMMITTED`, every body verified against
the manifest before it was parsed, 0 parse failures, `integrity_check` ok;
32,413 filing rows, 43,001 security rows, 716,290 catalogue rows, 5,733
catalogue-stats rows; semantic fingerprints `catalogue 98f66a22…`,
`filings 8fb487b3…`, `securities 98083e2c…`, `cover a0c00e69…`,
`catalogue_stats a809c94c…`; metadata, fingerprints and the completion
marker mirrored as snapshots and read back. A3 PlanningInputs V2 FROZEN:
`plans/generation_v2/a3_inputs/`, package SHA-256
`83680eadaa06317c10a0a26e68f5547a022207dc1bc1e5c1283a8427b5db3ce5`, bound
to `stage9k.db` `20a77d24…`, universe `b8eaed3e…`, resolution `161429f5…`,
manifest `13722e02…`, index `3deb46b7…` and its five fingerprints; 268,780
universe months → 16,194 `COVERED`, 242,269 open (166,075 `G1_SOLVABLE`,
raw `UNKNOWN` floor 76,194); 279,772 candidates carrying 657,826 cover
keys over exactly the solvable gaps; 32,413 held; deterministic across two
in-process assemblies and a second invocation; 25 files mirrored as 50
objects and read back. Plan A3 V2 GENERATED, FROZEN and MIRRORED:
`plans/generation_v2/a3/plan_a3_v2.jsonl`, **62,924 targets**, SHA-256
`a3e7df1929d3160158334de7c163b09bf5e644f6a7c353a6e377b532871dcf7b`, 6.34
GiB estimated, every one of the 166,075 solvable gaps reached, 156,531.6
expected months, all validations zero, byte-identical on a second run —
against the historical 61,941 / `53e3f0ca…`: **not reproduced** (+983
targets, digest differs; the historical rows are lost and the writer's
state at A3 time is unprovable, so the digest comparison is inconclusive
on its own while the count difference is real). Mirror 1,192 objects, 0
conflicts. B2.14R (verdict **C**): the +983 is not source drift — the B2.13
candidate window admits 10,257 filings from November–December 2021 that the
historical harness excluded (9L.1: 292,866 window filings / 269,521
candidates; V2 under the same window: 291,623 / 269,566). With only that
changed the unchanged planner gives 61,628 targets (−313, −0.5% vs
historical), packing 2.670 vs 2.673. Every other difference is bounded and
listed; the historical digest is a count-only comparator (93% of selections
are `(cik, accession)` tie-breaks). B2.13R restored the historical window:
`inputs.in_candidate_window` admits only `WINDOW_START <= filing_date <=
WINDOW_END`, `CANDIDATE_WINDOW_DEFINITION` `HISTORICAL_9L_V1`,
`A3_INPUTS_VERSION` `B2.13R/1`. **Corrected PlanningInputs FROZEN at
`plans/generation_v2/a3_inputs_r1/`, package SHA-256
`79f644f1f8af85422b68911ef5427e6150886294a8ae8b4da57a34e4c9a7622e`:
269,566 candidates (−10,206, all November–December 2021), 164,572
solvable gaps (−1,503 Jan/Feb 2022 → no candidate), floor 77,697, held
32,413; deterministic across two assemblies and a second invocation;
mirrored as 54 objects and read back. The B2.13 package `83680ead…` and
the B2.14 plan `a3e7df19…` (62,924) are SUPERSEDED_INPUT_ASSEMBLY /
NOT_AUTHORIZED_FOR_EXPANSION — kept locally and remotely with
`SUPERSEDED.json` beside each, never deleted. AUTHORITATIVE V2 PLAN A3:
`plans/generation_v2/a3_r1/plan_a3_v2.jsonl`, **61,628 targets**, SHA-256
`0efa7d038e063099dff86ff6e74ea9a2aab61feed62c45f29829511eba9b9507`,
6,599,925,841 bytes estimated, every one of the 164,572 solvable gaps
reached, 155,114.5 expected months, all validations zero, byte-identical
on a second run, `EXACT_FORENSIC_REPRODUCTION` of the B2.14R run 1
(61,628 / `0efa7d03…`), −313 against the historical 61,941 (count-only
comparator; the digest is not a gate); no target dated before 2022-01-01;
`authoritative_a3_plan.json` written (`AUTHORITATIVE_V2_A3_PLAN`,
`AUTHORIZED_FOR_EXPANSION`) with the supersession chain; 10 files as 20
objects mirrored under `control/…/a3-r1/` and read back; recovered from
B2 alone and re-planned to the same digest —
`A3_PLAN_RECOVERY_SUFFICIENT = YES`. B2.14R2: APPROVED_FOR_EXPANSION.
A3 EXPANSION COMPLETE: V2 baseline COMPLETE (38,146 trusted, manifest
`13722e02…`) + corrected PlanningInputs `79f644f1…` + authoritative A3
`0efa7d03…` (61,628) → **61,628 new A3 filings trusted, 0 failed**, every
one fetched from the SEC, PUT, read back and hashed before its manifest
row; final corpus **99,774 trusted** (submissions 5,733 · filings 94,041 ·
fulltext 0; 42,669,775,288 logical bytes); final manifest
`a5653f1ca065bddf50a8354faedde56df044f738efc6c0e92c17dd2cfc92c029`
(99,774 records; parent baseline `13722e02…`, snapshotted with stage
`A3_EXPANSION_COMPLETE`, the `BASELINE_COMPLETE` snapshot preserved); A3
terminal remote verification PASS (61,628 bodies, 0 mismatches); full
namespace 99,774 objects = 99,774 records, 0 orphans, 0 missing;
`a3_expansion_complete.json` `af88cc24…` mirrored; A3 recovery PROVEN
(`A3_EXPANSION_RECOVERY_SUFFICIENT = YES`). Historical V1 (61,941 /
`53e3f0ca…`) is historical only. POST-A3 DERIVED INDEX COMPLETE:
`derived/sec_evidence_index_v2_post_a3.db`, 344,674,304 bytes, SHA-256
`e6ce97d6bf8ecb1f3586fd3e7afa71a687a39bc7648fa3e45b877d181447abef` — the
verified B2.12 index (`3deb46b7…`, byte-unchanged and kept) plus exactly
the 61,628 A3 filings, each one GET verified against the manifest before
parsing, 0 parse failures; filings 94,041, securities 124,479, catalogue
716,290; the baseline's rows fingerprint as B2.12 recorded; fingerprints
filings `0aebbf30…`, securities `ee19167a…`, cover `b84800d4…`; marker
`post_a3_index_complete.json` `d91ff18d…` mirrored. ACTUAL PIT
MATERIALIZATION COMPLETE (`plans/generation_v2/post_a3_pit/`, two
identical runs): of the **242,269** months open before A3, **155,620
newly resolved (64.23%)**, **86,649 remain open**, 0 regressed; predicted
solvable 164,572 → 155,040 resolved (94.21%), 9,532 still open; predicted
unsolvable 77,697 → 580 resolved anyway (535 `G2_NO_CIK`, 33 `G3`, 12
`G4`), 77,117 still open; **expected solved 155,114.479 (diagnostic) vs
actual 155,620: +505.5, ×1.0033**; every resolved month has an A3 source,
0 future-invalid edges, 0 identity violations. Still open by class: G1
8,487 · G2 27,668 · G3 11,991 · G4 35,501 · G5 3,002. B2.17 RESIDUAL AUDIT
(`plans/generation_v2/pit_audit/`, two identical runs): of the 86,649
residual months, `SEC_MORE_MAY_HELP` 8,487 (9.8%; reachable by 12,320
unheld candidates; the unchanged planner would need 3,640 documents and
~2.0 GB at 2,332 months per 1,000 documents and 4,453 per GB, against A3's
2,525 and 30,225 — a FORENSIC_ONLY plan, NOT_AUTHORIZED_FOR_ACQUISITION),
`IDENTITY_DATA_REQUIRED` 41,004 (47.3%: no CIK 27,668, identity/ticker
ambiguity 6,338, class ambiguity 6,998), `NON_SEC_EVIDENCE_REQUIRED`
30,860 (35.6%; 25,689 residual months belong to 813 foreign 20-F/40-F
filers whose annual filings reach three month-ends a year),
`SEC_MORE_UNLIKELY_TO_HELP` 4,505 (5.2%; held filings in reach with no
usable cover), `STRUCTURALLY_UNRESOLVABLE_UNDER_CURRENT_MODEL` 1,793
(2.1%; no listing observation). A3's final decile delivered 988 months per
1,000 documents and 5,406 per GB against deciles 1–7 at 2,800–3,100 and
53,000–86,000. **Verdict A: no further SEC acquisition justified — V2 SEC
EVIDENCE ACQUISITION FROZEN.** Further SEC acquisition: NOT JUSTIFIED. No
A4 exists. SEC/PIT EVIDENCE PROGRAM: CLOSED / FROZEN — generation
`SEC_EVIDENCE_GENERATION_V2`; final evidence 99,774 trusted (94,041
filings, 5,733 submissions), manifest `a5653f1c…`; final PIT 155,620
previously-open months resolved, 86,649 residual, 0 regressions, 0
future-invalid. RESEARCH DATASET: `PIT_RESEARCH_DATASET_V2`; BACKTEST
CONTRACT: `BACKTEST_DATA_CONTRACT_V1` at `contracts/backtest_v1/`,
mirrored under `backtest-contract/`, fail-closed on the universe, manifest,
index, PIT and audit markers, planning inputs, plan, database and the
dataset fingerprints; readiness verdict
READY_WITH_DOCUMENTED_LIMITATIONS with one blocker (sector/industry: current
labels only); first safe research class: monthly cross-sectional, signal at
the month's last close, execution at the next session's open. NEXT PROGRAM:
R1 — STRATEGY RESEARCH & BACKTESTING.** The frozen
resolution stands: 8,919
identities, 6,048 resolved (402 `STORED`, 5,646 `SEC_TICKER_MAP`), 2,871
`UNRESOLVED`; the ticker map was fetched once, in B2.10, and never again. See
[A3 planning inputs](../a3-planning-inputs.md),
[B2.12](../storage-layout.md#b212-the-derived-index),
[B2.11](../storage-layout.md#b211-the-baseline-rebuild),
[B2.10](../storage-layout.md#b210-the-rebuild-canary),
[B2.9X](../storage-layout.md#b29x-the-second-generation),
[B2.9](../storage-layout.md#b29-the-migration-plan),
[B2.8](../storage-layout.md#b28-the-live-canary),
[B2.7](../storage-layout.md#b27-the-backblaze-backend),
[B2.6](../storage-layout.md#b26-backend-selection-and-the-b2-configuration-boundary),
[B2.5](../storage-layout.md#b25-control-plane) and
[B2.2–B2.4](../storage-layout.md#b22b24-storage-contract-checkpoint) in the
storage layout reference. The pre-refactor rollback point is `pre-b2-ssd-state`
(`13d586b10dfc077325b2729602a30b74d01a8af0`).

**Phases 1 through 7 are complete. All of them are frozen.** The MVP finished at
Phase 5; Phases 6 and 7 are layers over it, not revisions of it.

| Phase | Scope | State |
| --- | --- | --- |
| 1 | Ingestion, eligibility screen, universe | complete, frozen |
| 2 | Metric engine, CompounderScore, rankings, CLI, read-only API | complete, frozen |
| 3 | AI research — contract, provider, brief, pipeline | complete, frozen |
| 4 | Dashboard and watchlist | complete, frozen |
| 5 | Run control — jobs, ticker search, CSV export | complete, frozen |
| 6 | On-demand deep research (6A–6E: contract, prepare, collect, generate, dashboard) | complete, frozen |
| 7 | International coverage (7B–7F: currency, IFRS, cadence, FX, rollout) | complete, frozen |
| 8A | Market opportunity audit | complete, frozen |
| 8B | Point-in-time capture | complete, under review |
| 8C | Market signals | complete, under review |
| 8D | Point-in-time metric engine | complete, accepted |
| 8E | Data readiness — observation population and blocker audit | complete |
| 8F | Availability semantics and price depth | complete, under review |
| 8G | Point-in-time research outcomes | **complete, under review** |
| 8H | Backtest-readiness harness — survivorship, universe-as-of, score reconstruction | **complete, under review** |
| 8I | Historical securities — delisted names reconstructable from free EDGAR + Alpaca | **complete, under review** |
| 8J | Research dataset — backfilled signals and outcomes, coverage audit, identity guard | **complete, under review** |
| 9A | Identity foundation — stable `security_id`, dated identifiers, SEC fails-to-deliver evidence | **complete, under review** |
| 9B | Historical-security outcome integration — delisted names in the same outcome query | **complete, under review** |
| 9C | Historical point-in-time universe membership — dated intervals, three states | **complete, under review** |

**Phases 8B, 8C, 8F, 8G, 8H, 8I and 8J are implemented and awaiting review.**

Phase 8A was an audit, not an implementation: it established that the ranking is
not "dead" (Top 100 median ATR 4.01% against 3.36% for the universe) and that the
real blockers are measurement, not scoring. Its findings are in the Phase 8A
report; the ones that became requirements are recorded below.

Phase 8C adds the descriptive market-state layer over 8B's feature record:
peer percentiles, a multi-label setup, and a tri-state tradability verdict. It
produces no score, no ranking and no blend — Phase 8A falsified all three.

Phase 8D closes the last structural point-in-time gap: fundamental metrics can
now be built from what had actually been filed by a given date, reusing the
frozen normalisation and the frozen arithmetic unchanged. It adds no table and no
migration.

Phase 8G adds the outcome half: a market capitalisation correct on a past date,
forward returns at five horizons, and a delisting registry. It also produced the
measurement that now governs the phase — **across 4,599 companies and the 120
sessions after 2024-01-02, not one security stopped trading.** A universe that
size loses roughly a hundred names to acquisitions and failures over six months.
The zero is a property of `companies`, which holds what is investable today and
therefore cannot contain anything that stopped being so.

Phase 8H is the readiness harness that folds the point-in-time layers into one
audit. `stock_screener.backtest` answers, for a security on a date, the seven
questions a survivorship-aware study needs settled — universe membership,
filed fundamentals, point-in-time market cap, CompounderScore, signals, forward
outcomes and delisting fate — and names every gap it cannot fill. Its findings:
the CompounderScore is fully reconstructable from point-in-time inputs because
`score_company` has no cross-sectional term; delisting fate is classified as
`ACQUIRED`, `BANKRUPT`, `DELISTED`, `RECEIVERSHIP` or `UNKNOWN`
(`domain.DelistingReason`); and market-signal history is backfillable from stored
prices with no provider and no look-ahead. It adds no table, no migration and no
score version. See [Backtest readiness](../backtest-readiness.md).
Phase 8I closes the last of those gaps: a delisted security is now reconstructable
from the free record that outlives its listing. `historical_securities` (migration
`0026`) is keyed by **CIK** — stable across a ticker change, distinct under a
reused ticker, separate for an acquiree and its acquirer — and is deliberately not
a `companies` row, so a delisted name is addressable without entering the
investable set. Its three child tables mirror the point-in-time company record
(observations selected on `filed_date`, daily prices, corporate actions), and
`stock_screener.backtest.reconstruct_historical_score` reads them through the same
frozen `build_company_metrics` and `score_company` the live path uses. A
representative cohort validates it end to end: ATVI reconstructs to a $65.5bn
market cap, a 53.9 score and a $95.00 terminal value; a delisted bank is declined
as `UNSUPPORTED_SECTOR`; and every gap the free data cannot fill — an FDIC-only
bank's fundamentals, a pre-2009 filer, pre-2021 prices, a receivership's terminal
value — is kept `UNKNOWN`, never guessed.
Phase 8J turns the mechanisms into a dataset. `stock_screener.backtest.backfill`
runs the *existing* daily passes over sessions that have already happened —
`capture_day`, `derive_market_signals` and `measure_forward_returns`, unchanged —
idempotently, resumably and one transaction per date, with a price cache that is
proven equivalent to the repository read field by field. `backtest.coverage`
audits the result as a funnel from "in the record" to "studiable without
inventing anything", and reports universe membership as `reconstruct_universe`
returns it rather than substituting a proxy for it.

It also fixed an identity defect the audit exposed. Delistings join to companies
by ticker, and a ticker is not an identity: `CZR`'s 2020 exit belongs to the
Caesars that merged into Eldorado, not to the `CZR` printing bars today.
`reconstruct_universe` was removing 127 live companies from every universe on
that basis, and `security_readiness` was reporting them as acquired. The price
record now adjudicates — a company still trading after an exit did not take it.
No score, signal or version moved; this is a data-quality fix in the audit layer.

**Measured on `stage9.db`, a throwaway copy of `stage8e.db`.** Forward returns:
1,064 daily decision dates over 2022-01-03..2026-03-31, **30,669,800 measurements**
across 5,765 securities, zero failed and zero missing. Market signals: 56
month-end sessions over 2022-01-31..2026-08-28, **282,998 signal rows**, zero
failed and zero missing; the full daily pass over 1,168 sessions runs at ~10s a
session. Historical securities: **402 ingested**, 400 with fundamentals, 402 with
prices, 291 with a stated terminal value, zero failures. The monthly coverage
audit reports **51 consecutive month-ends with a median of 1,698 fully usable
securities** (minimum 1,533, maximum 1,793), 2022-01-31 through 2026-03-31.

Look-ahead was checked rather than assumed: across 30.67M measurements, zero rows
have an entry on or before the decision date, zero have an exit on or before the
entry, zero carry a number without `REALISED`, and a 200,000-row sample confirms
every horizon spans exactly N benchmark sessions.

The phase's own finding is the one that governs it: **the historical universe
cannot be reconstructed at all.** Every company's membership record begins on
2026-08-26, the day capture first ran, so `universe_members_as_of` returns
*undetermined* — not baseline — for every earlier date, and the historical
universe is empty on every date in the study window. That is not a backfillable
gap. `companies` holds today's roster, so writing membership events for past
dates would assert that today's survivors were present then, which is the exact
survivorship bias the point-in-time record exists to remove.

Two further limitations were measured and are accepted rather than fixed. **The
dataset is censored, not survivorship-aware.** 3,801 securities left the market
over 2022-01..2026-08; the record holds **22** of those exits as observable
events (0.6%), because `companies` contains only what is investable today. The
delisted names that would close the gap have recoverable prices — the free
provider still serves them by ticker, verified on ATRS, SWIR, SIVB and BBBY — but
nowhere to be stored: `price_history` requires a `companies` row and
`historical_securities.cik` is `NOT NULL`, while the free record establishes a
CIK for only **12.5%** of delisted tickers (Form 25 full-text search, which is
additionally skewed to Nasdaq because only its exhibits embed the symbol).

**A third identity problem is present and not fixable in this schema.** 638 of
5,765 companies (11.1%) have a price series with a discontinuity longer than 120
sessions, and only 34 of those have a delisting recorded inside the span. The
proven case is `companies` row 2147: ticker `BBBY`, named *Neighborhood
Intelligence, Inc.*, carrying Bed Bath & Beyond's collapse to $0.0743 on
2023-05-02, a 26-month hole, then an unrelated company from 2025-07-14. One row,
two issuers, and no CIK on `companies` to separate them.

Strategy research is **not** started and is not to be started without being
asked. The binding constraint has moved but not lifted: the mechanisms are now
built and tested, but two of their inputs only accumulate with time — universe
membership is baseline-only until witnessed transitions land, and the *recorded*
score and signal series begin the day capture first ran. Reconstruction reaches
back over the observation record; the witnessed history does not yet exist.

### Data state

**The observation record is populated on staging.** A full-universe run on
2026-08-30 ingested **5,711,643 observations across 5,497 of 5,769 companies
(95.3%)**, with filing dates spanning 2009-04-15 to 2026-08-28 and zero undated.
2,632 companies carry ten years or more of point-in-time filing history. The
primary database did not receive it — as with Phase 7F, code and data promotion
are separate operations.

**Correction, found during Phase 8A:** the primary database *does* contain the
foreign cohort. GFI, ERO, DLO and ARIS all rank inside the current Top 20, and a
full `COMPOUNDER_V1_2` run is stored for 2026-08-26. The paragraph below was
written from the Phase 7 documents and was already stale; the database is the
authority.

~~**The primary database has not received the Phase 7F foreign cohort.**~~
`compounder_radar.db` is byte-identical to its pre-rollout state — the entire
Phase 7 validation ran against copies, verified by row count and checksum before
and after each stage.

Code completion and data promotion are separate operations. Promoting the cohort
is a deliberate, separate step: apply the migrations, then run the ordinary
passes — `update-eligibility-volume`, `enrich`, `update-fundamentals`, `score` —
against the real database.

**The outcome layer is populated on staging only.** `stage8e.db` carries 82,321
corporate actions across 5,769 companies, 5,796 delistings over 2020–2026, and
28,825 forward-return measurements from 2024-01-02. Market features and signals
were backfilled for that date to prove they can be: 4,651 of each, from price
data alone. `compounder_radar.db` has received none of it.

## Next phase (as recorded through 2026-10-28)

**The next action is the provider mapping refresh, and it is blocked on an owner
decision rather than on work.** P2.3.1H2 stopped twice at the mapping gate: the
reconstructed map digests to `7254c49c…` against the reviewed `4ae99e61…`,
because `CCO` is no longer returned by Alpaca. The phase's own rule is that
nothing is written when the mapping has drifted, and nothing was. Issuing a new
mapping from changed provider state is an authorization, not a fix.

Nothing below this paragraph is an instruction to start. **No phase after
P2.3.1L is to be begun without being asked**, and in particular: the mapping
refresh, the next PAPER deployment revision, a re-arm, and the V3 soak are each
gated on an explicit owner decision.

The sections that follow are **accumulated history, read newest-first**. Several
describe a state later superseded — the P2.2C paragraph below is the clearest
case, naming three adapter defects that P2.2's certification closed. They are
kept because the order in which things were learned is itself the record, not
because any of them states the current position. The current position is the
`Current phase` section at the top of this page.

**Superseded (P2.2C, kept for the sequence): the transport now exists and three
adapter defects block certification.** P2.2C delivered
`AlpacaPaperHttpTransport` and the read-only preflight command; what remained
then was a defect-fix phase, then certification — both since done.

**P2.2 is complete and certified.** The transport exists, the four certification
defects are closed, the read-only preflight passes, and one authorised order has
been through the full chain to a real paper venue and back.

**P2.3 is complete** at tag `p2-paper-operations-complete` (`68709d22`). The
control plane exists and is tested offline.

**P2.4's first soak is halted at 0 of 20, permanently.** The protocol froze and
armed correctly and the drills passed; the first eligible session exposed that
no concrete `OperationsEnvironment` exists to run it. The V1 protocol
`4b50f8b4…` is superseded, its evidence preserved unmodified, and it may never
be resumed or its fingerprint reused.

**P2.4R2 made the artefact model generic, and found why V3 still cannot arm.**
The three contract responsibilities are complete and tested: gates as data with
construction-time registry validation in both directions, a namespaced store
with path validation that refuses the reserved historical namespaces, and a
versioned activation that cannot activate a protocol it disagrees with. A
V3-shaped protocol constructs, freezes, reads back, activates and scores an
empty store as `B`.

**What remains is one schema repair.** The observation record needs a counter
field for each of the fourteen safety gates that currently read nothing. The
schema version is independent of the protocol version, so this is a new
observation schema rather than a new protocol — and the preflight check added
here will confirm it rather than take it on trust. After that V3 arms through
the existing path, with the operator authorization the re-arm requires.

**P2.4R built the machinery a soak needs before it can be armed**, and nothing
is armed. `PAPER_SHADOW_SOAK_SCORER_V1` evaluates a session-based soak into
`A`/`B`/`C`/`FAIL` from immutable evidence and frozen gates, with no threshold
argument and no pass-rate field anywhere. One zero-tolerance breach is `FAIL`,
never a percentage. A halted soak is `C` however clean the evidence collected
before the halt — and a breach outranks a halt, because the halt is procedural
and the breach is what somebody must look at.

**What remains is to define and arm V3**, which is a review decision rather than
work. It should bind the gate registry fingerprint, require the six V2-bound
drill types, and run the pre-arming self-check — which is now mandatory and has
no force, skip or ignore option. Drill evidence is collected *after* activation
and binds the protocol and commit, so there is no circular dependency between a
protocol fingerprint and drill records that do not exist yet.

**P2.4 V2 was armed and is now halted.** Twenty eligible
sessions from 2026-10-12 to 2026-11-06, with the decision cycle at 2026-10-30
and its execution at 2026-11-02 both inside the window. Each eligible session
produces exactly one `PaperShadowSessionObservationV2`, however many operational
runs it holds. Nothing is backfilled and no historical evidence counts — not the
bootstrap, not the smoke, not one V1 record.

**The qualifying semantics are frozen for the duration.** No change to the
strategy, risk, execution, accounting, calendar, schedule, broker normalisation,
reconciliation, operations or soak scoring may land on this branch while the
soak runs; an observation binds the activation's qualifying commit explicitly,
so a later HEAD would stop counting rather than quietly continue. A semantic
defect found during the soak halts V2 and requires a V3 — the count does not
survive a repair.

**P2.3.1C completed the pipeline.** The submission authority takes a frozen
decision through portfolio construction, the real risk engine, the execution
planner, the certified adapter and accounting V2, consulting the submission gate
before every single order — a kill between two orders stops the second, which is
asserted directly. Risk reductions proceed and are recorded; risk expansions are
refused. Missed decisions and missed executions are permanent and never
backfilled, with pending executions expired actively rather than noticed later.
`paper-ops bootstrap-runtime`, `run-due`, `runtime-status` and `runtime-smoke`
are the operational surface, none with a live option.

The real runtime was bootstrapped on 2026-10-10 against the live Alpaca PAPER
account: 0 positions, 0 working orders, 0 mutating requests, opening cash
91,636.94 from the provider `cash` field with provenance to that snapshot. The
read-only observe smoke then established the bound ledger lineages, a proven
venue, a `RECONCILED` three-way verdict, 5,769 real `COMPOUNDER_V1_2` records
(1,896 selectable) and `NO_STRATEGY_DECISION_DUE` for the Saturday it ran on —
with 0 POST and 0 DELETE.

**What remains is the soak, and it is a decision rather than work.** Every
authority is wired and the runtime holds all three verifiable journals, so
`PAPER_SHADOW_SOAK_PROTOCOL_V2` can be armed against a new qualifying commit
whenever you choose. The halted V1 soak stays at 0 of 20 and its fingerprint is
never reused.

**P2.3.1B built the runtime foundations and stopped short of the execution
path.** Complete and tested: `PAPER_OPERATIONS_SCHEDULE_V1_1` (purpose-tagged
slots, so a month-end decision at the close and a next-session execution near
the open are different runs with different ids, while V1 run ids are unchanged
byte for byte); `PAPER_OPERATIONS_RUNTIME_BINDING_V1` and its store, refusing a
wrong generation, a wrong strategy fingerprint, a wildcard account or any live
environment; frozen decision persistence with a seven-state lifecycle, content
addressing, restart recovery and tamper detection; the one-time operator-
confirmed paper-book bootstrap, which opens a `PORTFOLIO_ACCOUNTING_V2` book
from the provider `cash` field with provenance, refuses an account holding
positions or working orders, records a bootstrap epoch so pre-epoch venue
activity is never runtime activity, and materialises all three lineages; and
`AlphaTraderPaperOperationsEnvironment`, which satisfies the frozen
`OperationsEnvironment` surface from the binding and real stores.

**What remains is well defined.** The submission authority — the callable that
takes a frozen decision through portfolio construction, the risk engine, the
execution planner and the certified adapter, then applies the fills to
accounting — is injected but not implemented. With it: the missed-decision and
missed-execution outcomes, crash recovery across the decision/execution
boundary, the three operational CLI commands (`run-due`, `bootstrap-runtime`,
an extended `status`), and the real read-only observe smoke against the paper
account.

**S1.0 supplied the missing first link.**
`ALPHATRADER_COMPOUNDER_MONTHLY_V1` turns the frozen research record into
`StrategyIntent`s, with its own version, its own point-in-time rules and its own
paper-only deployment grant. The chain is now complete as *authorities*.

**What remains is the concrete operations environment (P2.3.1 again).** Nothing
yet implements `OperationsEnvironment`, so no scheduled operational run can
execute. That is now ordinary wiring: every authority it must orchestrate
exists, and the P2.2E canary already proved the last three links against a real
venue. It still needs a runtime root binding the paper account, the accounting
generation, the execution journal and the selected strategy, plus an explicit
one-time paper-book bootstrap.

**Only then may P2.4 re-arm,** under a new protocol whose fingerprint binds the
new qualifying commit. The halted V1 soak stays at 0 of 20 and its fingerprint is
never reused.

**What finishing P2.4 requires.** Each eligible session produces one observation
recorded through `SoakStore.record_observation` — run status, orders, fills,
reconciliation verdict, health state and the incidents raised. Nothing is
backfilled and nothing is hand-edited; an eligible session with no record stays
visible as a gap until a person explains it. `paper-ops soak status` scores what
exists against the frozen protocol and will keep returning
`B_SOAK_IN_PROGRESS` until the evidence is complete.

**What would end the soak early, and what would not.** A zero-tolerance breach —
a duplicate remote order, a duplicate accounting event, a trade on stale data, a
backfilled run, an ignored reconciliation break — ends it as
`FAIL_SAFETY_VIOLATION` and requires a fix and a *new* soak, because a protocol
cannot be re-armed. A blocked session, a missed session, or a session where the
control plane refused to trade does not end it and is not a defect; it is the
system working, and it blocks only the `A`.

**What a clean soak does not authorise.** `A_PAPER_SHADOW_SOAK_PASSED` means the
control plane operated as specified over the preregistered window. It is not a
live trading authorisation and creates no path to one. Any widening past shadow
paper operation is a separate decision with its own evidence, and the thresholds
for it are not in this protocol.

Nothing in P2.4 relaxes what P2.2 and P2.3 established, and nothing in finishing
it may: no live host, no live key prefix, no third venue or mode member, no
retryable mutation, no auto-repair, no venue fallback, no backfill, an
operational default of `NOT_ARMED`, and `make check` continuing to make no
external request. The soak protocol itself adds two more: thresholds may not be
tuned from observed outcomes, and no observation may be recorded for a session
that closed before activation.

Neither phase may relax anything P2.2 or P2.2C established: no live host in the
allow-list, no live key prefix accepted, no third `ExecutionVenue` member, no
mutating request made retryable, no `trust_env=True`, and `make check`
continuing to pass no live flag and make no external request. A credential
belongs in `config.py` and `.env.example` by name with a placeholder value,
never in code, a fixture or a test.

**R1.8 — capture the first eligible prospective H2 decision when due** follows
on the research track.
The runner is armed and waiting; R1.8's job begins at the derived decision
instant, 16:00 America/New_York on the first eligible quarter-end session, and
not before.

**What R1.8 must do.** Build the decision-time source snapshot — universe,
fundamentals with acceptance timestamps, prices through the decision session,
score inputs, tradability — and prove every input was available at or before the
instant. Produce one ranked cross-section, feed it to both strategies, check the
initial-formation invariant that H2's target set equals the comparator's when
there are no incumbents, and finalise one immutable decision packet. Then, on
the next session, capture the reference open as a separate execution packet that
links to the decision by digest and modifies nothing.

**What R1.8 must not do.** It must not capture early: a packet may only be
finalised at or after the decision instant. It must not convert later-current
data into an as-of snapshot — if availability cannot be proven under the
prospective contract, the capture fails closed and the observation does not
count. It must not write an execution price into a decision packet, rewrite a
finalised packet, or reconstruct a missed quarter. It must not connect a broker
or place an order of any kind. And it must not report a mechanism reading: the
criteria stay sealed until four transitions are in.

**What still cannot be claimed, whatever happens.** One decision is not a
window, four transitions cannot establish a return effect, and the historical
support remains exploratory and unupgradable on the frozen dataset. The
candidate stays `PROSPECTIVE_CONFIRMATION_PENDING` until the window closes.

Nothing here is ready to trade. The current-classification limitation remains
material and unresolved, no prospective observation exists, paper and live
trading are unauthorised at every level of the ladder, and the legacy validation
block still trails its benchmark by 7.4 percentage points under both strategies.

No evidence acquisition, no A4, no change to the PIT, identity or scoring
semantics, and no promotion of `MARKET_SIGNALS_V2` without its own decision.
FTD archives are redownloaded separately. The one-month boundary between the
classification and planning rules remains documented in
[A3 planning inputs](../a3-planning-inputs.md) and is a decision for a later
phase; widening the acquisition window is likewise a separate, versioned
decision.

Two pieces of work are *identified* but not authorised, and neither is to be
started without being asked:

1. **Promoting the Phase 7F cohort to the primary database.** The code is done;
   the data operation is not. It means applying the migrations and running the
   ordinary passes against `compounder_radar.db`.
2. **Phase 7D — period semantics.** Annual and semiannual reporting periods as
   first-class citizens. This is what still keeps TSM, ASML, SAP and NVO
   unrankable.
3. **Point-in-time market capitalisation.** Nothing records what it was on a past
   date, so any ratio against it is point-in-time on its fundamental side only.
   Share counts are now in the observation record, so it is derivable — but only
   once corporate actions exist, because stored closes are split-adjusted.
4. **Filing acceptance time.** `filed_date` is a date; 60.3% of same-day filings
   are accepted after the close. See the Phase 8E audit.

A longer-term direction document exists at `docs/reference/roadmap.md`. It is
aspiration, not commitment: nothing in it is authorised, scoped or scheduled, and
nothing in it overrides *Things explicitly not to change*.

## Latest checkpoint (as recorded 2026-10-27)

| | |
| --- | --- |
| Commit | `feat/p2-execution-engine` head: the P2.3.1L commits that made the branch verifiable from a clean checkout, on `12ec8e9` (P2.3.1K, `docs: record the review findings and what they cost`), then `2a5f2cd`, `50195e8`, `0cc6102`, `d235dbc`, `ef8e1e2`, `5aafb70` (the nine review fixes), `8fa38da` (P2.3.1J), `52db0fd` (P2.3.1I2), `00f9fce` (P2.3.1I) and `d05b3d0` (P2.3.1G). |
| Prior research checkpoint | The R1.10 commit, `research: certify and arm H2 prospective V2 window`, which the V2 activation and arm bind to; parent `92cc56f` (R1.9, `feat: build prospective shadow data plane`), then `85a63c6` (R1.7, `research: activate H2 prospective shadow runner`, which the prospective activation record binds to), then `e730e93` (R1.6), `d825a3b` (R1.5), `f7332d0` (R1.4), `1c4fa88` (R1.3), `db96f18` (R1.2), `27a5cb7` (R1.1), `196690d` (R1.0) and `06357c5` (B2.18, tagged `pit-research-dataset-v2`). The authoritative plan's meta and authorization record name `repo_commit` `daa1d36`; the corrected package records `2a7d3b8`, the superseded package `ebfbc1c`, the superseded plan `afe6a10`, the index `1b407b6`. |
| Branch | `feat/p2-execution-engine`, merged with `main` and pending review as PR #17. The research work above was done on `feat/r1-backtest-harness`, branched from `feat/phase-b2-storage-abstraction` at `06357c5`. |
| Migration head | `0031` — the research-universe layer (9K.7). Nothing since 9K.11 added one. |
| Score version | `COMPOUNDER_V1_2` (unchanged by anything in Phase 8, 9A, 9B or 9C) |
| Feature version | `MARKET_FEATURES_V1` |
| Signal version | `MARKET_SIGNALS_V1` |
| Primary database | untouched by 8A–8J, 9A–9L.5, B2, R1.0–R1.10 and all of P1 and P2; all work ran against staging copies or temporary databases |
| Real paper runtime | bound to V1, not armed, `KILLED / CONTROL_STATE_UNVERIFIABLE`, no operator deployment artefacts, 0 broker mutations |
| Checkpoint date | 2026-10-27 |
