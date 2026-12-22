"""Stage a deployment for review: read everything, write only a staging directory.

Before the paper runtime can trade, its operations root needs six operator
artefacts — the risk policy, the symbol mapping, the deployment universe, the
deployment capability, the strategy authorisation and the account identity. The
builders for each exist and are tested; until now nothing an operator could run
called them, and the last real attempt was driven from a Python session.

`stage_deployment` (`PAPER_DEPLOYMENT_STAGING_V1`) is the first half of the
operator path. It:

- reads the runtime's active binding, and nothing else, from the operations
  root — it never writes there;
- reads the paper venue through the certified read path: one account read and
  one `GET /v2/assets`, over a transport built with no request audit, which
  refuses any mutation;
- builds every artefact with the existing builders, and copies the reviewed
  risk policy and strategy authorisation from `docs/reference/deployment/`
  only after they digest to the fingerprints they record and the code expects;
- writes the artefacts, a `MANIFEST.json` and a `REVIEW.md` to a staging
  directory, laid out so each artefact is read by its own `read_*` function.

It approves nothing and installs nothing. A reviewed staging directory is what
the install step consumes; approval is an owner's act.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

__all__ = [
    "DEPLOYMENT_STAGING_VERSION",
    "EVIDENCE_MAPPING_FILENAME",
    "MANIFEST_FILENAME",
    "REVIEWED_DEPLOYMENT_UNIVERSE",
    "REVIEWED_INSTRUMENT_MAPPING",
    "REVIEWED_RISK_POLICY",
    "REVIEWED_STRATEGY_AUTHORIZATION",
    "REVIEW_FILENAME",
    "SOURCE_SCORE_VERSION",
    "SOURCE_UNIVERSE",
    "RepeatedSymbol",
    "StagedDeployment",
    "VenueEvidence",
    "preflight_staging",
    "read_venue",
    "score_identities",
    "stage_deployment",
]

#: The staging contract.
DEPLOYMENT_STAGING_VERSION = "PAPER_DEPLOYMENT_STAGING_V1"

#: How the candidate identities are drawn: the same population the reviewed
#: mapping was built over. It is part of the mapping's fingerprinted body, so a
#: different label would move the fingerprint for a reason unrelated to the
#: venue.
SOURCE_UNIVERSE = "COMPOUNDER_V1_2 SCORED+CURRENT cross-section"

#: The score version that population is read under.
SOURCE_SCORE_VERSION = "COMPOUNDER_V1_2"

#: The reviewed artefacts, by file name under `docs/reference/deployment/`.
REVIEWED_RISK_POLICY = "paper-risk-policy-v2.json"
REVIEWED_STRATEGY_AUTHORIZATION = "compounder-monthly-v2-paper-authorization-v2.json"
REVIEWED_INSTRUMENT_MAPPING = "alpaca-paper-instrument-mapping.json"
REVIEWED_DEPLOYMENT_UNIVERSE = "alphatrader-paper-fractionable-universe.json"

#: What the staging directory holds beside the operator artefacts.
MANIFEST_FILENAME = "MANIFEST.json"
REVIEW_FILENAME = "REVIEW.md"
EVIDENCE_MAPPING_FILENAME = "evidence/instrument_mapping.json"

#: Universe statuses that mean the identity was routable at the venue.
_ROUTABLE_STATUSES = frozenset({"MEMBER", "WHOLE_SHARE_ONLY"})


@dataclass(frozen=True)
class RepeatedSymbol:
    """A symbol the venue listed more than once, and which row was kept.

    A ticker reused after a delisting, a rename or a re-registration appears in
    the unfiltered asset list once per asset: one inactive row and one active
    one. The venue routes an order for the symbol to its active asset, so that
    row is kept. With no active row, the lowest asset id is kept, so the choice
    does not depend on the order the venue returned them in; it is inactive
    whichever is kept.

    Attributes:
        symbol: The upper-cased venue symbol.
        kept: The venue asset id of the row kept.
        kept_status: That row's `status`, as the venue gave it.
        set_aside: The venue asset ids of the other rows, sorted.
    """

    symbol: str
    kept: str
    kept_status: str
    set_aside: tuple[str, ...]

    def as_json(self) -> dict[str, Any]:
        """Return the resolution as a JSON-safe mapping."""
        return {
            "symbol": self.symbol,
            "kept": self.kept,
            "kept_status": self.kept_status,
            "set_aside": list(self.set_aside),
        }


@dataclass(frozen=True)
class VenueEvidence:
    """What the paper venue said, and the evidence for each read.

    Attributes:
        assets: Upper-cased venue symbol to the venue's raw asset payload.
        assets_fingerprint: The digest of the asset-list response.
        assets_received_at: When the asset list was read.
        assets_request_id: The provider's request id for it, where sent.
        account_fingerprint: The digest of the account response.
        account_received_at: When the account was read.
        account_request_id: The provider's request id for it, where sent.
        account_identity: The account identity, as P2.3.1J defines it.
        venue_binding_fingerprint: The digest of the venue binding the reads
            were made through, with its default capabilities.
        repeated: Each symbol the venue listed more than once, with the row
            kept for it, in symbol order. Empty when every symbol is listed once.
    """

    assets: dict[str, dict[str, Any]]
    assets_fingerprint: str
    assets_received_at: str
    assets_request_id: str
    account_fingerprint: str
    account_received_at: str
    account_request_id: str
    account_identity: Any
    venue_binding_fingerprint: str
    repeated: tuple[RepeatedSymbol, ...] = ()


@dataclass(frozen=True)
class StagedDeployment:
    """What was staged, and where.

    Attributes:
        out: The staging directory.
        manifest: The manifest written to it.
        review: The review text written to it.
    """

    out: Path
    manifest: dict[str, Any]
    review: str


def read_venue(adapter: Any, *, now: str) -> VenueEvidence:
    """Read the paper account and its instrument list, and nothing else.

    Two `GET`s. The account read is the adapter's own, which refuses a venue
    that answers for another account. The instrument list is read raw because
    the mapping builder digests fields the adapter's parsed asset drops: the
    venue's asset id, and a fractionability the venue did not state, which is
    not the same as `false`.

    The list is read unfiltered, so a reused ticker appears once per asset. A
    symbol listed more than once keeps its one `active` row, or with none
    active its lowest asset id, and the resolution is recorded in `repeated`.
    Two active rows for one symbol are refused: which of them an order would
    reach is not chosen here. The evidence fingerprint is over every row the
    venue returned, whichever were kept.

    Args:
        adapter: The certified paper adapter, over a transport with no request
            audit — which refuses every mutation.
        now: The instant of the reads, recorded as evidence.

    Returns:
        The evidence.

    Raises:
        RuntimeBindingError: `DEPLOYMENT_VENUE_UNREADABLE` if the instrument
            list cannot be read, is not a list, or lists one symbol with more
            than one active row.
    """
    from stock_screener.execution.external import (
        ASSETS_PATH,
        ExternalReadEvidence,
        account_identity_of,
        read_with_retry,
    )

    account = adapter.account_evidence(received_at=now)
    response = read_with_retry(adapter.transport, ASSETS_PATH, limit=adapter.read_limit)
    if not response.ok or not isinstance(response.body, list):
        raise RuntimeBindingError(
            Code.DEPLOYMENT_VENUE_UNREADABLE,
            f"the venue's instrument list could not be read ({response.outcome}). No "
            "mapping is built from a partial or absent list: every identity would "
            "read as unmapped",
        )
    rows = [row for row in response.body if isinstance(row, dict) and row.get("symbol")]
    assets, repeated = _resolve_repeats(rows)
    listing = ExternalReadEvidence.of(rows, response, received_at=now)
    return VenueEvidence(
        assets=assets,
        assets_fingerprint=listing.fingerprint,
        assets_received_at=now,
        assets_request_id=str(listing.request_id or ""),
        account_fingerprint=account.fingerprint,
        account_received_at=now,
        account_request_id=str(account.request_id or ""),
        account_identity=account_identity_of(adapter.binding),
        venue_binding_fingerprint=adapter.binding.binding_fingerprint(),
        repeated=repeated,
    )


def _is_active(row: dict[str, Any]) -> bool:
    """Whether the venue reports a row `active`, read as the mapping builder reads it."""
    return str(row.get("status", "")).lower() == "active"


def _asset_id(row: dict[str, Any]) -> str:
    return str(row.get("id", ""))


def _resolve_repeats(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], tuple[RepeatedSymbol, ...]]:
    """Key the venue's rows by symbol, resolving a symbol listed more than once.

    Args:
        rows: The venue's asset rows, each carrying a symbol.

    Returns:
        Upper-cased symbol to the row kept for it, in the order the venue first
        listed each symbol, and each repeated symbol's resolution, in symbol
        order. A symbol listed once keeps its row as is.

    Raises:
        RuntimeBindingError: `DEPLOYMENT_VENUE_UNREADABLE` naming every symbol
            listed with more than one active row.
    """
    listed: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        listed.setdefault(str(row["symbol"]).strip().upper(), []).append(row)

    assets: dict[str, dict[str, Any]] = {}
    repeated: list[RepeatedSymbol] = []
    ambiguous: list[str] = []
    for symbol, group in listed.items():
        if len(group) == 1:
            assets[symbol] = group[0]
            continue
        active = [row for row in group if _is_active(row)]
        if len(active) > 1:
            ambiguous.append(symbol)
            continue
        kept = active[0] if active else min(group, key=_asset_id)
        assets[symbol] = kept
        repeated.append(
            RepeatedSymbol(
                symbol=symbol,
                kept=_asset_id(kept),
                kept_status=str(kept.get("status", "")),
                set_aside=tuple(sorted(_asset_id(row) for row in group if row is not kept)),
            )
        )
    if ambiguous:
        named = sorted(ambiguous)
        more = f" (+{len(named) - 5} more)" if len(named) > 5 else ""
        raise RuntimeBindingError(
            Code.DEPLOYMENT_VENUE_UNREADABLE,
            f"the venue lists {named[:5]}{more} with more than one active asset. "
            "Which of them an order routes to is not chosen here",
        )
    return assets, tuple(sorted(repeated, key=lambda row: row.symbol))


def score_identities(db: Any, *, as_of: date) -> dict[int, str]:
    """The candidate identities: one day's scored, current cross-section.

    Args:
        db: An open database session.
        as_of: The cross-section date.

    Returns:
        `companies.id` to the company's current ticker. The id is the durable
        identity; the ticker is only the symbol asked of the venue.
    """
    from sqlalchemy import select

    from data_access import Company, ScoreSnapshot

    rows = db.execute(
        select(ScoreSnapshot.company_id, Company.ticker)
        .join(Company, Company.id == ScoreSnapshot.company_id)
        .where(
            ScoreSnapshot.score_date == as_of,
            ScoreSnapshot.score_version == SOURCE_SCORE_VERSION,
            ScoreSnapshot.scoring_status == "SCORED",
            ScoreSnapshot.freshness == "CURRENT",
        )
    ).all()
    return {int(company_id): str(ticker) for company_id, ticker in rows}


def stage_deployment(
    *,
    root: Path,
    out: Path,
    venue: VenueEvidence,
    identities: dict[int, str],
    universe_as_of: str,
    reviewed_dir: Path,
    code_commit: str,
    now: str,
    overwrite: bool = False,
) -> StagedDeployment:
    """Build every operator artefact and write them, for review, to `out`.

    Every refusal is made before the first file is written.

    Args:
        root: The operations root. Only its active binding is read.
        out: The staging directory.
        venue: What the venue said, from `read_venue`.
        identities: The candidate identities, from `score_identities`.
        universe_as_of: The cross-section date the identities were read for.
        reviewed_dir: Where the last reviewed artefacts are.
        code_commit: The build doing the staging.
        now: When the staging was made.
        overwrite: Whether a non-empty `out` may be written into.

    Returns:
        What was staged.

    Raises:
        RuntimeBindingError: `RUNTIME_NOT_BOUND` for a root with no runtime;
            `DEPLOYMENT_STAGING_REFUSED` for an `out` inside the operations
            root, a non-empty `out` without `overwrite`, no candidate
            identities, or a missing reviewed artefact;
            `DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH` for a reviewed risk policy
            or strategy authorisation that does not digest to what it records
            or to what the code expects.
    """
    from .deployment import mapping_from_evidence
    from .deployment_capability import deployment_capability
    from .operator_inputs import (
        write_account_identity,
        write_deployment_capability,
        write_deployment_universe,
        write_risk_policy,
        write_strategy_authorization,
        write_symbol_mapping,
    )
    from .universe import fractionable_universe

    binding = preflight_staging(root=root, out=out, overwrite=overwrite)
    if not identities:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED,
            f"no {SOURCE_SCORE_VERSION} SCORED+CURRENT snapshot exists for "
            f"{universe_as_of}, so there are no identities to map. Nothing is staged "
            "from an empty population",
        )
    policy, policy_body = _reviewed_risk_policy(reviewed_dir / REVIEWED_RISK_POLICY)
    grant = _reviewed_strategy_authorization(reviewed_dir / REVIEWED_STRATEGY_AUTHORIZATION)
    baseline = _reviewed_baseline(
        reviewed_dir / REVIEWED_INSTRUMENT_MAPPING, reviewed_dir / REVIEWED_DEPLOYMENT_UNIVERSE
    )

    mapping = mapping_from_evidence(
        identities=identities,
        provider_assets=venue.assets,
        universe=SOURCE_UNIVERSE,
        universe_as_of=universe_as_of,
        evidence_at=venue.assets_received_at,
        provider_evidence_fingerprint=venue.assets_fingerprint,
    )
    universe = fractionable_universe(mapping)
    capability = deployment_capability(mapping, universe)
    _require_grant_strategy(grant, universe=universe)

    out.mkdir(parents=True, exist_ok=True)
    written = {
        "RISK_POLICY": write_risk_policy(out, policy_body),
        "SYMBOL_MAPPING": write_symbol_mapping(out, mapping.authored_symbols()),
        "DEPLOYMENT_UNIVERSE": write_deployment_universe(out, universe),
        "DEPLOYMENT_CAPABILITY": write_deployment_capability(out, capability),
        "STRATEGY_AUTHORIZATION": write_strategy_authorization(out, grant),
        "ACCOUNT_IDENTITY": write_account_identity(out, venue.account_identity),
    }
    evidence_path = out / EVIDENCE_MAPPING_FILENAME
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        json.dumps(mapping.as_json(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    staged = _staged_fingerprints(out, policy=policy)
    manifest = _manifest(
        out=out,
        written={**written, "INSTRUMENT_MAPPING_EVIDENCE": evidence_path},
        staged=staged,
        binding=binding,
        venue=venue,
        identities=len(identities),
        universe_as_of=universe_as_of,
        reviewed_dir=reviewed_dir,
        code_commit=code_commit,
        now=now,
        mapping=mapping,
    )
    (out / MANIFEST_FILENAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    review = _review(
        manifest=manifest,
        mapping=mapping,
        universe=universe,
        capability=capability,
        grant=grant,
        baseline=baseline,
        binding=binding,
        venue=venue,
    )
    (out / REVIEW_FILENAME).write_text(review, encoding="utf-8")
    return StagedDeployment(out=out, manifest=manifest, review=review)


# -- refusals ---------------------------------------------------------------


def preflight_staging(*, root: Path, out: Path, overwrite: bool = False) -> Any:
    """Refuse, before any read, what no evidence could make stageable.

    Checks only local state, so a caller can run it before it reads the venue
    or the database and refuse without spending either.

    Args:
        root: The operations root.
        out: The staging directory.
        overwrite: Whether a non-empty `out` may be written into.

    Returns:
        The runtime's active binding.

    Raises:
        RuntimeBindingError: `RUNTIME_NOT_BOUND` for a root with no runtime;
            `DEPLOYMENT_STAGING_REFUSED` for an `out` inside the root or a
            non-empty one without `overwrite`.
    """
    from .rebind import active_binding

    binding = _require_bound(root, active_binding)
    _require_staging_target(out, root=root, overwrite=overwrite)
    return binding


def _require_bound(root: Path, active_binding: Any) -> Any:
    """The runtime's active binding, or a refusal an operator can act on."""
    if not (root / "runtime").exists():
        raise RuntimeBindingError(
            Code.RUNTIME_NOT_BOUND,
            f"no paper runtime is bootstrapped at {root}. A deployment is staged for "
            "a runtime that exists: bootstrap it first",
        )
    return active_binding(root)


def _require_staging_target(out: Path, *, root: Path, overwrite: bool) -> None:
    """Refuse a staging directory inside the root, or one already in use."""
    target = out.resolve()
    operations = root.resolve()
    if target == operations or operations in target.parents:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED,
            f"{out} is inside the operations root {root}. Staging writes nothing "
            "there; installing a reviewed staging directory is a separate step",
        )
    if out.exists() and not out.is_dir():
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED, f"{out} exists and is not a directory"
        )
    if out.exists() and any(out.iterdir()) and not overwrite:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED,
            f"{out} is not empty. A staged deployment is evidence for a review, and "
            "writing over one silently would change what was reviewed. Choose an "
            "empty directory, or pass --overwrite",
        )


def _load(path: Path) -> dict[str, Any]:
    """Read one reviewed artefact, refusing rather than defaulting."""
    if not path.exists():
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED,
            f"the reviewed artefact {path} does not exist. Staging compares against "
            "and copies from the reviewed set; it does not invent a substitute",
        )
    body = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(body, dict):
        raise RuntimeBindingError(
            Code.DEPLOYMENT_STAGING_REFUSED, f"the reviewed artefact {path} is not an object"
        )
    return body


def _reviewed_risk_policy(path: Path) -> tuple[Any, dict[str, Any]]:
    """The reviewed risk policy, verified, and the body the runtime reads.

    Verified twice: the file must digest to the fingerprint it records, and
    that fingerprint must be the one the code's approved policy of that
    contract produces. The runtime body is the reviewed limits in the reader's
    format — copied, never regenerated.
    """
    from .deployment import (
        PAPER_RISK_POLICY_V2_VERSION,
        PaperRiskPolicy,
        paper_risk_policy_v2,
    )
    from .operator_inputs import authored_risk_policy_body

    body = _load(path)
    if str(body.get("version", "")) != PAPER_RISK_POLICY_V2_VERSION:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed risk policy at {path} is contract {body.get('version')!r}; "
            f"the runtime is authored from {PAPER_RISK_POLICY_V2_VERSION}, whose every "
            "limit is representable",
        )
    try:
        policy = PaperRiskPolicy(
            policy_id=str(body["policy_id"]),
            policy_version=str(body["policy_version"]),
            environment=str(body["environment"]),
            engine_version=str(body["engine_version"]),
            limits=dict(body["limits"]),
            authorized_for_paper=bool(body["authorized_for_paper"]),
            authorized_for_live=bool(body["authorized_for_live"]),
            unrepresentable=tuple(str(row) for row in body.get("unrepresentable", ())),
            contract_version=str(body["version"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed risk policy at {path} is not a valid policy: {exc!r}",
        ) from exc
    recorded = str(body.get("policy_fingerprint", ""))
    expected = paper_risk_policy_v2().fingerprint()
    if policy.fingerprint() != recorded or recorded != expected:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed risk policy at {path} digests to "
            f"{policy.fingerprint()[:16]}…, records {recorded[:16]}…, and the approved "
            f"policy in this build is {expected[:16]}…. It is not copied: a limit that "
            "differs from what was approved is not an approved limit",
        )
    return policy, authored_risk_policy_body(policy.engine_policy())


def _reviewed_strategy_authorization(path: Path) -> Any:
    """The reviewed strategy grant, verified against its own record."""
    from stock_screener.strategies import StrategyDeploymentAuthorizationV2, StrategyError

    body = _load(path)
    try:
        grant = StrategyDeploymentAuthorizationV2.from_body(body)
    except StrategyError as exc:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed strategy authorization at {path} is not valid: {exc}",
        ) from exc
    recorded = str(body.get("authorization_fingerprint", ""))
    if grant.fingerprint() != recorded:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed strategy authorization at {path} digests to "
            f"{grant.fingerprint()[:16]}… and records {recorded[:16]}…. It is not "
            "copied: a grant that was edited after approval authorises nothing",
        )
    return grant


def _require_grant_strategy(grant: Any, *, universe: Any) -> None:
    """Refuse a grant for a strategy build this code does not produce."""
    from .resolver import strategy_spec

    produced = strategy_spec(grant.strategy_id, grant.strategy_version).build(universe=universe)
    if produced.fingerprint() != grant.strategy_fingerprint:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH,
            f"the reviewed grant names strategy {grant.strategy_fingerprint[:16]}… and "
            f"this build's {grant.strategy_version} is {produced.fingerprint()[:16]}…. "
            "It is not copied: it authorises a policy this code would not run",
        )


# -- the reviewed baseline and the diff ------------------------------------


@dataclass(frozen=True)
class _Baseline:
    """The last reviewed mapping and universe, as far as they record."""

    mapping_fingerprint: str
    universe_fingerprint: str
    universe_as_of: str
    counts: dict[str, int]
    candidates: int
    size: int
    excluded_counts: dict[str, int]
    statuses: dict[tuple[str, int], str]
    symbols: dict[tuple[str, int], str]


def _reviewed_baseline(mapping_path: Path, universe_path: Path) -> _Baseline:
    """Read the reviewed mapping summary and universe, for the diff."""
    mapping = _load(mapping_path)
    universe = _load(universe_path)
    statuses: dict[tuple[str, int], str] = {
        (str(kind), int(identity_id)): "MEMBER" for kind, identity_id in universe["members"]
    }
    for row in universe.get("exclusions", ()):
        statuses[(str(row["kind"]), int(row["identity_id"]))] = str(row["reason"])
    symbols = {
        (str(row["kind"]), int(row["identity_id"])): str(row.get("internal_symbol", ""))
        for row in (*mapping.get("non_routable_records", ()), *mapping.get("routable_sample", ()))
    }
    return _Baseline(
        mapping_fingerprint=str(mapping.get("mapping_fingerprint", "")),
        universe_fingerprint=str(universe.get("universe_fingerprint", "")),
        universe_as_of=str(universe.get("source_universe_as_of", "")),
        counts={str(key): int(value) for key, value in mapping.get("counts", {}).items()},
        candidates=int(mapping.get("candidate_identities", len(statuses))),
        size=int(universe.get("size", len(universe["members"]))),
        excluded_counts={
            str(key): int(value) for key, value in universe.get("excluded_counts", {}).items()
        },
        statuses=statuses,
        symbols=symbols,
    )


def _staged_statuses(universe: Any) -> dict[tuple[str, int], str]:
    """Each staged identity's universe status: `MEMBER` or its exclusion."""
    statuses = dict.fromkeys(universe.members, "MEMBER")
    for row in universe.exclusions:
        statuses[(row.kind, row.identity_id)] = row.reason
    return statuses


def _diff(*, baseline: _Baseline, universe: Any, mapping: Any) -> dict[str, list[str]]:
    """What changed between the reviewed set and the staged one, per identity."""
    staged = _staged_statuses(universe)
    symbols = {(row.kind, row.identity_id): row.internal_symbol for row in mapping.records}

    def name(key: tuple[str, int]) -> str:
        symbol = symbols.get(key) or baseline.symbols.get(key) or "?"
        return f"{key[0]}:{key[1]} ({symbol})"

    removed: list[str] = []
    added: list[str] = []
    changed: list[str] = []
    for key in sorted(set(baseline.statuses) | set(staged)):
        before = baseline.statuses.get(key)
        after = staged.get(key)
        if before == after:
            reviewed_symbol = baseline.symbols.get(key)
            if reviewed_symbol and symbols.get(key) and reviewed_symbol != symbols[key]:
                changed.append(f"{name(key)}: symbol {reviewed_symbol} → {symbols[key]}")
            continue
        was_routable = before in _ROUTABLE_STATUSES
        is_routable = after in _ROUTABLE_STATUSES
        line = f"{name(key)}: {before or 'not a candidate'} → {after or 'not a candidate'}"
        if was_routable and not is_routable:
            removed.append(line)
        elif is_routable and not was_routable:
            added.append(line)
        else:
            changed.append(line)
    return {"removed": removed, "added": added, "changed": changed}


# -- the manifest and the review -------------------------------------------


def _sha256(path: Path) -> str:
    """The digest of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _staged_fingerprints(out: Path, *, policy: Any) -> dict[str, str]:
    """Each artefact's fingerprint, as its own reader computes it from `out`."""
    from .operator_inputs import (
        read_account_identity,
        read_deployment_capability,
        read_deployment_universe,
        read_strategy_authorization,
        read_symbol_mapping,
        symbol_mapping_fingerprint,
    )

    return {
        "RISK_POLICY": policy.fingerprint(),
        "SYMBOL_MAPPING": symbol_mapping_fingerprint(read_symbol_mapping(out)),
        "DEPLOYMENT_UNIVERSE": read_deployment_universe(out).fingerprint(),
        "DEPLOYMENT_CAPABILITY": read_deployment_capability(out).fingerprint(),
        "STRATEGY_AUTHORIZATION": read_strategy_authorization(out).fingerprint(),
        "ACCOUNT_IDENTITY": read_account_identity(out).fingerprint(),
    }


def _manifest(
    *,
    out: Path,
    written: dict[str, Path],
    staged: dict[str, str],
    binding: Any,
    venue: VenueEvidence,
    identities: int,
    universe_as_of: str,
    reviewed_dir: Path,
    code_commit: str,
    now: str,
    mapping: Any,
) -> dict[str, Any]:
    """Every staged file, its fingerprint, and what it was built from."""
    from .operator_inputs import OPERATOR_INPUT_FILES

    files = []
    for name, path in sorted(written.items()):
        _, binding_field = OPERATOR_INPUT_FILES.get(name, ("", ""))
        files.append(
            {
                "artefact": name,
                "path": path.relative_to(out).as_posix(),
                "sha256": _sha256(path),
                "fingerprint": staged.get(name, mapping.fingerprint()),
                "binding_field": binding_field,
            }
        )
    return {
        "version": DEPLOYMENT_STAGING_VERSION,
        "staged_at": now,
        "code_commit": code_commit,
        "approved": False,
        "installed": False,
        "target_binding": {
            "version": str(getattr(binding, "version", "")),
            "fingerprint": binding.fingerprint(),
            "runtime_id": binding.runtime_id,
            "account_binding_fingerprint": binding.account_binding_fingerprint,
            "account_identity_fingerprint": str(
                getattr(binding, "account_identity_fingerprint", "") or ""
            ),
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "strategy_fingerprint": binding.strategy_fingerprint,
            "accounting_generation": binding.accounting_generation,
            "execution_journal_generation": binding.execution_journal_generation,
        },
        "evidence": {
            "account": {
                "fingerprint": venue.account_fingerprint,
                "read_at": venue.account_received_at,
                "request_id": venue.account_request_id,
            },
            "assets": {
                "fingerprint": venue.assets_fingerprint,
                "read_at": venue.assets_received_at,
                "request_id": venue.assets_request_id,
                "listed": len(venue.assets),
                "repeated_symbols": {
                    "count": len(venue.repeated),
                    "resolved": [row.as_json() for row in venue.repeated],
                },
            },
            "identities": {
                "source": SOURCE_UNIVERSE,
                "as_of": universe_as_of,
                "count": identities,
            },
            "venue_binding_fingerprint": venue.venue_binding_fingerprint,
        },
        "reviewed_source": {
            "directory": reviewed_dir.as_posix(),
            "risk_policy": REVIEWED_RISK_POLICY,
            "strategy_authorization": REVIEWED_STRATEGY_AUTHORIZATION,
            "instrument_mapping": REVIEWED_INSTRUMENT_MAPPING,
            "deployment_universe": REVIEWED_DEPLOYMENT_UNIVERSE,
        },
        "files": files,
    }


def _count_table(title: str, reviewed: dict[str, int], staged: dict[str, int]) -> list[str]:
    """A markdown table of counts, reviewed beside staged."""
    lines = [f"| {title} | Reviewed | Staged | Change |", "| --- | ---: | ---: | ---: |"]
    for key in sorted(set(reviewed) | set(staged)):
        before = reviewed.get(key, 0)
        after = staged.get(key, 0)
        lines.append(f"| {key} | {before} | {after} | {after - before:+d} |")
    return lines


def _review(
    *,
    manifest: dict[str, Any],
    mapping: Any,
    universe: Any,
    capability: Any,
    grant: Any,
    baseline: _Baseline,
    binding: Any,
    venue: VenueEvidence,
) -> str:
    """The human-readable review of what was staged and what changed."""
    diff = _diff(baseline=baseline, universe=universe, mapping=mapping)
    covered = grant.deployment_universe_fingerprint == universe.fingerprint()
    target = manifest["target_binding"]
    lines = [
        "# Staged paper deployment — for review",
        "",
        "Nothing here is approved or installed. This directory is evidence for the",
        "owner and the orchestrator; installing it is a separate step.",
        "",
        f"- Staged at `{manifest['staged_at']}` by code `{manifest['code_commit']}`.",
        f"- Target runtime `{target['runtime_id']}`, binding `{target['version']}` "
        f"`{target['fingerprint'][:16]}…`.",
        f"- Bound strategy `{target['strategy_version']}`; the staged grant names "
        f"`{grant.strategy_version}`.",
        f"- Account read at `{venue.account_received_at}`, evidence "
        f"`{venue.account_fingerprint[:16]}…`; account identity "
        f"`{venue.account_identity.fingerprint()[:16]}…`.",
        f"- Instrument list read at `{venue.assets_received_at}` "
        f"({len(venue.assets)} assets), evidence `{venue.assets_fingerprint[:16]}…`.",
        _repeated_line(venue.repeated),
        f"- Candidates: {len(mapping.records)} identities, {SOURCE_UNIVERSE} "
        f"as of `{mapping.universe_as_of}` (reviewed: {baseline.candidates} as of "
        f"`{baseline.universe_as_of}`).",
        "",
        "## Fingerprints",
        "",
        "| Artefact | Reviewed | Staged | Same |",
        "| --- | --- | --- | --- |",
        f"| instrument mapping | `{baseline.mapping_fingerprint[:16]}…` | "
        f"`{mapping.fingerprint()[:16]}…` | "
        f"{'yes' if baseline.mapping_fingerprint == mapping.fingerprint() else 'NO'} |",
        f"| deployment universe | `{baseline.universe_fingerprint[:16]}…` | "
        f"`{universe.fingerprint()[:16]}…` | "
        f"{'yes' if baseline.universe_fingerprint == universe.fingerprint() else 'NO'} |",
        "",
        "The universe fingerprint digests when the venue was read, so it changes on",
        "every read even when membership does not. Compare membership below.",
        "",
        "## Routability",
        "",
        *_count_table("Outcome", baseline.counts, mapping.by_routability()),
        "",
        "## Deployment universe",
        "",
        f"Members: {universe.size} (reviewed {baseline.size}, {universe.size - baseline.size:+d}).",
        "",
        *_count_table("Excluded because", baseline.excluded_counts, universe.by_reason()),
        "",
        f"Deployment capability: `{capability.required_capability}` "
        f"{'SUPPORTED' if capability.supported else 'NOT SUPPORTED'} "
        f"for {capability.verified_identities} of {capability.eligible_identities} members.",
        "",
        "## Changes against the reviewed artefacts",
        "",
        "Routable means a universe member or `WHOLE_SHARE_ONLY`.",
        "",
    ]
    for title, rows, empty in (
        ("Removed: routable before, not routable now", diff["removed"], "none"),
        ("Added: routable now, not routable before", diff["added"], "none"),
        ("Changed", diff["changed"], "none"),
    ):
        lines.append(f"### {title} ({len(rows)})")
        lines.append("")
        if rows:
            lines.extend(f"- {row}" for row in rows)
        else:
            lines.append(f"{empty}.")
        lines.append("")
    lines += [
        "## Strategy authorisation",
        "",
        f"The reviewed grant `{grant.authorization_id}` "
        f"(`{grant.fingerprint()[:16]}…`) covers universe "
        f"`{grant.deployment_universe_fingerprint[:16]}…`.",
        "",
        (
            "It covers the staged universe."
            if covered
            else "**It does not cover the staged universe.** A grant names one exact "
            "universe; binding this one needs a new grant reviewed and issued by the "
            "owner."
        ),
        "",
        "## Risk policy",
        "",
        "Copied from the reviewed policy after it digested to the fingerprint it",
        "records and to the approved policy in this build: "
        f"`{manifest_fingerprint(manifest, 'RISK_POLICY')[:16]}…`.",
        "",
        "## Account",
        "",
        _account_line(binding=binding, venue=venue),
        "",
    ]
    return "\n".join(lines)


def _repeated_line(repeated: tuple[RepeatedSymbol, ...]) -> str:
    """One review line saying how many symbols the venue listed more than once."""
    if not repeated:
        return "- Repeated symbols: none; the venue listed every symbol once."
    first = ", ".join(row.symbol for row in repeated[:5])
    more = f" and {len(repeated) - 5} more" if len(repeated) > 5 else ""
    return (
        f"- Repeated symbols: {len(repeated)}, each resolved to its one active asset, "
        f"or with none active its lowest asset id: {first}{more}. Every resolution "
        "is listed under `evidence.assets.repeated_symbols` in `MANIFEST.json`."
    )


def _account_line(*, binding: Any, venue: VenueEvidence) -> str:
    """Whether the account read is the account the runtime is bound to.

    Compared by account identity, which digests provider, environment and the
    account alone. A binding from before identity was separated records only a
    digest that also covers capabilities, so it is named rather than compared.
    """
    read = venue.account_identity.fingerprint()
    bound = str(getattr(binding, "account_identity_fingerprint", "") or "")
    if bound:
        verdict = "matches" if bound == read else "**does not match**"
        return (
            f"The venue answered as account identity `{read[:16]}…`, which {verdict} "
            f"the identity the runtime is bound to (`{bound[:16]}…`)."
        )
    return (
        f"The venue answered as account identity `{read[:16]}…`. This runtime's binding "
        "predates account identity: its account binding digest "
        f"`{binding.account_binding_fingerprint[:16]}…` also covers capabilities, so it "
        "is not compared here. Check the identity when the deployment is installed."
    )


def manifest_fingerprint(manifest: dict[str, Any], artefact: str) -> str:
    """One artefact's fingerprint, as the manifest records it.

    Args:
        manifest: The staging manifest.
        artefact: The artefact name, for example `RISK_POLICY`.

    Returns:
        Its fingerprint, or `""` when the manifest lists no such artefact.
    """
    for row in manifest.get("files", ()):
        if row.get("artefact") == artefact:
            return str(row.get("fingerprint", ""))
    return ""
