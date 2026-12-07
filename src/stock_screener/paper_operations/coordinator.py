"""The run pipeline: recover, gate, act, verify — in that order, every time.

This is where the package's rules meet. The sequence is not a convenience; each
step exists because the step after it would be unsafe without it.

**Recover before deciding.** A process that starts and immediately plans has no
idea whether the previous run submitted anything. So the journal is read, the
run id is derived, and an existing run for the same slot is resumed rather than
duplicated.

**Gate before acting, and gate again before every order.** Health at T0 says
nothing about T0 plus ten minutes. The kill switch is re-read before each
submission — not cached — because the entire value of a persistent switch is
that the *next* check sees it. An operator who kills mid-run must not have to
wait for the run to finish.

**Never substitute.** A missing input is not zero, a stale input is not fresh
enough, an unreachable venue is not a reason to use the local simulator, and a
missed slot is not something to run late. Each of those substitutions would make
a run succeed where it should have stopped, which is the only kind of bug that
matters here.

The coordinator has no authority of its own. It does not choose targets, size
orders, or decide what a fill means — it asks the existing layers and records
what they said. The callbacks it takes are how that stays true: planning and
submission are supplied by the caller, so this module cannot invent either.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from .errors import Code, OperationsError
from .health import HealthCheck, HealthState, PaperOperationsHealthReport
from .incidents import IncidentSeverity, IncidentStore
from .kill_switch import KillState, KillSwitchStore
from .leases import RunLeaseStore
from .models import OperationsMode, RunState, RunStatus, SessionFreshnessPolicy
from .reports import PaperOperationsRunReport, paper_operations_manifest
from .run_journal import OperationsRunJournal, RunEventType

if TYPE_CHECKING:
    from datetime import datetime

    from .arming import ArmingStore
    from .clock import Clock
    from .models import OperationalInput

__all__ = [
    "OperationsEnvironment",
    "PaperOperationsCoordinator",
    "RunOutcome",
    "SubmissionGate",
]


class OperationsEnvironment(Protocol):
    """What the coordinator asks the rest of the system.

    A protocol rather than a concrete dependency, so this module cannot reach
    into execution or accounting and cannot become a second authority over
    either. Everything it learns, it learns by asking.
    """

    def verify_local_integrity(self) -> dict[str, Any]:
        """Verify the execution journal and the accounting ledger.

        Returns:
            What was established.

        Raises:
            Exception: If either does not verify. The coordinator treats that as
                critical: a ledger that does not verify means the system has
                lost track of what is true.
        """
        ...

    def prove_paper_environment(self) -> dict[str, Any]:
        """Prove the venue is the certified paper account.

        Returns:
            The proof, including the account binding fingerprint.
        """
        ...

    def reconcile(self) -> dict[str, Any]:
        """Run the three-way reconciliation.

        Returns:
            The verdict and findings.
        """
        ...

    def required_inputs(self) -> tuple[OperationalInput, ...]:
        """The inputs this run depends on, with their freshness declared.

        Returns:
            The inputs. An empty tuple means the run declares none, which is
            different from a missing required input.
        """
        ...

    def accounting_state_fingerprint(self) -> str:
        """The book's current state fingerprint.

        Returns:
            The fingerprint.
        """
        ...


@runtime_checkable
class OperationalSlot(Protocol):
    """What the coordinator needs from a scheduled slot.

    Structural rather than nominal, because two schedule types legitimately
    produce slots: the P2.3 `ScheduledSlot` (one run per session) and the V1.1
    `StrategySlot` (a decision and an execution in one session). The coordinator
    gates runs and does not care which, but it does care that both answer the
    same questions — and that is the part that was never checked.

    `due_at` takes no argument here on purpose. The two schedules' own `due_at`
    methods have different signatures — the strategy schedule needs a purpose as
    well as a session — so reaching a slot's due time through
    `slot.schedule.due_at(slot.session)` type-errored on every run the
    production CLI made. The fix was to ask the slot, which knows its own
    purpose, and this protocol is what keeps it fixed.
    """

    @property
    def session(self) -> str:
        """The market session this slot belongs to."""
        ...

    def due_at(self) -> datetime:
        """When this slot becomes due."""
        ...

    def run_id(self, *, account_binding_fingerprint: str, mode: OperationsMode) -> str:
        """This slot's derived run id."""
        ...


@runtime_checkable
class OperationalSchedule(Protocol):
    """What the coordinator needs from a schedule.

    Deliberately narrow: four members, no `due_at`. A schedule that cannot
    answer these cannot drive a coordinated run, and one that answers more is
    free to.
    """

    @property
    def schedule_id(self) -> str:
        """Which schedule."""
        ...

    def fingerprint(self) -> str:
        """Its digest."""
        ...

    def slot_for(self, now: str) -> Any:
        """The slot open at an instant, or None."""
        ...

    def missed_slot_for(self, now: str) -> Any:
        """The most recent slot whose window closed unused, or None."""
        ...


@dataclass
class SubmissionGate:
    """The checks that run immediately before every single order.

    Separate from the run-level health check on purpose. A run-level check
    establishes that the system was fit to begin; this establishes that it is
    still fit *now*, one order later. The two are different claims and the
    second is the one that catches an operator killing a run mid-flight.

    Attributes:
        kill_store: The persistent control state. Re-read, never cached.
        incidents: The incident store, re-read for new blocking findings.
        checks_performed: How many times this gate ran. Reported so a test can
            assert it ran once per order rather than once per run.
    """

    kill_store: KillSwitchStore
    incidents: IncidentStore
    checks_performed: int = 0

    def require(self, *, context: str, expected_account: str) -> None:
        """Refuse a submission unless every immediate condition still holds.

        Args:
            context: What is being submitted.
            expected_account: The account binding the run is bound to.

        Raises:
            OperationsError: `PAPER_OPERATIONS_KILLED`,
                `PAPER_OPERATIONS_PAUSED`,
                `KILLED_WITH_UNRESOLVED_REMOTE_ORDER`,
                `OPERATIONS_ACCOUNT_BINDING_MISMATCH` or
                `BLOCKED_OPEN_INCIDENT`.
        """
        self.checks_performed += 1
        switch = self.kill_store.current()
        switch.require_submission_permitted(context=context)
        if (
            switch.account_binding_fingerprint
            and switch.account_binding_fingerprint != expected_account
        ):
            raise OperationsError(
                Code.OPERATIONS_ACCOUNT_BINDING_MISMATCH,
                f"{context}: the control state governs a different account binding "
                "than this run is bound to",
            )
        blocking = self.incidents.blocking()
        if blocking:
            raise OperationsError(
                Code.BLOCKED_OPEN_INCIDENT,
                f"{context}: {len(blocking)} blocking incident(s) are open "
                f"({[incident.reason_code for incident in blocking]}). A run that was "
                "healthy when it started is not thereby healthy now",
            )


@dataclass
class RunOutcome:
    """What one coordinated run produced.

    Attributes:
        report: The run report.
        manifest: The operational manifest.
        health: The gate's verdict.
        recovered: Whether this invocation resumed an existing run rather than
            starting one.
    """

    report: PaperOperationsRunReport
    manifest: dict[str, Any]
    health: PaperOperationsHealthReport | None = None
    recovered: bool = False

    @property
    def external_mutations(self) -> int:
        """How many mutating requests the run made."""
        return self.report.external_mutations

    def as_json(self) -> dict[str, Any]:
        """Return the outcome as a JSON-safe mapping."""
        return {
            "report": self.report.as_json(),
            "manifest": self.manifest,
            "health": self.health.as_json() if self.health else None,
            "recovered": self.recovered,
        }


@dataclass
class PaperOperationsCoordinator:
    """Runs a scheduled operational slot, gating every step.

    Attributes:
        root: The operational root.
        clock: The operational clock.
        schedule: When runs are due.
        environment: How to ask the rest of the system what is true.
        code_commit: Which build is running.
        refusals: The exception types the caller's planner raises to refuse a
            run — a strategy declining to decide, for instance. One of them is
            recorded as a `BLOCKED` run carrying its message, which names its
            code, and then re-raised for the caller to report. Declared by the
            caller rather than imported here, so this module stays ignorant of
            the layers it gates. Nothing else is caught: an unexpected error
            still surfaces.
    """

    root: Any
    clock: Clock
    schedule: OperationalSchedule
    environment: OperationsEnvironment
    arming: ArmingStore
    code_commit: str = ""
    refusals: tuple[type[Exception], ...] = ()
    _journal: OperationsRunJournal = field(init=False)
    _kill: KillSwitchStore = field(init=False)
    _incidents: IncidentStore = field(init=False)
    _leases: RunLeaseStore = field(init=False)

    def __post_init__(self) -> None:
        """Open the operational stores."""
        self._journal = OperationsRunJournal(self.root)
        self._kill = KillSwitchStore(self.root)
        self._incidents = IncidentStore(self.root)
        self._leases = RunLeaseStore(self.root)

    # -- accessors -----------------------------------------------------------

    @property
    def journal(self) -> OperationsRunJournal:
        """The append-only operational journal."""
        return self._journal

    @property
    def kill_store(self) -> KillSwitchStore:
        """The persistent control state."""
        return self._kill

    @property
    def incidents(self) -> IncidentStore:
        """The incident store."""
        return self._incidents

    @property
    def leases(self) -> RunLeaseStore:
        """The run lease store."""
        return self._leases

    # -- the pipeline --------------------------------------------------------

    def run_due(
        self,
        *,
        mode: OperationsMode,
        plan_and_submit: Any = None,
    ) -> RunOutcome:
        """Run the slot that is due now, if one is, gating every step.

        Args:
            mode: The mode to run in. `OBSERVE_ONLY` makes zero mutations.
            plan_and_submit: A callable the caller supplies to do the planning
                and submission, given a `SubmissionGate`. Supplied rather than
                implemented here so the coordinator cannot invent a target, an
                order or a fill — it gates, and somebody else decides.

        Returns:
            The outcome. A blocked or missed run is a normal outcome, reported
            rather than raised: a gate refusing is the system working.
        """
        now = self.clock.iso()
        slot = self.schedule.slot_for(now)
        if slot is None:
            return self._missed_or_not_due(now=now, mode=mode)

        account = self._account_fingerprint()
        run_id = slot.run_id(account_binding_fingerprint=account, mode=mode)

        # Idempotency first: a second invocation for the same slot must find the
        # first run, not become a competitor.
        recorded = self._journal.last_state_of(run_id)
        if recorded in {
            RunState.COMPLETED,
            RunState.BLOCKED,
            RunState.KILLED,
            RunState.MISSED,
            RunState.FAILED,
        }:
            return self._already_finished(run_id=run_id, slot=slot, mode=mode, state=recorded)

        return self._execute(
            run_id=run_id,
            slot=slot,
            mode=mode,
            account=account,
            now=now,
            resumed=recorded is not None,
            plan_and_submit=plan_and_submit,
        )

    def _account_fingerprint(self) -> str:
        """The account binding this coordinator operates on.

        Returns:
            The fingerprint, from the paper proof rather than from
            configuration.
        """
        try:
            proof = self.environment.prove_paper_environment()
        except Exception:
            return ""
        return str(proof.get("account_binding_fingerprint", ""))

    def _missed_or_not_due(self, *, now: str, mode: OperationsMode) -> RunOutcome:
        """Record a missed slot, or report that nothing is due.

        A missed slot is recorded and never run. An order planned against
        yesterday's prices and risk state is not a late version of yesterday's
        decision — it is a new, unreviewed one wearing an old authorisation.

        Args:
            now: The operational instant.
            mode: The mode that was requested.

        Returns:
            The outcome.
        """
        missed = self.schedule.missed_slot_for(now)
        if missed is None:
            return self._bare_outcome(
                run_id="",
                session="",
                mode=mode,
                status=RunStatus.BLOCKED,
                blockers=(f"{Code.OPERATIONS_RUN_NOT_DUE}: no slot is due at {now}",),
            )
        account = self._account_fingerprint()
        run_id = missed.run_id(account_binding_fingerprint=account, mode=mode)
        if self._journal.last_state_of(run_id) is None:
            self._journal.append(
                clock=self.clock,
                event_type=RunEventType.RUN_SCHEDULED,
                run_id=run_id,
                detail=f"slot {missed.session} was due at {missed.due_at()}",
            )
            self._journal.append(
                clock=self.clock,
                event_type=RunEventType.RUN_STATE_CHANGED,
                run_id=run_id,
                from_state=RunState.SCHEDULED,
                to_state=RunState.MISSED,
                detail=(
                    "the execution window closed before this process looked. The run "
                    "is recorded as missed and is never run late: yesterday's plan is "
                    "not a late version of yesterday's decision"
                ),
            )
        return self._bare_outcome(
            run_id=run_id,
            session=missed.session,
            mode=mode,
            status=RunStatus.MISSED,
            scheduled_for=missed.due_at().isoformat(),
            blockers=(
                f"{Code.MISSED_OPERATIONAL_RUN}: the window for {missed.session} closed "
                "before this process looked; nothing is backfilled",
            ),
        )

    def _already_finished(
        self, *, run_id: str, slot: OperationalSlot, mode: OperationsMode, state: RunState
    ) -> RunOutcome:
        """Report an existing finished run rather than starting another.

        Args:
            run_id: The run.
            slot: Its slot.
            mode: The mode.
            state: The state it finished in.

        Returns:
            The outcome, marked recovered.
        """
        status = {
            RunState.COMPLETED: RunStatus.COMPLETED_NO_ACTION,
            RunState.BLOCKED: RunStatus.BLOCKED,
            RunState.KILLED: RunStatus.KILLED,
            RunState.MISSED: RunStatus.MISSED,
            RunState.FAILED: RunStatus.FAILED,
        }[state]
        outcome = self._bare_outcome(
            run_id=run_id,
            session=slot.session,
            mode=mode,
            status=status,
            scheduled_for=slot.due_at().isoformat(),
            blockers=(
                f"{Code.RUN_ALREADY_COMPLETED}: run {run_id} already finished as "
                f"{state}; this invocation is a no-op rather than a second run",
            ),
        )
        outcome.recovered = True
        return outcome

    def _bare_outcome(
        self,
        *,
        run_id: str,
        session: str,
        mode: OperationsMode,
        status: RunStatus,
        blockers: tuple[str, ...] = (),
        health: PaperOperationsHealthReport | None = None,
        scheduled_for: str = "",
    ) -> RunOutcome:
        """Build an outcome for a run that did not act.

        Args:
            run_id: The run.
            session: Its session.
            mode: The mode.
            status: How it ended.
            blockers: Why.
            health: The gate's verdict, when one was taken.
            scheduled_for: When the slot was due, ISO-8601. Passed in by the
                caller that holds the slot rather than re-derived here: this
                method is also reached when nothing is due, and there is then
                no slot whose due time could be asked for.

        Returns:
            The outcome.
        """
        switch = self._kill.current()
        report = PaperOperationsRunReport(
            run_id=run_id,
            schedule_id=self.schedule.schedule_id,
            session=session,
            mode=mode,
            status=status,
            scheduled_for=scheduled_for,
            started_at=self.clock.iso(),
            ended_at=self.clock.iso(),
            health_before=str(health.state) if health else "",
            external_mutations=0,
            kill_state=str(switch.state),
            incidents=tuple(incident.incident_id for incident in self._incidents.open_incidents()),
            blockers=blockers,
        )
        return RunOutcome(
            report=report,
            manifest=self._manifest(run_id=run_id, health=health),
            health=health,
        )

    def _manifest(
        self, *, run_id: str, health: PaperOperationsHealthReport | None, **extra: str
    ) -> dict[str, Any]:
        """Build the operational manifest for a run.

        Args:
            run_id: The run.
            health: The gate's verdict.
            extra: Additional bindings.

        Returns:
            The manifest.
        """
        grant = None
        try:
            grant = self.arming.current()
        except OperationsError:
            grant = None
        anchor = self._journal.read_anchor() or {}
        return paper_operations_manifest(
            run_id=run_id,
            schedule_fingerprint=self.schedule.fingerprint(),
            authorization_fingerprint=grant.fingerprint() if grant else "",
            kill_state_fingerprint=self._kill.current().fingerprint(),
            health_fingerprint=health.fingerprint() if health else "",
            incident_set_fingerprint=self._incidents.fingerprint(),
            account_binding_fingerprint=self._account_fingerprint(),
            operations_journal_head=str(anchor.get("head_hash", "")),
            code_commit=self.code_commit,
            **extra,
        )

    def evaluate_health(
        self, *, run_id: str, mode: OperationsMode, account: str, now: str
    ) -> PaperOperationsHealthReport:
        """Evaluate every required gate, collecting failures rather than raising.

        Args:
            run_id: The run.
            mode: The mode.
            account: The expected account binding.
            now: The operational instant.

        Returns:
            The report. Checks that could not run are reported as not reached
            rather than assumed passed.
        """
        checks: list[HealthCheck] = []

        switch = self._kill.current()
        checks.append(
            HealthCheck(
                name="KILL_SWITCH_ACTIVE",
                passed=switch.state is KillState.ACTIVE,
                state=HealthState.BLOCKED,
                reason_code=(
                    Code.PAPER_OPERATIONS_KILLED
                    if switch.state.is_killed
                    else Code.PAPER_OPERATIONS_PAUSED
                    if switch.state is KillState.PAUSED
                    else ""
                ),
                detail=f"control state is {switch.state} ({switch.reason_code})",
            )
        )
        checks.append(
            HealthCheck(
                name="CONTROL_STATE_VERIFIED",
                passed=switch.reason_code != Code.CONTROL_STATE_UNVERIFIABLE,
                state=HealthState.UNHEALTHY,
                reason_code=Code.CONTROL_STATE_UNVERIFIABLE,
                detail=switch.detail,
            )
        )

        armed = False
        grant_detail = "no authorization is present; the safe default is not armed"
        try:
            grant = self.arming.current()
            if grant is not None:
                grant.require(mode=mode, now=now, account_fingerprint=account)
                armed = True
                grant_detail = ""
        except OperationsError as exc:
            grant_detail = str(exc)
        checks.append(
            HealthCheck(
                name="OPERATIONS_ARMED",
                passed=armed,
                state=HealthState.BLOCKED,
                reason_code=Code.PAPER_OPERATIONS_NOT_ARMED,
                detail=grant_detail,
            )
        )

        try:
            integrity = self.environment.verify_local_integrity()
            checks.append(
                HealthCheck(
                    name="EXECUTION_JOURNAL_VERIFIED",
                    passed=bool(integrity.get("execution_journal_verified", False)),
                    state=HealthState.UNHEALTHY,
                    reason_code=Code.BLOCKED_LOCAL_INTEGRITY,
                    detail=str(integrity.get("execution_detail", "")),
                )
            )
            checks.append(
                HealthCheck(
                    name="ACCOUNTING_LEDGER_VERIFIED",
                    passed=bool(integrity.get("accounting_ledger_verified", False)),
                    state=HealthState.UNHEALTHY,
                    reason_code=Code.BLOCKED_LOCAL_INTEGRITY,
                    detail=str(integrity.get("accounting_detail", "")),
                )
            )
        except Exception as exc:
            for name in ("EXECUTION_JOURNAL_VERIFIED", "ACCOUNTING_LEDGER_VERIFIED"):
                checks.append(
                    HealthCheck(
                        name=name,
                        passed=False,
                        state=HealthState.UNHEALTHY,
                        reason_code=Code.BLOCKED_LOCAL_INTEGRITY,
                        detail=f"{type(exc).__name__}: local records did not verify",
                    )
                )

        try:
            self._journal.verify()
            checks.append(HealthCheck(name="OPERATIONS_JOURNAL_VERIFIED", passed=True))
        except OperationsError as exc:
            checks.append(
                HealthCheck(
                    name="OPERATIONS_JOURNAL_VERIFIED",
                    passed=False,
                    state=HealthState.UNHEALTHY,
                    reason_code=exc.code,
                    detail=str(exc),
                )
            )

        try:
            proof = self.environment.prove_paper_environment()
            checks.append(
                HealthCheck(
                    name="PAPER_ENVIRONMENT_PROVEN",
                    passed=bool(proof.get("proven", False)),
                    state=HealthState.BLOCKED,
                    reason_code="BROKER_ENVIRONMENT_NOT_PROVEN_PAPER",
                    detail=str(proof.get("detail", "")),
                )
            )
            checks.append(
                HealthCheck(
                    name="ACCOUNT_BINDING_MATCHED",
                    passed=str(proof.get("account_binding_fingerprint", "")) == account
                    and bool(account),
                    state=HealthState.BLOCKED,
                    reason_code="BROKER_ACCOUNT_MISMATCH",
                    detail="the venue answered for a different account binding",
                )
            )
            checks.append(HealthCheck(name="PROVIDER_REACHABLE", passed=True))
        except Exception as exc:
            checks.append(
                HealthCheck(
                    name="PROVIDER_REACHABLE",
                    passed=False,
                    state=HealthState.BLOCKED,
                    reason_code=Code.BLOCKED_PROVIDER_UNAVAILABLE,
                    detail=(
                        f"{type(exc).__name__}: the paper venue could not be reached. "
                        "The local deterministic broker is NOT used as a fallback — "
                        "the venue is bound for the run"
                    ),
                )
            )
            for name in ("PAPER_ENVIRONMENT_PROVEN", "ACCOUNT_BINDING_MATCHED"):
                checks.append(
                    HealthCheck(
                        name=name,
                        passed=False,
                        state=HealthState.BLOCKED,
                        reason_code=Code.BLOCKED_PROVIDER_UNAVAILABLE,
                        detail="not established: the venue could not be reached",
                    )
                )

        try:
            reconciliation = self.environment.reconcile()
            verdict = str(reconciliation.get("verdict", ""))
            checks.append(
                HealthCheck(
                    name="STARTUP_RECONCILIATION_CLEAN",
                    passed=bool(reconciliation.get("may_execute", False)),
                    state=HealthState.BLOCKED,
                    reason_code=Code.BLOCKED_RECONCILIATION_BREAK,
                    detail=f"three-way reconciliation is {verdict}",
                )
            )
            checks.append(
                HealthCheck(
                    name="NO_REMOTE_STATE_UNKNOWN",
                    passed=not reconciliation.get("remote_state_unknown", False),
                    state=HealthState.BLOCKED,
                    reason_code=Code.BLOCKED_REMOTE_STATE_UNKNOWN,
                    detail=(
                        "a submission's state at the venue is unresolved. Operations "
                        "are blocked for this whole account, not just the affected "
                        "name: there may be a working order nobody is tracking"
                    ),
                )
            )
            checks.append(
                HealthCheck(
                    name="NO_UNEXPECTED_REMOTE_ORDER",
                    passed=int(reconciliation.get("unexpected_remote_orders", 0)) == 0,
                    state=HealthState.BLOCKED,
                    reason_code=Code.BLOCKED_RECONCILIATION_BREAK,
                    detail="the venue holds an order this system did not place",
                )
            )
            checks.append(
                HealthCheck(
                    name="NO_UNEXPLAINED_REMOTE_POSITION",
                    passed=int(reconciliation.get("unexplained_remote_positions", 0)) == 0,
                    state=HealthState.BLOCKED,
                    reason_code=Code.BLOCKED_RECONCILIATION_BREAK,
                    detail="the venue holds a position this book does not account for",
                )
            )
        except Exception as exc:
            for name in (
                "STARTUP_RECONCILIATION_CLEAN",
                "NO_REMOTE_STATE_UNKNOWN",
                "NO_UNEXPECTED_REMOTE_ORDER",
                "NO_UNEXPLAINED_REMOTE_POSITION",
            ):
                checks.append(
                    HealthCheck(
                        name=name,
                        passed=False,
                        state=HealthState.BLOCKED,
                        reason_code=Code.BLOCKED_RECONCILIATION_BREAK,
                        detail=f"{type(exc).__name__}: reconciliation did not complete",
                    )
                )

        inputs = self.environment.required_inputs()
        # An empty declaration passes both input checks — observation and
        # execution read no input that has a freshness — but it says so. A bare
        # pass over nothing is indistinguishable from a pass over evidence, and
        # missing safety evidence must never read as a clean result.
        undeclared = (
            f"no inputs are required for {self._purpose_at(now)}; nothing was declared, "
            "so nothing was checked"
            if not inputs
            else ""
        )
        absent = [row for row in inputs if not row.source_fingerprint]
        missing = [row.name for row in absent]
        # Why each one is missing, where the environment knows: an operator
        # repairs an unreadable store and reruns a pass for a session with no
        # snapshot, and one undifferentiated "missing" sends them to guess.
        reasons = "".join(
            f" {row.name}: {row.missing_reason}." for row in absent if row.missing_reason
        )
        checks.append(
            HealthCheck(
                name="REQUIRED_INPUTS_PRESENT",
                passed=not missing,
                state=HealthState.BLOCKED,
                reason_code=Code.REQUIRED_OPERATIONAL_INPUT_MISSING,
                detail=(
                    f"missing: {missing}.{reasons} A required input has no source; no "
                    "value is guessed and no other session's input is substituted"
                    if missing
                    else undeclared
                ),
            )
        )
        stale = [row.name for row in inputs if not row.is_fresh(now)]
        checks.append(
            HealthCheck(
                name="REQUIRED_INPUTS_FRESH",
                passed=not stale,
                state=HealthState.BLOCKED,
                reason_code=Code.STALE_OPERATIONAL_INPUT,
                detail=(
                    f"stale: {stale}. An input existing is not evidence that it still "
                    "describes the market"
                    if stale
                    else undeclared
                ),
            )
        )

        checks.append(
            HealthCheck(
                name="SESSION_ELIGIBLE",
                passed=self.schedule.slot_for(now) is not None,
                state=HealthState.BLOCKED,
                reason_code=Code.OPERATIONS_SESSION_NOT_ELIGIBLE,
                detail="no scheduled slot is open at this instant",
            )
        )
        holder = self._leases.held_by()
        checks.append(
            HealthCheck(
                name="NO_OVERLAPPING_RUN",
                passed=holder in {None, run_id},
                state=HealthState.BLOCKED,
                reason_code=Code.RUN_ALREADY_ACTIVE,
                detail=f"run {holder} holds the mutation lease",
            )
        )

        return PaperOperationsHealthReport.from_incidents(
            self._incidents.open_incidents(),
            checks=tuple(checks),
            evaluated_at=now,
            run_id=run_id,
            account_binding_fingerprint=account,
        )

    def _record_inputs_frozen(self, *, run_id: str, now: str) -> None:
        """Record the operational inputs this run depends on, as they were.

        Each source's `as_of`, its digest and its freshness verdict. A stale
        source is recorded as stale rather than omitted: the gate that asks
        "did an execution happen on stale data" needs both halves, and absence
        of an input record cannot distinguish "fresh" from "never checked".

        Args:
            run_id: The run.
            now: The operational instant.
        """
        from stock_screener.execution import fingerprint_of

        try:
            inputs = self.environment.required_inputs()
        except Exception as exc:
            self._journal.append(
                clock=self.clock,
                event_type=RunEventType.INPUTS_FROZEN,
                run_id=run_id,
                detail=f"{type(exc).__name__}: the required inputs could not be read",
                evidence=(("inputs", "UNREADABLE"),),
            )
            return
        sources = [_frozen_source(row, now) for row in inputs]
        body: dict[str, Any] = {"evaluated_at": now, "sources": sources}
        stale = [str(row["name"]) for row in sources if not row["fresh"]]
        missing = [str(row["name"]) for row in sources if not row["present"]]
        self._journal.append(
            clock=self.clock,
            event_type=RunEventType.INPUTS_FROZEN,
            run_id=run_id,
            detail=(
                f"{len(inputs)} source(s); stale {stale}; missing {missing}"
                if (stale or missing)
                else f"{len(inputs)} source(s), all fresh and present"
            ),
            evidence=(
                ("inputs", fingerprint_of(body)),
                ("stale_count", str(len(stale))),
                ("missing_count", str(len(missing))),
            ),
        )

    def _purpose_at(self, now: str) -> str:
        """Name what the run due at `now` is for, for an operator to read.

        Args:
            now: The operational instant.

        Returns:
            The slot's purpose where its schedule tags one, otherwise a plain
            description. The P2.3 schedule's slots carry no purpose.
        """
        slot = self.schedule.slot_for(now)
        purpose = getattr(slot, "purpose", None)
        return str(purpose) if purpose else "this run"

    def _record_reconciled(self, *, run_id: str, now: str) -> None:
        """Record the three-way reconciliation verdict and persist its report.

        Both are done: the journal entry links the verdict to this run, and
        `write_reconciliation` keeps the report itself. That method existed
        with no caller, which is why no soak gate could read a reconciliation
        result.

        Args:
            run_id: The run.
            now: The operational instant.
        """
        from stock_screener.execution import fingerprint_of

        try:
            result = self.environment.reconcile()
        except Exception as exc:
            self._journal.append(
                clock=self.clock,
                event_type=RunEventType.RECONCILED,
                run_id=run_id,
                detail=f"{type(exc).__name__}: reconciliation did not complete",
                evidence=(("reconciliation", "UNREACHABLE"),),
            )
            return
        body = {
            "evaluated_at": now,
            "verdict": str(result.get("verdict", "")),
            "may_execute": bool(result.get("may_execute", False)),
            "remote_state_unknown": bool(result.get("remote_state_unknown", False)),
            "unexpected_remote_orders": int(result.get("unexpected_remote_orders", 0)),
            "unexplained_remote_positions": int(result.get("unexplained_remote_positions", 0)),
        }
        self._journal.append(
            clock=self.clock,
            event_type=RunEventType.RECONCILED,
            run_id=run_id,
            detail=(
                f"{body['verdict']}; may_execute={body['may_execute']}; "
                f"unexpected orders {body['unexpected_remote_orders']}; "
                f"unexplained positions {body['unexplained_remote_positions']}; "
                f"remote_state_unknown={body['remote_state_unknown']}"
            ),
            evidence=(
                ("reconciliation", fingerprint_of(body)),
                # The verdict and the counts go in the evidence, not only into
                # the prose detail. A gate that has to parse a sentence to find
                # out whether reconciliation passed is a gate that will one day
                # read the wrong sentence.
                ("verdict", str(body["verdict"])),
                ("may_execute", str(body["may_execute"])),
                ("remote_state_unknown", str(body["remote_state_unknown"])),
                ("unexpected_remote_orders", str(body["unexpected_remote_orders"])),
                ("unexplained_remote_positions", str(body["unexplained_remote_positions"])),
            ),
        )
        persist = getattr(self.environment, "persist_reconciliation", None)
        if persist is not None:
            with contextlib.suppress(Exception):
                # The verdict is already journaled above, so failing to keep
                # the fuller report costs detail rather than the safety fact.
                persist(result=result, run_id=run_id, now=now)

    def _escalate(self, *, health: PaperOperationsHealthReport, run_id: str, account: str) -> None:
        """Open incidents for what health found, killing on critical conditions.

        The frozen critical list decides what kills. Everything else blocks.
        Escalating ordinary trouble — a stale input, an unreachable provider — to
        a state that needs operator recovery would train an operator to clear
        kills without reading them, which is worse than not having one.

        Args:
            health: The gate's verdict.
            run_id: The run.
            account: The account binding.
        """
        for check in health.failures:
            if not check.reason_code:
                continue
            severity = IncidentStore.severity_for(check.reason_code)
            self._incidents.record(
                clock=self.clock,
                reason_code=check.reason_code,
                severity=severity,
                subject=check.name,
                account_fingerprint=account,
                detail=check.detail,
                run_id=run_id,
                local_evidence_fingerprint=health.fingerprint(),
            )
            if severity is IncidentSeverity.CRITICAL:
                self._kill.kill(
                    clock=self.clock,
                    reason_code=check.reason_code,
                    detail=(
                        f"automatically killed by {check.name}: the system has lost "
                        "track of what is true. No position is liquidated"
                    ),
                    account_binding_fingerprint=account,
                    changed_by="AUTOMATIC",
                )
                self._journal.append(
                    clock=self.clock,
                    event_type=RunEventType.KILL_OBSERVED,
                    run_id=run_id,
                    detail=f"critical condition {check.reason_code} activated the kill switch",
                )

    def _execute(
        self,
        *,
        run_id: str,
        slot: OperationalSlot,
        mode: OperationsMode,
        account: str,
        now: str,
        resumed: bool,
        plan_and_submit: Any,
    ) -> RunOutcome:
        """Run the pipeline for one slot.

        Args:
            run_id: The derived run id.
            slot: The slot.
            mode: The mode.
            account: The account binding.
            now: The operational instant.
            resumed: Whether this resumes an existing run.
            plan_and_submit: The caller's planning and submission callable.

        Returns:
            The outcome.
        """
        state = self._journal.last_state_of(run_id) or RunState.SCHEDULED
        if not resumed:
            self._journal.append(
                clock=self.clock,
                event_type=RunEventType.RUN_SCHEDULED,
                run_id=run_id,
                detail=f"slot {slot.session} in mode {mode}",
            )
            state = self._advance(run_id, state, RunState.RECOVERING, "reading back local state")
        accounting_before = ""
        try:
            accounting_before = self.environment.accounting_state_fingerprint()
        except Exception:
            accounting_before = ""

        # Part of reading back local state: an environment that settles orders
        # an earlier run left at the venue does so now, before the gates judge
        # the book against the venue. Optional, and asked rather than reached
        # into — the coordinator learns nothing about fills, it only lets the
        # environment finish recording what has already happened. A refusal is
        # the environment's to report through its reconciliation.
        self._settle_under_lease(run_id=run_id, account=account, now=now)

        if state is RunState.RECOVERING:
            state = self._advance(run_id, state, RunState.HEALTH_CHECK, "evaluating gates")

        health = self.evaluate_health(run_id=run_id, mode=mode, account=account, now=now)
        self._journal.append(
            clock=self.clock,
            event_type=RunEventType.HEALTH_EVALUATED,
            run_id=run_id,
            detail=f"health is {health.state}",
            evidence=(("health", health.fingerprint()),),
        )
        # Record the two safety facts the soak gates need and nothing else
        # durably held: what the inputs actually were, and what reconciliation
        # actually said. Both are written whether they passed or failed —
        # evidence that a stale input blocked a run is as important as evidence
        # that a fresh one permitted it, and a store that only kept the clean
        # cases would show an unblemished record of exactly what it failed to
        # record.
        self._record_inputs_frozen(run_id=run_id, now=now)
        self._record_reconciled(run_id=run_id, now=now)
        self._escalate(health=health, run_id=run_id, account=account)

        switch = self._kill.current()
        if not switch.may_submit:
            state = self._advance(
                run_id, state, RunState.KILLED, f"control state is {switch.state}"
            )
            return self._finish(
                run_id=run_id,
                slot=slot,
                mode=mode,
                status=RunStatus.KILLED,
                health=health,
                accounting_before=accounting_before,
                blockers=(f"{switch.state}: {switch.reason_code}",),
            )

        if not health.may_mutate and mode.may_mutate:
            state = self._advance(run_id, state, RunState.BLOCKED, f"health is {health.state}")
            return self._finish(
                run_id=run_id,
                slot=slot,
                mode=mode,
                status=RunStatus.BLOCKED,
                health=health,
                accounting_before=accounting_before,
                blockers=tuple(f"{check.name}: {check.reason_code}" for check in health.failures),
            )

        state = self._advance(run_id, state, RunState.RECONCILING, "three-way reconciliation")
        state = self._advance(run_id, state, RunState.READY, "every gate passed")

        lease_held = False
        if mode.may_mutate:
            self._leases.acquire(
                run_id=run_id, account_binding_fingerprint=account, clock=self.clock
            )
            lease_held = True

        gate = SubmissionGate(kill_store=self._kill, incidents=self._incidents)
        planned: dict[str, Any] = {}
        try:
            state = self._advance(run_id, state, RunState.PLANNING, "building an authorised plan")
            if plan_and_submit is not None:
                planned = (
                    plan_and_submit(
                        run_id=run_id,
                        mode=mode,
                        gate=gate,
                        account=account,
                        journal=self._journal,
                        clock=self.clock,
                    )
                    or {}
                )
            if mode.may_mutate and int(planned.get("orders_submitted", 0)):
                state = self._advance(run_id, state, RunState.EXECUTING, "submitting")
                state = self._advance(run_id, state, RunState.VERIFYING, "ingesting fills")
            status = (
                RunStatus.COMPLETED_OBSERVE_ONLY
                if not mode.may_mutate
                else RunStatus.COMPLETED_PAPER_EXECUTION
                if int(planned.get("orders_submitted", 0))
                else RunStatus.COMPLETED_NO_ACTION
            )
            state = self._advance(run_id, state, RunState.COMPLETED, f"finished as {status}")
        except OperationsError as exc:
            terminal = (
                RunState.KILLED
                if exc.code
                in {
                    Code.PAPER_OPERATIONS_KILLED,
                    Code.PAPER_OPERATIONS_PAUSED,
                    Code.KILLED_WITH_UNRESOLVED_REMOTE_ORDER,
                }
                else RunState.BLOCKED
            )
            sent = self._orders_sent(run_id)
            if terminal is RunState.BLOCKED and sent is not None:
                return self._failed_after_sending(
                    run_id=run_id,
                    state=state,
                    slot=slot,
                    mode=mode,
                    health=health,
                    accounting_before=accounting_before,
                    refusal=exc,
                    sent=sent,
                    gate=gate,
                    recovered=resumed,
                )
            self._advance(run_id, state, terminal, str(exc))
            return self._finish(
                run_id=run_id,
                slot=slot,
                mode=mode,
                status=(RunStatus.KILLED if terminal is RunState.KILLED else RunStatus.BLOCKED),
                health=health,
                accounting_before=accounting_before,
                blockers=(str(exc),),
                planned=planned,
                gate=gate,
                recovered=resumed,
            )
        except self.refusals as exc:
            # A declared refusal is a blocked run, not a crash: it ends in the
            # existing BLOCKED state with the refusal's own message, so the run
            # journal says what stopped it. It is then re-raised, because the
            # caller is the one that reports it to an operator.
            #
            # Unless an order already went out. A refusal raised after the
            # first order of a batch reached the venue — a settlement refusal
            # of the batch just sent — is not a gate refusing before anything
            # happened, and a clean BLOCKED would say nothing was sent. The run
            # journal decides, not the exception's type.
            sent = self._orders_sent(run_id)
            if sent is not None:
                return self._failed_after_sending(
                    run_id=run_id,
                    state=state,
                    slot=slot,
                    mode=mode,
                    health=health,
                    accounting_before=accounting_before,
                    refusal=exc,
                    sent=sent,
                    gate=gate,
                    recovered=resumed,
                )
            self._advance(run_id, state, RunState.BLOCKED, str(exc))
            self._finish(
                run_id=run_id,
                slot=slot,
                mode=mode,
                status=RunStatus.BLOCKED,
                health=health,
                accounting_before=accounting_before,
                blockers=(str(exc),),
                planned=planned,
                gate=gate,
                recovered=resumed,
            )
            raise
        finally:
            if lease_held:
                self._leases.release(run_id=run_id, clock=self.clock)

        return self._finish(
            run_id=run_id,
            slot=slot,
            mode=mode,
            status=status,
            health=health,
            accounting_before=accounting_before,
            planned=planned,
            gate=gate,
            recovered=resumed,
        )

    def _orders_sent(self, run_id: str) -> int | None:
        """Whether this run cleared an order for the venue, from its own journal.

        The submission authority records the gate's permit *before* each order
        is sent, and that record is mandatory, so a run with no permit sent
        nothing. A permit or an `ORDER_SUBMITTED` record means an order may
        have reached the venue; the count is of the orders recorded as sent.
        Read from the journal rather than from the exception, because a missing
        count is not a zero.

        Args:
            run_id: The run.

        Returns:
            `None` when nothing was cleared to send; otherwise how many orders
            the journal records as sent, which may be zero if the order the
            gate permitted was refused before its request.
        """
        cleared = False
        submitted = 0
        for entry in self._journal.entries_for(run_id):
            if entry.event_type is RunEventType.ORDER_SUBMITTED:
                cleared = True
                submitted += 1
            elif entry.event_type is RunEventType.SUBMISSION_GATE_CHECKED and (
                ("permitted", "True") in entry.evidence
            ):
                cleared = True
        return submitted if cleared else None

    def _failed_after_sending(
        self,
        *,
        run_id: str,
        state: RunState,
        slot: OperationalSlot,
        mode: OperationsMode,
        health: PaperOperationsHealthReport,
        accounting_before: str,
        refusal: Exception,
        sent: int,
        gate: SubmissionGate,
        recovered: bool,
    ) -> RunOutcome:
        """Record a refusal raised after orders were cleared for the venue.

        The run passes through `EXECUTING`, which is where orders are sent, and
        ends `FAILED`: the transition table has no edge from `EXECUTING` to
        `BLOCKED`, because a block means a gate refused before anything was
        sent. The report carries the orders sent, and the refusal's own message
        names its code. Reported rather than raised, so `run-due` prints one
        `FAILED:` line from the run's own status.

        Args:
            run_id: The run.
            state: Where the run was when the refusal arrived.
            slot: Its slot.
            mode: The mode.
            health: The gate's verdict.
            accounting_before: The book before.
            refusal: What was raised.
            sent: The orders the journal records as sent.
            gate: The submission gate.
            recovered: Whether this resumed an existing run.

        Returns:
            The outcome, `FAILED`.
        """
        if state is RunState.PLANNING:
            state = self._advance(
                run_id,
                state,
                RunState.EXECUTING,
                f"{sent} order(s) reached the venue before the refusal",
            )
        self._advance(run_id, state, RunState.FAILED, str(refusal))
        return self._finish(
            run_id=run_id,
            slot=slot,
            mode=mode,
            status=RunStatus.FAILED,
            health=health,
            accounting_before=accounting_before,
            blockers=(
                str(refusal),
                f"{sent} order(s) reached the venue before this refusal; the run is "
                "not a clean block",
            ),
            planned={"orders_submitted": sent, "external_mutations": sent},
            gate=gate,
            recovered=recovered,
        )

    def _settle_under_lease(self, *, run_id: str, account: str, now: str) -> None:
        """Let the environment settle earlier fills, holding the run lease.

        Settlement appends to the accounting ledger and the execution journal,
        and neither has a file lock of its own: the lease is the only thing
        that stops two processes appending the same fill, which would leave a
        book that no longer replays. So the lease is taken for this step in
        every mode, including one that never mutates the venue. If another run
        holds it, nothing is settled and `NO_OVERLAPPING_RUN` blocks this run,
        exactly as it would have; a crashed holder is recovered first, never
        overtaken. A lease this run already held is left held.

        Args:
            run_id: The run.
            account: The account binding the lease covers.
            now: The operational instant.

        Raises:
            OperationsError: Whatever the lease store raises other than
                `RUN_ALREADY_ACTIVE`.
        """
        settle = getattr(self.environment, "settle_outstanding_fills", None)
        if not callable(settle):
            return
        already_held = self._leases.held_by() == run_id
        try:
            self._leases.acquire(
                run_id=run_id, account_binding_fingerprint=account, clock=self.clock
            )
        except OperationsError as exc:
            if exc.code == Code.RUN_ALREADY_ACTIVE:
                return
            raise
        try:
            settle(run_id=run_id, now=now, journal=self._journal, clock=self.clock)
        finally:
            if not already_held:
                self._leases.release(run_id=run_id, clock=self.clock)

    def _advance(self, run_id: str, current: RunState, proposed: RunState, detail: str) -> RunState:
        """Record a legal state transition.

        Args:
            run_id: The run.
            current: Where it is.
            proposed: Where it goes.
            detail: Why.

        Returns:
            The new state.

        Raises:
            OperationsError: `INVALID_OPERATIONS_RUN_TRANSITION` if the edge is
                not legal, checked before anything is written.
        """
        self._journal.append(
            clock=self.clock,
            event_type=RunEventType.RUN_STATE_CHANGED,
            run_id=run_id,
            from_state=current,
            to_state=proposed,
            detail=detail,
        )
        return proposed

    def _finish(
        self,
        *,
        run_id: str,
        slot: OperationalSlot,
        mode: OperationsMode,
        status: RunStatus,
        health: PaperOperationsHealthReport,
        accounting_before: str,
        blockers: tuple[str, ...] = (),
        planned: dict[str, Any] | None = None,
        gate: SubmissionGate | None = None,
        recovered: bool = False,
    ) -> RunOutcome:
        """Build and record the run's final report.

        Args:
            run_id: The run.
            slot: Its slot.
            mode: The mode.
            status: How it ended.
            health: The gate's verdict.
            accounting_before: The book before.
            blockers: Why it stopped, when it did.
            planned: What the caller's planner reported.
            gate: The submission gate, for its check count.
            recovered: Whether this resumed an existing run.

        Returns:
            The outcome.
        """
        rows = planned or {}
        accounting_after = ""
        try:
            accounting_after = self.environment.accounting_state_fingerprint()
        except Exception:
            accounting_after = ""
        switch = self._kill.current()
        report = PaperOperationsRunReport(
            run_id=run_id,
            schedule_id=self.schedule.schedule_id,
            session=slot.session,
            mode=mode,
            status=status,
            scheduled_for=slot.due_at().isoformat(),
            started_at=health.evaluated_at,
            ended_at=self.clock.iso(),
            health_before=str(health.state),
            reconciliation_before=str(rows.get("reconciliation_before", "")),
            reconciliation_after=str(rows.get("reconciliation_after", "")),
            inputs=self.environment.required_inputs(),
            planned_orders=int(rows.get("planned_orders", 0)),
            orders_submitted=int(rows.get("orders_submitted", 0)),
            orders_filled=int(rows.get("orders_filled", 0)),
            would_submit=tuple(rows.get("would_submit", ())),
            external_mutations=int(rows.get("external_mutations", 0)),
            execution_manifest_fingerprint=str(rows.get("execution_manifest_fingerprint", "")),
            accounting_before=accounting_before,
            accounting_after=accounting_after,
            kill_state=str(switch.state),
            incidents=tuple(incident.incident_id for incident in self._incidents.open_incidents()),
            blockers=blockers,
        )
        self._journal.append(
            clock=self.clock,
            event_type=RunEventType.RUN_COMPLETED,
            run_id=run_id,
            detail=f"status {status}",
            evidence=(("run_report", report.fingerprint()),),
        )
        return RunOutcome(
            report=report,
            manifest=self._manifest(
                run_id=run_id,
                health=health,
                accounting_before=accounting_before,
                accounting_after=accounting_after,
                reconciliation_before=str(rows.get("reconciliation_before", "")),
                reconciliation_after=str(rows.get("reconciliation_after", "")),
                execution_manifest_fingerprint=str(rows.get("execution_manifest_fingerprint", "")),
            ),
            health=health,
            recovered=recovered,
        )


def _frozen_source(row: OperationalInput, now: str) -> dict[str, Any]:
    """Describe one input as the `INPUTS_FROZEN` record holds it.

    A seconds-bounded input is recorded exactly as it always was, so the digest
    of an existing kind of record does not move. A same-session input has no
    seconds limit and is not given one: `max_age_seconds` is `None` and the
    session it had to describe is recorded beside it.

    Args:
        row: The input.
        now: The operational instant.

    Returns:
        The JSON-safe description.
    """
    policy = row.policy
    entry: dict[str, Any] = {
        "name": row.name,
        "as_of": row.as_of,
        "source_fingerprint": row.source_fingerprint,
        "max_age_seconds": (
            None if isinstance(policy, SessionFreshnessPolicy) else policy.max_age_seconds
        ),
        "fresh": bool(row.is_fresh(now)),
        "present": bool(row.source_fingerprint),
    }
    if isinstance(policy, SessionFreshnessPolicy):
        entry["required_session"] = policy.session
    return entry
