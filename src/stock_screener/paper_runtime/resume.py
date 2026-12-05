"""The operator's way back to `ACTIVE`: gated, explicit, and on fresh evidence.

A kill survives a restart, and an absent control record reads as killed. Both
are deliberate, and both need a way back that is neither a restart nor a hand
edit of `.operations/kill_switch.json`. This is it, and it is only ever reached
from `paper-ops resume`: nothing on the run path calls it, and a test pins that.

The way back goes through `KillSwitchStore.require_resume_authorized`, the gate
that has existed since P2.3 with no caller. The gate takes two facts —
whether a clean reconciliation was done, and how many blocking incidents are
open — and reads the third, owned orders unresolved at the venue, from the
switch itself. Both of the facts it is handed are established here, from
evidence gathered at the moment of the resume, and never from a flag:

* **reconciled** means the bound journal and ledger verify, the venue answers
  and is proven to be the bound paper account, and one reconciliation run now
  returns the verdict `RECONCILED`. `PENDING_SETTLEMENT` does not count — the
  book has not caught up with the venue yet — and neither does any break, an
  unreadable book or a venue that cannot be reached;
* **open blocking incidents** are counted from the incident store.

Gathering reads the venue and sends nothing that could change it. The
environment it is handed is composed without a submission authority or a
request audit, so the transport refuses a mutation structurally.

Resuming does not arm. Arming is a separate grant with its own command, and
conflating the two would let one command both permit and authorise.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from stock_screener.paper_operations import (
    Code,
    IncidentStore,
    KillState,
    KillSwitchStore,
    OperationsError,
    PaperKillSwitch,
)

from .errors import RuntimeBindingError

if TYPE_CHECKING:
    from pathlib import Path

    from stock_screener.paper_operations import Clock

__all__ = [
    "OPERATOR_RESUMED",
    "ResumeEvidence",
    "authorize_resume",
    "gather_resume_evidence",
    "resume_operations",
]

#: The reason recorded on a switch an operator resumed.
OPERATOR_RESUMED = "OPERATOR_RESUMED"

#: The one reconciliation verdict that counts as clean.
RECONCILED = "RECONCILED"


@dataclass(frozen=True)
class ResumeEvidence:
    """What a resume found, read before anything is written.

    Attributes:
        kill_state: The switch's state when the evidence was gathered.
        kill_reason: Its reason code.
        kill_state_fingerprint: Its fingerprint, so a resume can refuse when
            the switch changed between gathering and writing.
        unresolved_remote_orders: Owned orders the switch records as unresolved
            at the venue.
        blocking_incidents: `(incident id, reason code)` for every open
            incident that blocks a submission.
        lineage_error: The code `require_generations` refused with, or `""`
            when the records on disk are the bound lineages.
        execution_journal_verified: Whether the bound execution journal
            verified.
        accounting_ledger_verified: Whether the bound accounting ledger
            verified.
        venue_proven: Whether the venue was proven to be the bound paper
            account.
        venue_error: The exception type that stopped the venue being read, or
            `""`. Only the type: an exception's message may carry a request.
        verdict: The reconciliation verdict, or `""` when none was reached.
        blocking_reasons: The reconciliation's blocking reasons.
        pending_settlement_orders: Orders the reconciliation found outstanding.
    """

    kill_state: str
    kill_reason: str
    kill_state_fingerprint: str
    unresolved_remote_orders: tuple[str, ...] = ()
    blocking_incidents: tuple[tuple[str, str], ...] = ()
    lineage_error: str = ""
    execution_journal_verified: bool = False
    accounting_ledger_verified: bool = False
    venue_proven: bool = False
    venue_error: str = ""
    verdict: str = ""
    blocking_reasons: tuple[str, ...] = ()
    pending_settlement_orders: tuple[str, ...] = ()

    @property
    def reconciled(self) -> bool:
        """Whether this evidence is a clean reconciliation."""
        return not self.not_reconciled_because()

    def not_reconciled_because(self) -> tuple[str, ...]:
        """Why this evidence is not a clean reconciliation.

        Returns:
            One sentence per reason, or none when it is clean.
        """
        reasons: list[str] = []
        if self.lineage_error:
            reasons.append(
                f"the records on disk are not this runtime's bound lineage ({self.lineage_error})"
            )
        if not self.execution_journal_verified:
            reasons.append("the bound execution journal does not verify")
        if not self.accounting_ledger_verified:
            reasons.append("the bound accounting ledger does not verify")
        if self.venue_error:
            reasons.append(f"the paper venue could not be read ({self.venue_error})")
        elif not self.venue_proven:
            reasons.append("the venue could not be proven to be the bound paper account")
        elif self.verdict != RECONCILED:
            reasons.append(
                f"the reconciliation verdict is {self.verdict or 'missing'}; "
                f"only {RECONCILED} counts"
            )
            reasons.extend(self.blocking_reasons)
            if self.pending_settlement_orders:
                reasons.append(
                    f"{len(self.pending_settlement_orders)} order(s) have not settled into the book"
                )
        return tuple(reasons)

    def refusal_reasons(self) -> tuple[str, ...]:
        """Every reason the gate would refuse, in the order it checks them.

        Returns:
            One sentence per reason.
        """
        reasons = list(self.not_reconciled_because())
        reasons.extend(
            f"blocking incident {incident_id} ({reason_code}) is open"
            for incident_id, reason_code in self.blocking_incidents
        )
        if self.unresolved_remote_orders:
            reasons.append(
                "owned orders are unresolved at the venue: "
                + ", ".join(self.unresolved_remote_orders)
            )
        return tuple(reasons)

    def lines(self) -> tuple[tuple[str, str], ...]:
        """The evidence as labelled rows, for a terminal.

        Returns:
            `(label, value)` pairs.
        """
        return (
            ("control state", f"{self.kill_state} ({self.kill_reason or 'no reason'})"),
            (
                "unresolved owned orders",
                ", ".join(self.unresolved_remote_orders) or "none",
            ),
            ("open blocking incidents", str(len(self.blocking_incidents))),
            ("bound lineage", self.lineage_error or "matches"),
            ("execution journal verified", str(self.execution_journal_verified)),
            ("accounting ledger verified", str(self.accounting_ledger_verified)),
            (
                "paper venue",
                f"UNREACHABLE ({self.venue_error})"
                if self.venue_error
                else "proven"
                if self.venue_proven
                else "NOT PROVEN",
            ),
            ("reconciliation", self.verdict or "not reached"),
        )


def gather_resume_evidence(*, root: Path, environment: Any) -> ResumeEvidence:
    """Read everything a resume is judged on, changing nothing.

    Args:
        root: The operations root.
        environment: The runtime's `AlphaTraderPaperOperationsEnvironment`,
            composed read-only (`composition.compose_reconciliation`).

    Returns:
        The evidence. A venue that cannot be reached is recorded as such and
        is never read as a clean reconciliation.

    Raises:
        OperationsError: `OPERATIONS_PARTIAL_RECORD` if an incident record
            cannot be read. Not caught: an unreadable incident is not an
            absent one.
    """
    switch = KillSwitchStore(root).current()
    blocking = IncidentStore(root).blocking()
    lineage = ""
    try:
        environment.require_generations()
    except RuntimeBindingError as exc:
        lineage = exc.code
    integrity = environment.verify_local_integrity()
    venue_error = ""
    proven = False
    result: dict[str, Any] = {}
    try:
        proof = environment.prove_paper_environment()
        proven = bool(proof.get("proven", False))
        if proven:
            result = environment.reconcile()
    except Exception as exc:
        # Whatever stopped the venue being read refuses the resume. Only the
        # type is kept: a transport's message may carry a request.
        venue_error = type(exc).__name__
    return ResumeEvidence(
        kill_state=str(switch.state),
        kill_reason=switch.reason_code,
        kill_state_fingerprint=switch.fingerprint(),
        unresolved_remote_orders=tuple(switch.unresolved_remote_orders),
        blocking_incidents=tuple(
            (incident.incident_id, incident.reason_code) for incident in blocking
        ),
        lineage_error=lineage,
        execution_journal_verified=bool(integrity.get("execution_journal_verified", False)),
        accounting_ledger_verified=bool(integrity.get("accounting_ledger_verified", False)),
        venue_proven=proven,
        venue_error=venue_error,
        verdict=str(result.get("verdict", "")),
        blocking_reasons=tuple(str(reason) for reason in result.get("blocking_reasons", ())),
        pending_settlement_orders=tuple(
            str(order) for order in result.get("pending_settlement_orders", ())
        ),
    )


def authorize_resume(*, root: Path, evidence: ResumeEvidence) -> None:
    """Ask the resume gate, writing nothing.

    Args:
        root: The operations root.
        evidence: What `gather_resume_evidence` found.

    Raises:
        OperationsError: `KILL_RESUME_NOT_AUTHORIZED` when the switch changed
            since the evidence was gathered, or when
            `require_resume_authorized` refuses.
    """
    store = KillSwitchStore(root)
    if store.current().fingerprint() != evidence.kill_state_fingerprint:
        raise OperationsError(
            Code.KILL_RESUME_NOT_AUTHORIZED,
            "the control state changed while the evidence was gathered, so the "
            "evidence no longer describes it. Nothing was changed; run resume again",
        )
    store.require_resume_authorized(
        reconciled=evidence.reconciled,
        open_blocking_incidents=len(IncidentStore(root).blocking()),
    )


def resume_operations(
    *,
    root: Path,
    evidence: ResumeEvidence,
    clock: Clock,
    account_binding_fingerprint: str,
) -> PaperKillSwitch:
    """Set the switch to `ACTIVE` through the gate, and read it back.

    Args:
        root: The operations root.
        evidence: What `gather_resume_evidence` found.
        clock: The operational clock.
        account_binding_fingerprint: The account the runtime is bound to.

    Returns:
        The switch as read back from disk.

    Raises:
        OperationsError: `KILL_RESUME_NOT_AUTHORIZED` if the switch is already
            `ACTIVE`, changed since the evidence was gathered, or the gate
            refuses; `CONTROL_STATE_UNVERIFIABLE` if what is read back is not
            what was written.
    """
    if evidence.kill_state == KillState.ACTIVE:
        raise OperationsError(
            Code.KILL_RESUME_NOT_AUTHORIZED,
            "the control state is already ACTIVE; there is nothing to resume",
        )
    authorize_resume(root=root, evidence=evidence)
    store = KillSwitchStore(root)
    written = store.activate(
        clock=clock,
        account_binding_fingerprint=account_binding_fingerprint,
        reason_code=OPERATOR_RESUMED,
        detail=(
            f"resumed by the operator from {evidence.kill_state} "
            f"({evidence.kill_reason or 'no reason'}) after a {evidence.verdict} "
            "reconciliation with no open blocking incident. Resuming does not arm"
        ),
    )
    read_back = store.current()
    if read_back.state is not KillState.ACTIVE or read_back.fingerprint() != written.fingerprint():
        raise OperationsError(
            Code.CONTROL_STATE_UNVERIFIABLE,
            "the resumed control state did not read back as written. It is treated as killed",
        )
    return read_back
