"""Draft the owner's strategy grant for a staged deployment universe.

A `STRATEGY_DEPLOYMENT_AUTHORIZATION_V2` grant names one exact deployment
universe, and a universe's fingerprint digests when the venue was read. So every
staging `deployment-plan` writes holds a universe the reviewed grant it copied
does not cover, and `revise_deployment` refuses to bind it. The owner needs a
grant for each staged universe they approve, and this module drafts it:

- `draft_grant` verifies the staging directory against its `MANIFEST.json` —
  every file the manifest lists, by SHA-256 and by the fingerprint its own
  reader computes — and builds the grant with the existing contract, for the
  strategy this build produces over the staged universe. It writes nothing.
- `write_grant` writes the grant into the staging directory's `runtime/`, keeps
  the grant it replaces byte for byte under `evidence/`, and updates
  `MANIFEST.json` and `REVIEW.md`. Nothing is written outside the staging
  directory.

The owner's approval is the act of running the command with their name. Nothing
here approves on its own, installs, rebinds or arms, and nothing reads the
venue, the score store or the runtime's books: the operations root is consulted
only as a path, to refuse a staging directory inside it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "SUPERSEDED_GRANT_ARTEFACT",
    "SUPERSEDED_GRANT_PATH",
    "DeploymentGrantDraft",
    "draft_grant",
    "write_grant",
]

#: The manifest entry for the grant a drafted grant replaces.
SUPERSEDED_GRANT_ARTEFACT = "SUPERSEDED_STRATEGY_AUTHORIZATION"

#: Where that grant is kept, relative to the staging directory.
SUPERSEDED_GRANT_PATH = "evidence/superseded_strategy_authorization.json"

#: The manifest entry for the full instrument mapping, as staging names it.
_EVIDENCE_ARTEFACT = "INSTRUMENT_MAPPING_EVIDENCE"

#: The manifest entry for the grant itself.
_GRANT_ARTEFACT = "STRATEGY_AUTHORIZATION"

#: The only environment a grant is drafted for.
_ENVIRONMENT = "EXTERNAL_PAPER"

#: The sentence staging's review opens with, which a grant makes untrue.
_UNAPPROVED_LEAD = "Nothing here is approved or installed."

#: The review section a drafted grant replaces.
_REVIEW_SECTION = "## Strategy authorisation"


@dataclass(frozen=True)
class DeploymentGrantDraft:
    """A verified staging directory and the grant drafted for it.

    Attributes:
        staging: The staging directory.
        manifest: Its manifest, as verified.
        manifest_sha256: The digest of the manifest's bytes, as reviewed.
        universe: The staged deployment universe.
        strategy: The strategy this build produces over that universe.
        staged: The grant the staging directory holds.
        grant: The grant drafted for the staged universe; the staged grant
            itself when that already covers it.
        covered: Whether the staged grant already covers the staged strategy
            and universe, in which case there is nothing to draft or write.
    """

    staging: Path
    manifest: dict[str, Any]
    manifest_sha256: str
    universe: Any
    strategy: Any
    staged: Any
    grant: Any
    covered: bool

    def lines(self) -> tuple[str, ...]:
        """The draft, for a terminal: what is staged and the grant itself."""
        from .universe import DEPLOYMENT_UNIVERSE_VERSION

        staged = self.staged
        lines = [
            f"  staging            : {self.staging}",
            f"  manifest           : {self.manifest_sha256[:16]}… staged at "
            f"{self.manifest.get('staged_at', '')} by {self.manifest.get('code_commit', '')}",
            f"  staged universe    : {DEPLOYMENT_UNIVERSE_VERSION} "
            f"{self.universe.fingerprint()[:16]}… ({self.universe.size} members)",
            f"  strategy           : {self.strategy.strategy_version} "
            f"{self.strategy.fingerprint()[:16]}…",
            f"  staged grant       : {staged.authorization_id} {staged.fingerprint()[:16]}…, "
            f"universe {staged.deployment_universe_fingerprint[:16]}…",
        ]
        if self.covered:
            return tuple(lines)
        body = json.dumps(self.grant.as_json(), indent=2, sort_keys=True, ensure_ascii=False)
        writes = (
            (SUPERSEDED_GRANT_PATH, "the staged grant, byte for byte"),
            ("runtime/strategy_authorization.json", "the grant above, replacing the staged one"),
            ("REVIEW.md", "the strategy authorisation section"),
            ("MANIFEST.json", "both files' digests and fingerprints, last"),
        )
        lines += [
            "",
            "  GRANT, as runtime/strategy_authorization.json would hold it",
            *(f"    {line}" for line in body.splitlines()),
            "",
            "  WRITES, with --confirm, in this order, all inside the staging directory",
            *(f"    {path:<48} {what}" for path, what in writes),
        ]
        return tuple(lines)


# -- the draft -----------------------------------------------------------------


def draft_grant(
    *, root: Path, staging: Path, approved_by: str, code_commit: str, now: str
) -> DeploymentGrantDraft:
    """Verify a staging directory and draft the grant for its universe.

    Writes nothing. Every refusal `write_grant` could make before its first
    write is made here.

    Args:
        root: The operations root. Read as a path only: a staging directory
            inside it is refused, and nothing under it is opened.
        staging: The staging directory `deployment-plan` wrote.
        approved_by: Who approves the strategy over the staged universe, as the
            owner typed it. Required; surrounding whitespace is dropped.
        code_commit: The build drafting the grant.
        now: When, ISO-8601. The grant's `created_at`.

    Returns:
        The draft. When the staged grant already covers the staged strategy and
        universe it is `covered`, and its `grant` is the staged one.

    Raises:
        RuntimeBindingError: `DEPLOYMENT_GRANT_REFUSED` for a blank
            `approved_by`, a staging directory that is absent or inside the
            root, a manifest that is not a staging manifest, no `REVIEW.md`, a
            write target that resolves outside the staging directory, or a
            superseded grant already kept where this one would go;
            `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` for a listed file that is
            missing, outside the staging directory, does not match its SHA-256,
            or fails its reader at the manifest's fingerprint, and for a
            strategy this build no longer produces.
    """
    from stock_screener.strategies import StrategyDeploymentAuthorizationV2

    from .universe import DEPLOYMENT_UNIVERSE_VERSION

    name = approved_by.strip()
    if not name:
        raise RuntimeBindingError(
            Code.DEPLOYMENT_GRANT_REFUSED,
            "--approved-by is empty. A grant records who approved it, and the owner's "
            "name on it is the approval: nothing is drafted without one",
        )
    _require_staging_directory(staging, root=root)
    manifest, manifest_sha256 = _read_manifest(staging)
    rows = _verified_files(staging, manifest)
    universe, staged, strategy = _verified_artefacts(staging, rows)

    draft: dict[str, Any] = {
        "staging": staging,
        "manifest": manifest,
        "manifest_sha256": manifest_sha256,
        "universe": universe,
        "strategy": strategy,
        "staged": staged,
    }
    if _covers(staged, strategy=strategy, universe=universe):
        return DeploymentGrantDraft(**draft, grant=staged, covered=True)

    _require_writable(staging)
    grant = StrategyDeploymentAuthorizationV2(
        authorization_id=(
            f"{strategy.strategy_version}_PAPER_GRANT_FOR_UNIVERSE_{universe.fingerprint()[:16]}"
        ),
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        strategy_fingerprint=strategy.fingerprint(),
        deployment_universe_version=DEPLOYMENT_UNIVERSE_VERSION,
        deployment_universe_fingerprint=universe.fingerprint(),
        code_commit=code_commit,
        created_at=now,
        environment=_ENVIRONMENT,
        authorization_state="IN_FORCE",
        approved_by=name,
        notes=_notes(
            manifest=manifest,
            manifest_sha256=manifest_sha256,
            strategy=strategy,
            universe=universe,
            staged=staged,
        ),
        supersedes=staged.fingerprint(),
    )
    return DeploymentGrantDraft(**draft, grant=grant, covered=False)


def _notes(
    *,
    manifest: dict[str, Any],
    manifest_sha256: str,
    strategy: Any,
    universe: Any,
    staged: Any,
) -> str:
    """The grant's prose: what it approves, from which review, and what it replaces."""
    from .universe import DEPLOYMENT_UNIVERSE_VERSION

    return (
        f"Approves {strategy.strategy_version} for {_ENVIRONMENT} over exactly the "
        f"{DEPLOYMENT_UNIVERSE_VERSION} universe {universe.fingerprint()} "
        f"({universe.size} members), as staged at {manifest.get('staged_at', '')} by "
        f"code {manifest.get('code_commit', '')} and reviewed in the staging directory "
        f"whose MANIFEST.json had SHA-256 {manifest_sha256}. Supersedes "
        f"{staged.authorization_id} ({staged.fingerprint()}), the reviewed grant the "
        f"staging copied, which names universe {staged.deployment_universe_fingerprint} "
        "and so does not cover this one; it is kept in the staging directory at "
        f"{SUPERSEDED_GRANT_PATH}. Drafted by `paper-ops deployment-grant`; approved by "
        "the person named in approved_by, who ran it. Approving this authorises no "
        "install, no rebind, no re-arm, no order and no live trading."
    )


def _covers(grant: Any, *, strategy: Any, universe: Any) -> bool:
    """Whether a grant already authorises this strategy over this universe."""
    from stock_screener.strategies import StrategyError, require_authorization

    try:
        require_authorization(
            grant,
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.strategy_version,
            fingerprint=strategy.fingerprint(),
            environment=_ENVIRONMENT,
            universe_fingerprint=universe.fingerprint(),
        )
    except StrategyError:
        return False
    return True


# -- refusals ------------------------------------------------------------------


def _refused(detail: str) -> RuntimeBindingError:
    """A refusal to draft or write a grant."""
    return RuntimeBindingError(Code.DEPLOYMENT_GRANT_REFUSED, detail)


def _mismatch(detail: str) -> RuntimeBindingError:
    """A refusal for a staged file that is not what was reviewed."""
    return RuntimeBindingError(
        Code.DEPLOYMENT_STAGED_ARTEFACT_MISMATCH,
        f"{detail}. No grant is drafted for a staging directory that does not verify",
    )


def _inside(base: Path, path: Path) -> bool:
    """Whether a path, with every link followed, is inside a directory."""
    resolved = path.resolve()
    return resolved == base or base in resolved.parents


def _require_staging_directory(staging: Path, *, root: Path) -> None:
    """Refuse a staging directory that is absent, or inside the runtime root."""
    if not staging.is_dir():
        raise _refused(
            f"{staging} is not a staging directory. Stage one with "
            "`paper-ops deployment-plan` first"
        )
    if _inside(root.resolve(), staging):
        raise _refused(
            f"{staging} is inside the operations root {root}. A staging directory is "
            "evidence for a review and lives outside the runtime it changes; nothing "
            "is written there"
        )


def _read_manifest(staging: Path) -> tuple[dict[str, Any], str]:
    """The staging manifest and the digest of its bytes."""
    from .deployment_plan import DEPLOYMENT_STAGING_VERSION, MANIFEST_FILENAME

    path = staging / MANIFEST_FILENAME
    if not path.is_file():
        raise _refused(
            f"{staging} holds no {MANIFEST_FILENAME}. A grant is drafted only for a "
            "staging directory whose files a manifest lists and fingerprints"
        )
    raw = path.read_bytes()
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise _refused(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != DEPLOYMENT_STAGING_VERSION:
        raise _refused(
            f"{path} is not a {DEPLOYMENT_STAGING_VERSION} manifest. A manifest of "
            "another shape is refused rather than read hopefully"
        )
    return manifest, hashlib.sha256(raw).hexdigest()


def _sha256(path: Path) -> str:
    """The digest of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _expected_paths() -> dict[str, str]:
    """Where each artefact a staging manifest must list is read from."""
    from .deployment_plan import EVIDENCE_MAPPING_FILENAME
    from .operator_inputs import OPERATOR_INPUT_FILES

    return {
        **{name: f"runtime/{filename}" for name, (filename, _) in OPERATOR_INPUT_FILES.items()},
        _EVIDENCE_ARTEFACT: EVIDENCE_MAPPING_FILENAME,
    }


def _verified_files(staging: Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every file the manifest lists, each checked against its SHA-256.

    Every staging artefact must be listed, at the path its reader reads. The
    grant an earlier draft superseded may also be listed. Anything else is
    refused: a file whose fingerprint this command cannot recompute is a file
    it cannot verify.

    Returns:
        The manifest row for each artefact, by name.
    """
    expected = _expected_paths()
    known = {**expected, SUPERSEDED_GRANT_ARTEFACT: SUPERSEDED_GRANT_PATH}
    files = manifest.get("files")
    if not isinstance(files, list):
        raise _mismatch("the manifest lists no files")
    rows: dict[str, dict[str, Any]] = {}
    for row in files:
        name = str(row.get("artefact", "")) if isinstance(row, dict) else ""
        if name not in known:
            raise _mismatch(f"the manifest lists {name or row!r}, which no staging writes")
        if name in rows:
            raise _mismatch(f"the manifest lists {name} twice")
        rows[name] = dict(row)
    missing = sorted(set(expected) - set(rows))
    if missing:
        raise _mismatch(f"the manifest does not list {missing}")
    base = staging.resolve()
    for name, row in sorted(rows.items()):
        path = known[name]
        if str(row.get("path", "")) != path:
            raise _mismatch(
                f"the manifest places {name} at {row.get('path')!r}; it is read from "
                f"{path!r}, so a digest of any other file would prove nothing about it"
            )
        if not str(row.get("fingerprint", "")).strip():
            raise _mismatch(
                f"the manifest records no fingerprint for {name}. An empty fingerprint "
                "would skip the check its reader makes"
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


def _verified_artefacts(staging: Path, rows: dict[str, dict[str, Any]]) -> tuple[Any, Any, Any]:
    """Each listed file, read by its own reader at the manifest's fingerprint.

    Returns:
        The staged universe, the staged grant, and the strategy this build
        produces for the strategy that grant names, over that universe.
    """
    from stock_screener.execution import ExecutionError

    from .operator_inputs import (
        read_account_identity,
        read_deployment_capability,
        read_deployment_universe,
        read_risk_policy,
        read_strategy_authorization,
        read_symbol_mapping,
    )
    from .resolver import resolve_strategy

    def pinned(name: str) -> str:
        return str(rows[name]["fingerprint"])

    try:
        read_symbol_mapping(staging, expected_fingerprint=pinned("SYMBOL_MAPPING"))
        universe = read_deployment_universe(
            staging, expected_fingerprint=pinned("DEPLOYMENT_UNIVERSE")
        )
        read_deployment_capability(staging, expected_fingerprint=pinned("DEPLOYMENT_CAPABILITY"))
        staged = read_strategy_authorization(staging, expected_fingerprint=pinned(_GRANT_ARTEFACT))
        read_account_identity(staging, expected_fingerprint=pinned("ACCOUNT_IDENTITY"))
        read_risk_policy(staging)
        # The production resolver, so the strategy granted is the one a runtime
        # bound to this grant would construct. It refuses a build whose policy
        # digest is not the one the staged grant names: the review showed that
        # policy, and a grant for any other would approve something unreviewed.
        strategy = resolve_strategy(
            strategy_id=staged.strategy_id,
            strategy_version=staged.strategy_version,
            strategy_fingerprint=staged.strategy_fingerprint,
            universe=universe,
        )
    except (RuntimeBindingError, ExecutionError) as exc:
        raise _mismatch(f"a staged artefact fails its reader: {exc}") from exc
    _require_approved_risk_policy(staging, rows["RISK_POLICY"])
    _require_mapping_fingerprint(staging, rows[_EVIDENCE_ARTEFACT])
    if SUPERSEDED_GRANT_ARTEFACT in rows:
        _require_grant_fingerprint(staging, rows[SUPERSEDED_GRANT_ARTEFACT])
    return universe, staged, strategy


def _require_approved_risk_policy(staging: Path, row: dict[str, Any]) -> None:
    """Refuse a staged risk policy that is not the approved policy in this build.

    The staged file is the engine body, which carries no fingerprint of its
    own; the manifest records the approved policy's. So the file must be
    exactly what that policy authors, and the manifest must name it.
    """
    from .deployment import paper_risk_policy_v2
    from .operator_inputs import OPERATOR_INPUTS_VERSION, authored_risk_policy_body

    policy = paper_risk_policy_v2()
    body = {"version": OPERATOR_INPUTS_VERSION, **authored_risk_policy_body(policy.engine_policy())}
    staged = json.loads((staging / str(row["path"])).read_text(encoding="utf-8"))
    if staged != json.loads(json.dumps(body)) or str(row["fingerprint"]) != policy.fingerprint():
        raise _mismatch(
            f"the staged risk policy is not the approved policy in this build "
            f"({policy.fingerprint()[:16]}…)"
        )


def _require_mapping_fingerprint(staging: Path, row: dict[str, Any]) -> None:
    """Refuse an instrument mapping that does not digest to the manifest's value.

    Rebuilt from its fields, so the digest is recomputed rather than read from
    the file's own record of it.
    """
    from dataclasses import fields

    from .deployment import InstrumentMapping, InstrumentRecord

    record_fields = [field.name for field in fields(InstrumentRecord)]
    mapping_fields = [field.name for field in fields(InstrumentMapping) if field.name != "records"]
    try:
        body = json.loads((staging / str(row["path"])).read_text(encoding="utf-8"))
        mapping = InstrumentMapping(
            records=tuple(
                InstrumentRecord(**{name: record[name] for name in record_fields if name in record})
                for record in body["records"]
            ),
            **{name: body[name] for name in mapping_fields if name in body},
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise _mismatch(f"the staged instrument mapping cannot be read: {exc!r}") from exc
    if mapping.fingerprint() != str(row["fingerprint"]):
        raise _mismatch(
            f"the staged instrument mapping digests to {mapping.fingerprint()[:16]}… and "
            f"the manifest records {str(row['fingerprint'])[:16]}…"
        )


def _require_grant_fingerprint(staging: Path, row: dict[str, Any]) -> None:
    """Refuse a kept, superseded grant that does not digest to the manifest's value."""
    from stock_screener.strategies import StrategyDeploymentAuthorizationV2, StrategyError

    try:
        body = json.loads((staging / str(row["path"])).read_text(encoding="utf-8"))
        grant = StrategyDeploymentAuthorizationV2.from_body(body)
    except (StrategyError, ValueError, AttributeError) as exc:
        raise _mismatch(f"the superseded grant kept in evidence cannot be read: {exc}") from exc
    if grant.fingerprint() != str(row["fingerprint"]):
        raise _mismatch(
            f"the superseded grant kept in evidence digests to {grant.fingerprint()[:16]}… "
            f"and the manifest records {str(row['fingerprint'])[:16]}…"
        )


def _require_writable(staging: Path) -> None:
    """Refuse, before any write, a staging directory the write could not finish in.

    Every path the write touches must resolve inside the staging directory, so a
    link cannot carry a write anywhere else, and the place the superseded grant
    is kept must be free: it is never overwritten.
    """
    from .deployment_plan import MANIFEST_FILENAME, REVIEW_FILENAME

    base = staging.resolve()
    review = staging / REVIEW_FILENAME
    if not review.is_file():
        raise _refused(
            f"{staging} holds no {REVIEW_FILENAME}. The owner approves what the review "
            "shows; with no review there is nothing a grant could be the approval of"
        )
    kept = staging / SUPERSEDED_GRANT_PATH
    for path in (staging / MANIFEST_FILENAME, review, kept.parent):
        if not _inside(base, path):
            raise _refused(f"{path} resolves outside {staging}; nothing is written through it")
    if kept.exists() or kept.is_symlink():
        raise _refused(
            f"{kept} already exists and the staged grant does not cover the staged "
            "universe. A superseded grant is evidence and is never overwritten; stage "
            "the deployment again"
        )


# -- the write -----------------------------------------------------------------


def write_grant(draft: DeploymentGrantDraft) -> tuple[Path, ...]:
    """Write a drafted grant into its staging directory.

    In this order: the staged grant is copied byte for byte to
    `evidence/superseded_strategy_authorization.json`; the drafted grant
    replaces `runtime/strategy_authorization.json` through
    `write_strategy_authorization`; `REVIEW.md` says the grant covers the staged
    universe and which grant it supersedes; and last, `MANIFEST.json` records
    both files' digests and fingerprints. Nothing is written outside the
    staging directory.

    The manifest is the last write, so an interrupted write is never a
    directory that verifies. Stopped after the first write, a superseded grant
    is already kept and this command refuses, while the install refuses the
    staged grant that does not cover the universe; stopped later, the grant no
    longer matches the manifest and both refuse. Stage it again.

    Args:
        draft: A draft from `draft_grant`, not `covered`.

    Returns:
        The files written, in the order they were written.

    Raises:
        RuntimeBindingError: `DEPLOYMENT_GRANT_REFUSED` for a covered draft,
            which has nothing to write, or for a write that fails part-way;
            `DEPLOYMENT_STAGED_ARTEFACT_MISMATCH` for a staging directory that
            changed after it was verified.
    """
    from stock_screener.paper_operations import OperationsError, atomic_write_verified

    from .deployment_plan import MANIFEST_FILENAME, REVIEW_FILENAME
    from .operator_inputs import OPERATOR_INPUT_FILES, write_strategy_authorization

    if draft.covered:
        raise _refused(
            "the staged grant already covers the staged universe; there is no grant to write"
        )
    staging = draft.staging
    manifest_path = staging / MANIFEST_FILENAME
    grant_path = staging / f"runtime/{OPERATOR_INPUT_FILES[_GRANT_ARTEFACT][0]}"
    kept = staging / SUPERSEDED_GRANT_PATH
    rows = {str(row["artefact"]): row for row in draft.manifest["files"]}
    if (
        _sha256(manifest_path) != draft.manifest_sha256
        or _sha256(grant_path) != rows[_GRANT_ARTEFACT]["sha256"]
    ):
        raise _mismatch(f"{staging} changed after it was verified")
    _require_writable(staging)

    written: list[Path] = []
    try:
        with kept.open("xb") as handle:
            handle.write(grant_path.read_bytes())
        written.append(kept)
        written.append(write_strategy_authorization(staging, draft.grant))
        review = staging / REVIEW_FILENAME
        review.write_text(
            _updated_review(review.read_text(encoding="utf-8"), draft), encoding="utf-8"
        )
        written.append(review)
        # Last, so a directory whose manifest verifies is one whose every write
        # landed: a stop before this leaves files the manifest does not match.
        atomic_write_verified(
            manifest_path, _updated_manifest(draft, grant_path=grant_path, kept=kept)
        )
        written.append(manifest_path)
    except (OSError, OperationsError) as exc:
        done = ", ".join(path.relative_to(staging).as_posix() for path in written) or "nothing"
        raise _refused(
            f"writing the grant stopped after {done}: {exc}. The staging directory no "
            "longer matches its manifest, so this command and the install refuse it. "
            "Stage the deployment again"
        ) from exc
    return tuple(written)


def _updated_manifest(
    draft: DeploymentGrantDraft, *, grant_path: Path, kept: Path
) -> dict[str, Any]:
    """The manifest with the drafted grant and the superseded one recorded."""
    from .operator_inputs import OPERATOR_INPUT_FILES

    files = [
        dict(row)
        for row in draft.manifest["files"]
        if row["artefact"] not in {_GRANT_ARTEFACT, SUPERSEDED_GRANT_ARTEFACT}
    ]
    files += [
        {
            "artefact": _GRANT_ARTEFACT,
            "path": grant_path.relative_to(draft.staging).as_posix(),
            "sha256": _sha256(grant_path),
            "fingerprint": draft.grant.fingerprint(),
            "binding_field": OPERATOR_INPUT_FILES[_GRANT_ARTEFACT][1],
        },
        {
            "artefact": SUPERSEDED_GRANT_ARTEFACT,
            "path": SUPERSEDED_GRANT_PATH,
            "sha256": _sha256(kept),
            "fingerprint": draft.staged.fingerprint(),
            "binding_field": "",
        },
    ]
    return {**draft.manifest, "files": sorted(files, key=lambda row: str(row["artefact"]))}


def _updated_review(review: str, draft: DeploymentGrantDraft) -> str:
    """The review with its strategy authorisation section describing the new grant.

    The section staging wrote is replaced; a review without one gains it at the
    end, so an owner's own notes elsewhere in the file are kept.
    """
    grant = draft.grant
    staged = draft.staged
    section = "\n".join(
        [
            _REVIEW_SECTION,
            "",
            f"Drafted by `paper-ops deployment-grant` at `{grant.created_at}` by code "
            f"`{grant.code_commit}`, from the manifest as reviewed "
            f"(SHA-256 `{draft.manifest_sha256[:16]}…`).",
            "",
            f"The grant `{grant.authorization_id}` (`{grant.fingerprint()[:16]}…`), "
            f"approved by {grant.approved_by}, authorises `{grant.strategy_version}` "
            f"(`{grant.strategy_fingerprint[:16]}…`) in `{grant.environment}` over "
            f"universe `{grant.deployment_universe_fingerprint[:16]}…`.",
            "",
            "It covers the staged universe.",
            "",
            f"It supersedes `{staged.authorization_id}` (`{staged.fingerprint()[:16]}…`), "
            "the reviewed grant staging copied, which covers universe "
            f"`{staged.deployment_universe_fingerprint[:16]}…` and not this one. That "
            f"grant is kept, byte for byte, at `{SUPERSEDED_GRANT_PATH}`.",
            "",
            "Nothing is installed, rebound or armed by the grant.",
            "",
        ]
    )
    review = review.replace(
        _UNAPPROVED_LEAD,
        f"Nothing here is installed. The strategy grant was approved by {grant.approved_by}.",
        1,
    )
    start = review.find(f"{_REVIEW_SECTION}\n")
    if start < 0:
        return f"{review.rstrip()}\n\n{section}"
    end = review.find("\n## ", start + len(_REVIEW_SECTION))
    tail = review[end + 1 :] if end >= 0 else ""
    return f"{review[:start]}{section}\n{tail}" if tail else f"{review[:start]}{section}"
