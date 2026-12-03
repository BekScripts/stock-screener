"""P1-T11 — `paper-ops deployment-grant` drafts the grant for a staged universe.

Each test bootstraps a temporary V1 runtime, stages a deployment for it with
P1-T3's real `stage_deployment` (the venue's answer supplied as evidence, so no
network is involved), and drives the real command through Typer's runner. The
staging copies the repository's reviewed grant, which names another universe,
so every staging here starts uncovered, as every real one does.

The seams replaced are the settings, the git commit and the clock. Nothing
reaches a network, a real runtime root or a research database.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from stock_screener.execution.external import (
    BrokerCapabilities,
    BrokerEnvironment,
    ExternalBrokerAccountBinding,
    ExternalBrokerAccountIdentity,
    account_fingerprint,
    prove_paper_environment,
)
from stock_screener.paper_operations import ArmingStore
from stock_screener.paper_runtime import (
    DEPLOYMENT_UNIVERSE_VERSION,
    RUNTIME_BINDING_V4_VERSION,
    VenueEvidence,
    active_binding,
    fractionable_universe,
    mapping_from_evidence,
    read_account_identity,
    read_deployment_capability,
    read_deployment_universe,
    read_strategy_authorization,
    read_symbol_mapping,
    stage_deployment,
    write_strategy_authorization,
)
from stock_screener.paper_runtime.deployment_plan import (
    REVIEWED_DEPLOYMENT_UNIVERSE,
    REVIEWED_INSTRUMENT_MAPPING,
    REVIEWED_RISK_POLICY,
    REVIEWED_STRATEGY_AUTHORIZATION,
    SOURCE_UNIVERSE,
)
from stock_screener.paper_runtime.resolver import resolve_strategy
from stock_screener.strategies import StrategyDeploymentAuthorizationV2, require_authorization

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_REVIEWED = REPO_ROOT / "docs" / "reference" / "deployment"
PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
AS_OF = "2026-08-26"
STAGED_AT = "2026-12-02T14:00:00+00:00"
GRANTED_AT = "2026-12-03T15:30:00+00:00"
OWNER = "test owner"
KEPT = "evidence/superseded_strategy_authorization.json"
GRANT_FILE = "runtime/strategy_authorization.json"

#: The candidates, and the venue's answer for each: CCC whole-share only, DDD
#: not tradable, so the universe is AAA and BBB.
COMPANIES: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC", 4: "DDD"}


def asset(symbol: str, **overrides: Any) -> dict[str, Any]:
    """One Alpaca asset payload."""
    body: dict[str, Any] = {
        "id": f"asset-{symbol.lower()}",
        "symbol": symbol,
        "class": "us_equity",
        "exchange": "NASDAQ",
        "status": "active",
        "tradable": True,
        "fractionable": True,
    }
    body.update(overrides)
    return body


ASSETS: list[dict[str, Any]] = [
    asset("AAA"),
    asset("BBB"),
    asset("CCC", fractionable=False),
    asset("DDD", tradable=False),
]


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


@dataclass
class FakeSettings:
    """Typed settings, as the CLI reads them. No environment is touched."""

    database_url: str = "sqlite:///:memory:"
    alpaca_paper_base_url: str = PAPER
    alpaca_paper_account_id: str = ACCOUNT_ID
    alpaca_paper_key_id: Any = None
    alpaca_paper_secret_key: Any = None

    def __post_init__(self) -> None:
        """Attach masked test credentials."""
        self.alpaca_paper_key_id = SecretStr("PKTESTKEY01")
        self.alpaca_paper_secret_key = SecretStr("not-a-real-secret")


@dataclass
class FixedClock:
    """The system clock, stopped at one instant."""

    def iso(self) -> str:
        """The instant."""
        return GRANTED_AT


def venue() -> VenueEvidence:
    """What the venue answered, as `read_venue` would have recorded it."""
    return VenueEvidence(
        assets={row["symbol"]: row for row in ASSETS},
        assets_fingerprint="a" * 64,
        assets_received_at=STAGED_AT,
        assets_request_id="req-assets",
        account_fingerprint="c" * 64,
        account_received_at=STAGED_AT,
        account_request_id="req-account",
        account_identity=ExternalBrokerAccountIdentity(
            provider="ALPACA",
            environment=BrokerEnvironment.PAPER,
            account_fingerprint_hex=account_fingerprint(ACCOUNT_ID),
        ),
        venue_binding_fingerprint=ExternalBrokerAccountBinding.paper(
            provider="ALPACA",
            account_id=ACCOUNT_ID,
            proof=prove_paper_environment(
                environment=BrokerEnvironment.PAPER, base_url=PAPER, key_id="PKTESTKEY01"
            ),
            capabilities=BrokerCapabilities(fractional_quantities=True),
        ).binding_fingerprint(),
    )


def reviewed_directory(path: Path) -> Path:
    """The reviewed set: the repository's policy and grant, and a mapping and
    universe built with the production builders."""
    path.mkdir(parents=True)
    for name in (REVIEWED_RISK_POLICY, REVIEWED_STRATEGY_AUTHORIZATION):
        shutil.copyfile(REPO_REVIEWED / name, path / name)
    mapping = mapping_from_evidence(
        identities=COMPANIES,
        provider_assets={row["symbol"]: row for row in ASSETS},
        universe=SOURCE_UNIVERSE,
        universe_as_of=AS_OF,
        evidence_at="2026-10-12T13:04:37+00:00",
        provider_evidence_fingerprint="b" * 64,
    )
    summary = {key: value for key, value in mapping.as_json().items() if key != "records"}
    summary["non_routable_records"] = [row.body() for row in mapping.records if not row.routable]
    summary["routable_sample"] = [row.body() for row in mapping.routable()[:2]]
    (path / REVIEWED_INSTRUMENT_MAPPING).write_text(json.dumps(summary), encoding="utf-8")
    (path / REVIEWED_DEPLOYMENT_UNIVERSE).write_text(
        json.dumps(fractionable_universe(mapping).as_json()), encoding="utf-8"
    )
    return path


def tree_digest(root: Path, *, skip: Path | None = None) -> str:
    """A digest of every file's path and bytes under a directory."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if skip is not None and (path == skip or skip in path.parents):
            continue
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def manifest(out: Path) -> dict[str, Any]:
    """The staging manifest."""
    body: dict[str, Any] = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    return body


def row(out: Path, artefact: str) -> dict[str, Any]:
    """One artefact's manifest row."""
    return next(entry for entry in manifest(out)["files"] if entry["artefact"] == artefact)


def restamp(out: Path, artefact: str, fingerprint: str | None = None) -> None:
    """Record a staged file's current digest in the manifest, as a tamperer would."""
    path = out / "MANIFEST.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    for entry in body["files"]:
        if entry["artefact"] == artefact:
            entry["sha256"] = hashlib.sha256((out / entry["path"]).read_bytes()).hexdigest()
            if fingerprint is not None:
                entry["fingerprint"] = fingerprint
    path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")


@dataclass
class Run:
    """What one `deployment-grant` invocation printed."""

    exit_code: int
    output: str


@pytest.fixture
def staged(paper_runtime: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A staging directory for the bootstrapped V1 runtime, and the CLI wired to it."""
    import stock_screener.cli as cli
    import stock_screener.paper_operations as paper_operations

    monkeypatch.setattr(cli, "_bootstrap", lambda: FakeSettings())
    monkeypatch.setattr(cli, "_git_commit", lambda: "9c1d2e3")
    monkeypatch.setattr(paper_operations, "SystemClock", FixedClock)
    monkeypatch.chdir(tmp_path)  # `_operations_root()` is ./.operations
    out = tmp_path / "staging"
    stage_deployment(
        root=paper_runtime.root,
        out=out,
        venue=venue(),
        identities=COMPANIES,
        universe_as_of=AS_OF,
        reviewed_dir=reviewed_directory(tmp_path / "reviewed"),
        code_commit="3e254a2",
        now=STAGED_AT,
    )
    return out


def grant_command(staging: Path, *extra: str, approved_by: str | None = OWNER) -> Run:
    """Invoke the real `paper-ops deployment-grant`."""
    from typer.testing import CliRunner

    from stock_screener.cli import app

    owner = [] if approved_by is None else ["--approved-by", approved_by]
    result = CliRunner().invoke(
        app, ["paper-ops", "deployment-grant", "--staging", str(staging), *owner, *extra]
    )
    return Run(exit_code=result.exit_code, output=result.output)


def granted(staging: Path) -> StrategyDeploymentAuthorizationV2:
    """Write the grant with `--confirm`, and read it back at its manifest fingerprint."""
    run = grant_command(staging, "--confirm")
    assert run.exit_code == 0, run.output
    grant: StrategyDeploymentAuthorizationV2 = read_strategy_authorization(
        staging, expected_fingerprint=row(staging, "STRATEGY_AUTHORIZATION")["fingerprint"]
    )
    return grant


# --------------------------------------------------------------------------- #
# AC1 — a grant require_authorization accepts and read_strategy_authorization reads
# --------------------------------------------------------------------------- #


def test_the_written_grant_is_read_at_the_fingerprint_the_manifest_records(
    staged: Path,
) -> None:
    grant = granted(staged)

    assert grant.fingerprint() == row(staged, "STRATEGY_AUTHORIZATION")["fingerprint"]


def test_require_authorization_accepts_the_grant_for_the_staged_strategy_and_universe(
    staged: Path,
) -> None:
    reviewed = read_strategy_authorization(staged)
    universe = read_deployment_universe(staged)
    strategy = resolve_strategy(
        strategy_id=reviewed.strategy_id,
        strategy_version=reviewed.strategy_version,
        strategy_fingerprint=reviewed.strategy_fingerprint,
        universe=universe,
    )

    grant = granted(staged)

    require_authorization(
        grant,
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.strategy_version,
        fingerprint=strategy.fingerprint(),
        environment="EXTERNAL_PAPER",
        universe_fingerprint=universe.fingerprint(),
    )
    assert grant.deployment_universe_version == DEPLOYMENT_UNIVERSE_VERSION


def test_the_staged_grant_did_not_cover_the_staged_universe_before(staged: Path) -> None:
    # The premise of the task: a re-staged universe is never the reviewed one.
    reviewed = read_strategy_authorization(staged)

    assert (
        reviewed.deployment_universe_fingerprint != read_deployment_universe(staged).fingerprint()
    )


def test_the_grant_records_the_owner_the_build_the_clock_and_paper_only(staged: Path) -> None:
    grant = granted(staged)

    assert grant.approved_by == OWNER
    assert grant.code_commit == "9c1d2e3"
    assert grant.created_at == GRANTED_AT
    assert grant.environment == "EXTERNAL_PAPER"
    assert grant.authorization_state == "IN_FORCE"


def test_the_grant_notes_name_the_manifest_digest_that_was_reviewed(staged: Path) -> None:
    reviewed_manifest = hashlib.sha256((staged / "MANIFEST.json").read_bytes()).hexdigest()

    grant = granted(staged)

    assert reviewed_manifest in grant.notes


def test_the_install_accepts_the_drafted_grant_and_binds_it(
    paper_runtime: Any, staged: Path
) -> None:
    from typer.testing import CliRunner

    from stock_screener.cli import app

    grant = granted(staged)
    ArmingStore(paper_runtime.root).disarm(clock=paper_runtime.clock, reason="install")

    result = CliRunner().invoke(
        app, ["paper-ops", "deployment-install", "--from", str(staged), "--confirm"]
    )

    assert result.exit_code == 0, result.output
    binding = active_binding(paper_runtime.root)
    assert binding.version == RUNTIME_BINDING_V4_VERSION
    assert binding.strategy_authorization_fingerprint == grant.fingerprint()


# --------------------------------------------------------------------------- #
# AC2 — the manifest verifies afterwards; the review says the grant covers it
# --------------------------------------------------------------------------- #


def test_every_manifest_row_matches_its_file_after_the_grant(staged: Path) -> None:
    granted(staged)

    for entry in manifest(staged)["files"]:
        digest = hashlib.sha256((staged / entry["path"]).read_bytes()).hexdigest()
        assert digest == entry["sha256"], entry["path"]


def test_every_staged_artefact_still_reads_at_its_manifest_fingerprint(staged: Path) -> None:
    granted(staged)

    def pinned(artefact: str) -> str:
        return str(row(staged, artefact)["fingerprint"])

    read_symbol_mapping(staged, expected_fingerprint=pinned("SYMBOL_MAPPING"))
    read_deployment_universe(staged, expected_fingerprint=pinned("DEPLOYMENT_UNIVERSE"))
    read_deployment_capability(staged, expected_fingerprint=pinned("DEPLOYMENT_CAPABILITY"))
    read_account_identity(staged, expected_fingerprint=pinned("ACCOUNT_IDENTITY"))
    assert row(staged, "STRATEGY_AUTHORIZATION")["binding_field"] == (
        "strategy_authorization_fingerprint"
    )


def test_running_it_again_verifies_the_manifest_and_reports_already_covered(
    staged: Path,
) -> None:
    granted(staged)
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm")

    assert run.exit_code == 0, run.output
    assert "ALREADY COVERED" in run.output
    assert f"approved by {OWNER}" in run.output
    assert tree_digest(staged) == before


def test_the_review_says_the_grant_covers_the_staged_universe(staged: Path) -> None:
    grant = granted(staged)

    review = (staged / "REVIEW.md").read_text(encoding="utf-8")
    assert "It covers the staged universe." in review
    assert "**It does not cover the staged universe.**" not in review
    assert f"`{grant.authorization_id}`" in review
    assert f"approved by {OWNER}" in review


def test_the_review_names_the_grant_it_supersedes_and_keeps_its_other_sections(
    staged: Path,
) -> None:
    reviewed = read_strategy_authorization(staged)

    granted(staged)

    review = (staged / "REVIEW.md").read_text(encoding="utf-8")
    assert f"It supersedes `{reviewed.authorization_id}`" in review
    assert f"`{KEPT}`" in review
    assert "Nothing here is approved or installed." not in review
    for heading in ("## Fingerprints", "## Deployment universe", "## Risk policy", "## Account"):
        assert heading in review
    assert review.count("## Strategy authorisation") == 1


# --------------------------------------------------------------------------- #
# AC3 — the superseded grant is kept under evidence/ and named in supersedes
# --------------------------------------------------------------------------- #


def test_the_superseded_grant_is_kept_byte_for_byte_under_evidence(staged: Path) -> None:
    held = (staged / GRANT_FILE).read_bytes()

    granted(staged)

    assert (staged / KEPT).read_bytes() == held


def test_the_grant_supersedes_the_one_it_replaces(staged: Path) -> None:
    reviewed = read_strategy_authorization(staged)

    grant = granted(staged)

    assert grant.supersedes == reviewed.fingerprint()


def test_the_manifest_lists_the_kept_grant_with_its_digest_and_fingerprint(
    staged: Path,
) -> None:
    reviewed = read_strategy_authorization(staged)
    held = row(staged, "STRATEGY_AUTHORIZATION")["sha256"]

    granted(staged)

    kept = row(staged, "SUPERSEDED_STRATEGY_AUTHORIZATION")
    assert kept["path"] == KEPT
    assert kept["sha256"] == held
    assert kept["fingerprint"] == reviewed.fingerprint()
    assert kept["binding_field"] == ""


# --------------------------------------------------------------------------- #
# AC4 — without --confirm the staging directory is byte-identical
# --------------------------------------------------------------------------- #


def test_without_confirm_the_staging_directory_is_byte_identical(staged: Path) -> None:
    before = tree_digest(staged)

    run = grant_command(staged)

    assert run.exit_code == 0, run.output
    assert "PLAN ONLY. Nothing was changed" in run.output
    assert tree_digest(staged) == before


def test_without_confirm_it_prints_the_grant_it_would_write(staged: Path) -> None:
    universe = read_deployment_universe(staged).fingerprint()

    run = grant_command(staged)

    assert '"contract": "STRATEGY_DEPLOYMENT_AUTHORIZATION_V2"' in run.output
    assert f'"approved_by": "{OWNER}"' in run.output
    assert f'"deployment_universe_fingerprint": "{universe}"' in run.output


# --------------------------------------------------------------------------- #
# AC5 — tamper, no approver, inside the root: each refused before any write
# --------------------------------------------------------------------------- #


def _edit_universe(staging: Path) -> None:
    """Change the staged universe's content, which moves its fingerprint."""
    path = staging / "runtime/deployment_universe.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["evidence_at"] = "2026-12-02T14:05:00+00:00"
    path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _bytes_only(staging: Path) -> None:
    """A staged file changed; the manifest still records the old digest."""
    _edit_universe(staging)


def _digest_restamped(staging: Path) -> None:
    """A staged file changed and its SHA-256 re-recorded: only the fingerprint
    its reader recomputes can catch it."""
    _edit_universe(staging)
    restamp(staging, "DEPLOYMENT_UNIVERSE")


def _fingerprint_blanked(staging: Path) -> None:
    """The same, with the fingerprint blanked, which would skip the reader's check."""
    _edit_universe(staging)
    restamp(staging, "DEPLOYMENT_UNIVERSE", fingerprint="")


def _evidence_edited(staging: Path) -> None:
    """The full instrument mapping changed and its digest re-recorded."""
    path = staging / "evidence/instrument_mapping.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["records"][0]["provider_symbol"] = "ZZZ"
    path.write_text(json.dumps(body), encoding="utf-8")
    restamp(staging, "INSTRUMENT_MAPPING_EVIDENCE")


@pytest.mark.parametrize(
    "tamper", [_bytes_only, _digest_restamped, _fingerprint_blanked, _evidence_edited]
)
def test_a_tampered_staging_file_is_refused_before_any_write(staged: Path, tamper: Any) -> None:
    tamper(staged)
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert tree_digest(staged) == before


def test_a_strategy_this_build_does_not_produce_is_refused(staged: Path) -> None:
    reviewed = read_strategy_authorization(staged)
    other = StrategyDeploymentAuthorizationV2(
        authorization_id=reviewed.authorization_id,
        strategy_id=reviewed.strategy_id,
        strategy_version=reviewed.strategy_version,
        strategy_fingerprint="f" * 64,
        deployment_universe_version=reviewed.deployment_universe_version,
        deployment_universe_fingerprint=reviewed.deployment_universe_fingerprint,
        code_commit=reviewed.code_commit,
        created_at=reviewed.created_at,
    )
    write_strategy_authorization(staged, other)
    restamp(staged, "STRATEGY_AUTHORIZATION", other.fingerprint())
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in run.output
    assert "RUNTIME_STRATEGY_NOT_RESOLVABLE" in run.output
    assert tree_digest(staged) == before


def test_a_missing_approved_by_is_refused_before_any_write(staged: Path) -> None:
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm", approved_by=None)

    assert run.exit_code == 2
    # Typer renders a usage error through rich, which styles it when it detects
    # CI (GITHUB_ACTIONS), splitting the option name with escape codes.
    assert "--approved-by" in re.sub(r"\x1b\[[0-9;]*m", "", run.output)
    assert tree_digest(staged) == before


@pytest.mark.parametrize("blank", ["", "   "])
def test_an_empty_approved_by_is_refused_before_any_write(staged: Path, blank: str) -> None:
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm", approved_by=blank)

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_GRANT_REFUSED: --approved-by is empty" in run.output
    assert tree_digest(staged) == before


def test_a_staging_directory_inside_the_operations_root_is_refused(
    paper_runtime: Any, staged: Path
) -> None:
    inside = paper_runtime.root / "staging"
    shutil.copytree(staged, inside)
    before = tree_digest(paper_runtime.root)

    run = grant_command(inside, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_GRANT_REFUSED" in run.output
    assert "inside the operations root" in run.output
    assert tree_digest(paper_runtime.root) == before


def test_a_write_stopped_before_the_manifest_leaves_a_directory_both_commands_refuse(
    staged: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    import stock_screener.paper_operations as paper_operations
    from stock_screener.cli import app

    real = paper_operations.atomic_write_verified

    def manifest_fails(path: Path, payload: Any) -> None:
        if path.name == "MANIFEST.json":
            raise paper_operations.OperationsError("OPERATIONS_PARTIAL_RECORD", "disk full")
        real(path, payload)

    monkeypatch.setattr(paper_operations, "atomic_write_verified", manifest_fails)
    stopped = grant_command(staged, "--confirm")
    monkeypatch.setattr(paper_operations, "atomic_write_verified", real)

    again = grant_command(staged, "--confirm")
    install = CliRunner().invoke(app, ["paper-ops", "deployment-install", "--from", str(staged)])

    assert stopped.exit_code == 1
    assert "STOPPED: DEPLOYMENT_GRANT_REFUSED: writing the grant stopped after" in stopped.output
    assert again.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in again.output
    assert install.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGED_ARTEFACT_MISMATCH" in install.output


def test_a_superseded_grant_already_kept_is_never_overwritten(staged: Path) -> None:
    (staged / KEPT).write_text('{"left": "by hand"}\n', encoding="utf-8")
    before = tree_digest(staged)

    run = grant_command(staged, "--confirm")

    assert run.exit_code == 1
    assert "STOPPED: DEPLOYMENT_GRANT_REFUSED" in run.output
    assert tree_digest(staged) == before


# --------------------------------------------------------------------------- #
# AC6 — no venue, no score store, no books; nothing written outside the staging
# --------------------------------------------------------------------------- #


def test_nothing_outside_the_staging_directory_changes(tmp_path: Path, staged: Path) -> None:
    before = tree_digest(tmp_path, skip=staged)

    granted(staged)

    assert tree_digest(tmp_path, skip=staged) == before


def test_nothing_in_the_grant_command_can_read_the_venue_the_scores_or_the_books() -> None:
    import stock_screener.cli as cli
    from stock_screener.paper_runtime import deployment_grant

    sources = {
        "module": inspect.getsource(deployment_grant),
        "command": inspect.getsource(cli.paper_ops_deployment_grant_command),
    }
    forbidden_names = {
        "AlpacaPaperPreflightRun",
        "AlpacaPaperHttpTransport",
        "AlpacaPaperAdapter",
        "from_settings",
        "read_venue",
        "_database",
        "session_scope",
        "score_identities",
        "active_binding",
        "RuntimeBindingStore",
        "RuntimeBindingHistory",
        "revise_deployment",
        "compose_operations",
        "arm",
    }
    forbidden_modules = (
        "httpx",
        "sqlalchemy",
        "data_access",
        "execution.external",
        "portfolio_accounting",
        "rebind",
        "binding",
        "composition",
        "settlement",
    )

    for label, source in sources.items():
        tree = ast.parse(source.lstrip())
        names = {
            node.attr if isinstance(node, ast.Attribute) else node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute | ast.Name)
        }
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import | ast.ImportFrom)
            for alias in node.names
        }
        modules = {
            node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        } | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        reached = (names | imported) & forbidden_names
        assert not reached, (label, reached)
        assert not [m for m in modules if any(part in m for part in forbidden_modules)], (
            label,
            modules,
        )


def test_no_run_path_module_imports_the_grant_command() -> None:
    # The command writes an authority. A scheduled run must never reach it;
    # only the owner's command does.
    runtime = REPO_ROOT / "src" / "stock_screener" / "paper_runtime"
    importers = []
    for path in sorted(runtime.glob("*.py")):
        if path.name in {"deployment_grant.py", "__init__.py"}:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (
                (node.module or "").endswith("deployment_grant")
                or any(alias.name == "deployment_grant" for alias in node.names)
            ):
                importers.append(path.name)

    assert importers == []
