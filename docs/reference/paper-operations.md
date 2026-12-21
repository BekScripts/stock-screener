---
type: reference
title: Paper operations control plane
---

# Paper operations control plane

`PAPER_OPERATIONS_ENGINE_V1`. The layer that decides whether the system may act,
and records what happened. Implemented in `src/stock_screener/paper_operations/`.

P2.0–P2.2 established that *one* authorised external paper execution can be made
safe. This package is what makes running it again — unattended, on a schedule —
also safe, and most of what it contains is refusal.

It is versioned apart from `EXECUTION_ENGINE_V1_2` and
`PORTFOLIO_ACCOUNTING_V2`, and neither moves because an operational coordinator
exists. A scheduling change must not invalidate a reproducible execution
artefact.

## It gains no authority

The authority chain is unchanged:

```
strategy / research   finds opportunities
portfolio / risk      decides what may be held
execution             decides how an authorised delta becomes an order
broker                decides what fills
accounting            decides holdings, cash and P&L
operations            decides whether the system may act, and records it
```

Operations may schedule, gate, pause, kill, recover, require reconciliation and
record incidents. It may never invent a target, an order, a fill, a position, a
cash balance or a risk approval. That is structural rather than aspirational:
`PaperOperationsCoordinator` takes planning and submission as an injected
callable, so the module has no code path that could build either.

## The default is no

| Condition | Result |
| --- | --- |
| fresh install | `NOT_ARMED` |
| no kill-switch file | `KILLED` |
| unparseable kill-switch file | `KILLED` |
| kill state this build does not recognise | `KILLED` |
| kill state whose fingerprint does not match | `KILLED` |
| expired authorization | authorises nothing |

Absent control state is never permission. Any other default means a disk error
grants the right to trade.

Every control-state write is flushed, `fsync`ed, atomically renamed **and read
back and compared** before it is treated as committed. For a kill switch, "I
wrote it" and "it is there" are different claims and only the second is worth
anything after a power loss.

## Arming is not order authorization

`PaperOperationsAuthorization` permits the *coordinator* to operate. It
authorises no security, quantity or side. Every order still needs the full
portfolio → risk → `ExecutionPlan` → `Order` chain, and arming grants none of
it.

The distinction is load-bearing: if arming could authorise an order, one
operator action would stand between a scheduled process and an arbitrary trade.

A grant names one account binding fingerprint — never a wildcard, which would
keep authorising after a credential was repointed, exactly when it must stop —
and the commit the operator approved. `expires_at` is optional and no default is
invented: a grant that silently expired would strand the scheduler, one that
never expires outlives its reason. The operator picks.

## Kill and pause

| | Stops later runs and submissions | Cancels orders at the venue | Liquidates positions | Touches unknown orders |
| --- | --- | --- | --- | --- |
| `PAUSED` | yes | **no** | **no** | **no** |
| `KILLED` | yes | **no** | **no** | **no** |

**A kill cancels nothing at the venue (P1-T16).** It writes `KILLED` locally,
verifies it, and contacts no venue. Every later run then ends `KILLED` before any
submission, and the switch is re-read before every order. Nothing on the runtime
path cancels an order that was already sent: `record_cancellation_outcome` has no
production caller, so `KILL_COMPLETE` and `KILLED_WITH_UNRESOLVED_REMOTE_ORDER`
are not written today. An order the execution sent is a DAY order and expires at
that session's close if it has not filled. If one needs cancelling sooner, the
owner cancels it in the broker's own dashboard. The next run settles a cancelled
order like any other terminal one (`ORDER_CANCELLED`, see the fill settlement
section below).

**A kill does not liquidate.** A filled position is an accounting fact an
authorised decision created, and only another authorised decision may unwind it.
A kill switch that flattened the book would be the largest unreviewed trade the
system ever made, at exactly the moment something is already known to be wrong.

**A kill does not touch what it cannot prove it owns.** An open order the
execution journal does not account for belongs to somebody else; it is reported
as `UNEXPECTED_REMOTE_ORDER` and left alone.

**A kill needs no venue.** Because it only writes local state, a provider outage
cannot prevent the system from becoming killed. The design leaves room for a
later cancellation step after the write (`record_cancellation_outcome`); none
is built.

If a later cancellation step could not establish an owned order's fate, the
state would become `KILLED_WITH_UNRESOLVED_REMOTE_ORDER`:
strictly worse than `KILLED` and never collapsed into it, because there may be a
working order nobody is tracking.

**Resuming is a recovery, not a restart.** `require_resume_authorized` demands a
clean three-way reconciliation, no open blocking incident and no unresolved
owned order. `RunState.KILLED` has no outgoing edge in the transition table.

`paper-ops resume` is the one command that asks it (P1-T15). It establishes each
condition itself, at that moment and never from a flag. The bound ledgers must
verify, the paper venue must be proven, and one reconciliation run then must
return `RECONCILED`: `PENDING_SETTLEMENT`, any break, an unreadable book and an
unreachable venue all refuse. Blocking incidents are counted from the store. It
reads the venue and sends no mutating request, because it composes no submission
authority and no request audit. Without `--confirm` it writes nothing. With it,
it writes `ACTIVE` with `OPERATOR_RESUMED` and reads it back. A root with no
kill-switch record is resumed the same way as a killed one. Resuming does not
arm. A run is a new run, never the killed one resumed: the transition table is
unchanged, and nothing on the run path calls `activate`.

`disarm` is the narrower action again: it blocks future scheduled runs, cancels
nothing and touches no position.

## Permission is not cached

The kill switch is re-read before **every single order**, not once per run.
`SubmissionGate.require` runs per submission and counts its checks so a test can
assert it. A process armed at startup has not been armed for the rest of time,
and an operator who kills mid-run must not have to wait for the run to finish.

## Scheduling

`PAPER_OPERATIONS_SCHEDULE_V1` holds a timezone, a local time of day, an
explicit execution window and an explicit session calendar. It holds no
strategy — a schedule says *when* to look, not what to do.

Sessions come from `ExecutionCalendar`: never `date + 1`, never a weekday guess,
never a hard-coded holiday. A Friday slot's successor is Monday, and arithmetic
would schedule a run against a closed market.

`paper-ops run-due`, `runtime-status` and `runtime-smoke` read the declared
operational calendar (`US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1`, in
`paper_runtime/operational_calendar.py`), the same one the scheduler tick and
soak V2 read (P1-T14). It runs from 2026-10-12 to 2028-03-31. They never read stored benchmark bars, which end
wherever ingestion stopped: over bars, today is not a session until its bar is
stored, and once it is, today is the last session of its month. The bars still
matter for data. A decision reads its session's stored scores.

An instant whose New York date is after the calendar's last session is refused
as `CALENDAR_EXHAUSTED`. It is never reported as "nothing due", because past
the last session nothing can say whether a day is a session.

### Calendar versions (P1-T17)

Each range is a separate declaration, a `CalendarDeclaration`, and extending
the calendar adds one rather than editing one. `CURRENT_CALENDAR` is the one
every scheduled command runs over. The others stay in the module so the
fingerprint a record holds can be reproduced.

| Version | Range | Status |
| --- | --- | --- |
| `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2027Q1_V1` | 2026-10-12 to 2027-03-31 | kept; fingerprint `582eebd1…` pinned by a test |
| `US_EQUITY_OPERATIONAL_CALENDAR_2026Q4_2028Q1_V1` | 2026-10-12 to 2028-03-31 | current |

The second version keeps every session of the first exactly, and adds the
closures and early closes NYSE's
[Holidays & Trading Hours](https://www.nyse.com/markets/hours-calendars) page
lists, read 2026-12-05. Three 2027 holidays fall on a weekend and close the
market on the observed weekday: Juneteenth on Friday 2027-06-18, Independence
Day on Monday 2027-07-05 and Christmas Day on Friday 2027-12-24. New Year's Day
2028 is a Saturday and is not observed, so 2027-12-31 is a full session and its
decision executes on 2028-01-03. The one early close added is 2027-11-26. No
month end in range closes early.

The binding's `calendar_fingerprint`, soak V2's protocol and every strategy
decision record the calendar they were made under, and nothing compares any of
them with the current calendar, so a new version invalidates none of them. The
prospective runner uses `NYSE_SESSION_CALENDAR_V1`, which this calendar does not
touch.

A slot's run id digests the schedule, and the schedule digests the calendar. A
new version therefore gives every slot a new run id. A decision slot retried
across the change finds the session's stored decision and recovers it rather
than deciding again (`test_a_decision_rerun_after_the_calendar_changes_recovers_the_stored_decision`).

### Run identity

`DERIVED_OPERATIONS_RUN_ID_SHA256_V1`. The run id is a digest of the slot's
semantic inputs — schedule fingerprint, session, account binding, mode — and
carries no clock. Invoking the scheduler twice for one slot yields the same id,
so the second invocation recovers the first run instead of starting a
competitor. A UUID would make every invocation a new run, which is the easiest
way to submit one decision as two orders.

### A missed run is never backfilled

If the process starts after the window closes, the slot is `MISSED` and nothing
is submitted. An order planned against yesterday's prices, sizing and risk state
is not a late version of yesterday's decision — it is a new, unreviewed one
wearing an old authorisation.

### Overlap

A durable `RunLease` admits one mutation-capable run per account. A stale lease
is **never** taken on age: a stale lease and a crashed run are the same
observation from outside, and the crashed run may already have submitted. The
recorded run must be recovered first.

Durable rather than an in-process mutex, because an in-process lock protects
against two threads and nothing against two processes — which is the case that
actually happens when a cron job overlaps a manual invocation.

## Health gates mutation

Eighteen required checks, declared as data in `REQUIRED_HEALTH_CHECKS` so a new
requirement cannot be added without appearing there, and evaluated as a list so
one failure does not hide the rest.

| State | Means | May mutate |
| --- | --- | --- |
| `HEALTHY` | every required check passed | **yes** |
| `DEGRADED` | something is wrong that does not stop a run being understood | no |
| `BLOCKED` | an external condition stops us | no |
| `UNHEALTHY` | our own records do not verify | no |

There is deliberately **no `DEGRADED` path to a mutation**. Every
"degraded but probably fine" exception anyone has written is the one that later
turns out to have been the problem.

A required check that did not *run* is reported in `not_reached` and fails the
report. A check that never ran has established nothing, and treating silence as
a pass is how a gate permits what it was built to stop.

## Nothing is substituted for missing truth

| Condition | Behaviour |
| --- | --- |
| stale required input | `STALE_OPERATIONAL_INPUT`, no submission |
| missing required input | `REQUIRED_OPERATIONAL_INPUT_MISSING`, never guessed or reused |
| provider unreachable | `BLOCKED_PROVIDER_UNAVAILABLE`; **no fallback to the local simulator** |
| reconciliation break | `BLOCKED_RECONCILIATION_BREAK`, never repaired |
| `REMOTE_STATE_UNKNOWN` | blocks the **whole account**, not just the affected name |
| missed slot | `MISSED`, never run late |

Freshness is inclusive at the limit — an input exactly at its `max_age_seconds`
is fresh — stated explicitly because `<` and `<=` differing between two sources
produces a run that is fresh by one check and stale by another. A future-dated
input is not fresh either: it cannot be trusted to describe the present.

## Incidents

`APPEND_ONLY_INCIDENTS_NO_AUTO_REPAIR_V1`. An incident id is *derived* from the
condition it describes, so re-detecting the same problem appends to one incident
rather than opening a hundred copies that read as a hundred problems. A
re-detection keeps the incident's status, except that a resolved incident found
again is reopened: the operator settled it and the condition came back.

Status is derived from the history rather than stored, so there is no mutable
field that could disagree with the record of how it got there. An automatic
actor may detect and escalate; it may not resolve a blocking incident — a system
that clears its own alarms has no alarms.

| Severity | Blocks submission | Kills |
| --- | --- | --- |
| `INFO` | no | no |
| `WARNING` | no | no |
| `BLOCKING` | yes | no |
| `CRITICAL` | yes | yes |

Only `paper-ops incident resolve` resolves an incident, with a required note
recorded as the operator's. `paper-ops incident acknowledge` records that it was
seen and leaves it blocking. Nothing on the run path calls either.

`CRITICAL_AUTO_KILL_REASONS` is frozen and short: account mismatch, paper
environment not proven, live trading not authorised, ledger integrity failure,
execution journal integrity failure, duplicate accounting fill, control state
unverifiable. Each means the system has lost track of what is true.

Ordinary trouble — a stale input, an unreachable provider, a reconciliation
break — *blocks* instead. Escalating routine problems to a state needing
operator recovery would train an operator to clear kills without reading them,
which is worse than not having one. An unclassified reason code defaults to
`BLOCKING`, because the safe reading of "I do not know what this is" is "do not
trade".

## The run journal

`PAPER_OPERATIONS_JOURNAL_HASH_CHAIN_V1` plus a mandatory
`PAPER_OPERATIONS_JOURNAL_HEAD_ANCHOR_V1`. Same pattern as the execution journal
and the accounting ledger, for the same reason: a chain detects tampering,
deletion, reordering and insertion, and cannot detect its own truncation. Only
the anchor catches that, and it may never move backward.

An illegal run transition is refused **before** the record reaches disk — the
P1.4 lesson. A journal containing a transition the state machine rejects can
never be replayed.

A run's current state is derived from the journal rather than cached, so there is
no second authority that could disagree with the history.

Stated plainly: **a coordinated local rollback of the journal and its anchor
together, to a mutually consistent earlier state, is undetectable from local
files alone.** Closing that needs an anchor held where this process cannot reach.

## Modes

`OBSERVE_ONLY` and `EXTERNAL_PAPER`. There is no live member, and adding one
would not be sufficient to enable live trading — the transport is host-locked
and the paper proof binds the origin — but it would be the first step, and the
enum is where that step is refused.

Observe-only runs recovery, health, reconciliation, input capture and planning,
reports what it *would* have submitted marked `NOT_SUBMITTED`, and makes
**zero** external mutations — asserted by counting, not by prose.

## The operational store

Control state lives under `.operations/` and never shares a root with SEC
evidence, the point-in-time research corpus, the accounting ledger or the
execution journal. Those are different trust domains with different retention
rules, and a control file among them would eventually be swept up by a cleanup
written for the other kind. `guard_operations_root` refuses such a path.

## Commands

```bash
stock-screener paper-ops status           # local only; no network, no credential
stock-screener paper-ops arm --confirm --mode EXTERNAL_PAPER
stock-screener paper-ops disarm --reason "end of day"
stock-screener paper-ops pause
stock-screener paper-ops kill --confirm
stock-screener paper-ops show-incidents
stock-screener paper-ops incident acknowledge --id <incident-id>
stock-screener paper-ops incident resolve --id <incident-id> --note "what was done"
stock-screener paper-ops resume [--confirm]
stock-screener paper-ops verify-journal
```

`arm` and `kill` both require `--confirm`; there is no default-yes and no live
mode. `kill` does not need the provider to be reachable.

### Staging a deployment for review (P1-T3)

```bash
stock-screener paper-ops deployment-plan --out <staging-dir> [--overwrite] \
    [--universe-as-of YYYY-MM-DD] [--reviewed-dir docs/reference/deployment]
```

This builds the six operator artefacts a deployment needs and writes them, for
review, to a staging directory. It writes nothing to the operations root and
sends nothing that could change the account. The contract is
`PAPER_DEPLOYMENT_STAGING_V1` (`paper_runtime/deployment_plan.py`).

**What it reads.**

- The runtime's active binding. It refuses `RUNTIME_NOT_BOUND` if no runtime is
  bootstrapped.
- The `COMPOUNDER_V1_2` `SCORED`+`CURRENT` cross-section from the score store,
  for the reviewed universe's own date unless `--universe-as-of` says otherwise.
- The paper venue, read twice: the account, then one raw `GET /v2/assets`. The
  transport is built with no request audit, and without one it refuses every
  mutating request before it is sent.
- The asset list is unfiltered, so a ticker reused after a delisting, a rename
  or a re-registration is listed once per asset (P2-T10). A symbol listed more
  than once keeps its one `active` row, the asset the venue routes the symbol
  to. With no active row it keeps the lowest asset id, whichever order the
  venue returned them in; that row is inactive and maps as any inactive asset
  does. The evidence fingerprint is over every row returned.

**What it builds.** It uses the existing builders, unchanged:

- `mapping_from_evidence` for the symbol mapping;
- `fractionable_universe` for the deployment universe;
- `deployment_capability` for the capability;
- the account identity as P2.3.1J defines it.

The risk policy and strategy authorisation are **copied** from the reviewed
directory, never regenerated. The risk policy must digest to the fingerprint it
records, and that must be the approved policy in this build. The grant must
digest to its recorded fingerprint and name a strategy this build produces.
Anything else is refused with `DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH` before a
file is written.

**What it writes.**

| Path | Holds |
| --- | --- |
| `runtime/*.json` | the six artefacts, in the format each `read_*` function in `operator_inputs.py` accepts, so `read_*(<staging-dir>)` reads them |
| `evidence/instrument_mapping.json` | the full mapping, every record, for review |
| `MANIFEST.json` | every file with its SHA-256, its fingerprint and the binding field it would fill; the target binding; the code commit; the read times and evidence fingerprints; under `evidence.assets.repeated_symbols`, how many symbols were listed more than once and, for each, the asset id kept, its status and the ids set aside. `approved` and `installed` are both `false` |
| `REVIEW.md` | how many symbols were listed more than once and the first of them, routability and exclusion counts beside the reviewed ones, both fingerprints, the per-identity diff (removed, added, changed), whether the reviewed grant covers the staged universe, and the account identity read |

**The diff** is by durable identity. The reviewed instrument mapping is a
summary and does not list every routable record, so routability before is read
from the reviewed universe: a member or `WHOLE_SHARE_ONLY` counts as routable.
A venue that stops listing a reviewed symbol (the `CCO` case) shows as
`Removed`. The universe fingerprint digests the read time, so it changes on
every staging even when membership does not; `REVIEW.md` says so.

**What it refuses.**

- An `--out` inside the operations root.
- A non-empty `--out`, unless `--overwrite` is given.

Both are checked before the venue or the database is read. After the read, an
instrument list that cannot be read, or that lists one symbol with more than
one active asset, is refused with `DEPLOYMENT_VENUE_UNREADABLE` before a file
is written: which of two active assets an order would reach is not chosen. With `--overwrite`
the command's own files are replaced, and anything else in the directory stays
outside the manifest.

It approves nothing. A grant names one exact universe, so a staged universe
that differs from the reviewed one is reported as **not covered**, and a new
grant is the owner's to issue with `deployment-grant`, below.

### Drafting the strategy grant for a staged universe (P1-T11)

```bash
stock-screener paper-ops deployment-grant --staging <staging-dir> --approved-by "<name>"            # plan only
stock-screener paper-ops deployment-grant --staging <staging-dir> --approved-by "<name>" --confirm  # write it
```

A `STRATEGY_DEPLOYMENT_AUTHORIZATION_V2` grant names one exact universe
fingerprint, and that fingerprint digests when the venue was read. So the
reviewed grant `deployment-plan` copies never covers a staged universe, and
`revise_deployment` refuses to bind one. This command drafts the grant for the
universe in a staging directory (`paper_runtime/deployment_grant.py`). Running
it with `--confirm` and the owner's name is the owner's approval; the command
approves nothing on its own. It uses the grant contract unchanged.

**What it reads.** The staging directory only. It reads no venue, no score
store and nothing in the operations root, whose path it uses only to refuse a
staging directory inside it.

**What it verifies, before any write.**

- `MANIFEST.json` is a `PAPER_DEPLOYMENT_STAGING_V1` manifest listing every
  staging artefact at the path its reader reads. The only other row it accepts
  is a grant an earlier draft superseded.
- Every listed file exists inside the staging directory and matches its
  SHA-256.
- Every listed file has a non-empty fingerprint, and digests to it. Each
  operator artefact is read by its own `read_*` function at that fingerprint.
  The risk policy must be what the approved `paper_risk_policy_v2()` in this
  build authors. The instrument mapping is rebuilt from its fields and
  re-digested.
- The strategy the staged grant names is the one this build produces over the
  staged universe, through the production `resolve_strategy`.

**The grant it drafts.**

| Field | Value |
| --- | --- |
| `authorization_id` | `<strategy_version>_PAPER_GRANT_FOR_UNIVERSE_<first 16 hex of the universe fingerprint>` |
| `strategy_id`, `strategy_version`, `strategy_fingerprint` | the strategy this build produces over the staged universe |
| `deployment_universe_version`, `deployment_universe_fingerprint` | the staged universe's |
| `environment`, `authorization_state` | `EXTERNAL_PAPER`, `IN_FORCE` |
| `approved_by` | `--approved-by`, surrounding whitespace removed; required and non-empty |
| `supersedes` | the fingerprint of the grant staging copied |
| `code_commit`, `created_at` | the running build and the system clock |
| `notes` | the SHA-256 of the manifest the grant was drafted from, the staging time and commit, and the grant superseded |

**Without `--confirm`** it prints the grant as it would be written, and the
files it would write. Nothing on disk changes.

**What `--confirm` writes, all inside the staging directory, in this order.**

1. `evidence/superseded_strategy_authorization.json`: the staged grant, byte for
   byte. It is never overwritten: if the file exists, the command refuses.
2. `runtime/strategy_authorization.json`: the drafted grant, through
   `write_strategy_authorization`.
3. `REVIEW.md`: the *Strategy authorisation* section says the grant covers the
   staged universe, who approved it, and which grant it supersedes. The opening
   line no longer says nothing is approved. The other sections are kept.
4. `MANIFEST.json`, last: the `STRATEGY_AUTHORIZATION` row gets the new
   SHA-256, fingerprint and binding field. A `SUPERSEDED_STRATEGY_AUTHORIZATION`
   row is added for the kept grant. Nothing else in the manifest changes;
   `approved` stays `false`.

The manifest is written last, so a directory whose manifest verifies is one
where every write landed. If the write stops part-way, the command and the
install both refuse the directory; see
[known limitations](state/known-limitations.md).

`deployment-install --from <staging-dir>` then installs the drafted grant with
the rest. Run again after success, the command prints `ALREADY COVERED` and
changes nothing. That also holds for any staging whose staged grant already
covers its universe.

**What it refuses.**

| Refusal code | When |
| --- | --- |
| `DEPLOYMENT_GRANT_REFUSED` | an empty `--approved-by`; a staging directory that is absent or inside the operations root; no readable staging manifest; no `REVIEW.md`; a kept superseded grant already where this one's would go; a path the write would follow outside the staging directory; a write that stopped part-way |
| `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` | a listed file missing, outside the directory, or not matching its SHA-256; an empty or wrong fingerprint; an unknown or duplicated manifest row; a risk policy that is not the approved one; a strategy this build does not produce; a staging directory that changed between verification and write |

A missing `--approved-by` is a usage error (exit 2) before anything is read.

### Installing a reviewed deployment (P1-T4)

```bash
stock-screener paper-ops deployment-install --from <staging-dir>            # plan only
stock-screener paper-ops deployment-install --from <staging-dir> --confirm  # install
```

This installs a staging directory `deployment-plan` wrote into the operations
root, and moves the runtime binding from V1 to V4 in one step. The contract is
`PAPER_DEPLOYMENT_INSTALL_V1` (`paper_runtime/deployment_install.py`). It reads
no network and never arms.

**Without `--confirm`** it verifies everything below and prints every file it
would write, in order, and the binding transition. Nothing on disk changes.

**What it verifies, before any write.**

- Every file `MANIFEST.json` lists exists at the path its reader reads, and
  matches its SHA-256.
- Each artefact passes its own `read_*` function at the manifest's fingerprint.
  The risk policy must be exactly what the approved `paper_risk_policy_v2()`
  in this build authors.
- The artefacts agree with each other: the universe came from the staged
  instrument mapping, the capability was proven for that mapping and universe,
  and the symbol mapping is that mapping's routable records.
- The staged grant authorises the strategy it names over the staged universe,
  through the same `require_authorization` check `revise_deployment` makes. The
  reviewed grant never covers a re-staged universe; P1-T11 drafts the grant.
- The manifest was staged against this runtime's active binding.
- The account identity is the bound account's. A V4 binding names its identity
  directly. A V1 binding records only the capability-bearing account digest, so
  the venue binding the staging read the account through
  (`evidence.venue_binding_fingerprint`) must be that digest.
- The runtime is safe to change: not armed, no run holding the lease, no
  decision short of terminal, no unresolved submission intent, and no order in
  the execution journal that has not settled. A store that cannot be read
  refuses.

**What `--confirm` does.**

1. It writes the five artefacts a V4 binding pins: symbol mapping, deployment
   universe, deployment capability, strategy authorisation and account
   identity. Each is checked byte for byte against the staged file.
2. It makes one `revise_deployment` call, straight to V4. The account binding
   digest is the predecessor's recorded value, passed unchanged. The strategy
   moves to the version the grant names (`ALPHATRADER_COMPOUNDER_MONTHLY_V2`).
   The runtime's decision store and execution state are passed in, so in-flight
   authority refuses. No V2 or V3 binding is written, and `rebind_runtime` is
   not used.
3. It writes the risk policy last.

Then it reads the runtime back, checking the binding, the chain and its anchor,
and operator input status. It prints what the root holds in the same lines as
`scripts/verify_operator_runtime.py`, followed by the active binding.

**Why this order.** A V1 binding pins neither the risk policy nor the symbol
mapping. A V4 binding pins the risk policy at composition since P1-T12, to the
approved policy it names
([pinned at composition](#the-risk-policy-is-pinned-at-composition-p1-t12)),
and the install still writes it last. If step 1 fails, the runtime is V1 with
no risk policy. If step 2 fails, it is V4 with no
risk policy. Composition refuses both with `RUNTIME_RISK_POLICY_NOT_AUTHORED`,
and the refusal names which state the runtime is in. Running the same command
again finishes from there.

Under a V1 predecessor this argument holds only while the root has no
`risk_policy.json`. So a V1 root that holds one is refused before any write
(`DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT`), even if it is byte-identical to the
staged policy, and the file is left alone for the owner to decide about. A V4
root's policy is left in place when it is identical to the staged one, and
refused otherwise. A V2 or V3 predecessor is refused.

**Running it again** after success prints `ALREADY INSTALLED` and changes
nothing.

## The deployed runtime (P2.3.1B/C)

`PAPER_OPERATIONS_RUNTIME_BINDING_V1` in `src/stock_screener/paper_runtime/` is
one *deployment* of this control plane: which paper account, which approved
strategy build, which accounting ledger lineage, which execution journal
lineage, which calendar, which schedule. The control plane is reusable; a
runtime is not, and a run that opened the wrong book would reconcile valid
records belonging to something else against the right venue. So the binding is
explicit and checked, and a mismatch fails closed.

The binding's `calendar_fingerprint` and `schedule_fingerprint` are bootstrap
evidence, not checks. `bootstrap-runtime` records the benchmark calendar it
read that day, and a rebind carries both values forward unchanged. Nothing
compares either with the calendar or schedule a run uses.

### Reconciling the book to the venue by security

`AlphaTraderPaperOperationsEnvironment.reconcile` compares the runtime's
accounting book, the venue's positions and the venue's working orders before
every run. The book is replayed from the bound ledger under the bound accounting
engine version, and is keyed by durable identity — `("COMPANY", n)` — never by
ticker. Each venue position's symbol is resolved to an identity through the
environment's symbol mapping and compared with the book's holding under that
key by `position_breaks` in `execution/external/reconciliation.py`, the same
comparison `reconcile_external` uses. Quantities are `Decimal` and are compared
exactly; a fractional quantity that matches reconciles, and any difference is a
break.

| Result key | Counts | Blocks |
| --- | --- | --- |
| `unexpected_remote_orders` | a working order this runtime did not place | yes |
| `unexplained_remote_positions` | a venue position with no mapped identity, or whose identity the book does not hold | yes |
| `position_quantity_mismatches` | a security both sides hold in different quantities | yes |
| `missing_remote_positions` | a security the book holds and the venue does not | yes |

`position_breaks` lists each finding, and `positions_compared` says how many
holdings were compared. Any break makes the verdict `BREAKS_BLOCKING` and
`may_execute` false. Nothing is repaired.

**No mapping, fail closed.** An environment without a mapping cannot attribute a
venue symbol to a security. If either side holds anything, the verdict is
`BREAKS_BLOCKING`, `position_comparison` is `BLOCKED_NO_SYMBOL_MAPPING` and
`blocking_reasons` names the missing mapping. An empty book against an empty
account still reconciles.

**Unreadable book, fail closed.** If the ledger cannot be loaded or replayed,
the verdict is `BREAKS_BLOCKING` whatever the venue holds:
`position_comparison` is `BLOCKED_BOOK_UNREADABLE` and `blocking_reasons` names
the exception type. The integrity check verifies only the hash chain, so a
chain that verifies and a replay that raises is caught here.

Every production construction passes the runtime's bound mapping: `run-due`
through the composition root, which requires one, and `paper-ops runtime-smoke`
and `paper-ops soak arm-v2` through `installed_symbol_mapping`, which pins it to
the binding exactly as the composition root does and returns `None` only where
none has been authored. Both commands print the new counts, and
`persist_reconciliation` keeps the whole result, these keys included, under
`runtime/reconciliations/`. Cash and the execution journal are not compared
here.

### One accounting version on the runtime path (P1-T8)

`replay` defaults to `PORTFOLIO_ACCOUNTING_V1`, and `state_fingerprint` covers
the version, so one ledger has a different fingerprint under V1 and V2. Every
ledger replay under `paper_runtime/` now passes the binding's
`accounting_engine_version` (which the binding requires to be V2):

| Replay | Where | Used for |
| --- | --- | --- |
| The book the plan is sized and bound against | `RuntimeSubmissionAuthority._open_book` | the plan's `book.accounting_state_fingerprint` |
| The book just before the first order | `RuntimeSubmissionAuthority._require_no_drift` | the `STATE_DRIFT_SINCE_APPROVAL` comparison |
| The book reconciled against the venue | `AlphaTraderPaperOperationsEnvironment._accounting_state` | `reconcile` |

Before this, the submission authority replayed under the default. A plan was
labelled V2 but bound to a V1 fingerprint, while fill admission and the
execution engine replay under V2. The drift check compared two V1 digests, so it
never misfired, but the plan's label and digest described different books.
`tests/unit/test_p1_t8_replay_version.py` reads the package source and fails on
any `replay(...)` call under `paper_runtime/` that does not pass the binding's
version.

`tests/integration/test_p1_t8_end_to_end_cycle.py` runs one monthly cycle
through `compose_operations` and the real coordinator, against a temporary root,
an in-memory score store and a scripted paper venue, with sockets disabled:

1. 2026-10-30 at 16:00 ET: the decision is recorded and nothing is submitted.
2. 2026-11-02 at 09:35 ET: three orders are submitted. One fills in two
   executions and one fills half and is still working, so the batch has not
   settled and nothing is admitted yet (P1-T10, below).
3. 2026-11-03 at 12:00 ET: the half-filled order expired at the close. The run
   settles the batch before its gates, every execution is admitted, and the
   observation reconciles `RECONCILED` with three positions compared and no
   breaks.

### Every fill admitted once, in execution-time order (P1-T10)

A batch of market orders fills on the venue's clock, not the runtime's. Two
facts made admitting fills order by order, in the one read after the last order
was sent, unsafe:

- **Fills from different orders interleave.** The book and the execution journal
  both refuse an event that takes effect before the last one they hold. With
  order A filling at 09:35:10 and 09:35:30 and order B at 09:35:20, admitting
  all of A first made B a regression, and the run failed with
  `ACCOUNTING_ADMISSION_FAILED` after its orders were at the venue.
- **A fill reported after that read was never admitted.** Nothing else on the
  runtime path read fills, so the book stayed short, and since P1-T1 a short
  book is a blocking break.

`RUNTIME_FILL_SETTLEMENT_V1` (`RuntimeSubmissionAuthority.settle`,
`paper_runtime/settlement.py`) settles a batch as a whole:

1. An order is **outstanding** while the execution journal does not hold it
   terminal with every fill applied.
2. The venue is asked about each outstanding order. The batch settles only when
   every order is terminal there (filled, cancelled, expired or rejected) and
   its listed executions add up to the quantity the venue reports filled. One
   read that lists fewer is "not visible yet", never "did not fill".
3. Until then nothing of the batch is admitted, and no run waits for it. There is
   no polling loop and no timeout.
4. Once it settles, every fill of the batch is ordered by execution instant
   (ties broken by the venue's execution id), rehearsed on a copy of the ledger
   under the binding's accounting version, and only then admitted. An order the
   venue expired, cancelled or rejected is recorded with the matching existing
   journal event (`ORDER_EXPIRED` with its residual, `ORDER_CANCELLED`,
   `ORDER_REJECTED`).

Admission stays exactly once: the ledger ignores an event id it already holds,
`FILL_INGESTED` records `DUPLICATE_IGNORED` for a re-presented fill, and a
settlement interrupted part-way is completed, not repeated.

**Who settles.** The execution run settles its batch right after the last order
if the batch is already settled at the venue. Every later run settles first:
the coordinator asks the environment to `settle_outstanding_fills` while reading
back local state, before the health gates. So a batch that settled after its
execution run reaches the book before that later run compares the book with the
venue. It runs in every mode, because booking what the venue already filled is
not a broker mutation, and always under the run lease. The ledger and the
execution journal have no file lock of their own, so the lease is what stops two
processes appending the same fill. If another run holds the lease, nothing is
settled and `NO_OVERLAPPING_RUN` blocks the run. A decision stays
`EXECUTION_SUBMITTED` until its batch
settles and then becomes `EXECUTION_COMPLETED`. `expire_pending_executions` no
longer marks a submitted decision `EXECUTION_MISSED`, because its orders reached
the venue inside the window.

**Reconciliation while a batch settles.** While orders are outstanding, the venue
may lead the book on their securities by up to their quantity: up to the
outstanding buys, down to the outstanding sells. A difference inside that band
is reported under `pending_position_findings`, naming the orders. It is not a
break. Any difference outside the band is a break. The verdict is
`PENDING_SETTLEMENT` with `may_execute` true, and the new keys are
`pending_settlement_orders` and `positions_pending_settlement`. Once nothing is
outstanding, any remaining difference is a blocking break, as before.

A working order the runtime placed is now recognised as its own. The adapter
derives each client order id from the local order id alone (`ssx1-` plus a
digest), and ownership was tested against the runtime id, which no derived id
starts with. So every order left working counted as an
`unexpected_remote_orders` break. Ownership is now the derived id of an order in
the runtime's own execution journal.

| Refusal | When | What happens |
| --- | --- | --- |
| `FILL_ADMISSION_WOULD_REGRESS` | a fill takes effect before an event the book or the execution journal already holds | nothing of the batch is written; in a later run the reconciliation names it as a blocking reason and the run is `BLOCKED`; in the execution run the decision is recorded `EXECUTION_SUBMITTED` and the refusal is raised |
| `FILL_ADMISSION_REFUSED` | accounting would refuse a fill for another reason, or a fill's time cannot be read | as above |
| `FILLS_AWAITING_SETTLEMENT` | an execution run finds an earlier batch still outstanding | no new plan is sized against a book still owed fills |

Limits:

- **An order the journal holds `SUBMITTED` but unacknowledged keeps its batch
  open** until its submission is resolved. That condition already blocks
  through `remote_state_unknown`.
- **An order the venue reports terminal but the journal cannot close stays
  outstanding.** Two cases are known: a venue reporting `filled` for less than
  the runtime ordered, and an order rejected after it part-filled, since the
  lifecycle has no move from `PARTIALLY_FILLED` to `REJECTED`. It is listed in
  the settlement outcome, and no new plan is sized while it stands.

  Since P1-T18 every settlement that finds one opens a `BLOCKING` incident,
  `ORDER_STUCK_OUTSTANDING`, naming the local order, its client order id, the
  venue's status and the state the journal holds. Its id is derived from the
  code, the client order id and the account, so finding the same order again
  re-detects the one incident and reopens it if it was resolved. The run that
  finds it is then blocked by `NO_BLOCKING_INCIDENT`, so the operator sees the
  order rather than a bare `FILLS_AWAITING_SETTLEMENT` every month. Only an
  operator resolves it, with `paper-ops incident resolve`. Nothing is forced
  into the record: the lifecycle's transitions are unchanged.

### The journal compared with the venue, order by order (P1-T5)

Reconciliation compares three records: the book, the venue, and the runtime's
own journal of what it sent and had filled. Until P1-T5 the third was reported
as `journal_comparison: NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD`.

**No record was added.** The execution journal already holds what the
comparison needs, at the generation the binding names, in a hash chain with a
head anchor:

| Event | Carries | Written |
| --- | --- | --- |
| `ORDER_CREATED` | the order: identity, side, quantity | before the order is sent |
| `ORDER_ACKNOWLEDGED` | that the venue accepted it | when the venue answered with it |
| `ORDER_FILLED` | each execution and its quantity | when its batch settles |
| `FILL_APPLIED` | the ledger event the fill became, and **no quantity** | after the book admits it |

The derived ledger gives, per order, the quantity sent and
`cumulative_filled_quantity`. `FILL_APPLIED` is unchanged: the position lives in
the book alone.

**What is compared** (`paper_runtime/journal_comparison.py`). Every order the
journal holds is matched, by its derived client order id, against the venue's
order history since the bootstrap epoch. The adapter lists that history once
per reconciliation with `orders_submitted_after`:

| Page | Query on `GET /v2/orders` |
| --- | --- |
| first | `status=all`, `direction=asc`, `limit=500`, `after=<bootstrap epoch>` |
| each next | the same, with `after_order_id=<last order of the page before>` in place of `after` |

A page shorter than 500 is the last. Alpaca refuses `after_order_id` combined
with `after` or `until`, so a later page carries the cursor alone. A full page
whose last order gives no new cursor is refused rather than read again.

Only a journaled order the listing gives no single answer for is asked about by
itself, with `read_order`. That covers an order the listing does not carry, since
a missing row is not the venue saying it has no such order. It also covers an
order two pages carry with different content, since the pages are read at
different moments and neither row is chosen. An order repeated unchanged is one
answer. So for `n` orders submitted since the epoch, one reconciliation's
comparison reads `n // 500 + 1` pages, plus one request per such order, where
it made one per journaled order. A failed read is retried as every read
is. Venue orders the journal does not hold are not compared here; open ones
are already counted as `unexpected_remote_orders`.

The two are compared by `order_breaks`
(`execution/external/reconciliation.py`), the order comparison
`reconcile_external` also uses. It is the reviewed rule, made public as
`position_breaks` was, and `reconcile_external` decides exactly what it did.
The runtime adds three things:

- **Unsettled orders are pending.** A batch's fills reach the journal only once
  every order of it is terminal at the venue, so the venue leads the journal on
  an outstanding order by design. `REMOTE_FILL_MISSING_LOCAL` and
  `REMOTE_ORDER_MISMATCH` on an outstanding order go to
  `journal_pending_findings`. On a settled order they stand.
- **An acknowledged order the venue does not know blocks.** The reviewed rule
  flags a local order the venue lacks only once it has fills
  (`LOCAL_FILL_MISSING_REMOTE`). An order the journal holds `ACKNOWLEDGED`,
  `PARTIALLY_FILLED`, `FILLED` or `EXPIRED` with nothing filled, which the
  venue reports it does not have, is `REMOTE_ORDER_NOT_FOUND`, blocking.
- **A record that cannot be trusted is never "no orders".** Each of these is a
  blocking reason:

  | Condition | Why it blocks |
  | --- | --- |
  | `generation.json` is missing | the bootstrap writes it so an absent journal and an empty one differ |
  | a record does not parse or its chain does not verify | the journal is refused, not read without it |
  | the head anchor is not `CONSISTENT` or `RECOVERY_REQUIRED` | its completeness is unestablished |
  | an intent recorded since the bootstrap epoch names an order the journal lacks | every order is journaled before its intent is written, so the journal is missing orders |
  | a page of the order history cannot be read, is not a list of orders, or gives no new cursor | the pages before it are not the whole history; no order is then asked about by itself |
  | the venue cannot be asked about an order | not knowing is not agreement |

  Intents recorded before the epoch, such as the P2.2E canary's, are not the
  runtime's and are not checked.

**What it reports.** The reconciliation result carries:

| Key | Holds |
| --- | --- |
| `journal_comparison` | `RECONCILED`, `PENDING_SETTLEMENT`, `BREAKS_WARNING` or `BREAKS_BLOCKING` |
| `journal_comparison_policy` | `EXTERNAL_PAPER_THREE_WAY_RECONCILIATION_V1` |
| `journal_source` | `RUNTIME_EXECUTION_JOURNAL` |
| `journal_orders_compared` | how many journaled orders were compared |
| `journal_breaks` | the findings that stand, most severe first |
| `journal_blocking_breaks` | how many of them block |
| `journal_pending_findings` | findings an outstanding order explains, each naming it |
| `journal_blocking_reasons` | why the journal or the venue could not be trusted |

A blocking break or a blocking reason makes `may_execute` false and the verdict
`BREAKS_BLOCKING`, and each reason appears in `blocking_reasons` prefixed
`journal comparison:`. A warning is reported and blocks nothing. An order that
ended part-filled, such as a DAY order expiring with quantity outstanding,
carries the reviewed `REMOTE_ORDER_MISMATCH` warning on every reconciliation
after it.

**Cash is not compared.** The runtime has never compared it, and the reviewed
rule's tolerance is zero, so every cent of difference would block. A tolerance
is an owner decision.

### Pacing venue requests (P1-T13)

Alpaca allows an account 200 requests a minute, counting every call, and
answers 429 above that. A 429 on a read fails the read. A 429 on an order
submission is ambiguous, because the venue may or may not have acted, so the
order becomes an unresolved submission that blocks every later run until it is
resolved. An execution run sends its whole batch at once. For `N` orders with
an empty journal and nothing outstanding, the run makes:
- 3 account reads, 2 positions reads and 2 open-order reads;
- `N` order submissions;
- after the batch, `N` order reads, plus a fills read for each order already
  terminal.

That is more than 200 requests for any batch over about 100 orders.

**Every request the certified transport sends is paced.**
`AlpacaPaperHttpTransport` holds a `RequestPacer` (`execution/external/pacing.py`),
and each request waits on it immediately before it is sent:

| Source | Rule |
| --- | --- |
| the budget | no more than `ALPACA_PAPER_REQUESTS_PER_MINUTE` (default 180) requests in any rolling 60 seconds |
| the venue's count | when a response reports `X-Ratelimit-Remaining` at 5 or fewer (`VENUE_REMAINING_FLOOR`), nothing more is sent until `X-Ratelimit-Reset`, and never for longer than 60 seconds |

The pacer only waits. It does not drop, reorder or repeat a request, so the
transport still makes one request per call. A response without the rate-limit
headers is paced by the budget alone. The headers are read for pacing only.
They are not recorded among the response's allow-listed headers, because the
remaining count changes on every response and would change every evidence
fingerprint with it.

**Reads back off before a retry.** `read_with_retry` still tries a read at most
three times. Between attempts, a paced transport waits:
- until the venue's reset, when the failed response gave one;
- otherwise for 1 second, then 2.

Every wait, pacing and back-off alike, is recorded on the reply as
`waited_seconds` and on `ExternalReadEvidence`, outside the fingerprint.

**Submissions are never retried.** An order submission is paced before it is
sent, once. A 429 on it is still ambiguous and is resolved by reading the
order, as before.

At the default budget, an execution run of about 183 orders and the reads
around it takes a few minutes.

**A batch the window cannot send is refused whole.**
- **The rule:** each order is one submission. At the budget, the execution
  window has room for `budget × minutes left before it closes` orders.
- **The check:** `RuntimeSubmissionAuthority` compares the sized plan with that
  room immediately after planning, before the plan is authorised, journaled or
  sent.
- **The refusal:** a plan with more orders is refused as
  `BATCH_EXCEEDS_EXECUTION_WINDOW`, and no order is sent. A batch sent in part
  would leave the rest unplaced, with no later run to send them, because a
  missed slot is never backfilled.
- **Not counted:** the reads around the batch. Settlement after it need not
  finish inside the window.
- **Where the figures come from:** composition gives the authority the
  transport pacer's budget and the slot's `window_closes_at`.

### Decision and execution are different events

`PAPER_OPERATIONS_SCHEDULE_V1_1` adds purpose-tagged slots beside V1 rather than
reinterpreting it — V1 run ids are unchanged byte for byte, which
`test_a_v1_run_id_is_unchanged_by_the_purpose_parameter` asserts directly. A
session can hold an execution near the open and an observation at midday with
distinct run ids; that is not duplicate scheduling. The schedule refuses to be
configured with an execution slot later in the day than its decision slot,
because that would let a month-end decision execute on the data that produced
it.

| Purpose | When | May mutate |
| --- | --- | --- |
| `STRATEGY_DECISION` | month-end session, 16:00 ET | no |
| `STRATEGY_EXECUTION` | next session, 09:35 ET | yes, under every gate |
| `SESSION_OBSERVATION` | any other session, 12:00 ET | no |

### A decision run declares the cross-section it reads (P1-T2)

`REQUIRED_INPUTS_PRESENT` and `REQUIRED_INPUTS_FRESH` used to pass over an empty
list in production, because nothing gave the runtime a score date. Now
`compose_operations` hands the environment the slot and the same `bundle_for`
reader the strategy is given, and a `STRATEGY_DECISION` slot declares one
required input:

| Field | Value |
| --- | --- |
| `name` | `compounder_score_cross_section` |
| `as_of` | the session the stored rows describe (every date they carry, joined, if they disagree) |
| `source_fingerprint` | the bundle's own `fingerprint()` over the stored rows; empty when nothing could be read |
| `policy` | `SessionFreshnessPolicy`: fresh only when `as_of` is exactly the slot's session |

| Case | Gate result |
| --- | --- |
| no snapshot for the session, no reader, or the reader fails | `REQUIRED_INPUTS_PRESENT` blocks with `REQUIRED_OPERATIONAL_INPUT_MISSING` |
| the cross-section belongs to another session | `REQUIRED_INPUTS_FRESH` blocks with `STALE_OPERATIONAL_INPUT` |
| the session's snapshot is stored | both pass; the run report records the input |

Since P1-T9 the `REQUIRED_INPUTS_PRESENT` detail also says why the input is
missing, because each cause needs a different repair. The check's name, code and
pass/fail are unchanged.

| Cause | Detail names | Operator action |
| --- | --- | --- |
| no reader was composed | "no score reader was composed for this run" | a composition fault, not a data problem |
| the store could not be read | "the score store could not be read (`<ExceptionType>`)" | repair access to the database. Only the exception's type is shown, because its message can carry a connection string |
| the store refused for another strategy reason | "the score store could not be read as a cross-section [`<code>`]" | the stored data is not usable as it stands |
| the session has no snapshot | "the score store holds no snapshot for session `<date>`" | run the daily pass for that session. A rerun in the same slot does nothing: the blocked run is final for its slot and `run-due` reports it as `RUN_ALREADY_COMPLETED`. The next slot is the next chance |

The reason is carried on `OperationalInput.missing_reason`, which defaults to
empty. It is not part of the `INPUTS_FROZEN` record or the run report's input
list, so both are unchanged.

Freshness here is a property of the session, not a number of seconds. A seconds
window would be a limit nobody approved, so the rule is stated directly. The
`INPUTS_FROZEN` journal record keeps `max_age_seconds: null` and a
`required_session` for this input. Records for seconds-bounded inputs are
unchanged.

Observation and execution runs declare no inputs and behave as they did before.
Their health record now says `no inputs are required for <purpose>` instead of
passing with no explanation. In `EXTERNAL_PAPER` a blocked input gate stops the
run before the planner, so the strategy is never asked. In `OBSERVE_ONLY` the
coordinator does not stop on health, so the strategy's own `load_bundle` check
remains what refuses a decision with no snapshot.

**A strategy refusal is a blocked run (P1-T9).** That `OBSERVE_ONLY` refusal used
to escape `paper-ops run-due` as a traceback, leaving the run with no terminal
state. The coordinator now takes `refusals`, the exception types its planner
raises to refuse a run, from whoever builds it. The composition root declares
`StrategyError`, so `paper_operations` still imports nothing from `strategies`.
A declared refusal ends the run in the existing `BLOCKED` state: the
`RUN_STATE_CHANGED` detail starts with the refusal's code (for example
`STRATEGY_INPUT_INCOMPLETE:`) and `RUN_COMPLETED` says `status BLOCKED`. The
refusal is then re-raised. `run-due` prints one line, `BLOCKED: <code>: …`, and
exits 1; a `StrategyError` raised while composing prints `STOPPED: …`. Any other
exception still surfaces unchanged. `run-due` now reads the instant that picks
its slot from the same clock it hands the coordinator.

**Every run that did not complete exits 1 (P1-T16).** A run can also end
`BLOCKED`, `KILLED`, `PAUSED` or `MISSED` without raising, for example every run
while the switch is not `ACTIVE`. `run-due` used to print that status and exit 0,
so the tick logged `ok` and sent no alert. Now any status other than
`COMPLETED_NO_ACTION`, `COMPLETED_PAPER_EXECUTION` or `COMPLETED_OBSERVE_ONLY`
ends with one line after the run summary, and the command exits 1:

- `BLOCKED: <status>: <reason>` for `BLOCKED`, `KILLED`, `PAUSED` and `MISSED`.
  The tick alerts on it once as a block and does not retry;
- `FAILED: <status>: <reason>` for any other status. Since P1-T18 a run refused
  after an order reached the venue ends `FAILED` (below).

The status and the reason are the run report's own `status` and `blockers`.
A slot that already ran reports its recorded status again, as
`RUN_ALREADY_COMPLETED`, so re-running a blocked slot exits 1 again; it does not
retry it. "No slot is due" still exits 0.

**A runtime refusal is a recorded run, and never a clean block after an order
(P1-T18).** The composition root declared only `StrategyError`, so a
`RuntimeBindingError` from the planner or the submission authority escaped the
coordinator: `run-due` printed one line and exited 1, but the run journal never
said why and the run stayed in `PLANNING`. The root now declares
`RuntimeBindingError` too. What the coordinator records depends on whether the
run cleared an order for the venue, which it reads from its own journal, not
from the exception's type: the authority records the gate's permit before every
order, so a run with no permit sent nothing.

- **Nothing cleared.** The run ends `BLOCKED` with the refusal's code, exactly
  as a strategy refusal does, and `run-due` prints `BLOCKED: <code>: …` and
  exits 1.
- **An order cleared.** The run passes through `EXECUTING` and ends `FAILED`.
  The transition table has no edge from `EXECUTING` to `BLOCKED`, because a
  block means a gate stopped the run before anything was sent. The report
  carries the orders sent and the refusal as its first blocker, the second
  saying the run is not a clean block, and `run-due` prints
  `FAILED: FAILED: <code>: …` and exits 1. The tick alerts once and retries
  nothing. A later invocation of the slot finds it finished, as
  `RUN_ALREADY_COMPLETED`, so the orders are never sent again. The same applies
  to an `OperationsError` that would have blocked the run, such as the gate
  refusing the second order of a batch on an incident opened after the first.

Which `RuntimeBindingError` codes can arrive after an order:

| Raised | Codes | After an order? |
| --- | --- | --- |
| The planner, before calling the submission authority | `OPERATIONS_MODE_FORBIDS_MUTATION`, `RUNTIME_STRATEGY_NOT_RESOLVABLE`, `RUNTIME_STRATEGY_MISMATCH`, `SCORE_SNAPSHOT_UNAVAILABLE`, `DECISION_NOT_FOUND`, `DECISION_TAMPERED`, `DECISION_NOT_YET_EXECUTABLE`, `DECISION_EXECUTION_WINDOW_MISSED`, `DECISION_ALREADY_EXECUTED`, `RUNTIME_BINDING_INVALID` (no authority) | never |
| The submission authority, before its order loop | `OPERATIONS_MODE_FORBIDS_MUTATION`, `RISK_POLICY_NOT_BOUND`, `RUNTIME_STRATEGY_NOT_RESOLVABLE`, `RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED`, `RUNTIME_DEPLOYMENT_CAPABILITY_UNPROVEN`, `RUNTIME_IDENTITY_NOT_IN_DEPLOYMENT_UNIVERSE`, `FILLS_AWAITING_SETTLEMENT`, `RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY`, `BATCH_EXCEEDS_EXECUTION_WINDOW`, `STATE_DRIFT_SINCE_APPROVAL`; and `FILL_ADMISSION_REFUSED`, `FILL_ADMISSION_WOULD_REGRESS`, `RUNTIME_BINDING_INVALID` from settling an *earlier* batch | never |
| The settlement of the batch just sent, re-raised by the planner once the decision is recorded `EXECUTION_SUBMITTED` | `FILL_ADMISSION_REFUSED`, `FILL_ADMISSION_WOULD_REGRESS`, `RUNTIME_BINDING_INVALID` (a fill with no single owner) | **always** |

The last three codes are the only ones that name both cases, which is why the
coordinator reads the journal rather than the code.

### Risk reduces; risk never expands

A strategy expresses desired exposure, risk decides permitted exposure, and
execution acts only on the permitted set. A risk reduction is therefore *not* a
divergence to block on — blocking would mean the risk engine could only be
obeyed when it agreed. `RISK_MAY_REDUCE_NEVER_EXPAND_STRATEGY_AUTHORITY_V1` is
the frozen rule: risk may reduce any requested exposure to zero, and may never
give this strategy positive exposure to a security it did not request, nor raise
one above the request. Either of those raises
`RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY` and execution is refused rather than
trimmed, because trimming would hide it.

When risk reduces every request to zero the outcome is
`COMPLETED_NO_ACTION_RISK_CONSTRAINED` — a valid recorded result, not a
strategy failure. Nothing is forced and no other name is increased.

The desired-to-permitted mapping is written down beside the decision, because
risk's answer depends on the book and the policy at that instant and is not
reconstructable from the decision alone. The `StrategyDecision` itself is never
rewritten: making it look as though risk had selected fewer names would destroy
the only evidence of what the strategy wanted.

### The risk policy is pinned at composition (P1-T12)

The risk policy is the only sizing authority. `compose_operations` reads
`runtime/risk_policy.json` against the policy the active binding names, as it
reads the symbol mapping, universe, capability, grant and account identity
against theirs. A file that is not that policy is refused with
`RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`, and the message names the file's
digest and the bound policy's digest. Nothing is substituted.

The pin cannot compare the binding's field with the file directly. Three digests
describe one policy:

| Digest | Over | Used by |
| --- | --- | --- |
| `PaperRiskPolicy.fingerprint()` | the owner's approval: contract version, environment, engine version, authorisation, the limits as approved | the binding's `risk_policy_fingerprint`, and the staging manifest's `RISK_POLICY` row |
| `RiskPolicy.fingerprint()` | the engine policy, every limit it applies, including the drawdown ladder, volatility ceiling, ADV fractions and correlation controls | the pin |
| `fingerprint_of(RiskPolicy.body())` | the engine policy without those loss controls | what the submission authority records in its transformations; not used by the pin |

The file holds the engine policy and none of the approval's own fields, so the
binding's value cannot be recomputed from it. `bound_risk_policy_fingerprint`
(`paper_runtime/deployment.py`) finds the approval by that value among the
approved policies this build ships, `paper_risk_policy_v2()` and
`paper_risk_policy()`. The file must then digest to that approval's engine form
on `RiskPolicy.fingerprint()`. A binding that names any other policy is refused
with the same code: nothing can show the file is the one it names.

- **A V1 binding** names no risk policy and reads the file unpinned, as it reads
  every artefact.
- **`paper_risk_policy_v2()`**, the policy `deployment-install` binds, declares
  no field unrepresentable, so its pin covers every limit.
- **`paper_risk_policy()`**, the earlier approval, declares `max_positions`
  unrepresentable. Its engine could not hold the owner's NO CAP, so an operator
  states a substitute, and no binding records it. That one field is read from
  the file. Every other limit is pinned.

`composition_readiness` reports the refusal as `ready: false` with the code in
`detail`. Its `operator_inputs` block lists the artefact in `refused`. Given a
binding, `operator_input_status` reads every present artefact that binding pins
at its pin, the risk policy and the symbol mapping alike, and lists each one
refused. Without a binding it reports presence only, as before.

Since P1-T18 the two screens read before arming check the same pins.
`paper-ops runtime-status` and `deployment-install`'s runtime summary both pass
the active binding, so a file refused at its pin reads
`operator inputs : REFUSED AT PIN ['RISK_POLICY']; composition refuses this
runtime`, followed by the reader's code and reason, rather than `COMPLETE`.

### Two timing differences from the research convention

Both are recorded as fingerprinted profiles rather than left to be discovered,
and both are conservative — they cost return rather than manufacturing it.

**`OPERATIONAL_COMPOUNDER_SCORE_AVAILABILITY_V1`.** A decision at the month-end
16:00 ET close may only use evidence admissible at that instant, so the score
must have been computed before the close — and a score computed before the close
can only have read the *previous* session's closing prices. Verified against
production rows: `score_date=2026-08-26` was computed at 07:40 UTC (03:40 ET)
and the newest stored price bar was 2026-08-25. The research convention says
"signal at the last session's close", which is unreachable prospectively without
computing after the cutoff and claiming it as the cutoff's input.

**`OPERATIONAL_EXECUTION_TIMING_V1`.** Execution runs at 09:35 ET, not at the
opening auction. No market-on-open order, pre-open submission or auction
semantics were added to imitate an opening print; doing that to chase backtest
equivalence would be a new execution contract needing its own phase.

**Therefore no direct paper-versus-backtest performance comparison is
authorised.** The deployment decides on older information and executes later in
the session than the convention assumes, so a difference in outcome is not
evidence about the strategy. An apples-to-apples comparison needs a research run
using operational timing.

### A missed slot is a fact, not a retry

A missed decision is never taken the next morning: that decision would be made
on information the close did not contain. A missed execution is never filled
later — and because a decision left in `PENDING_EXECUTION` is one the next
scheduler tick would submit, `expire_pending_executions` moves it to the
terminal `EXECUTION_MISSED` *actively*, before any slot is considered. That is
what makes "never late" a property of the store rather than a hope about
scheduling.

## Known limitations

- **Coordinated local rollback is undetectable.** As above, and the same limit
  applies to the execution journal and the accounting ledger.
- **Operational control is not execution quality.** This plane can establish
  that a run was permitted, reconciled and recorded. It says nothing about
  whether the orders it permitted were good ones.
- **A soak has not been run.** The control plane is complete and tested offline;
  no multi-day unattended paper operation has happened yet. That is P2.4.
