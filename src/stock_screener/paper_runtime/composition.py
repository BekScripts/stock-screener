"""The one production route from a scheduled slot to an audited paper order.

Before this module the CLI built a `RuntimePlanner` with no submission
authority, so `paper-ops run-due` reached a decision slot and then raised
`RUNTIME_BINDING_INVALID` on every execution slot: the authority was fully
implemented, tested, and constructed nowhere in `src/`. It also built a
transport with no request audit, so nothing durable recorded where a mutation
went — which is why `live_mutations` derived as `EVIDENCE_MISSING` rather than
as a clean zero.

This is the composition root that closes both. It builds, in one place and in
one order:

    persisted runtime binding
    → operations run id, derived from the slot and that binding
    → durable request audit, rooted at this runtime's own operations root
    → audited HTTPS transport, host-locked to the paper origin
    → certified adapter
    → environment, coordinator, planner
    → RuntimeSubmissionAuthority

Three properties are load-bearing.

**Constructing the authority does not grant permission.** Composition is not
authorisation. Every gate that stood before stands now — armed, proven paper,
right account, health, reconciliation, control state, a frozen decision, a
risk-approved plan — and a run against today's real control state still submits
nothing, because that state is not armed and is killed.

**The audit is rooted, not incidental.** It is written under the operations root
the runtime binding names, never the working directory, and the run id is
derived before the transport exists so every request can carry it.

**There is one route.** Nothing here hands a transport to anything but the
certified adapter, and the only seam is a pre-built HTTP client used to put a
scripted network *under* the real transport — so a test exercises the real host
lock, the real headers and the real audit rather than stand-ins for them. Its
one companion is a pre-built request pacer, so the same test can pace that
network on a clock that does not really wait. There is no flag that selects a
transport in ordinary CLI use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "AUDIT_DIRECTORY",
    "PRODUCTION_COMPOSITION_VERSION",
    "OperationsComposition",
    "ReconciliationComposition",
    "compose_operations",
    "compose_reconciliation",
    "composition_readiness",
]

#: The composition contract. Bound into the readiness report so a reader can
#: tell which wiring produced a run.
PRODUCTION_COMPOSITION_VERSION = "PAPER_OPERATIONS_PRODUCTION_COMPOSITION_V1"

#: Where request-audit records live, under the operations root.
AUDIT_DIRECTORY = "request_audit"

#: The fee this venue charges for a US equity execution, declared rather than
#: observed. Alpaca states no fee on a paper equity fill, and `require_fee`
#: refuses to substitute zero for an unstated one — so the declaration is made
#: here, explicitly, where an operator can see it. "The venue charges nothing"
#: and "nobody checked" must not look the same in the book.
DECLARED_EQUITY_FEE = Decimal(0)


@dataclass
class OperationsComposition:
    """Everything one scheduled operational run needs, wired once.

    Attributes:
        root: The operations root.
        binding: The persisted runtime binding. Authoritative for the account,
            the strategy, the ledger lineage and the journal lineage.
        slot: The slot being run.
        run_id: The run id derived from that slot and binding.
        audit: The durable request audit sink.
        transport: The audited, host-locked HTTPS transport.
        adapter: The certified paper adapter — the only object here that
            reaches a network.
        environment: The concrete operations environment.
        coordinator: The gating coordinator.
        submit: The submission authority. Constructed here, which is the gap
            this module exists to close.
        planner: The slot router, holding the authority.
        schedule: The operational schedule.
        calendar: The market calendar.
    """

    root: Path
    binding: Any
    slot: Any
    run_id: str
    audit: Any
    transport: Any
    adapter: Any
    environment: Any
    coordinator: Any
    submit: Any
    planner: Any
    schedule: Any
    calendar: Any
    _closers: list[Any] = field(default_factory=list, repr=False)

    def close(self) -> None:
        """Release the transport's connection pool."""
        for row in self._closers:
            row()

    def __enter__(self) -> OperationsComposition:
        """Enter the composition's lifetime."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Release what was opened."""
        self.close()

    def readiness(self) -> dict[str, Any]:
        """What this composition can and cannot do, without touching a network.

        The §41 self-check. It answers the question a future activation needs
        answered — is the production path actually wired — without arming
        anything or reaching a venue.

        Returns:
            The report. Carries no credential: the account appears as its
            binding fingerprint and never as an account number.
        """
        from stock_screener.execution.external import LIVE_HOSTS

        from .deployment_capability import DEPLOYMENT_CAPABILITY_VERSION
        from .operator_inputs import operator_input_status
        from .resolver import STRATEGY_RESOLVER_VERSION

        binding_version = str(getattr(self.binding, "version", ""))
        universe = getattr(self.submit, "deployment_universe", None)
        capability = getattr(self.submit, "deployment_capability", None)
        return {
            "operator_inputs": operator_input_status(
                self.root, binding_version=binding_version
            ).as_json(),
            "composition_version": PRODUCTION_COMPOSITION_VERSION,
            # The strategy this runtime actually constructed, resolved from the
            # binding. Reported so a readiness check answers "which policy would
            # decide" from the object that would decide, rather than from the
            # version string the binding happens to carry.
            "strategy_resolver_version": STRATEGY_RESOLVER_VERSION,
            "resolved_strategy_version": str(
                getattr(self.planner.strategy, "strategy_version", "")
            ),
            "resolved_strategy_fingerprint": (
                self.planner.strategy.fingerprint() if self.planner.strategy is not None else ""
            ),
            "deployment_universe_version": str(
                getattr(self.binding, "deployment_universe_version", "")
            ),
            "deployment_universe_fingerprint": (
                universe.fingerprint() if universe is not None else ""
            ),
            "deployment_universe_members": universe.size if universe is not None else 0,
            "deployment_universe_source_mapping": (
                universe.mapping_fingerprint if universe is not None else ""
            ),
            "deployment_capability_version": DEPLOYMENT_CAPABILITY_VERSION,
            "deployment_capability_fingerprint": (
                capability.fingerprint() if capability is not None else ""
            ),
            "deployment_capability_supported": (
                bool(capability.supported) if capability is not None else False
            ),
            "deployment_capability_scope": (capability.scope if capability is not None else ""),
            "risk_engine_version": str(getattr(self.binding, "risk_engine_version", "")),
            "submission_authority_constructible": self.submit is not None,
            "request_audit_constructible": self.audit is not None,
            "request_audit_root": str(self.audit.root) if self.audit is not None else "",
            "certified_adapter_constructible": self.adapter is not None,
            "transport_origin": str(getattr(self.transport, "origin", "")),
            "transport_audited": getattr(self.transport, "audit", None) is not None,
            "binding_version": str(getattr(self.binding, "version", "")),
            "binding_fingerprint": self.binding.fingerprint(),
            "predecessor_fingerprint": str(getattr(self.binding, "predecessor_fingerprint", "")),
            "risk_policy_fingerprint": str(getattr(self.binding, "risk_policy_fingerprint", "")),
            "instrument_mapping_fingerprint": str(
                getattr(self.binding, "instrument_mapping_fingerprint", "")
            ),
            "account_capability": dict(getattr(self.binding, "account_capability", {}) or {}),
            "live_capability": False,
            "live_hosts_refused": sorted(LIVE_HOSTS),
            "accounting_generation": self.binding.accounting_generation,
            "execution_journal_generation": self.binding.execution_journal_generation,
            "account_binding_fingerprint": self.binding.account_binding_fingerprint,
            "run_id": self.run_id,
            "purpose": str(getattr(self.slot, "purpose", "")),
            "declared_equity_fee": str(DECLARED_EQUITY_FEE),
        }


def compose_operations(
    *,
    settings: Any,
    root: Path,
    binding: Any,
    slot: Any,
    schedule: Any,
    calendar: Any,
    mode: Any,
    clock: Any,
    code_commit: str = "",
    bundle_for: Any = None,
    client: Any = None,
    audit: Any = None,
    marks: dict[str, Decimal] | None = None,
    pacer: Any = None,
) -> OperationsComposition:
    """Wire one scheduled operational run, end to end.

    Args:
        settings: Typed application settings. Credentials are read through
            typed fields only and never rendered here.
        root: The operations root.
        binding: The persisted runtime binding.
        slot: The slot to run.
        schedule: The operational schedule.
        calendar: The market calendar.
        mode: The requested operations mode.
        clock: The operational clock.
        code_commit: Which build is running.
        bundle_for: Supplies the research cross-section for a decision session.
        client: A pre-built HTTP client. The composition root's seam for
            putting a scripted network under the real transport.
        audit: A pre-built request audit sink, for a test that needs to make its
            persistence fail. Defaults to one rooted at `root`.
        marks: Sizing marks by identity label. Defaults to the stored closes on
            or before this slot's session, read from price history.
        pacer: A pre-built `RequestPacer` for the transport, beside `client`:
            a test gives it a clock that does not really wait. Defaults to one
            built from the settings' request budget.

    Returns:
        The composition.

    Raises:
        RuntimeBindingError: `RUNTIME_BINDING_INVALID` if the request audit sink
            cannot be constructed — mutation capability fails closed rather than
            proceeding unaudited, and there is no flag that disables auditing;
            `RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED` or
            `RUNTIME_RISK_POLICY_NOT_AUTHORED` if an operator has not authored
            the inputs the authority needs; or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` if an authored input,
            the risk policy included, is not the one the binding pins.
    """
    from stock_screener.execution import fingerprint_of
    from stock_screener.execution.external import (
        AlpacaPaperPreflightRun,
        SubmissionIntentLog,
    )
    from stock_screener.execution.external.request_audit import RequestAuditStore
    from stock_screener.strategies import require_authorization

    from .deployment import bound_risk_policy_fingerprint
    from .environment import AlphaTraderPaperOperationsEnvironment
    from .operator_inputs import (
        read_account_identity,
        read_deployment_capability,
        read_deployment_universe,
        read_risk_policy,
        read_strategy_authorization,
        read_symbol_mapping,
    )
    from .orchestration import RuntimePlanner
    from .resolver import resolve_strategy
    from .submission import RuntimeSubmissionAuthority

    # The run id first: it is derived from the slot and the *persisted* binding,
    # so it exists before the transport does and every audited request can name
    # the run it belongs to. Deriving it from a proven account would need the
    # network, and the audit has to be ready before the first request.
    account = binding.account_binding_fingerprint
    run_id = slot.run_id(account_binding_fingerprint=account, mode=mode)

    sink = audit
    if sink is None:
        try:
            sink = RequestAuditStore(root / AUDIT_DIRECTORY)
        except Exception as exc:
            raise RuntimeBindingError(
                Code.RUNTIME_BINDING_INVALID,
                f"the request audit sink could not be opened under {root}: "
                f"{type(exc).__name__}. Operations do not proceed unaudited: a "
                "mutation nothing recorded is worse than one that never happened",
            ) from exc

    run = AlpacaPaperPreflightRun.from_settings(
        settings,
        store_root=root / "submissions",
        audit=sink,
        operations_run_id=run_id,
        account_binding_fingerprint=account,
        client=client,
        pacer=pacer,
    )
    # Both operator inputs are read before the authority is built, so a run
    # that cannot size an order says which artefact is missing rather than
    # failing later with a guessed number.
    # Pinned where the binding names one. The routing map decides which venue
    # symbol a durable identity reaches, so an unverified one could reroute a
    # holding while every other fingerprint check still passed.
    mapping = read_symbol_mapping(
        root, expected_fingerprint=str(getattr(binding, "symbol_mapping_fingerprint", "") or "")
    )
    # The risk policy is the only sizing authority, so it is pinned too: to the
    # engine form of the approved policy the binding names, where it names one.
    # The binding records the approval's digest, not the file's, so the pin is
    # derived rather than read off the binding. A V1 binding names none and
    # reads it unpinned, as it reads every artefact.
    risk_policy = read_risk_policy(
        root, expected_fingerprint=bound_risk_policy_fingerprint(binding, root=root)
    )
    # The deployment authority, read from the binding rather than chosen here.
    # A binding that names a universe fingerprint gets exactly that universe or
    # the composition fails: the alternative — building the strategy without it
    # — is how a deployment comes to reach identities nobody authorised.
    universe = None
    capability = None
    if getattr(binding, "deployment_universe_fingerprint", ""):
        universe = read_deployment_universe(
            root, expected_fingerprint=binding.deployment_universe_fingerprint
        )
        capability = read_deployment_capability(
            root, expected_fingerprint=binding.deployment_capability_fingerprint
        )
        _require_deployment_authority(binding, universe=universe, capability=capability)
    # The binding names which strategy decides. Nothing here picks one.
    strategy = resolve_strategy(
        strategy_id=binding.strategy_id,
        strategy_version=binding.strategy_version,
        strategy_fingerprint=binding.strategy_fingerprint,
        universe=universe,
    )
    # And the grant is asked, separately, whether this exact strategy over this
    # exact universe is authorised. The binding's own agreement is not accepted
    # as the answer: the binding records which grant applies, while the grant
    # records what an owner actually approved, and checking only the first would
    # make the second decorative.
    if universe is not None:
        authorization = read_strategy_authorization(
            root, expected_fingerprint=binding.strategy_authorization_fingerprint
        )
        require_authorization(
            authorization,
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.strategy_version,
            fingerprint=strategy.fingerprint(),
            environment="EXTERNAL_PAPER",
            universe_fingerprint=universe.fingerprint(),
        )
    # Account identity, where the binding declares one. Loaded and pinned
    # separately from the deployment capability: the proof in the environment
    # compares identity alone, and a runtime that could not produce the identity
    # it claims to be bound to must not reach a venue at all.
    if getattr(binding, "account_identity_fingerprint", ""):
        bound_identity = read_account_identity(
            root, expected_fingerprint=binding.account_identity_fingerprint
        )
        _require_account_identity(binding, run.binding, declared=bound_identity)
    # Fractionability is a property of the instrument, not of the venue, so a
    # venue-level default is necessarily wrong for one side or the other — the
    # certified canary makes exactly this point and declares the capability
    # from the venue's own asset read. Here it is declared from the authored
    # mapping, which carries `fractionable` per symbol: the operator who
    # declares which securities this runtime may route also declares how they
    # trade. The default stays whole-shares-only and is widened only by that
    # declaration.
    adapter = _venue_adapter(run, mapping, binding=binding, capability=capability)
    # The slot and the reader go to the environment as well as the planner: a
    # decision slot declares its session's cross-section as a required input,
    # so the coordinator refuses a decision with nothing to read before the
    # strategy is asked, rather than passing a gate over an empty list.
    environment = AlphaTraderPaperOperationsEnvironment(
        root=root,
        binding=binding,
        adapter=adapter,
        mapping=mapping,
        slot=slot,
        bundle_for=bundle_for,
    )
    environment.require_generations()

    submit = RuntimeSubmissionAuthority(
        root=root,
        adapter=adapter,
        risk_policy=risk_policy,
        risk_policy_fingerprint=fingerprint_of(risk_policy.body()),
        marks=_resolve_marks(marks, settings=settings, mapping=mapping, slot=slot),
        intent_log=SubmissionIntentLog(root / "submissions"),
        fee_schedule=DECLARED_EQUITY_FEE,
        deployment_universe=universe,
        deployment_capability=capability,
        session_timezone=str(getattr(schedule, "timezone", "") or ""),
        # The pace the transport will actually send at, and when this slot
        # stops accepting a start: together, how many orders the window holds.
        request_budget_per_minute=_request_budget(run.transport),
        window_closes_at=_window_closes_at(slot),
    )
    # The same authority settles what earlier runs left at the venue. The
    # coordinator asks the environment to do that before every run's gates, so
    # a batch that settled after its execution run reaches the book before the
    # next reconciliation compares the book with the venue.
    environment.settlement = submit
    planner = RuntimePlanner(
        root=root,
        binding=binding,
        slot=slot,
        calendar=calendar,
        bundle_for=bundle_for,
        submit=submit,
        strategy=strategy,
    )
    coordinator = _coordinator(
        root=root,
        schedule=schedule,
        environment=environment,
        clock=clock,
        code_commit=code_commit,
    )
    return OperationsComposition(
        root=root,
        binding=binding,
        slot=slot,
        run_id=run_id,
        audit=sink,
        transport=run.transport,
        adapter=adapter,
        environment=environment,
        coordinator=coordinator,
        submit=submit,
        planner=planner,
        schedule=schedule,
        calendar=calendar,
        _closers=[run.close],
    )


def _request_budget(transport: Any) -> int | None:
    """The requests a minute the transport's pacer sends, or None without a pacer."""
    pacer = getattr(transport, "pacer", None)
    if pacer is None:
        return None
    return int(pacer.requests_per_minute)


def _window_closes_at(slot: Any) -> Any:
    """When the slot's window closes, or None for a slot that declares none."""
    closes = getattr(slot, "window_closes_at", None)
    return closes() if callable(closes) else None


def _resolve_marks(
    supplied: dict[str, Decimal] | None, *, settings: Any, mapping: Any, slot: Any
) -> dict[str, Decimal]:
    """Sizing marks for this slot, read only when the slot can trade.

    An observation or decision slot submits nothing, so it does not pay for a
    price read — the same reasoning that makes the research cross-section a
    callable rather than a value. A readiness check does not trade either.

    Args:
        supplied: Marks the caller already has, if any.
        settings: Typed settings, for the database.
        mapping: The authored symbol mapping.
        slot: The slot being composed for.

    Returns:
        The marks. Empty for a slot that cannot submit.
    """
    from stock_screener.paper_operations.strategy_schedule import RunPurpose

    from .operator_inputs import stored_marks

    if supplied is not None:
        return supplied
    if getattr(slot, "purpose", None) is not RunPurpose.STRATEGY_EXECUTION:
        return {}
    return stored_marks(settings=settings, mapping=mapping, as_of=str(getattr(slot, "session", "")))


def _venue_adapter(run: Any, mapping: Any, *, binding: Any, capability: Any) -> Any:
    """Hand a run's transport to the certified adapter, under the declared binding.

    The one place in the composition root that builds an adapter, for a run and
    for a read-only reconciliation alike, so both reach the venue under the same
    venue binding and so prove the same account.

    Args:
        run: The `AlpacaPaperPreflightRun` whose transport and binding are used.
        mapping: The venue symbol mapping to route and attribute by.
        binding: The runtime binding in force.
        capability: The deployment capability proof, where the binding has one.

    Returns:
        The `AlpacaPaperAdapter`.
    """
    from stock_screener.execution.external import AlpacaPaperAdapter

    venue_binding = _declared_binding(run.binding, mapping, binding=binding, capability=capability)
    return AlpacaPaperAdapter(transport=run.transport, binding=venue_binding, mapping=mapping)


def _declared_binding(
    venue: Any, mapping: Any, *, binding: Any = None, capability: Any = None
) -> Any:
    """Widen a venue binding's capabilities to what is actually declared.

    Three sources, in order of authority.

    A **proven deployment capability** comes first, and it is what a V3 binding
    supplies. `BrokerCapabilities.fractional_quantities` is the adapter's
    execution permission for this run, and under a deployment restricted to
    identities the venue states are fractionable every order the run can produce
    is submittable — so the permission is granted. Nothing about the account's
    own record changes: the persisted `account_capability` still says fractional
    support is *not* account-wide, because whole-share-only instruments still
    exist outside this deployment. The two statements are about different
    scopes and both stay true. The per-instrument check in the adapter remains
    the per-order guard, so this permission is not a licence.

    Next, a `PAPER_OPERATIONS_RUNTIME_BINDING_V2` records the capability an
    operator rebound to. For a historical V1-only root there is no such record,
    so the capability comes from the authored mapping, and only when *every*
    routable symbol supports it: a partial claim would permit a fractional
    order for an instrument that cannot take one.

    Args:
        venue: The venue binding built from configuration, at its conservative
            default of whole shares only.
        mapping: The authored venue symbol mapping.
        binding: The active runtime binding, V1, V2 or V3.
        capability: The frozen deployment-scoped capability proof, where the
            binding declares one.

    Returns:
        The venue binding, widened only by a declaration or a proof. Narrowing
        is never done here and nothing is widened by inference.
    """
    from dataclasses import replace

    if capability is not None and getattr(capability, "supported", False):
        return replace(venue, capabilities=replace(venue.capabilities, fractional_quantities=True))
    declared = getattr(binding, "account_capability", None)
    if isinstance(declared, dict):
        if not declared.get("fractional_quantities", False):
            return venue
        return replace(venue, capabilities=replace(venue.capabilities, fractional_quantities=True))
    symbols = tuple(mapping.entries)
    if not symbols or not all(row.fractionable for row in symbols):
        return venue
    if venue.capabilities.fractional_quantities:
        return venue
    return replace(venue, capabilities=replace(venue.capabilities, fractional_quantities=True))


def _coordinator(
    *, root: Path, schedule: Any, environment: Any, clock: Any, code_commit: str
) -> Any:
    """Build the gating coordinator over this runtime's stores.

    `StrategyError` and `RuntimeBindingError` are declared as refusals: the
    strategy raises the first when it declines to decide, and the planner and
    the submission authority raise the second when the runtime refuses —
    `FILLS_AWAITING_SETTLEMENT`, `BATCH_EXCEEDS_EXECUTION_WINDOW` and the rest.
    The coordinator then records the run as blocked with the refusal's code
    rather than leaving it unfinished. A refusal raised after an order reached
    the venue is not recorded as a clean block: the coordinator reads its own
    journal for that, whatever the exception's type. The coordinator imports
    nothing from `strategies` or this package, so the declaration is made here.
    """
    from stock_screener.paper_operations import ArmingStore, PaperOperationsCoordinator
    from stock_screener.strategies import StrategyError

    return PaperOperationsCoordinator(
        root=root,
        clock=clock,
        schedule=schedule,
        environment=environment,
        arming=ArmingStore(root),
        code_commit=code_commit,
        refusals=(StrategyError, RuntimeBindingError),
    )


@dataclass
class ReconciliationComposition:
    """A read-only environment over the bound runtime.

    It can verify the bound records, prove the venue and reconcile. It cannot
    submit: there is no submission authority, and the transport has no request
    audit, without which it refuses every mutation.

    Attributes:
        environment: The environment, with no settlement authority.
        transport: The transport, held so a test can count what it sent.
    """

    environment: Any
    transport: Any
    _closers: list[Any] = field(default_factory=list)

    def close(self) -> None:
        """Release the transport's connection pool."""
        for close in self._closers:
            close()


def compose_reconciliation(
    *,
    settings: Any,
    root: Path,
    binding: Any,
    client: Any = None,
    pacer: Any = None,
) -> ReconciliationComposition:
    """Wire the runtime's environment for reading and reconciling only.

    The venue is reached exactly as `compose_operations` reaches it — the same
    pinned mapping, deployment capability, account identity and declared venue
    binding — so the account proven here is the account a run would prove. What
    is left out is everything that could change something: the submission
    authority, the planner, the coordinator and the request audit.

    Args:
        settings: Typed application settings.
        root: The operations root.
        binding: The binding in force.
        client: A pre-built HTTP client, the test seam `compose_operations`
            also has.
        pacer: A pre-built `RequestPacer`, beside `client`.

    Returns:
        The composition. Close it when done.

    Raises:
        RuntimeBindingError: As the operator-input readers, the deployment
            authority check and the account identity check raise. The bound
            lineages are not checked here; `gather_resume_evidence` checks them.
    """
    from stock_screener.execution.external import AlpacaPaperPreflightRun

    from .environment import AlphaTraderPaperOperationsEnvironment
    from .operator_inputs import (
        installed_symbol_mapping,
        read_account_identity,
        read_deployment_capability,
        read_deployment_universe,
    )

    # No audit: the transport refuses to mutate without one. That is what makes
    # this composition read-only by construction rather than by care.
    run = AlpacaPaperPreflightRun.from_settings(
        settings,
        store_root=root / "submissions",
        account_binding_fingerprint=binding.account_binding_fingerprint,
        client=client,
        pacer=pacer,
    )
    try:
        # Absence is an answer here, as it is for the smoke check: a runtime
        # with no mapping reconciles, and blocks on anything either side holds.
        mapping = installed_symbol_mapping(root, binding=binding)
        capability = None
        if getattr(binding, "deployment_universe_fingerprint", ""):
            universe = read_deployment_universe(
                root, expected_fingerprint=binding.deployment_universe_fingerprint
            )
            capability = read_deployment_capability(
                root, expected_fingerprint=binding.deployment_capability_fingerprint
            )
            _require_deployment_authority(binding, universe=universe, capability=capability)
        if getattr(binding, "account_identity_fingerprint", ""):
            bound_identity = read_account_identity(
                root, expected_fingerprint=binding.account_identity_fingerprint
            )
            _require_account_identity(binding, run.binding, declared=bound_identity)
        routing = mapping if mapping is not None else run.mapping
        adapter = _venue_adapter(run, routing, binding=binding, capability=capability)
        # The bound lineages are not required here, unlike in a run: whether the
        # records on disk are this runtime's is part of the evidence a caller
        # gathers and reports, not a reason to refuse before looking.
        environment = AlphaTraderPaperOperationsEnvironment(
            root=root, binding=binding, adapter=adapter, mapping=mapping
        )
    except Exception:
        run.close()
        raise
    return ReconciliationComposition(
        environment=environment, transport=run.transport, _closers=[run.close]
    )


def composition_readiness(
    *,
    settings: Any,
    root: Path,
    binding: Any,
    slot: Any,
    schedule: Any,
    calendar: Any,
    mode: Any,
    clock: Any,
    code_commit: str = "",
) -> dict[str, Any]:
    """Prove the production composition is wired, without reaching a network.

    Args:
        settings: Typed application settings.
        root: The operations root.
        binding: The persisted runtime binding.
        slot: A slot to compose for.
        schedule: The operational schedule.
        calendar: The market calendar.
        mode: The mode to compose for.
        clock: The operational clock.
        code_commit: Which build.

    Returns:
        The readiness report, or one carrying the reason it could not be built.
        A failed report's `operator_inputs` checks the binding's pins as well
        as presence, so an artefact composition refused on a pin is listed in
        its `refused`.
    """
    try:
        composition = compose_operations(
            settings=settings,
            root=root,
            binding=binding,
            slot=slot,
            schedule=schedule,
            calendar=calendar,
            mode=mode,
            clock=clock,
            code_commit=code_commit,
            # No marks: this proves the wiring, and reading prices is a
            # property of a run rather than of the composition.
            marks={},
        )
    except Exception as exc:
        from .operator_inputs import operator_input_status

        return {
            "composition_version": PRODUCTION_COMPOSITION_VERSION,
            "ready": False,
            "detail": f"{type(exc).__name__}: {exc}",
            "operator_inputs": operator_input_status(root, binding=binding).as_json(),
        }
    try:
        report = composition.readiness()
    finally:
        composition.close()
    return {**report, "ready": True, "detail": ""}


def _require_deployment_authority(binding: Any, *, universe: Any, capability: Any) -> None:
    """Refuse a deployment whose artefacts do not agree with each other.

    Three statements have to line up before a run is allowed: the universe was
    derived from the mapping the binding names, the capability was proven about
    exactly that mapping and that universe, and the capability was in fact
    proven. Any crossed pair would authorise identities against evidence nobody
    reviewed together.

    Args:
        binding: The active runtime binding.
        universe: The loaded deployment universe.
        capability: The loaded deployment capability proof.

    Raises:
        RuntimeBindingError: `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` for a
            crossed pair, or `RUNTIME_DEPLOYMENT_CAPABILITY_UNPROVEN` for a
            capability that was recorded as not proven.
    """
    bound_mapping = str(getattr(binding, "instrument_mapping_fingerprint", ""))
    if bound_mapping and universe.mapping_fingerprint != bound_mapping:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH,
            f"the deployment universe was derived from mapping "
            f"{universe.mapping_fingerprint[:16]}… and this runtime binds "
            f"{bound_mapping[:16]}…. The universe and its routing evidence are "
            "one artefact pair and are not crossed",
        )
    if (
        capability.instrument_mapping_fingerprint != universe.mapping_fingerprint
        or capability.deployment_universe_fingerprint != universe.fingerprint()
    ):
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH,
            "the deployment capability proves something about a different "
            "mapping or universe than the ones this runtime binds. A capability "
            "is a statement about one exact deployment",
        )
    capability.require_supported()


def _require_account_identity(binding: Any, venue: Any, *, declared: Any) -> None:
    """Refuse unless the configured venue is the account the runtime is bound to.

    Checked at composition, before a transport is handed to an adapter, and
    checked on identity alone. The capabilities the venue binding carries are
    not consulted: they describe what a deployment may send, not which account
    it would send to, and consulting them here is what made a legitimate
    capability change read as an account mismatch.

    Args:
        binding: The active runtime binding.
        venue: The venue binding built from configuration.
        declared: The `ExternalBrokerAccountIdentity` the operator authored and
            the binding pins.

    Raises:
        RuntimeBindingError: `RUNTIME_BINDING_INVALID` when the configured
            account is not the bound one, or when the authored identity does not
            describe the account the binding names.
    """
    from stock_screener.execution import ExecutionError
    from stock_screener.execution.external import account_identity_of

    configured = account_identity_of(venue)
    try:
        declared.require_matches(configured, context="composing an operational run")
    except ExecutionError as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_BINDING_INVALID,
            f"this runtime is bound to an account the configuration does not "
            f"reach: {exc}. Nothing is composed against a different account, "
            "whatever its capabilities",
        ) from exc
    if declared.fingerprint() != str(getattr(binding, "account_identity_fingerprint", "")):
        raise RuntimeBindingError(
            Code.RUNTIME_BINDING_INVALID,
            "the authored account identity does not digest to the fingerprint the "
            "active binding names",
        )
