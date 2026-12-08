"""Stable refusal codes for the paper-operations runtime.

Separate from `paper_operations.errors` because the control plane's codes
describe why a *run* was refused, and these describe why a *runtime* could not
be established or trusted. Collapsing them would make "this root is not bound"
indistinguishable from "this run is blocked", and an operator needs to act
differently on each.
"""

from __future__ import annotations

__all__ = ["Code", "RuntimeBindingError"]


class Code:
    """Every way a runtime can refuse.

    Attributes:
        RUNTIME_NOT_BOUND: No binding exists for this root.
        RUNTIME_ALREADY_BOUND: A different binding is already present.
        RUNTIME_BINDING_INVALID: The binding could not legitimately exist.
        RUNTIME_BINDING_UNREADABLE: A binding exists and cannot be trusted.
        RUNTIME_GENERATION_MISMATCH: The filesystem's lineage is not the bound
            one, so the records on disk belong to something else.
        RUNTIME_STRATEGY_MISMATCH: The strategy is not the bound build.
        RUNTIME_LIVE_NOT_AUTHORIZED: Live was named. There is no live.
        BOOTSTRAP_NOT_CONFIRMED: The operator did not confirm.
        BOOTSTRAP_ENVIRONMENT_NOT_PROVEN: The paper venue was not proven.
        BOOTSTRAP_ACCOUNT_MISMATCH: The venue answered for another account.
        BOOTSTRAP_POSITION_STATE_NOT_EMPTY: The account holds positions.
        BOOTSTRAP_OPEN_ORDERS_PRESENT: The account holds working orders.
        BOOTSTRAP_CASH_FIELD_AMBIGUOUS: No provider field matches internal cash.
        BOOTSTRAP_ALREADY_DONE: This root already holds an opened book.
        DECISION_NOT_FOUND: No frozen decision for the session claimed.
        DECISION_TAMPERED: A stored decision does not match its fingerprint.
        DECISION_NOT_YET_EXECUTABLE: Its execution session has not arrived.
        DECISION_EXECUTION_WINDOW_MISSED: Its window closed; never backfilled.
        DECISION_ALREADY_EXECUTED: It has already been executed.
        MISSED_STRATEGY_DECISION: A decision slot closed without a decision.
        MISSED_STRATEGY_EXECUTION: An execution slot closed without executing.
        SCORE_SOURCE_NOT_AUTHORITATIVE: The input did not come from the frozen
            score authority.
        SCORE_SNAPSHOT_UNAVAILABLE: No admissible cross-section exists.
        RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY: Risk granted exposure the
            strategy never requested, or raised one above the request.
        STATE_DRIFT_SINCE_APPROVAL: Authoritative state moved after approval.
        RISK_POLICY_NOT_BOUND: The runtime names no approved risk policy.
        FILL_ADMISSION_WOULD_REGRESS: A venue fill takes effect before the last
            event the book or the execution journal already holds. Nothing of
            the batch is admitted.
        FILL_ADMISSION_REFUSED: Accounting would refuse a fill of the batch for
            another reason. Nothing of the batch is admitted.
        FILLS_AWAITING_SETTLEMENT: Orders already at the venue have not settled
            into the book, so no new plan is sized against it.
        BATCH_EXCEEDS_EXECUTION_WINDOW: The plan has more orders than the
            request budget can send before the execution window closes, so
            none of them is sent.
        ORDER_STUCK_OUTSTANDING: An incident, not a refusal. The venue reports
            an owned order terminal in a state the order lifecycle cannot move
            it to from where the execution journal holds it, so it stays
            outstanding and every new plan is refused with
            `FILLS_AWAITING_SETTLEMENT`. The incident names the order.
        CALENDAR_EXHAUSTED: The instant is after the operational calendar's
            last declared session, so no slot can be placed in it.
        DEPLOYMENT_STAGING_REFUSED: A deployment could not be staged where it
            was asked to be, or from the evidence available.
        DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH: A reviewed artefact does not
            digest to the fingerprint it records, or to the one the code
            expects. It is refused, never copied.
        DEPLOYMENT_VENUE_UNREADABLE: The venue's instrument list could not be
            read, so no mapping can be built from it.
        DEPLOYMENT_INSTALL_REFUSED: A staging directory cannot be installed: it
            is absent, inside the root, has no readable manifest, or the
            runtime's binding is not one the install supersedes.
        DEPLOYMENT_STAGED_ARTEFACT_MISMATCH: A staged file does not match its
            manifest, fails its reader, or disagrees with another artefact or
            with the account the runtime is bound to.
        DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE: The staged grant does not
            authorise the staged strategy over the staged universe.
        DEPLOYMENT_TARGET_MISMATCH: The staging directory was staged against a
            binding this runtime is not bound to.
        DEPLOYMENT_RUNTIME_NOT_QUIESCENT: The runtime is armed, a run holds the
            lease, or a decision, submission or order is unresolved.
        DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT: The root holds a risk policy
            the install could only mix with the old binding. The owner decides
            what to do with it.
        DEPLOYMENT_INSTALL_INTERRUPTED: A step of the install failed after its
            first write. The refusal names the state left behind.
        DEPLOYMENT_GRANT_REFUSED: A strategy grant cannot be drafted for a
            staging directory: no approver was named, the directory is absent,
            inside the root or not a staging directory, a write target
            resolves outside it, a superseded grant is already kept where this
            one's would go, or the write stopped part-way.
    """

    RUNTIME_NOT_BOUND = "RUNTIME_NOT_BOUND"
    RUNTIME_ALREADY_BOUND = "RUNTIME_ALREADY_BOUND"
    RUNTIME_BINDING_INVALID = "RUNTIME_BINDING_INVALID"
    RUNTIME_BINDING_UNREADABLE = "RUNTIME_BINDING_UNREADABLE"
    RUNTIME_GENERATION_MISMATCH = "RUNTIME_GENERATION_MISMATCH"
    RUNTIME_STRATEGY_MISMATCH = "RUNTIME_STRATEGY_MISMATCH"
    RUNTIME_LIVE_NOT_AUTHORIZED = "RUNTIME_LIVE_NOT_AUTHORIZED"
    BOOTSTRAP_NOT_CONFIRMED = "BOOTSTRAP_NOT_CONFIRMED"
    BOOTSTRAP_ENVIRONMENT_NOT_PROVEN = "BOOTSTRAP_ENVIRONMENT_NOT_PROVEN"
    BOOTSTRAP_ACCOUNT_MISMATCH = "BOOTSTRAP_ACCOUNT_MISMATCH"
    BOOTSTRAP_POSITION_STATE_NOT_EMPTY = "PAPER_BOOK_BOOTSTRAP_POSITION_STATE_NOT_EMPTY"
    BOOTSTRAP_OPEN_ORDERS_PRESENT = "BOOTSTRAP_OPEN_ORDERS_PRESENT"
    BOOTSTRAP_CASH_FIELD_AMBIGUOUS = "BOOTSTRAP_CASH_FIELD_AMBIGUOUS"
    BOOTSTRAP_ALREADY_DONE = "BOOTSTRAP_ALREADY_DONE"
    DECISION_NOT_FOUND = "DECISION_NOT_FOUND"
    DECISION_TAMPERED = "DECISION_TAMPERED"
    DECISION_NOT_YET_EXECUTABLE = "DECISION_NOT_YET_EXECUTABLE"
    DECISION_EXECUTION_WINDOW_MISSED = "DECISION_EXECUTION_WINDOW_MISSED"
    DECISION_ALREADY_EXECUTED = "DECISION_ALREADY_EXECUTED"
    MISSED_STRATEGY_DECISION = "MISSED_STRATEGY_DECISION"
    MISSED_STRATEGY_EXECUTION = "MISSED_STRATEGY_EXECUTION"
    SCORE_SOURCE_NOT_AUTHORITATIVE = "SCORE_SOURCE_NOT_AUTHORITATIVE"
    SCORE_SNAPSHOT_UNAVAILABLE = "SCORE_SNAPSHOT_UNAVAILABLE"
    RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY = "RISK_OUTPUT_EXCEEDS_STRATEGY_AUTHORITY"
    STATE_DRIFT_SINCE_APPROVAL = "STATE_DRIFT_SINCE_APPROVAL"
    RISK_POLICY_NOT_BOUND = "RISK_POLICY_NOT_BOUND"
    RUNTIME_RISK_POLICY_NOT_AUTHORED = "RUNTIME_RISK_POLICY_NOT_AUTHORED"
    RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED = "RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED"
    RUNTIME_OPERATOR_INPUT_UNREADABLE = "RUNTIME_OPERATOR_INPUT_UNREADABLE"
    RUNTIME_REBIND_HISTORY_BROKEN = "RUNTIME_REBIND_HISTORY_BROKEN"
    RUNTIME_REBIND_REFUSED = "RUNTIME_REBIND_REFUSED"
    RUNTIME_REBIND_PRECONDITION_FAILED = "RUNTIME_REBIND_PRECONDITION_FAILED"
    RUNTIME_STRATEGY_NOT_RESOLVABLE = "RUNTIME_STRATEGY_NOT_RESOLVABLE"
    """The runtime binding names a strategy this build cannot construct. Fails
    closed: there is no latest strategy and no fallback to an older one."""
    RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED = "RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED"
    RUNTIME_DEPLOYMENT_CAPABILITY_NOT_AUTHORED = "RUNTIME_DEPLOYMENT_CAPABILITY_NOT_AUTHORED"
    RUNTIME_STRATEGY_AUTHORIZATION_NOT_AUTHORED = "RUNTIME_STRATEGY_AUTHORIZATION_NOT_AUTHORED"
    RUNTIME_ACCOUNT_IDENTITY_NOT_AUTHORED = "RUNTIME_ACCOUNT_IDENTITY_NOT_AUTHORED"
    OPERATIONS_MODE_FORBIDS_MUTATION = "OPERATIONS_MODE_FORBIDS_MUTATION"
    """The run was requested in a mode that permits no broker mutation. Raised
    by the planner and, independently, by the submission authority."""
    RUNTIME_DEPLOYMENT_CAPABILITY_UNPROVEN = "RUNTIME_DEPLOYMENT_CAPABILITY_UNPROVEN"
    RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH = "RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH"
    """A loaded operator artefact does not digest to the fingerprint the active
    binding names. Tamper, drift or the wrong file; all three fail closed."""
    RUNTIME_IDENTITY_NOT_IN_DEPLOYMENT_UNIVERSE = "RUNTIME_IDENTITY_NOT_IN_DEPLOYMENT_UNIVERSE"
    FILL_ADMISSION_WOULD_REGRESS = "FILL_ADMISSION_WOULD_REGRESS"
    FILL_ADMISSION_REFUSED = "FILL_ADMISSION_REFUSED"
    FILLS_AWAITING_SETTLEMENT = "FILLS_AWAITING_SETTLEMENT"
    BATCH_EXCEEDS_EXECUTION_WINDOW = "BATCH_EXCEEDS_EXECUTION_WINDOW"
    ORDER_STUCK_OUTSTANDING = "ORDER_STUCK_OUTSTANDING"
    CALENDAR_EXHAUSTED = "CALENDAR_EXHAUSTED"
    DEPLOYMENT_STAGING_REFUSED = "DEPLOYMENT_STAGING_REFUSED"
    DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH = "DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH"
    DEPLOYMENT_VENUE_UNREADABLE = "DEPLOYMENT_VENUE_UNREADABLE"
    DEPLOYMENT_INSTALL_REFUSED = "DEPLOYMENT_INSTALL_REFUSED"
    DEPLOYMENT_STAGED_ARTEFACT_MISMATCH = "DEPLOYMENT_STAGED_ARTEFACT_MISMATCH"
    DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE = "DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE"
    DEPLOYMENT_TARGET_MISMATCH = "DEPLOYMENT_TARGET_MISMATCH"
    DEPLOYMENT_RUNTIME_NOT_QUIESCENT = "DEPLOYMENT_RUNTIME_NOT_QUIESCENT"
    DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT = "DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT"
    DEPLOYMENT_INSTALL_INTERRUPTED = "DEPLOYMENT_INSTALL_INTERRUPTED"
    DEPLOYMENT_GRANT_REFUSED = "DEPLOYMENT_GRANT_REFUSED"


class RuntimeBindingError(RuntimeError):
    """Raised when a runtime refuses to be established, trusted or run.

    Attributes:
        code: Which refusal, from `Code`.
    """

    def __init__(self, code: str, message: str) -> None:
        """Build the error.

        Args:
            code: The stable code.
            message: What a reader needs. Carries no credential.
        """
        super().__init__(f"{code}: {message}")
        self.code = code
