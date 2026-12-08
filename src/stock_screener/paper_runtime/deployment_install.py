"""Install a reviewed deployment into the runtime root, and rebind V1 to V4.

The second half of the operator path P1-T3 began. `stage_deployment` writes a
staging directory the owner reviews; `plan_install` and `install_deployment`
(`PAPER_DEPLOYMENT_INSTALL_V1`) consume it:

- **Plan first.** `plan_install` verifies the staging directory completely —
  every file against `MANIFEST.json`, every artefact through its own `read_*`
  function, the artefacts against each other, the grant against the staged
  universe, the manifest against this runtime's binding — and checks the
  runtime is safe to change. It writes nothing.
- **One transition.** `install_deployment` writes the five artefacts a V4
  binding pins by their own digest, makes one `revise_deployment` call that
  supersedes the active binding directly with a V4, and writes the risk policy
  last. No V2 or V3 binding is written on the way; `rebind_runtime` is not
  used.
- **Never a mix composition accepts.** A V1 binding pins neither the risk policy
  nor the symbol mapping, so the risk policy is written only after the binding
  pins everything else, and a V1 root that already holds a risk policy is
  refused before any write. A failure part-way leaves a runtime composition
  refuses by name, and the refusal says which state it is in.
- **Idempotent, and never arms.** A staging directory already installed is
  reported as such and changes nothing. Arming stays a separate owner command;
  nothing here constructs a transport, an adapter or a grant to operate.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "DEPLOYMENT_INSTALL_VERSION",
    "INSTALL_ORDER",
    "PINNED_ARTEFACTS",
    "DeploymentInstallPlan",
    "InstallState",
    "StagedArtefact",
    "install_deployment",
    "plan_install",
    "runtime_survey_lines",
]

#: The install contract.
DEPLOYMENT_INSTALL_VERSION = "PAPER_DEPLOYMENT_INSTALL_V1"

#: The artefacts a V4 binding pins by their own digest, in the order they are
#: written. Written before the binding transition, because `revise_deployment`
#: pins the symbol mapping by reading it from disk.
PINNED_ARTEFACTS: tuple[str, ...] = (
    "SYMBOL_MAPPING",
    "DEPLOYMENT_UNIVERSE",
    "DEPLOYMENT_CAPABILITY",
    "STRATEGY_AUTHORIZATION",
    "ACCOUNT_IDENTITY",
)

#: Every artefact in write order: the pinned five, then the risk policy, written
#: only once the binding is V4. A V1 binding pins nothing, so a policy written
#: earlier would compose with it; a V4 binding pins the policy at composition
#: (P1-T12), to the engine form of the approved policy it names.
INSTALL_ORDER: tuple[str, ...] = (*PINNED_ARTEFACTS, "RISK_POLICY")

#: The manifest entry for the full instrument mapping the universe came from.
_EVIDENCE_ARTEFACT = "INSTRUMENT_MAPPING_EVIDENCE"

#: The bindings this command may supersede. A V1 or V4 predecessor is the case
#: the write order is argued for; V2 and V3 pin a different subset and are not.
_SUPPORTED_PREDECESSORS = (
    "PAPER_OPERATIONS_RUNTIME_BINDING_V1",
    "PAPER_OPERATIONS_RUNTIME_BINDING_V4",
)


class InstallState(StrEnum):
    """How far a staging directory has already been installed.

    Attributes:
        NOT_INSTALLED: The runtime is bound to the binding the manifest targets.
        RISK_POLICY_OUTSTANDING: The V4 binding this staging produces is active
            and every pinned artefact is in place, but no risk policy is. An
            earlier install stopped after its binding transition.
        INSTALLED: Everything is in place. A further install changes nothing.
    """

    NOT_INSTALLED = "NOT_INSTALLED"
    RISK_POLICY_OUTSTANDING = "RISK_POLICY_OUTSTANDING"
    INSTALLED = "INSTALLED"


@dataclass(frozen=True)
class StagedArtefact:
    """One operator artefact: where it is staged and where it installs.

    Attributes:
        artefact: Its name, for example `RISK_POLICY`.
        staged: Its path in the staging directory.
        target: Its path in the runtime root.
        sha256: The digest of its staged bytes, as the manifest records it.
        fingerprint: Its own fingerprint, as its reader computes it.
        binding_field: The V4 binding field that pins it, or `""`.
        present: Whether the runtime root already holds the file.
        identical: Whether the file the root holds is byte-identical to it.
    """

    artefact: str
    staged: Path
    target: Path
    sha256: str
    fingerprint: str
    binding_field: str
    present: bool
    identical: bool

    @property
    def effect(self) -> str:
        """What installing it does to the root."""
        if self.identical:
            return "unchanged"
        return "replaces" if self.present else "new"


@dataclass(frozen=True)
class DeploymentInstallPlan:
    """A verified staging directory and exactly what installing it would do.

    Attributes:
        root: The operations root.
        staging: The staging directory.
        manifest: The staging manifest.
        manifest_sha256: The digest of the manifest's bytes.
        state: How far it is already installed.
        target: The binding the manifest was staged against.
        artefacts: The six artefacts, in write order.
        mapping: The full instrument mapping the universe was derived from.
        universe: The staged deployment universe.
        capability: The staged deployment capability.
        grant: The staged strategy authorisation.
        identity: The staged account identity.
        risk_policy: The approved paper risk policy the staged one authors.
        risk_policy_body: The body written to `runtime/risk_policy.json`.
        strategy: The strategy the grant names, over the staged universe.
    """

    root: Path
    staging: Path
    manifest: dict[str, Any]
    manifest_sha256: str
    state: InstallState
    target: Any
    artefacts: tuple[StagedArtefact, ...]
    mapping: Any
    universe: Any
    capability: Any
    grant: Any
    identity: Any
    risk_policy: Any
    risk_policy_body: dict[str, Any]
    strategy: Any

    def artefact(self, name: str) -> StagedArtefact:
        """One artefact, by name."""
        return next(row for row in self.artefacts if row.artefact == name)

    def lines(self) -> tuple[str, ...]:
        """The plan, for a terminal: every file and the binding transition."""
        from .rebind import RUNTIME_BINDING_V4_VERSION

        target = self.target
        lines = [
            f"  staging            : {self.staging}",
            f"  manifest           : {self.manifest_sha256[:16]}… staged at "
            f"{self.manifest.get('staged_at', '')} by {self.manifest.get('code_commit', '')}",
            f"  runtime            : {self.root} ({target.runtime_id})",
            f"  state              : {self.state}",
            "",
            "  WRITES, in this order",
        ]
        for index, name in enumerate(INSTALL_ORDER, start=1):
            row = self.artefact(name)
            lines.append(
                f"    {index}. {row.target.relative_to(self.root).as_posix():<34} "
                f"{row.fingerprint[:16]}…  {row.effect}"
            )
            if name == PINNED_ARTEFACTS[-1]:
                lines.append("       then one revise_deployment call: the binding transition below")
        lines += [
            "",
            "  BINDING TRANSITION",
            f"    from               : {target.version} {target.fingerprint()[:16]}…",
            f"    to                 : {RUNTIME_BINDING_V4_VERSION}, directly; no V2 or "
            "V3 binding is written",
            f"    account binding    : {target.account_binding_fingerprint[:16]}… "
            "(the predecessor's, carried unchanged)",
            f"    account identity   : {self.identity.fingerprint()[:16]}…",
            f"    strategy           : {target.strategy_id} {target.strategy_version} -> "
            f"{self.strategy.strategy_version} {self.strategy.fingerprint()[:16]}…",
            f"    grant              : {self.grant.authorization_id} "
            f"{self.grant.fingerprint()[:16]}…",
            f"    risk policy        : {self.risk_policy.fingerprint()[:16]}…",
            f"    instrument mapping : {self.mapping.fingerprint()[:16]}…",
            f"    deployment universe: {self.universe.fingerprint()[:16]}… "
            f"({self.universe.size} members)",
            f"    capability         : {self.capability.fingerprint()[:16]}…",
        ]
        return tuple(lines)


# -- the plan ------------------------------------------------------------------


def plan_install(*, root: Path, staging: Path, now: str) -> DeploymentInstallPlan:
    """Verify a staging directory against this runtime, and write nothing.

    Every refusal the install can make before its first write is made here, so
    a plan that succeeds is the plan `install_deployment` carries out.

    Args:
        root: The operations root.
        staging: The staging directory `stage_deployment` wrote.
        now: The instant, for whether an arming grant has expired.

    Returns:
        The plan.

    Raises:
        RuntimeBindingError: `RUNTIME_NOT_BOUND` for a root with no runtime;
            `DEPLOYMENT_INSTALL_REFUSED` for a staging directory that is absent
            or inside the root, a manifest that cannot be read, or a predecessor
            this install does not supersede; `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH`
            for a file that does not match the manifest, fails its reader, or
            disagrees with another artefact or with the bound account;
            `DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE` for a grant that does
            not authorise the staged strategy over the staged universe;
            `DEPLOYMENT_TARGET_MISMATCH` for a manifest staged against another
            binding; `DEPLOYMENT_RUNTIME_NOT_QUIESCENT` for an armed runtime, a
            run in progress or an unresolved submission;
            `DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT` for a risk policy the
            install could only mix with the old binding.
    """
    from .binding import RuntimeBindingStore
    from .rebind import RuntimeBindingHistory, active_binding

    if not (root / "runtime").exists():
        raise RuntimeBindingError(
            Code.RUNTIME_NOT_BOUND,
            f"no paper runtime is bootstrapped at {root}. A deployment is installed "
            "into a runtime that exists",
        )
    _require_staging_directory(staging, root=root)
    manifest, manifest_sha256 = _read_manifest(staging)
    listed = _verified_files(staging, manifest)
    loaded = _load_artefacts(staging, listed)
    active = active_binding(root)
    target = _target_binding(
        str(manifest.get("target_binding", {}).get("fingerprint", "")),
        active=active,
        history=RuntimeBindingHistory(root),
        origin=RuntimeBindingStore(root).require(),
    )
    _require_consistent(loaded, target=target, manifest=manifest)

    artefacts = tuple(
        _staged_artefact(name, root=root, staging=staging, row=listed[name])
        for name in INSTALL_ORDER
    )
    state = _install_state(active, target=target, loaded=loaded, artefacts=artefacts)
    plan = DeploymentInstallPlan(
        root=root,
        staging=staging,
        manifest=manifest,
        manifest_sha256=manifest_sha256,
        state=state,
        target=target,
        artefacts=artefacts,
        **loaded,
    )
    if state is InstallState.INSTALLED:
        return plan
    _require_quiescent(root, binding=active, now=now)
    if state is InstallState.NOT_INSTALLED:
        _require_risk_policy_replaceable(plan)
    return plan


def _require_staging_directory(staging: Path, *, root: Path) -> None:
    """Refuse a staging directory that is absent, or inside the runtime root."""
    if not staging.is_dir():
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED,
            f"{staging} is not a staging directory. Stage one with "
            "`paper-ops deployment-plan` first",
        )
    target = staging.resolve()
    operations = root.resolve()
    if target == operations or operations in target.parents:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED,
            f"{staging} is inside the operations root {root}. A staging directory is "
            "evidence for a review and lives outside the runtime it changes",
        )


def _read_manifest(staging: Path) -> tuple[dict[str, Any], str]:
    """The staging manifest and the digest of its bytes."""
    from .deployment_plan import DEPLOYMENT_STAGING_VERSION, MANIFEST_FILENAME

    path = staging / MANIFEST_FILENAME
    if not path.is_file():
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED,
            f"{staging} holds no {MANIFEST_FILENAME}. Nothing is installed that a "
            "manifest does not list and fingerprint",
        )
    raw = path.read_bytes()
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED, f"{path} is not valid JSON: {exc}"
        ) from exc
    if not isinstance(manifest, dict) or manifest.get("version") != DEPLOYMENT_STAGING_VERSION:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED,
            f"{path} is not a {DEPLOYMENT_STAGING_VERSION} manifest. A manifest of "
            "another shape is refused rather than read hopefully",
        )
    return manifest, hashlib.sha256(raw).hexdigest()


def _sha256(path: Path) -> str:
    """The digest of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verified_files(staging: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every artefact the manifest lists, each file checked against its digest.

    Returns:
        The manifest row for each artefact, by name.
    """
    from .deployment_plan import EVIDENCE_MAPPING_FILENAME
    from .operator_inputs import OPERATOR_INPUT_FILES

    expected = {
        **{name: f"runtime/{filename}" for name, (filename, _) in OPERATOR_INPUT_FILES.items()},
        _EVIDENCE_ARTEFACT: EVIDENCE_MAPPING_FILENAME,
    }
    rows: dict[str, dict[str, Any]] = {}
    for row in manifest.get("files", ()):
        name = str(row.get("artefact", ""))
        if name in rows:
            raise _mismatch(f"the manifest lists {name} twice")
        rows[name] = dict(row)
    missing = sorted(set(expected) - set(rows))
    if missing:
        raise _mismatch(f"the manifest does not list {missing}")
    base = staging.resolve()
    for name, path in expected.items():
        row = rows[name]
        if str(row.get("path", "")) != path:
            raise _mismatch(
                f"the manifest places {name} at {row.get('path')!r}; it is read from "
                f"{path!r}, so a digest of any other file would prove nothing about it"
            )
        staged = staging / path
        if not staged.is_file() or base not in staged.resolve().parents:
            raise _mismatch(f"{path} is listed in the manifest and is not in {staging}")
        if _sha256(staged) != str(row.get("sha256", "")):
            raise _mismatch(
                f"{path} does not match the SHA-256 the manifest records. It changed "
                "after it was staged, and what was reviewed is not what is here"
            )
    return rows


def _mismatch(detail: str) -> RuntimeBindingError:
    """A refusal for a staged artefact that is not what was reviewed."""
    return RuntimeBindingError(
        Code.DEPLOYMENT_STAGED_ARTEFACT_MISMATCH,
        f"{detail}. Nothing is installed from this staging directory",
    )


def _load_artefacts(staging: Path, listed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Each artefact, read by its own reader at the manifest's fingerprint."""
    from stock_screener.execution import ExecutionError

    from .deployment import paper_risk_policy_v2
    from .operator_inputs import (
        OPERATOR_INPUTS_VERSION,
        authored_risk_policy_body,
        read_account_identity,
        read_deployment_capability,
        read_deployment_universe,
        read_risk_policy,
        read_strategy_authorization,
        read_symbol_mapping,
    )
    from .resolver import resolve_strategy

    def pinned(name: str) -> str:
        return str(listed[name].get("fingerprint", ""))

    try:
        read_symbol_mapping(staging, expected_fingerprint=pinned("SYMBOL_MAPPING"))
        symbols = json.loads((staging / str(listed["SYMBOL_MAPPING"]["path"])).read_text("utf-8"))
        universe = read_deployment_universe(
            staging, expected_fingerprint=pinned("DEPLOYMENT_UNIVERSE")
        )
        capability = read_deployment_capability(
            staging, expected_fingerprint=pinned("DEPLOYMENT_CAPABILITY")
        )
        grant = read_strategy_authorization(
            staging, expected_fingerprint=pinned("STRATEGY_AUTHORIZATION")
        )
        identity = read_account_identity(staging, expected_fingerprint=pinned("ACCOUNT_IDENTITY"))
        read_risk_policy(staging)
        strategy = resolve_strategy(
            strategy_id=grant.strategy_id,
            strategy_version=grant.strategy_version,
            strategy_fingerprint=grant.strategy_fingerprint,
            universe=universe,
        )
    except (RuntimeBindingError, ExecutionError) as exc:
        raise _mismatch(f"a staged artefact fails its reader: {exc}") from exc

    # The risk policy is held to the approved policy in this build: the staged
    # file must be exactly what that policy authors, and the manifest must name
    # it. Composition pins the runtime to the same policy once the binding names
    # it (P1-T12); this is where the staged file is shown to be that policy.
    policy = paper_risk_policy_v2()
    body = authored_risk_policy_body(policy.engine_policy())
    staged_policy = json.loads((staging / str(listed["RISK_POLICY"]["path"])).read_text("utf-8"))
    authored = json.loads(json.dumps({"version": OPERATOR_INPUTS_VERSION, **body}))
    if staged_policy != authored or pinned("RISK_POLICY") != policy.fingerprint():
        raise _mismatch(
            f"the staged risk policy is not the approved policy in this build "
            f"({policy.fingerprint()[:16]}…). A limit that differs from what was "
            "approved is not an approved limit"
        )
    # The routing map is the instrument mapping's routable records, exactly. A
    # map that differed would route identities the universe was not derived
    # from, with every pinned fingerprint still agreeing with itself.
    mapping = _evidence_mapping(staging / str(listed[_EVIDENCE_ARTEFACT]["path"]))
    if symbols.get("symbols") != json.loads(json.dumps(mapping.authored_symbols())):
        raise _mismatch(
            "the staged symbol mapping is not the routable records of the staged instrument mapping"
        )
    return {
        "mapping": mapping,
        "universe": universe,
        "capability": capability,
        "grant": grant,
        "identity": identity,
        "risk_policy": policy,
        "risk_policy_body": body,
        "strategy": strategy,
    }


def _evidence_mapping(path: Path) -> Any:
    """Rebuild the full instrument mapping from its staged evidence file.

    Read field by field and not coerced, so the rebuilt mapping digests to the
    fingerprint it was staged under exactly when nothing has been altered.
    """
    from .deployment import InstrumentMapping, InstrumentRecord

    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        mapping = InstrumentMapping(
            records=tuple(
                InstrumentRecord(
                    kind=row["kind"],
                    identity_id=row["identity_id"],
                    internal_symbol=row["internal_symbol"],
                    provider_asset_id=row["provider_asset_id"],
                    provider_symbol=row["provider_symbol"],
                    asset_class=row["asset_class"],
                    exchange=row["exchange"],
                    status=row["status"],
                    tradable=row["tradable"],
                    fractionable=row["fractionable"],
                    routability=row["routability"],
                    detail=row.get("detail", ""),
                )
                for row in body["records"]
            ),
            universe=body["universe"],
            universe_as_of=body["universe_as_of"],
            provider=body["provider"],
            environment=body["environment"],
            evidence_at=body["evidence_at"],
            provider_evidence_fingerprint=body["provider_evidence_fingerprint"],
            account_binding_fingerprint=body.get("account_binding_fingerprint", ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise _mismatch(f"the staged instrument mapping cannot be read: {exc!r}") from exc
    if mapping.fingerprint() != str(body.get("mapping_fingerprint", "")):
        raise _mismatch(
            "the staged instrument mapping does not digest to the fingerprint it records"
        )
    return mapping


def _target_binding(fingerprint: str, *, active: Any, history: Any, origin: Any) -> Any:
    """The binding the manifest was staged against, which must be this runtime's.

    It is the active binding, or, for a staging directory this command already
    installed, the binding the active one superseded.
    """
    candidates = [origin, *(row.binding for row in history.records())]
    for binding in candidates:
        if binding.fingerprint() != fingerprint:
            continue
        if binding.fingerprint() == active.fingerprint() or (
            str(getattr(active, "predecessor_fingerprint", "")) == fingerprint
        ):
            return binding
    raise RuntimeBindingError(
        Code.DEPLOYMENT_TARGET_MISMATCH,
        f"the staging directory was staged against binding {fingerprint[:16]}… and "
        f"this runtime's active binding is {active.version} "
        f"{active.fingerprint()[:16]}…. A deployment is reviewed against the binding "
        "it changes; stage it again against this one",
    )


def _require_consistent(loaded: dict[str, Any], *, target: Any, manifest: dict[str, Any]) -> None:
    """Refuse artefacts that disagree with each other or with the bound account."""
    from stock_screener.strategies import StrategyError, require_authorization

    mapping = loaded["mapping"]
    universe = loaded["universe"]
    capability = loaded["capability"]
    if universe.mapping_fingerprint != mapping.fingerprint():
        raise _mismatch(
            f"the staged universe was derived from mapping "
            f"{universe.mapping_fingerprint[:16]}… and the staged instrument mapping is "
            f"{mapping.fingerprint()[:16]}…"
        )
    if (
        capability.instrument_mapping_fingerprint != mapping.fingerprint()
        or capability.deployment_universe_fingerprint != universe.fingerprint()
    ):
        raise _mismatch(
            "the staged capability was proven for a different mapping or universe "
            "than the ones staged beside it"
        )
    if not capability.supported:
        raise _mismatch("the staged capability was recorded as not proven")
    strategy = loaded["strategy"]
    if strategy.strategy_id != target.strategy_id:
        raise _mismatch(
            f"the staged grant names strategy {strategy.strategy_id!r} and this runtime "
            f"is bound to {target.strategy_id!r}. A revision changes a strategy's "
            "version, never its identity"
        )
    try:
        require_authorization(
            loaded["grant"],
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.strategy_version,
            fingerprint=strategy.fingerprint(),
            environment="EXTERNAL_PAPER",
            universe_fingerprint=universe.fingerprint(),
        )
    except StrategyError as exc:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_GRANT_DOES_NOT_COVER_UNIVERSE,
            f"the staged grant does not authorise {strategy.strategy_version} over the "
            f"staged universe {universe.fingerprint()[:16]}…: {exc}. A re-read universe "
            "always has a new fingerprint, so the reviewed grant never covers it; the "
            "owner issues a grant for the approved universe",
        ) from exc
    _require_bound_account(loaded["identity"], target=target, manifest=manifest)


def _require_bound_account(identity: Any, *, target: Any, manifest: dict[str, Any]) -> None:
    """Refuse an account identity that is not the account these books belong to.

    A binding that records an account identity names it directly. A V1 binding
    records only the venue binding digest, which also covers capabilities and
    cannot be reproduced from an identity; the staging read the account through
    a venue binding whose digest the manifest records, and that digest must be
    the one this runtime was bootstrapped under. Nothing is recomputed.
    """
    bound = str(getattr(target, "account_identity_fingerprint", "") or "")
    if bound:
        if identity.fingerprint() != bound:
            raise _mismatch(
                f"the staged account identity is {identity.fingerprint()[:16]}… and this "
                f"runtime is bound to {bound[:16]}…. A deployment never changes the "
                "account these books belong to"
            )
        return
    read_through = str(manifest.get("evidence", {}).get("venue_binding_fingerprint", ""))
    if read_through != target.account_binding_fingerprint:
        raise _mismatch(
            f"the staging read the account through venue binding {read_through[:16]}… "
            f"and this runtime was bootstrapped under {target.account_binding_fingerprint[:16]}…"
            ". The staged identity cannot be tied to the account these books belong to"
        )


def _staged_artefact(
    name: str, *, root: Path, staging: Path, row: dict[str, Any]
) -> StagedArtefact:
    """One artefact's staged and installed paths, and how they compare."""
    from .operator_inputs import OPERATOR_INPUT_FILES

    filename, binding_field = OPERATOR_INPUT_FILES[name]
    target = root / "runtime" / filename
    present = target.is_file()
    return StagedArtefact(
        artefact=name,
        staged=staging / str(row["path"]),
        target=target,
        sha256=str(row["sha256"]),
        fingerprint=str(row["fingerprint"]),
        binding_field=binding_field,
        present=present,
        identical=present and _sha256(target) == str(row["sha256"]),
    )


def _install_state(
    active: Any,
    *,
    target: Any,
    loaded: dict[str, Any],
    artefacts: tuple[StagedArtefact, ...],
) -> InstallState:
    """How far this staging directory is already installed."""
    if active.fingerprint() == target.fingerprint():
        return InstallState.NOT_INSTALLED
    expected = {
        "predecessor_fingerprint": target.fingerprint(),
        "account_binding_fingerprint": target.account_binding_fingerprint,
        "strategy_fingerprint": loaded["strategy"].fingerprint(),
        "risk_policy_fingerprint": loaded["risk_policy"].fingerprint(),
        "instrument_mapping_fingerprint": loaded["mapping"].fingerprint(),
        **{row.binding_field: row.fingerprint for row in artefacts if row.binding_field},
    }
    drifted = sorted(
        name for name, value in expected.items() if str(getattr(active, name, "")) != value
    )
    if drifted:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_TARGET_MISMATCH,
            f"this runtime already moved on from the binding the staging directory "
            f"targets, and its active binding differs from what this staging produces "
            f"in {drifted}",
        )
    changed = [row.artefact for row in artefacts if row.binding_field and not row.identical]
    if changed:
        raise _mismatch(
            f"this staging directory's binding is active but {changed} in the runtime "
            "root no longer match it. Composition refuses that runtime on a pin"
        )
    policy = next(row for row in artefacts if row.artefact == "RISK_POLICY")
    if policy.identical:
        return InstallState.INSTALLED
    if not policy.present:
        return InstallState.RISK_POLICY_OUTSTANDING
    raise RuntimeBindingError(
        Code.DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT,
        "this staging directory's binding is active and runtime/risk_policy.json is "
        "not the staged policy. It is not overwritten: the owner decides what to do "
        "with that file",
    )


def _require_quiescent(root: Path, *, binding: Any, now: str) -> None:
    """Refuse unless the runtime is not armed, not running, and owes nothing.

    Each condition is read from its own store, and a store that cannot be read
    refuses: missing safety evidence is never a clean zero.
    """
    from stock_screener.paper_operations import ArmingStore, OperationsError, RunLeaseStore

    from .decisions import StrategyDecisionStore

    try:
        grant = ArmingStore(root).current()
        holder = RunLeaseStore(root).held_by()
        pending = StrategyDecisionStore(root).pending()
    except (OperationsError, RuntimeBindingError, OSError, ValueError) as exc:
        raise _not_quiescent(
            f"the control state cannot be read ({exc}), so whether the runtime is "
            "armed, running or owed a decision is unknown, and unknown is not safe"
        ) from exc
    if grant is not None and not grant.is_expired(now):
        raise _not_quiescent(
            f"the runtime is armed (grant {grant.authorization_id}, "
            f"{grant.allowed_mode}). Disarm it first: a deployment is never changed "
            "underneath a coordinator that may operate"
        )
    if holder is not None:
        raise _not_quiescent(
            f"run {holder} holds the run lease. A run is in progress, or one stopped "
            "without being recovered, and the deployment is not changed underneath it"
        )
    if pending is not None:
        raise _not_quiescent(
            f"decision {pending.decision_session} is {pending.status} and has not "
            "reached a terminal state. Let it execute, settle, miss or be superseded "
            "first"
        )
    state = _RuntimeExecutionState(root=root, binding=binding)
    if state.remote_state_unknown():
        raise _not_quiescent(
            f"submissions {list(state.unresolved)[:5]} were never resolved, so the "
            "venue may hold orders this runtime cannot account for"
        )
    if state.partially_executed():
        raise _not_quiescent(
            "the execution journal holds orders that have not settled into the book"
        )


def _not_quiescent(detail: str) -> RuntimeBindingError:
    """A refusal for a runtime that is not safe to change."""
    return RuntimeBindingError(
        Code.DEPLOYMENT_RUNTIME_NOT_QUIESCENT, f"{detail}. Nothing was written"
    )


@dataclass
class _RuntimeExecutionState:
    """This runtime's execution authority, as `revise_deployment` asks about it.

    Attributes:
        root: The operations root.
        binding: The binding in force, for the execution journal generation.
    """

    root: Path
    binding: Any

    @property
    def unresolved(self) -> tuple[str, ...]:
        """Client order ids whose submission the log never resolved."""
        from stock_screener.execution.external import SubmissionIntentLog

        return tuple(SubmissionIntentLog(self.root / "submissions").unresolved_intents())

    def remote_state_unknown(self) -> bool:
        """Whether any submission's fate at the venue is unknown."""
        return bool(self.unresolved)

    def partially_executed(self) -> bool:
        """Whether any order in the execution journal has not settled.

        Raises:
            RuntimeBindingError: `DEPLOYMENT_RUNTIME_NOT_QUIESCENT` when the journal
                cannot be read. An unreadable journal reports nothing about what is
                outstanding, and nothing is not none.
        """
        from stock_screener.execution import ExecutionError, ExecutionStore

        from .binding import RUNTIME_DIRECTORY
        from .settlement import outstanding_orders

        try:
            derived = (
                ExecutionStore(
                    self.root / RUNTIME_DIRECTORY / "execution",
                    generation=self.binding.execution_journal_generation,
                )
                .load_journal()
                .derive()
            )
        except (ExecutionError, OSError, KeyError, ValueError) as exc:
            raise _not_quiescent(
                f"the execution journal cannot be read ({type(exc).__name__}), so "
                "whether an order is still outstanding is unknown"
            ) from exc
        return bool(outstanding_orders(derived))


def _require_risk_policy_replaceable(plan: DeploymentInstallPlan) -> None:
    """Refuse a root whose risk policy the write order could mix with the old binding.

    A V1 binding pins neither the risk policy nor the symbol mapping, so a V1
    root holding any risk policy — even one byte-identical to the staged policy
    — would compose with the old binding and the new mapping the moment the
    pinned artefacts were written. A V4 root holding a different policy is
    refused as well. Since P1-T12 composition pins the risk policy too, so once
    the binding moved that root would not compose with the old policy: it would
    be refused on the pin until the file was replaced. The rule stays, because
    an install that left the runtime refusing every run is worse than one that
    never started, and the file is the owner's to decide about.
    """
    from .binding import PAPER_OPERATIONS_RUNTIME_BINDING_VERSION

    version = str(plan.target.version)
    if version not in _SUPPORTED_PREDECESSORS:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_REFUSED,
            f"this runtime is bound to {version}. The install supersedes a V1 or a V4 "
            "binding, the two whose intermediate states it has shown composition "
            "refuses; a V2 or V3 predecessor pins a different set of artefacts",
        )
    policy = plan.artefact("RISK_POLICY")
    if not policy.present:
        return
    if version == PAPER_OPERATIONS_RUNTIME_BINDING_VERSION:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT,
            f"this V1 runtime already holds {policy.target}. A V1 binding pins neither "
            "the risk policy nor the symbol mapping, so once the new mapping was "
            "written the old binding would compose with it — whatever the file "
            "holds. The file is not moved, renamed or deleted: the owner decides what "
            "to do with it, and then the install can run",
        )
    if not policy.identical:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_RISK_POLICY_ALREADY_PRESENT,
            f"this runtime holds a risk policy at {policy.target} that is not the "
            "staged one. Once the binding moved, composition would refuse this runtime "
            "on the risk policy pin until the file was replaced. The file is not "
            "overwritten: the owner decides what to do with it",
        )


# -- the install ---------------------------------------------------------------

#: The three steps of the write order, for a refusal that says where it stopped.
_STEPS: dict[int, str] = {
    1: "writing the five pinned artefacts",
    2: "the revise_deployment binding transition",
    3: "writing the risk policy",
    4: "verifying the installed runtime",
}


def install_deployment(plan: DeploymentInstallPlan, *, now: str, code_commit: str) -> Any:
    """Carry out a plan: the pinned artefacts, one transition, the risk policy.

    Args:
        plan: A plan `plan_install` produced, immediately before.
        now: When.
        code_commit: The build installing it.

    Returns:
        The active V4 binding. For a plan that was already installed, the binding
        that is active, and nothing is written.

    Raises:
        RuntimeBindingError: `DEPLOYMENT_INSTALL_INTERRUPTED` when a step fails
            after the first write, naming the step, which state the runtime is
            left in and why composition refuses it.
    """
    from . import operator_inputs as inputs
    from . import rebind
    from .decisions import StrategyDecisionStore

    if plan.state is InstallState.INSTALLED:
        return rebind.active_binding(plan.root)
    root = plan.root
    written: list[str] = []
    step = 0
    try:
        if plan.state is InstallState.NOT_INSTALLED:
            step = 1
            writers = {
                "SYMBOL_MAPPING": lambda: inputs.write_symbol_mapping(
                    root, plan.mapping.authored_symbols()
                ),
                "DEPLOYMENT_UNIVERSE": lambda: inputs.write_deployment_universe(
                    root, plan.universe
                ),
                "DEPLOYMENT_CAPABILITY": lambda: inputs.write_deployment_capability(
                    root, plan.capability
                ),
                "STRATEGY_AUTHORIZATION": lambda: inputs.write_strategy_authorization(
                    root, plan.grant
                ),
                "ACCOUNT_IDENTITY": lambda: inputs.write_account_identity(root, plan.identity),
            }
            for name in PINNED_ARTEFACTS:
                writers[name]()
                written.append(name)
            _require_installed_bytes(plan, PINNED_ARTEFACTS)
            step = 2
            rebind.revise_deployment(
                root=root,
                strategy=plan.strategy,
                authorization=plan.grant,
                risk_policy=plan.risk_policy,
                mapping=plan.mapping,
                universe=plan.universe,
                capability=plan.capability,
                # The predecessor's recorded digest, unchanged: never recomputed
                # and never widened to carry the deployment's capability.
                account_binding_fingerprint=plan.target.account_binding_fingerprint,
                account_identity=plan.identity,
                reason=(
                    f"{DEPLOYMENT_INSTALL_VERSION}: install staging manifest "
                    f"{plan.manifest_sha256[:16]}… (staged {plan.manifest.get('staged_at')}). "
                    f"Supersedes {plan.target.version} directly; no V2 or V3 binding "
                    "was operated"
                ),
                now=now,
                code_commit=code_commit,
                decisions=StrategyDecisionStore(root),
                executions=_RuntimeExecutionState(root=root, binding=plan.target),
                confirmed=True,
            )
        step = 3
        inputs.write_risk_policy(root, plan.risk_policy_body)
        written.append("RISK_POLICY")
        step = 4
        return _verified_install(plan)
    except Exception as exc:
        raise _interrupted(plan, step=step, written=written, exc=exc) from exc


def _require_installed_bytes(plan: DeploymentInstallPlan, names: tuple[str, ...]) -> None:
    """Refuse unless each installed file is byte-identical to the reviewed one."""
    differ = [
        name for name in names if _sha256(plan.artefact(name).target) != plan.artefact(name).sha256
    ]
    if differ:
        raise _mismatch(f"{differ} were written and do not match the staged bytes")


def _verified_install(plan: DeploymentInstallPlan) -> Any:
    """Read the installed runtime back and confirm it is the one planned."""
    from .operator_inputs import operator_input_status
    from .rebind import RUNTIME_BINDING_V4_VERSION, RuntimeBindingHistory, active_binding

    _require_installed_bytes(plan, INSTALL_ORDER)
    binding = active_binding(plan.root)
    report = RuntimeBindingHistory(plan.root).verify()
    status = operator_input_status(plan.root, binding_version=str(binding.version))
    if (
        binding.version != RUNTIME_BINDING_V4_VERSION
        or binding.predecessor_fingerprint != plan.target.fingerprint()
        or not (report["chain_verified"] and report["anchor_verified"])
        or not status.complete
    ):
        raise RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_INTERRUPTED,
            f"the installed runtime does not read back as planned: binding "
            f"{binding.version}, chain verified {report['chain_verified']}, anchor "
            f"verified {report['anchor_verified']}, missing {list(status.missing)}",
        )
    return binding


def _interrupted(
    plan: DeploymentInstallPlan, *, step: int, written: list[str], exc: Exception
) -> RuntimeBindingError:
    """Say where the install stopped, which state it left, and why.

    The state is read back rather than assumed: which binding is active, which
    artefacts were written over a different file, and whether a risk policy is
    in place decide whether composition refuses the runtime, and by what code.
    """
    from .operator_inputs import RISK_POLICY_FILENAME
    from .rebind import active_binding

    head = f"the install stopped at step {step}, {_STEPS.get(step, 'planning')}: {exc}"
    try:
        bound = active_binding(plan.root)
    except RuntimeBindingError as error:
        return RuntimeBindingError(
            Code.DEPLOYMENT_INSTALL_INTERRUPTED,
            f"{head}. The binding history no longer verifies ({error.code}), so "
            "composition refuses this runtime: it never operates under a binding it "
            f"cannot name. Written: {written or 'nothing'}",
        )
    moved = bound.fingerprint() != plan.target.fingerprint()
    policy = (plan.root / "runtime" / RISK_POLICY_FILENAME).is_file()
    # Written over a file that was byte-identical changes nothing a pin can see.
    changed = [name for name in written if not plan.artefact(name).identical]
    where = f"bound to {bound.version} {bound.fingerprint()[:16]}…" + (
        " (this staging's binding)" if moved else " (unchanged)"
    )
    if not policy:
        why = (
            "runtime/risk_policy.json is absent, so composition refuses it with "
            f"{Code.RUNTIME_RISK_POLICY_NOT_AUTHORED}"
        )
    elif step == 4:
        why = (
            "it did not read back as planned, so treat it as unverified and check it "
            "with `paper-ops runtime-status` before anything else"
        )
    elif moved:
        why = (
            "every artefact is in place and the risk policy is the staged one, so the "
            "runtime is complete and composition accepts it"
        )
    elif changed:
        why = (
            f"the artefacts written ({changed}) no longer digest to what that binding "
            f"pins, so composition refuses it with "
            f"{Code.RUNTIME_OPERATOR_INPUT_FINGERPRINT_MISMATCH}"
        )
    else:
        why = "nothing it pins changed, and the runtime is exactly as it was"
    return RuntimeBindingError(
        Code.DEPLOYMENT_INSTALL_INTERRUPTED,
        f"{head}. The runtime is {where}; written: {written or 'nothing'}; {why}. Run "
        "the same install with --confirm again to finish from this state",
    )


# -- the report ----------------------------------------------------------------


def runtime_survey_lines(root: Path) -> tuple[str, ...]:
    """What the runtime root holds, as `scripts/verify_operator_runtime.py` reports it.

    The first eleven lines are the script's own report, field for field, so the
    install's output can be compared with a later run of the script. The rest
    say which binding is active and whether it verifies.

    Args:
        root: The operations root.

    Returns:
        The lines. No credential and no account number; the account appears as
        its binding fingerprint.
    """
    from .operator_inputs import OPERATOR_INPUT_FILES, operator_input_status
    from .rebind import RuntimeBindingHistory, active_binding

    path = root / "runtime" / "binding.json"
    origin: dict[str, Any] = json.loads(path.read_text("utf-8")) if path.is_file() else {}
    chain = root / "runtime" / "bindings"
    supersessions = sorted(row.name for row in chain.glob("*.json")) if chain.exists() else []
    soak = root / "soak"
    soaks = sorted(row.name for row in soak.iterdir()) if soak.exists() else []
    artefacts = [
        filename
        for filename, _ in OPERATOR_INPUT_FILES.values()
        if (root / "runtime" / filename).exists()
    ]
    files = [row for row in root.rglob("*") if row.is_file()]
    binding = active_binding(root)
    history = RuntimeBindingHistory(root).verify()
    # Checked at the binding's pins, as composition checks them: a present file
    # the binding refuses is reported refused, never as complete.
    status = operator_input_status(root, binding_version=str(binding.version), binding=binding)
    return (
        f"  root                      : {root}",
        f"  origin binding            : {origin.get('version', '')}",
        f"  origin fingerprint        : {str(origin.get('binding_fingerprint', ''))[:32]}…",
        f"  origin strategy           : {origin.get('strategy_version', '')}",
        f"  account binding           : {str(origin.get('account_binding_fingerprint', ''))[:24]}…",
        f"  accounting generation     : {origin.get('accounting_generation', '')}",
        f"  bootstrap epoch           : {origin.get('bootstrap_epoch', '')}",
        f"  supersessions             : {len(supersessions)}",
        f"  deployment artefacts      : {artefacts or 'none'}",
        f"  soak directories          : {soaks or 'none'}",
        f"  files                     : {len(files)}",
        f"  active binding            : {binding.version} {binding.fingerprint()[:16]}…",
        f"  predecessor               : "
        f"{str(getattr(binding, 'predecessor_fingerprint', '') or 'none')[:16]}…",
        f"  active strategy           : {binding.strategy_version}",
        f"  chain / anchor verified   : {history['chain_verified']} / {history['anchor_verified']}",
        f"  operator inputs           : {status.summary()}",
        *(f"    {line}" for line in status.detail if line.split(":", 1)[0] in status.refused),
    )
