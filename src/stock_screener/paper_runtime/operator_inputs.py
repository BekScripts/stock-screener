"""The two inputs an operator must author before operations can trade.

Wiring `run-due` to the submission authority exposed something the old dead
path hid: two of the authority's inputs do not exist anywhere, and neither can
be derived from code or data.

**The risk policy.** `RuntimeSubmissionAuthority` needs a `RiskPolicy` — gross
exposure, position weight, position count, cash floor. The repository contains
none that is authorised: `EXAMPLE_POLICY_V1` is marked
`production_authorized=False` and its docstring says promoting those numbers
"requires a dedicated risk-policy phase with its own evidence". The operational
policy the V2 soak protocol bound is an *identity* — `ALPHATRADER_PAPER` / `V1`
— with no limits at all and a field recording
`operator_authored_policy_store: NOT_IMPLEMENTED`.

**The symbol mapping.** The adapter routes a `SecurityIdentity` to a venue
symbol through a declared mapping. The production path builds
`SymbolMapping.of(())`, so nothing is routable; the only mapping anywhere comes
from the canary's own `--identity-id`/`--symbol` arguments.

So this module reads both from artefacts under the operations root and
**refuses when they are absent**. It ships no defaults. A default risk limit is
an unauthorised risk limit wearing a plausible number, and a default symbol
mapping decides which securities the system may buy — neither is a decision a
composition root is entitled to make.

The consequence is deliberate: `run-due` now reaches the submission authority
and then stops, naming the artefact an operator has to author. That is a
different and much better failure than the one it replaces, where the authority
was simply never constructed and the run died on `RUNTIME_BINDING_INVALID` with
nothing to act on.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

__all__ = [
    "ACCOUNT_IDENTITY_FILENAME",
    "DEPLOYMENT_CAPABILITY_FILENAME",
    "DEPLOYMENT_UNIVERSE_FILENAME",
    "OPERATOR_INPUTS_VERSION",
    "OPERATOR_INPUT_FILES",
    "REQUIRED_OPERATOR_INPUTS",
    "RISK_POLICY_FILENAME",
    "STRATEGY_AUTHORIZATION_FILENAME",
    "SYMBOL_MAPPING_FILENAME",
    "OperatorInputStatus",
    "authored_risk_policy_body",
    "installed_symbol_mapping",
    "operator_input_status",
    "read_account_identity",
    "read_deployment_capability",
    "read_deployment_universe",
    "read_risk_policy",
    "read_strategy_authorization",
    "read_symbol_mapping",
    "stored_marks",
    "symbol_mapping_fingerprint",
    "write_account_identity",
    "write_deployment_capability",
    "write_deployment_universe",
    "write_risk_policy",
    "write_strategy_authorization",
    "write_symbol_mapping",
]

#: The operator-input contract.
OPERATOR_INPUTS_VERSION = "OPERATOR_AUTHORED_RUNTIME_INPUTS_V1"

#: Where each artefact lives, under `<root>/runtime/`.
RISK_POLICY_FILENAME = "risk_policy.json"
SYMBOL_MAPPING_FILENAME = "symbol_mapping.json"
DEPLOYMENT_UNIVERSE_FILENAME = "deployment_universe.json"
DEPLOYMENT_CAPABILITY_FILENAME = "deployment_capability.json"
STRATEGY_AUTHORIZATION_FILENAME = "strategy_authorization.json"
ACCOUNT_IDENTITY_FILENAME = "account_identity.json"

#: Which artefacts each runtime-binding contract requires. Data rather than a
#: branch, so the coverage guard can check every declared artefact has a writer,
#: a reader, a fingerprint validator and a production consumer — and so a V1
#: root goes on needing exactly what it always needed.
REQUIRED_OPERATOR_INPUTS: dict[str, tuple[str, ...]] = {
    "PAPER_OPERATIONS_RUNTIME_BINDING_V1": ("RISK_POLICY", "SYMBOL_MAPPING"),
    "PAPER_OPERATIONS_RUNTIME_BINDING_V2": ("RISK_POLICY", "SYMBOL_MAPPING"),
    "PAPER_OPERATIONS_RUNTIME_BINDING_V3": (
        "RISK_POLICY",
        "SYMBOL_MAPPING",
        "DEPLOYMENT_UNIVERSE",
        "DEPLOYMENT_CAPABILITY",
        "STRATEGY_AUTHORIZATION",
    ),
    "PAPER_OPERATIONS_RUNTIME_BINDING_V4": (
        "RISK_POLICY",
        "SYMBOL_MAPPING",
        "DEPLOYMENT_UNIVERSE",
        "DEPLOYMENT_CAPABILITY",
        "STRATEGY_AUTHORIZATION",
        "ACCOUNT_IDENTITY",
    ),
}

#: Each artefact's file and the binding field whose fingerprint it must match.
#: An artefact with no binding field is content an operator authors freely; one
#: with a field is an immutable authority and is verified on every read.
OPERATOR_INPUT_FILES: dict[str, tuple[str, str]] = {
    "RISK_POLICY": (RISK_POLICY_FILENAME, ""),
    "SYMBOL_MAPPING": (SYMBOL_MAPPING_FILENAME, "symbol_mapping_fingerprint"),
    "DEPLOYMENT_UNIVERSE": (
        DEPLOYMENT_UNIVERSE_FILENAME,
        "deployment_universe_fingerprint",
    ),
    "DEPLOYMENT_CAPABILITY": (
        DEPLOYMENT_CAPABILITY_FILENAME,
        "deployment_capability_fingerprint",
    ),
    "STRATEGY_AUTHORIZATION": (
        STRATEGY_AUTHORIZATION_FILENAME,
        "strategy_authorization_fingerprint",
    ),
    "ACCOUNT_IDENTITY": (
        ACCOUNT_IDENTITY_FILENAME,
        "account_identity_fingerprint",
    ),
}


#: The binding field that pins the risk policy. Kept out of
#: `OPERATOR_INPUT_FILES` on purpose: a field there means "this file digests to
#: the bound value", which the staging manifest and the install rely on, and the
#: risk policy's bound value is the digest of the owner's approval rather than
#: of the file (see `deployment.bound_risk_policy_fingerprint`).
_RISK_POLICY_BINDING_FIELD = "risk_policy_fingerprint"


@dataclass(frozen=True)
class OperatorInputStatus:
    """Which operator inputs are present, and what is missing or refused.

    Attributes:
        risk_policy_present: Whether an authored risk policy exists.
        symbol_mapping_present: Whether an authored symbol mapping exists.
        missing: The artefacts an operator still has to author.
        detail: Why, for a reader.
        refused: Artefacts that are present but that their reader refuses at
            the fingerprint the binding names. Reported only when a binding was
            given; composition refuses each of them.
    """

    risk_policy_present: bool
    symbol_mapping_present: bool
    missing: tuple[str, ...]
    detail: tuple[str, ...] = ()
    refused: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        """Whether operations have everything they need to size an order."""
        return not self.missing and not self.refused

    def summary(self) -> str:
        """One line for an operator's screen, in composition's own terms.

        `COMPLETE` only when nothing is missing and nothing is refused.
        Otherwise the missing artefacts, then the ones refused at their pin,
        which composition refuses with `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`
        or the reader's own code. A refused file is never reported as present:
        that was the screen saying all was well while composition refused.

        Returns:
            The line.
        """
        if self.complete:
            return "COMPLETE"
        parts: list[str] = []
        if self.missing:
            parts.append(f"MISSING {list(self.missing)}")
        if self.refused:
            parts.append(f"REFUSED AT PIN {list(self.refused)}; composition refuses this runtime")
        return "; ".join(parts)

    def as_json(self) -> dict[str, Any]:
        """Return the status as a JSON-safe mapping."""
        return {
            "version": OPERATOR_INPUTS_VERSION,
            "risk_policy_present": self.risk_policy_present,
            "symbol_mapping_present": self.symbol_mapping_present,
            "missing": list(self.missing),
            "refused": list(self.refused),
            "complete": self.complete,
            "detail": list(self.detail),
        }


def _directory(root: Path) -> Path:
    """The runtime directory the artefacts live in."""
    from .binding import RUNTIME_DIRECTORY

    return root / RUNTIME_DIRECTORY


def operator_input_status(
    root: Path, *, binding_version: str = "", binding: Any = None
) -> OperatorInputStatus:
    """Report which operator inputs exist, without reading a network.

    Args:
        root: The operations root.
        binding_version: The active binding contract, which decides what is
            required. Empty asks only for the two artefacts every contract
            needs, so a caller with no binding in hand is never told that a V1
            root is missing a V3 artefact.
        binding: The active binding, to check pins as well as presence. Each
            present artefact the binding pins is read by its own reader at that
            pin, the risk policy and the symbol mapping alike, and one the
            reader refuses is listed in `refused` with the reader's reason.
            Without a binding only presence is reported, as before.

    Returns:
        The status.
    """
    directory = _directory(root)
    required = REQUIRED_OPERATOR_INPUTS.get(
        binding_version, REQUIRED_OPERATOR_INPUTS["PAPER_OPERATIONS_RUNTIME_BINDING_V1"]
    )
    policy = (directory / RISK_POLICY_FILENAME).exists()
    mapping = (directory / SYMBOL_MAPPING_FILENAME).exists()
    missing: list[str] = []
    detail: list[str] = []
    if not policy:
        missing.append("RISK_POLICY")
        detail.append(
            f"no authored risk policy at runtime/{RISK_POLICY_FILENAME}; no risk "
            "limits exist in this repository that are authorised for use, and a "
            "default would be an unauthorised limit wearing a plausible number"
        )
    if not mapping:
        missing.append("SYMBOL_MAPPING")
        detail.append(
            f"no authored symbol mapping at runtime/{SYMBOL_MAPPING_FILENAME}; "
            "nothing declares which securities this runtime may route to the venue"
        )
    for name in (
        "DEPLOYMENT_UNIVERSE",
        "DEPLOYMENT_CAPABILITY",
        "STRATEGY_AUTHORIZATION",
        "ACCOUNT_IDENTITY",
    ):
        if name not in required:
            continue
        filename, _ = OPERATOR_INPUT_FILES[name]
        if (directory / filename).exists():
            continue
        missing.append(name)
        detail.append(
            f"no authored {name.lower().replace('_', ' ')} at runtime/{filename}; "
            "the bound strategy deploys only across a frozen universe whose "
            "capability was proven offline, and neither is rebuilt at run time"
        )
    refused = _refused_at_pin(root, binding) if binding is not None else ()
    return OperatorInputStatus(
        risk_policy_present=policy,
        symbol_mapping_present=mapping,
        missing=tuple(name for name in missing if name in required),
        detail=(*detail, *(f"{name}: {reason}" for name, reason in refused)),
        refused=tuple(name for name, _ in refused),
    )


def _refused_at_pin(root: Path, binding: Any) -> tuple[tuple[str, str], ...]:
    """Each present artefact the binding pins that its reader refuses at the pin.

    Args:
        root: The operations root.
        binding: The active binding. A field it does not name, or names empty,
            pins nothing, exactly as composition reads it.

    Returns:
        `(artefact, reason)` pairs, in `OPERATOR_INPUT_FILES` order.
    """
    from .deployment import bound_risk_policy_fingerprint

    readers: dict[str, Any] = {
        "RISK_POLICY": read_risk_policy,
        "SYMBOL_MAPPING": read_symbol_mapping,
        "DEPLOYMENT_UNIVERSE": read_deployment_universe,
        "DEPLOYMENT_CAPABILITY": read_deployment_capability,
        "STRATEGY_AUTHORIZATION": read_strategy_authorization,
        "ACCOUNT_IDENTITY": read_account_identity,
    }
    fields = {name: field for name, (_, field) in OPERATOR_INPUT_FILES.items()}
    fields["RISK_POLICY"] = _RISK_POLICY_BINDING_FIELD
    refused: list[tuple[str, str]] = []
    for name, (filename, _) in OPERATOR_INPUT_FILES.items():
        if not str(getattr(binding, fields[name], "") or ""):
            continue
        if not (_directory(root) / filename).exists():
            continue
        try:
            # The risk policy's pin is derived, as composition derives it: the
            # binding names the owner's approval, and the file holds its engine
            # form. Every other field is the file's own digest.
            pin = (
                bound_risk_policy_fingerprint(binding, root=root)
                if name == "RISK_POLICY"
                else str(getattr(binding, fields[name]))
            )
            readers[name](root, expected_fingerprint=pin)
        except RuntimeBindingError as exc:
            refused.append((name, str(exc)))
    return tuple(refused)


def _read_body(path: Path, *, code: str, what: str) -> dict[str, Any]:
    """Read one authored artefact, refusing rather than defaulting."""
    if not path.exists():
        raise RuntimeBindingError(
            code,
            f"{what} has not been authored at {path}. Operations do not invent one: "
            "a composition root that supplies its own would be deciding something an "
            "operator has to decide, and the number would look authoritative",
        )
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"{what} at {path} could not be read: {type(exc).__name__}",
        ) from exc
    if not isinstance(body, dict):
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"{what} at {path} is not an object",
        )
    return body


def read_risk_policy(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the authored risk policy for this runtime.

    Args:
        root: The operations root.
        expected_fingerprint: The engine digest, `RiskPolicy.fingerprint()`,
            of the approved policy the active binding names, as
            `bound_risk_policy_fingerprint` derives it. The policy is refused
            unless it digests to exactly that. It is the one digest that covers
            every limit the engine applies, the loss controls included. It is
            not the value the binding records: a binding records the digest of
            the owner's approval, which this file does not contain. Empty skips
            the check, which is how a V1 binding, naming no policy, reads every
            artefact.

    Returns:
        The `RiskPolicy`, exactly as authored. No limit is relaxed, defaulted or
        widened here.

    Raises:
        RuntimeBindingError: `RUNTIME_RISK_POLICY_NOT_AUTHORED` when the
            artefact is absent, `RUNTIME_OPERATOR_INPUT_UNREADABLE` when it
            cannot be parsed or omits a required limit, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the expected value.
    """
    from stock_screener.portfolio_risk import RiskPolicy
    from stock_screener.portfolio_risk.policy import ConstructionMode

    path = _directory(root) / RISK_POLICY_FILENAME
    body = _read_body(
        path, code=Code.RUNTIME_RISK_POLICY_NOT_AUTHORED, what="the runtime risk policy"
    )
    # Every field the owner approved, not merely the ones `RiskPolicy` needs to
    # construct. Reconstructing a subset left the drawdown ladder, the
    # volatility ceiling, both ADV fractions, the per-trade cap and the
    # correlation controls to engine defaults — the loss controls, silently
    # replaced by `EXAMPLE_POLICY_V1`'s, which declares itself unauthorised.
    # `construction_mode` mattered most: defaulting it to
    # NORMALIZE_TO_INVESTABLE_BUDGET was measured at 3.17x expansion on a 0.30
    # request, which the frozen risk rule forbids outright.
    required = (
        "policy_id",
        "policy_version",
        "construction_mode",
        "max_gross_exposure",
        "max_position_weight",
        "max_positions",
        "min_cash_weight",
        "max_trade_notional_weight",
        "min_position_weight",
        "max_portfolio_volatility",
        "max_position_adv_fraction",
        "max_trade_adv_fraction",
        "drawdown_bands",
        "max_risk_metric_age_seconds",
        "correlation_threshold",
        "max_correlated_pair_exposure",
    )
    absent = [name for name in required if name not in body]
    if absent:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the authored risk policy at {path} omits {absent}. A missing limit is "
            "not an absent limit: it would be filled by a default nobody approved",
        )
    try:
        policy = RiskPolicy(
            policy_id=str(body["policy_id"]),
            policy_version=str(body["policy_version"]),
            long_only=bool(body.get("long_only", True)),
            max_gross_exposure=float(body["max_gross_exposure"]),
            max_net_exposure=(
                None if body.get("max_net_exposure") is None else float(body["max_net_exposure"])
            ),
            max_position_weight=float(body["max_position_weight"]),
            # `null` is an explicit no-cap under PORTFOLIO_RISK_ENGINE_V1_3 and
            # is not the same thing as the key being absent: the key is still
            # required above, so a policy that forgot to state a cap is refused
            # while one that states there is none is honoured.
            max_positions=(
                None if body.get("max_positions") is None else int(body["max_positions"])
            ),
            min_cash_weight=float(body["min_cash_weight"]),
            max_trade_notional_weight=_optional_float(body["max_trade_notional_weight"]),
            min_position_weight=_optional_float(body["min_position_weight"]),
            max_portfolio_volatility=_optional_float(body["max_portfolio_volatility"]),
            max_position_adv_fraction=_optional_float(body["max_position_adv_fraction"]),
            max_trade_adv_fraction=_optional_float(body["max_trade_adv_fraction"]),
            drawdown_bands=_drawdown_bands(body["drawdown_bands"]),
            max_risk_metric_age_seconds=_optional_float(body["max_risk_metric_age_seconds"]),
            correlation_threshold=_optional_float(body["correlation_threshold"]),
            max_correlated_pair_exposure=_optional_float(body["max_correlated_pair_exposure"]),
            construction_mode=ConstructionMode(str(body["construction_mode"])),
            production_authorized=bool(body.get("production_authorized", False)),
        )
    except Exception as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the authored risk policy at {path} is not a valid policy: "
            f"{type(exc).__name__}: {exc}",
        ) from exc
    got = policy.fingerprint()
    if expected_fingerprint and got != expected_fingerprint:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH,
            f"the authored risk policy at {path} digests to {got[:16]}… and the "
            f"approved policy the active runtime binding names digests to "
            f"{expected_fingerprint[:16]}…. It is not accepted and nothing is "
            "substituted: the risk policy is the only sizing authority, and one "
            "edited after it was bound would size every order",
        )
    return policy


def symbol_mapping_fingerprint(mapping: Any) -> str:
    """The digest of a routing map, over the fields that decide routing.

    One definition, used by the transition that pins it and by the read that
    verifies it — two digests of the same artefact would eventually disagree
    and the disagreement would read as tamper.

    Args:
        mapping: The `SymbolMapping`.

    Returns:
        The digest, over identity, symbol and declared fractionability in
        identity order.
    """
    from stock_screener.execution import fingerprint_of

    return fingerprint_of(
        {
            "symbols": [
                {
                    "kind": row.kind,
                    "identity_id": row.identity_id,
                    "symbol": row.symbol,
                    "fractionable": row.fractionable,
                }
                for row in sorted(mapping.entries, key=lambda row: (row.kind, row.identity_id))
            ]
        }
    )


def read_symbol_mapping(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the authored venue symbol mapping for this runtime.

    Args:
        root: The operations root.
        expected_fingerprint: The fingerprint the active binding names. The map
            is refused unless it matches — this is the artefact the adapter
            turns an identity into a venue symbol with, so an unpinned one
            could reroute a holding to another ticker with every other
            fingerprint check still passing.

    Returns:
        The `SymbolMapping`.

    Raises:
        RuntimeBindingError: `RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED` when absent,
            `RUNTIME_OPERATOR_INPUT_UNREADABLE` when malformed, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the bound value.
    """
    from stock_screener.execution.external import SymbolMapping, VenueSymbol

    path = _directory(root) / SYMBOL_MAPPING_FILENAME
    body = _read_body(
        path,
        code=Code.RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED,
        what="the runtime venue symbol mapping",
    )
    rows = body.get("symbols")
    if not isinstance(rows, list) or not rows:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the authored symbol mapping at {path} declares no symbols. An empty "
            "mapping routes nothing, and a run that cannot route cannot size",
        )
    try:
        mapping = SymbolMapping.of(
            VenueSymbol(
                kind=str(row.get("kind", "COMPANY")),
                identity_id=int(row["identity_id"]),
                symbol=str(row["symbol"]),
                # Declared per symbol, as the venue reports it. The default is
                # whole shares only: an undeclared instrument is not assumed
                # fractionable, because a rounded quantity is not the
                # authorised order.
                fractionable=bool(row.get("fractionable", False)),
            )
            for row in rows
        )
    except Exception as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the authored symbol mapping at {path} is not valid: {type(exc).__name__}: {exc}",
        ) from exc
    _require_fingerprint(
        path,
        got=symbol_mapping_fingerprint(mapping),
        expected=expected_fingerprint,
        what="the authored symbol mapping",
    )
    return mapping


def installed_symbol_mapping(root: Path, *, binding: Any) -> Any:
    """Read the runtime's bound symbol mapping where one is installed.

    For read-only paths — the runtime smoke check, arming a soak — that
    reconcile but do not route an order, and so must run on a root with no
    mapping yet. The mapping is pinned exactly as the composition root pins
    it. A mapping that is present but malformed or not the bound one is still
    refused: only its absence is an answer.

    Args:
        root: The operations root.
        binding: The binding in force. Its `symbol_mapping_fingerprint`, where
            it names one, is the pin.

    Returns:
        The `SymbolMapping`, or `None` when none has been authored. A caller
        reconciling with `None` gets a blocking verdict whenever either side
        holds anything.

    Raises:
        RuntimeBindingError: `RUNTIME_OPERATOR_INPUT_UNREADABLE` or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`, as
            `read_symbol_mapping` raises them.
    """
    try:
        return read_symbol_mapping(
            root,
            expected_fingerprint=str(getattr(binding, "symbol_mapping_fingerprint", "") or ""),
        )
    except RuntimeBindingError as exc:
        if exc.code == Code.RUNTIME_SYMBOL_MAPPING_NOT_AUTHORED:
            return None
        raise


def stored_marks(*, settings: Any, mapping: Any, as_of: str = "") -> dict[str, Decimal]:
    """Sizing marks for every identity this runtime can route.

    Read from the stored price history rather than fetched at submission time,
    so a replay sizes against the same numbers. An identity with no stored
    close gets no mark, and the submission authority already refuses to size an
    identity it has no mark for rather than sending one at a guessed price.

    Args:
        settings: Typed application settings, for the database.
        mapping: The authored symbol mapping, naming the routable identities.
        as_of: Size against the last close on or before this date, ISO. Empty
            means the latest stored close.

    Returns:
        Marks by identity label. Identities with no stored price are absent.
    """
    from datetime import date

    from data_access import PriceHistoryRepository
    from data_access.session import session_scope

    boundary = date.fromisoformat(as_of) if as_of else None
    marks: dict[str, Decimal] = {}
    with _session_factory(settings) as factory, session_scope(factory) as session:
        prices = PriceHistoryRepository(session)
        for entry in mapping.entries:
            bars = prices.list_for_company(entry.identity_id, until=boundary)
            if not bars:
                continue
            marks[f"{entry.kind}:{entry.identity_id}"] = Decimal(str(bars[-1].close))
    return marks


@contextmanager
def _session_factory(settings: Any) -> Iterator[Any]:
    """Open a database session factory for the configured database."""
    from data_access import build_session_factory, create_engine_from_url

    engine = create_engine_from_url(settings.database_url)
    try:
        yield build_session_factory(engine)
    finally:
        engine.dispose()


def write_risk_policy(root: Path, body: dict[str, Any]) -> Path:
    """Persist an authored risk policy.

    The operator action, exposed so a CLI command or an offline test root can
    perform it explicitly. It writes exactly what it is given: this function
    authorises nothing and supplies no limit of its own.

    Args:
        root: The operations root.
        body: The authored policy.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / RISK_POLICY_FILENAME
    atomic_write_verified(path, {"version": OPERATOR_INPUTS_VERSION, **body})
    return path


def write_symbol_mapping(root: Path, symbols: list[dict[str, Any]]) -> Path:
    """Persist an authored venue symbol mapping.

    Args:
        root: The operations root.
        symbols: The declared symbols.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / SYMBOL_MAPPING_FILENAME
    atomic_write_verified(path, {"version": OPERATOR_INPUTS_VERSION, "symbols": list(symbols)})
    return path


def _require_fingerprint(path: Path, *, got: str, expected: str, what: str) -> None:
    """Refuse an artefact that does not digest to what the binding names.

    Args:
        path: Where it was read from.
        got: The artefact's own fingerprint, recomputed from its content.
        expected: The fingerprint the active binding records. Empty skips the
            check, for an artefact no binding field pins.
        what: The artefact, for the message.

    Raises:
        RuntimeBindingError: `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH`. The
            same refusal for tamper, for drift and for the wrong file — the
            runtime cannot tell them apart and must not guess.
    """
    if not expected or got == expected:
        return
    raise RuntimeBindingError(
        Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH,
        f"{what} at {path} digests to {got[:16]}… and the active runtime binding "
        f"names {expected[:16]}…. It is not accepted and nothing is substituted: "
        "a deployment authority that could be edited after it was bound would "
        "authorise whatever the editor chose",
    )


def read_deployment_universe(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the frozen deployment universe this runtime is bound to.

    Reconstructed from the stored body rather than re-derived from the provider.
    That is the whole point of freezing it: the identities a deployment may
    reach must not change because the venue reclassified something between the
    review and the run.

    Args:
        root: The operations root.
        expected_fingerprint: The fingerprint the active binding names. The
            artefact is refused unless it matches.

    Returns:
        The `DeploymentUniverse`.

    Raises:
        RuntimeBindingError: `RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED` when
            absent, `RUNTIME_OPERATOR_INPUT_UNREADABLE` when malformed or of an
            unknown contract version, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the bound value.
    """
    from .universe import (
        DEPLOYMENT_UNIVERSE_VERSION,
        DeploymentExclusion,
        DeploymentUniverse,
    )

    path = _directory(root) / DEPLOYMENT_UNIVERSE_FILENAME
    body = _read_body(
        path,
        code=Code.RUNTIME_DEPLOYMENT_UNIVERSE_NOT_AUTHORED,
        what="the runtime deployment universe",
    )
    if str(body.get("version", "")) != DEPLOYMENT_UNIVERSE_VERSION:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the deployment universe at {path} declares version "
            f"{body.get('version')!r} and this build reads "
            f"{DEPLOYMENT_UNIVERSE_VERSION}. An unknown contract is refused "
            "rather than parsed hopefully",
        )
    try:
        universe = DeploymentUniverse(
            members=tuple((str(kind), int(identity_id)) for kind, identity_id in body["members"]),
            exclusions=tuple(
                DeploymentExclusion(
                    kind=str(row["kind"]),
                    identity_id=int(row["identity_id"]),
                    reason=str(row["reason"]),
                )
                for row in body.get("exclusions", ())
            ),
            mapping_fingerprint=str(body["mapping_fingerprint"]),
            provider=str(body["provider"]),
            environment=str(body["environment"]),
            evidence_at=str(body["evidence_at"]),
            source_universe=str(body["source_universe"]),
            source_universe_as_of=str(body["source_universe_as_of"]),
        )
    except Exception as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the deployment universe at {path} is not valid: {type(exc).__name__}: {exc}",
        ) from exc
    if not universe.members:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the deployment universe at {path} has no members. An empty universe "
            "selects nothing and would read as a quiet no-op rather than the "
            "misconfiguration it is",
        )
    _require_fingerprint(
        path,
        got=universe.fingerprint(),
        expected=expected_fingerprint,
        what="the deployment universe",
    )
    return universe


def read_deployment_capability(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the frozen deployment-scoped capability proof.

    Args:
        root: The operations root.
        expected_fingerprint: The fingerprint the active binding names.

    Returns:
        The `DeploymentExecutionCapability`.

    Raises:
        RuntimeBindingError: `RUNTIME_DEPLOYMENT_CAPABILITY_NOT_AUTHORED` when
            absent, `RUNTIME_OPERATOR_INPUT_UNREADABLE` when malformed or of an
            unknown contract version, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the bound value.
    """
    from .deployment_capability import (
        DEPLOYMENT_CAPABILITY_VERSION,
        DeploymentExecutionCapability,
    )

    path = _directory(root) / DEPLOYMENT_CAPABILITY_FILENAME
    body = _read_body(
        path,
        code=Code.RUNTIME_DEPLOYMENT_CAPABILITY_NOT_AUTHORED,
        what="the runtime deployment capability",
    )
    if str(body.get("version", "")) != DEPLOYMENT_CAPABILITY_VERSION:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the deployment capability at {path} declares version "
            f"{body.get('version')!r} and this build reads "
            f"{DEPLOYMENT_CAPABILITY_VERSION}",
        )
    try:
        capability = DeploymentExecutionCapability(
            provider=str(body["provider"]),
            environment=str(body["environment"]),
            instrument_mapping_fingerprint=str(body["instrument_mapping_fingerprint"]),
            deployment_universe_fingerprint=str(body["deployment_universe_fingerprint"]),
            required_capability=str(body["required_capability"]),
            eligible_identities=int(body["eligible_identities"]),
            verified_identities=int(body["verified_identities"]),
            missing_identities=tuple(str(row) for row in body.get("missing_identities", ())),
            non_routable_identities=tuple(
                str(row) for row in body.get("non_routable_identities", ())
            ),
            non_tradable_identities=tuple(
                str(row) for row in body.get("non_tradable_identities", ())
            ),
            non_fractionable_identities=tuple(
                str(row) for row in body.get("non_fractionable_identities", ())
            ),
            unknown_fractionability_identities=tuple(
                str(row) for row in body.get("unknown_fractionability_identities", ())
            ),
            supported=bool(body["supported"]),
            scope=str(body["scope"]),
        )
    except Exception as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the deployment capability at {path} is not valid: {type(exc).__name__}: {exc}",
        ) from exc
    _require_fingerprint(
        path,
        got=capability.fingerprint(),
        expected=expected_fingerprint,
        what="the deployment capability",
    )
    return capability


def write_deployment_universe(root: Path, universe: Any) -> Path:
    """Persist a frozen deployment universe as an operator artefact.

    Writes the universe's own serialisation, so what is read back digests to
    exactly what was reviewed. It authorises nothing: the binding transition is
    what makes an artefact authoritative.

    Args:
        root: The operations root.
        universe: The `DeploymentUniverse` to freeze.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / DEPLOYMENT_UNIVERSE_FILENAME
    atomic_write_verified(path, universe.as_json())
    return path


def write_deployment_capability(root: Path, capability: Any) -> Path:
    """Persist a frozen deployment-scoped capability proof.

    Args:
        root: The operations root.
        capability: The `DeploymentExecutionCapability` to freeze.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / DEPLOYMENT_CAPABILITY_FILENAME
    atomic_write_verified(path, capability.as_json())
    return path


def read_strategy_authorization(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the deployment grant this runtime is bound to.

    The grant is an operator artefact rather than something production
    reconstructs, for the same reason the risk policy is: it records a judgement
    only an owner can make. Production's job is to check that the grant on disk
    is the one the binding names, and then to ask it whether this exact
    strategy, universe and environment are covered.

    Args:
        root: The operations root.
        expected_fingerprint: The fingerprint the active binding names. The
            artefact is refused unless it matches.

    Returns:
        The `StrategyDeploymentAuthorizationV2`.

    Raises:
        RuntimeBindingError: `RUNTIME_STRATEGY_AUTHORIZATION_NOT_AUTHORED` when
            absent, `RUNTIME_OPERATOR_INPUT_UNREADABLE` when malformed or of an
            unknown contract, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the bound value.
    """
    from stock_screener.strategies import StrategyDeploymentAuthorizationV2, StrategyError

    path = _directory(root) / STRATEGY_AUTHORIZATION_FILENAME
    body = _read_body(
        path,
        code=Code.RUNTIME_STRATEGY_AUTHORIZATION_NOT_AUTHORED,
        what="the runtime strategy deployment authorization",
    )
    try:
        grant = StrategyDeploymentAuthorizationV2.from_body(body)
    except StrategyError as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the strategy authorization at {path} is not valid: {exc}",
        ) from exc
    _require_fingerprint(
        path,
        got=grant.fingerprint(),
        expected=expected_fingerprint,
        what="the strategy deployment authorization",
    )
    return grant


def write_strategy_authorization(root: Path, authorization: Any) -> Path:
    """Persist a deployment grant as an operator artefact.

    Writes the grant's own serialisation, so what is read back digests to
    exactly what was approved. It authorises nothing by being written: the
    binding transition is what makes an artefact authoritative.

    Args:
        root: The operations root.
        authorization: The grant to freeze.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / STRATEGY_AUTHORIZATION_FILENAME
    atomic_write_verified(path, authorization.as_json())
    return path


def read_account_identity(root: Path, *, expected_fingerprint: str = "") -> Any:
    """Read the account identity this runtime is bound to.

    Identity only: provider, environment and the account fingerprint. It is a
    separate artefact from the deployment capability on purpose — the two
    answer different questions, and a single record would make a capability
    change look like an account change, which is the defect P2.3.1J resolved.

    Args:
        root: The operations root.
        expected_fingerprint: The fingerprint the active binding names. The
            artefact is refused unless it matches.

    Returns:
        The `ExternalBrokerAccountIdentity`.

    Raises:
        RuntimeBindingError: `RUNTIME_ACCOUNT_IDENTITY_NOT_AUTHORED` when
            absent, `RUNTIME_OPERATOR_INPUT_UNREADABLE` when malformed or of an
            unknown contract, or
            `RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH` when it does not
            digest to the bound value.
    """
    from stock_screener.execution import ExecutionError
    from stock_screener.execution.external import ExternalBrokerAccountIdentity

    path = _directory(root) / ACCOUNT_IDENTITY_FILENAME
    body = _read_body(
        path,
        code=Code.RUNTIME_ACCOUNT_IDENTITY_NOT_AUTHORED,
        what="the runtime account identity",
    )
    try:
        identity = ExternalBrokerAccountIdentity.from_body(body)
    except ExecutionError as exc:
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"the account identity at {path} is not valid: {exc}",
        ) from exc
    _require_fingerprint(
        path,
        got=identity.fingerprint(),
        expected=expected_fingerprint,
        what="the account identity",
    )
    return identity


def write_account_identity(root: Path, identity: Any) -> Path:
    """Persist an account identity as an operator artefact.

    Args:
        root: The operations root.
        identity: The `ExternalBrokerAccountIdentity` to freeze.

    Returns:
        Where it was written.
    """
    from stock_screener.paper_operations import atomic_write_verified

    path = _directory(root) / ACCOUNT_IDENTITY_FILENAME
    atomic_write_verified(path, identity.as_json())
    return path


def _optional_float(value: Any) -> float | None:
    """Read a limit that may legitimately be absent.

    `None` is an explicit "no limit" in several `RiskPolicy` fields and is not
    the same thing as the key being missing — presence is required by the caller
    before this is reached, so a policy that forgot a field is refused while one
    that states a field has no bound is honoured.

    Args:
        value: The authored value.

    Returns:
        The float, or `None`.
    """
    return None if value is None else float(value)


def _drawdown_bands(rows: Any) -> tuple[Any, ...]:
    """Rebuild the owner's drawdown ladder.

    Each rung is `(threshold, multiplier, label)` as the artefact stores it. The
    mode is `NORMAL` on every rung: the owner approved exposure caps and nothing
    else, and promoting a rung to REDUCE_ONLY or HALTED here would add behaviour
    they did not ask for — the same reasoning the authored artefact records.

    Args:
        rows: The authored bands.

    Returns:
        The bands, in the order authored.

    Raises:
        RuntimeBindingError: `RUNTIME_OPERATOR_INPUT_UNREADABLE` if a rung is not
            a triple.

        An **empty** ladder is accepted. The key is required to be present, and
        presence is what proves nothing was dropped in transit — so `[]` is an
        owner who approved no drawdown response, exactly as `null` elsewhere is
        a limit they approved as unbounded. `RiskPolicy` accepts no bands and
        applies no scaling, which is a policy, not a gap.
    """
    from stock_screener.portfolio_risk.drawdown import DrawdownBand
    from stock_screener.portfolio_risk.policy import PolicyMode

    if not isinstance(rows, list | tuple):
        raise RuntimeBindingError(
            Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
            f"drawdown_bands must be a list of rungs; got {type(rows).__name__}",
        )
    bands: list[Any] = []
    for row in rows:
        if not isinstance(row, list | tuple) or len(row) != 3:
            raise RuntimeBindingError(
                Code.RUNTIME_OPERATOR_INPUT_UNREADABLE,
                f"a drawdown band must be (threshold, multiplier, label); got {row!r}",
            )
        threshold, multiplier, label = row
        bands.append(
            DrawdownBand(
                threshold=float(threshold),
                max_gross_multiplier=float(multiplier),
                mode=PolicyMode.NORMAL,
                label=str(label),
            )
        )
    return tuple(bands)


def authored_risk_policy_body(policy: Any) -> dict[str, Any]:
    """Serialise a `RiskPolicy` into exactly what `read_risk_policy` requires.

    Writer and reader kept symmetric on purpose. The gap this closes is the one
    an independent review found: the reader reconstructed a handful of fields
    while callers hand-assembled bodies of their own, so a limit could be
    approved, written and then silently replaced by an engine default. A caller
    that serialises through here cannot produce a body the reader will refuse,
    and a field added to the contract fails in both directions at once.

    Args:
        policy: The `RiskPolicy` to author.

    Returns:
        The body, JSON-safe. `drawdown_bands` become `(threshold, multiplier,
        label)` triples and the construction mode becomes its string value.
    """
    return {
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "long_only": policy.long_only,
        # Tolerant of either form: `ConstructionMode` is a `StrEnum`, so a
        # policy built from a raw string holds a plain `str` and one built from
        # the enum holds a member. Both serialise to the same text.
        "construction_mode": str(
            getattr(policy.construction_mode, "value", policy.construction_mode)
        ),
        "max_gross_exposure": policy.max_gross_exposure,
        "max_net_exposure": policy.max_net_exposure,
        "max_position_weight": policy.max_position_weight,
        "max_positions": policy.max_positions,
        "min_cash_weight": policy.min_cash_weight,
        "max_trade_notional_weight": policy.max_trade_notional_weight,
        "min_position_weight": policy.min_position_weight,
        "max_portfolio_volatility": policy.max_portfolio_volatility,
        "max_position_adv_fraction": policy.max_position_adv_fraction,
        "max_trade_adv_fraction": policy.max_trade_adv_fraction,
        "drawdown_bands": [
            [band.threshold, band.max_gross_multiplier, band.label]
            for band in policy.drawdown_bands
        ],
        "max_risk_metric_age_seconds": policy.max_risk_metric_age_seconds,
        "correlation_threshold": policy.correlation_threshold,
        "max_correlated_pair_exposure": policy.max_correlated_pair_exposure,
        "production_authorized": policy.production_authorized,
    }
