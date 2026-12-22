"""P1-T3 — `paper-ops deployment-plan` stages a deployment for review.

Drives the real command through Typer's runner against a bootstrapped temporary
operations root, a temporary SQLite score store and a scripted Alpaca PAPER
venue under the real transport. The reviewed directory holds the repository's
real reviewed risk policy and strategy authorisation, and a reviewed mapping and
universe built — with the production builders — from the venue as it stood
before.

The seams replaced are the settings (nothing reads `.env`) and the HTTP client.
Nothing reaches a network, a real runtime root or a research database.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from stock_screener.paper_runtime import (
    read_account_identity,
    read_deployment_capability,
    read_deployment_universe,
    read_risk_policy,
    read_strategy_authorization,
    read_symbol_mapping,
)
from stock_screener.paper_runtime.deployment import mapping_from_evidence
from stock_screener.paper_runtime.deployment_plan import (
    REVIEWED_DEPLOYMENT_UNIVERSE,
    REVIEWED_INSTRUMENT_MAPPING,
    REVIEWED_RISK_POLICY,
    REVIEWED_STRATEGY_AUTHORIZATION,
    SOURCE_UNIVERSE,
)
from stock_screener.paper_runtime.universe import fractionable_universe

pytestmark = pytest.mark.integration

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT_ID = "paper-account-1"
AS_OF = date(2026, 8, 26)
REPO_REVIEWED = Path(__file__).resolve().parents[2] / "docs" / "reference" / "deployment"

#: The candidate population: id → ticker, and how the venue lists each one.
COMPANIES: dict[int, str] = {1: "AAA", 2: "BBB", 3: "CCC", 4: "DDD", 5: "EEE", 6: "FFF"}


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


#: The venue as it was reviewed: CCC whole-share only, DDD not tradable, EEE
#: unlisted, everything else fractionable.
REVIEWED_ASSETS: list[dict[str, Any]] = [
    asset("AAA"),
    asset("BBB"),
    asset("CCC", fractionable=False),
    asset("DDD", tradable=False),
    asset("FFF"),
    asset("ZZZ"),  # listed, never a candidate
]


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #


@dataclass
class FakeSettings:
    """Typed settings, as the CLI reads them. No environment is touched."""

    database_url: str = ""
    alpaca_paper_base_url: str = PAPER
    alpaca_paper_account_id: str = ACCOUNT_ID
    alpaca_paper_key_id: Any = None
    alpaca_paper_secret_key: Any = None

    def __post_init__(self) -> None:
        """Attach masked test credentials."""
        self.alpaca_paper_key_id = SecretStr("PKTESTKEY01")
        self.alpaca_paper_secret_key = SecretStr("not-a-real-secret")


@dataclass
class ScriptedVenue:
    """A scripted Alpaca PAPER endpoint. Records every request it is sent."""

    assets: list[dict[str, Any]] = field(default_factory=lambda: list(REVIEWED_ASSETS))
    calls: list[dict[str, Any]] = field(default_factory=list)

    def client(self) -> httpx.Client:
        """An HTTP client whose network is this script."""
        return httpx.Client(
            base_url=PAPER, transport=httpx.MockTransport(self._handle), timeout=5.0
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        """Answer the two reads; refuse anything else."""
        self.calls.append({"method": request.method, "path": request.url.path})
        if request.method != "GET":
            return httpx.Response(405, json={"message": "this script answers reads only"})
        if request.url.path == "/v2/account":
            return httpx.Response(
                200, json={"id": ACCOUNT_ID, "status": "ACTIVE", "cash": "100000.00"}
            )
        if request.url.path == "/v2/assets":
            return httpx.Response(200, json=self.assets)
        return httpx.Response(404, json={"message": "not found"})


def score_store(path: Path) -> str:
    """A SQLite score store holding the cross-section for `AS_OF`."""
    from data_access import (
        Company,
        ScoreSnapshot,
        build_session_factory,
        create_all,
        create_engine_from_url,
    )

    url = f"sqlite:///{path}"
    engine = create_engine_from_url(url)
    create_all(engine)
    factory = build_session_factory(engine)
    with factory() as db:
        for identity_id, ticker in COMPANIES.items():
            db.add(Company(id=identity_id, ticker=ticker, name=f"Co {ticker}"))
            db.add(
                ScoreSnapshot(
                    company_id=identity_id,
                    score_date=AS_OF,
                    score_version="COMPOUNDER_V1_2",
                    scoring_status="SCORED",
                    final_score=80.0 - identity_id,
                    freshness="CURRENT",
                    calculated_at=datetime(2026, 8, 26, 7, 40, tzinfo=UTC),
                    coverage="MARKET",
                )
            )
        db.commit()
    engine.dispose()
    return url


def reviewed_directory(path: Path) -> Path:
    """The reviewed set: the repository's real policy and grant, and a mapping
    and universe built with the production builders from the reviewed venue."""
    path.mkdir(parents=True)
    for name in (REVIEWED_RISK_POLICY, REVIEWED_STRATEGY_AUTHORIZATION):
        shutil.copyfile(REPO_REVIEWED / name, path / name)
    mapping = mapping_from_evidence(
        identities=COMPANIES,
        provider_assets={row["symbol"]: row for row in REVIEWED_ASSETS},
        universe=SOURCE_UNIVERSE,
        universe_as_of=AS_OF.isoformat(),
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


def tree_digest(root: Path) -> str:
    """A digest of every file's path and bytes under a directory."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


@dataclass
class Plan:
    """What one `deployment-plan` invocation printed and wrote."""

    exit_code: int
    output: str
    exception: BaseException | None
    out: Path
    venue: ScriptedVenue

    @property
    def manifest(self) -> dict[str, Any]:
        """The staged manifest."""
        body: dict[str, Any] = json.loads((self.out / "MANIFEST.json").read_text(encoding="utf-8"))
        return body

    @property
    def review(self) -> str:
        """The staged review."""
        return (self.out / "REVIEW.md").read_text(encoding="utf-8")

    def fingerprint(self, artefact: str) -> str:
        """One artefact's fingerprint, from the manifest."""
        return next(
            str(row["fingerprint"]) for row in self.manifest["files"] if row["artefact"] == artefact
        )


@pytest.fixture
def staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Everything a run of the command needs, wired to temporary state."""
    import stock_screener.cli as cli
    from stock_screener.execution import external

    settings = FakeSettings(database_url=score_store(tmp_path / "scores.db"))
    venue = ScriptedVenue()
    real = external.AlpacaPaperPreflightRun.from_settings.__func__  # type: ignore[attr-defined]

    def offline(cls: Any, /, settings: Any, **kwargs: Any) -> Any:
        return real(cls, settings, **kwargs, client=venue.client())

    monkeypatch.setattr(cli, "_bootstrap", lambda: settings)
    monkeypatch.setattr(cli, "_git_commit", lambda: "3e254a2")
    monkeypatch.setattr(external.AlpacaPaperPreflightRun, "from_settings", classmethod(offline))
    monkeypatch.chdir(tmp_path)  # `_operations_root()` is ./.operations
    return {
        "venue": venue,
        "reviewed": reviewed_directory(tmp_path / "reviewed"),
        "out": tmp_path / "staging",
    }


def run_plan(staging: dict[str, Any], *extra: str, out: Path | None = None) -> Plan:
    """Invoke the real `paper-ops deployment-plan`."""
    from typer.testing import CliRunner

    from stock_screener.cli import app

    target = out or staging["out"]
    result = CliRunner().invoke(
        app,
        [
            "paper-ops",
            "deployment-plan",
            "--out",
            str(target),
            "--reviewed-dir",
            str(staging["reviewed"]),
            *extra,
        ],
    )
    return Plan(
        exit_code=result.exit_code,
        output=result.output,
        exception=result.exception,
        out=target,
        venue=staging["venue"],
    )


# --------------------------------------------------------------------------- #
# AC1 — every artefact, the manifest and the review, each readable
# --------------------------------------------------------------------------- #


def test_the_plan_writes_every_artefact_a_manifest_and_a_review(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    staged = {row["artefact"] for row in plan.manifest["files"]}
    assert staged == {
        "RISK_POLICY",
        "SYMBOL_MAPPING",
        "DEPLOYMENT_UNIVERSE",
        "DEPLOYMENT_CAPABILITY",
        "STRATEGY_AUTHORIZATION",
        "ACCOUNT_IDENTITY",
        "INSTRUMENT_MAPPING_EVIDENCE",
    }
    assert (plan.out / "REVIEW.md").exists()


def test_each_staged_artefact_is_accepted_by_its_reader(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    from stock_screener.paper_runtime import symbol_mapping_fingerprint

    plan = run_plan(staging)

    assert read_risk_policy(plan.out).policy_version == "V2"
    assert symbol_mapping_fingerprint(
        read_symbol_mapping(plan.out, expected_fingerprint=plan.fingerprint("SYMBOL_MAPPING"))
    )
    assert read_deployment_universe(
        plan.out, expected_fingerprint=plan.fingerprint("DEPLOYMENT_UNIVERSE")
    ).members == (("COMPANY", 1), ("COMPANY", 2), ("COMPANY", 6))
    assert read_deployment_capability(
        plan.out, expected_fingerprint=plan.fingerprint("DEPLOYMENT_CAPABILITY")
    ).supported
    assert read_strategy_authorization(
        plan.out, expected_fingerprint=plan.fingerprint("STRATEGY_AUTHORIZATION")
    )
    assert read_account_identity(
        plan.out, expected_fingerprint=plan.fingerprint("ACCOUNT_IDENTITY")
    )


def test_the_manifest_names_the_target_binding_the_commit_and_the_read_times(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    plan = run_plan(staging)
    manifest = plan.manifest

    assert manifest["target_binding"]["fingerprint"] == paper_runtime.binding.fingerprint()
    assert manifest["code_commit"] == "3e254a2"
    assert manifest["approved"] is False
    assert manifest["evidence"]["account"]["read_at"]
    assert manifest["evidence"]["assets"]["read_at"]
    assert manifest["evidence"]["identities"] == {
        "source": SOURCE_UNIVERSE,
        "as_of": "2026-08-26",
        "count": 6,
    }
    for row in manifest["files"]:
        assert row["sha256"] == hashlib.sha256((plan.out / row["path"]).read_bytes()).hexdigest()


def test_an_unchanged_venue_reproduces_the_reviewed_mapping(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    plan = run_plan(staging)

    evidence = json.loads((plan.out / "evidence/instrument_mapping.json").read_text("utf-8"))
    reviewed = json.loads((staging["reviewed"] / REVIEWED_INSTRUMENT_MAPPING).read_text("utf-8"))
    assert evidence["mapping_fingerprint"] == reviewed["mapping_fingerprint"]
    assert "### Removed: routable before, not routable now (0)" in plan.review


# --------------------------------------------------------------------------- #
# AC2, AC3 — the runtime root untouched, nothing mutated at the venue
# --------------------------------------------------------------------------- #


def test_the_runtime_root_is_byte_identical_after_the_plan(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    before = tree_digest(paper_runtime.root)

    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    assert tree_digest(paper_runtime.root) == before


def test_the_plan_makes_only_two_reads_and_no_mutation(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    plan = run_plan(staging)

    assert [(row["method"], row["path"]) for row in plan.venue.calls] == [
        ("GET", "/v2/account"),
        ("GET", "/v2/assets"),
    ]


def test_the_plans_transport_refuses_a_mutation(paper_runtime: Any) -> None:
    # The command builds its run with no request audit. Without one the
    # certified transport refuses every mutating request before it is sent.
    from stock_screener.execution import ExecutionError
    from stock_screener.execution.external import AlpacaPaperPreflightRun, RequestMethod

    venue = ScriptedVenue()
    settings: Any = FakeSettings()
    run = AlpacaPaperPreflightRun.from_settings(
        settings, store_root=paper_runtime.root / "submissions", client=venue.client()
    )
    try:
        with pytest.raises(ExecutionError) as refused:
            run.transport.request(
                RequestMethod.POST, "/v2/orders", json_body={"client_order_id": "x"}
            )
    finally:
        run.close()
    assert refused.value.code == "EXTERNAL_REQUEST_AUDIT_FAILED"
    assert venue.calls == []


# --------------------------------------------------------------------------- #
# AC4 — a symbol the venue stopped returning (the CCO case)
# --------------------------------------------------------------------------- #


def test_a_symbol_the_venue_stopped_returning_is_shown_as_removed(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["venue"].assets = [row for row in REVIEWED_ASSETS if row["symbol"] != "FFF"]

    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    assert "### Removed: routable before, not routable now (1)" in plan.review
    assert "- COMPANY:6 (FFF): MEMBER → UNMAPPED" in plan.review


def test_a_symbol_the_venue_stopped_returning_moves_both_fingerprints(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["venue"].assets = [row for row in REVIEWED_ASSETS if row["symbol"] != "FFF"]
    reviewed_mapping = json.loads(
        (staging["reviewed"] / REVIEWED_INSTRUMENT_MAPPING).read_text("utf-8")
    )
    reviewed_universe = json.loads(
        (staging["reviewed"] / REVIEWED_DEPLOYMENT_UNIVERSE).read_text("utf-8")
    )

    plan = run_plan(staging)

    evidence = json.loads((plan.out / "evidence/instrument_mapping.json").read_text("utf-8"))
    assert evidence["mapping_fingerprint"] != reviewed_mapping["mapping_fingerprint"]
    assert plan.fingerprint("DEPLOYMENT_UNIVERSE") != reviewed_universe["universe_fingerprint"]
    assert "| instrument mapping |" in plan.review
    assert "NO |" in plan.review


# --------------------------------------------------------------------------- #
# AC5 — a reviewed policy or grant that does not match is refused
# --------------------------------------------------------------------------- #


def _tamper(path: Path, edit: Any) -> None:
    """Rewrite one reviewed artefact."""
    body = json.loads(path.read_text(encoding="utf-8"))
    edit(body)
    path.write_text(json.dumps(body), encoding="utf-8")


def test_a_reviewed_risk_policy_with_an_edited_limit_is_refused(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    _tamper(
        staging["reviewed"] / REVIEWED_RISK_POLICY,
        lambda body: body["limits"].update({"max_position_weight": 0.5}),
    )

    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH" in plan.output
    assert not plan.out.exists()


def test_a_reviewed_risk_policy_not_the_approved_one_is_refused(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    # Re-fingerprinted to match its own content, so only the comparison with
    # the policy this build approves can catch it.
    from stock_screener.paper_runtime.deployment import PaperRiskPolicy

    def edit(body: dict[str, Any]) -> None:
        body["limits"]["max_position_weight"] = 0.5
        body["policy_fingerprint"] = PaperRiskPolicy(
            policy_id=body["policy_id"],
            policy_version=body["policy_version"],
            environment=body["environment"],
            engine_version=body["engine_version"],
            limits=body["limits"],
            authorized_for_paper=body["authorized_for_paper"],
            authorized_for_live=body["authorized_for_live"],
            unrepresentable=tuple(body["unrepresentable"]),
            contract_version=body["version"],
        ).fingerprint()

    _tamper(staging["reviewed"] / REVIEWED_RISK_POLICY, edit)

    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH" in plan.output
    assert not plan.out.exists()


def test_a_reviewed_strategy_authorization_that_was_edited_is_refused(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    _tamper(
        staging["reviewed"] / REVIEWED_STRATEGY_AUTHORIZATION,
        lambda body: body.update({"environment": "EXTERNAL_PAPER_WIDENED"}),
    )

    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_REVIEWED_ARTEFACT_MISMATCH" in plan.output
    assert not plan.out.exists()


def test_a_grant_for_another_universe_is_flagged_in_the_review(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    # The repository's grant names the real reviewed universe, not this one.
    plan = run_plan(staging)

    assert "**It does not cover the staged universe.**" in plan.review


# --------------------------------------------------------------------------- #
# AC6 — an occupied --out, an un-bootstrapped runtime, --out inside the root
# --------------------------------------------------------------------------- #


def test_a_non_empty_out_is_refused_without_overwrite(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["out"].mkdir()
    (staging["out"] / "notes.txt").write_text("an earlier review", encoding="utf-8")

    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGING_REFUSED" in plan.output
    assert plan.venue.calls == []
    assert sorted(path.name for path in staging["out"].iterdir()) == ["notes.txt"]


def test_a_non_empty_out_is_written_with_overwrite(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["out"].mkdir()
    (staging["out"] / "notes.txt").write_text("an earlier review", encoding="utf-8")

    plan = run_plan(staging, "--overwrite")

    assert plan.exit_code == 0, plan.output
    assert (plan.out / "MANIFEST.json").exists()


def test_an_unbootstrapped_runtime_is_refused_readably(staging: dict[str, Any]) -> None:
    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert isinstance(plan.exception, SystemExit)
    assert "STOPPED: RUNTIME_NOT_BOUND: no paper runtime is bootstrapped" in plan.output
    assert plan.venue.calls == []


def test_an_out_inside_the_operations_root_is_refused(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    before = tree_digest(paper_runtime.root)

    plan = run_plan(staging, out=paper_runtime.root / "staging")

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_STAGING_REFUSED" in plan.output
    assert tree_digest(paper_runtime.root) == before


def test_the_review_says_a_pre_identity_binding_is_not_compared(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    # The fixture's binding is V1: it records only a digest that covers
    # capabilities, which differs for the right account under other ones.
    plan = run_plan(staging)

    assert "This runtime's binding predates account identity" in plan.review


def test_no_run_path_module_imports_the_staging_command() -> None:
    # Staging derives a candidate universe from the venue; a run must only
    # ever read the frozen one. So nothing a run executes may reach it.
    import ast

    runtime = Path(__file__).resolve().parents[2] / "src" / "stock_screener" / "paper_runtime"
    importers = []
    for path in sorted(runtime.glob("*.py")):
        # The install (P1-T4) and the grant (P1-T11) read the staging layout's
        # names to verify a staging directory. Each is an operator command, not
        # a run path, and each one's own guard pins that no run path imports it.
        if path.name in {
            "deployment_plan.py",
            "deployment_install.py",
            "deployment_grant.py",
            "__init__.py",
        }:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("deployment_plan"):
                importers.append(path.name)

    assert importers == []


# --------------------------------------------------------------------------- #
# P2-T10 — a venue symbol listed more than once
# --------------------------------------------------------------------------- #

#: A reused ticker's old asset: inactive, not tradable, on the same exchange. Its
#: id sorts below the active row's `asset-aaa`, so keeping the lowest id would
#: keep this row: only the active rule keeps the other one.
RETIRED_AAA = asset("AAA", id="asset-aa0-retired", status="inactive", tradable=False)


def _with(*extra: dict[str, Any], first: bool = False) -> list[dict[str, Any]]:
    """The reviewed venue with extra rows, after it or before it."""
    return [*extra, *REVIEWED_ASSETS] if first else [*REVIEWED_ASSETS, *extra]


def _resolved(plan: Plan) -> dict[str, Any]:
    body: dict[str, Any] = plan.manifest["evidence"]["assets"]["repeated_symbols"]
    return body


def _evidence(plan: Plan) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(
        (plan.out / "evidence/instrument_mapping.json").read_text("utf-8")
    )
    return body


def test_a_venue_listing_every_symbol_once_records_no_repeats(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    assert _resolved(plan) == {"count": 0, "resolved": []}
    assert "- Repeated symbols: none; the venue listed every symbol once." in plan.review


@pytest.mark.parametrize("first", [False, True], ids=["retired-last", "retired-first"])
def test_a_symbol_listed_inactive_and_active_maps_to_the_active_row(
    paper_runtime: Any, staging: dict[str, Any], first: bool
) -> None:
    staging["venue"].assets = _with(RETIRED_AAA, first=first)

    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    record = next(row for row in _evidence(plan)["records"] if row["identity_id"] == 1)
    assert (record["provider_asset_id"], record["routability"]) == ("asset-aaa", "ROUTABLE")


def test_the_mapping_from_a_resolved_symbol_equals_the_mapping_from_its_active_row_alone(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    alone = run_plan(staging, out=staging["out"].parent / "active-row-alone")
    staging["venue"].assets = _with(RETIRED_AAA)

    resolved = run_plan(staging)

    assert resolved.exit_code == 0, resolved.output
    assert _evidence(resolved)["mapping_fingerprint"] == _evidence(alone)["mapping_fingerprint"]
    assert resolved.fingerprint("SYMBOL_MAPPING") == alone.fingerprint("SYMBOL_MAPPING")
    # The universe fingerprint digests the read time, so its members are compared.
    assert (
        read_deployment_universe(resolved.out).members
        == read_deployment_universe(alone.out).members
    )


@pytest.mark.parametrize("first", [False, True], ids=["low-id-last", "low-id-first"])
def test_a_symbol_with_no_active_row_keeps_the_lowest_asset_id_in_either_order(
    paper_runtime: Any, staging: dict[str, Any], first: bool
) -> None:
    low = asset("DDD", id="asset-ddd-a", status="inactive", tradable=False)
    high = asset("DDD", id="asset-ddd-b", status="inactive", tradable=False)
    others = [row for row in REVIEWED_ASSETS if row["symbol"] != "DDD"]
    staging["venue"].assets = [low, *others, high] if first else [high, *others, low]

    plan = run_plan(staging)

    assert plan.exit_code == 0, plan.output
    assert _resolved(plan)["resolved"] == [
        {
            "symbol": "DDD",
            "kept": "asset-ddd-a",
            "kept_status": "inactive",
            "set_aside": ["asset-ddd-b"],
        }
    ]
    record = next(row for row in _evidence(plan)["records"] if row["identity_id"] == 4)
    assert (record["provider_asset_id"], record["routability"]) == ("asset-ddd-a", "INACTIVE")


def test_a_symbol_with_two_active_rows_is_refused_naming_it(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["venue"].assets = _with(asset("BBB", id="asset-bbb-2"), RETIRED_AAA)

    plan = run_plan(staging)

    assert plan.exit_code == 1
    assert "STOPPED: DEPLOYMENT_VENUE_UNREADABLE: the venue lists ['BBB'] with more" in plan.output
    assert not plan.out.exists()


def test_the_manifest_records_each_resolved_symbol_with_the_ids_kept_and_set_aside(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    retired_zzz = asset("ZZZ", id="asset-zzz-0", status="inactive", tradable=False)
    staging["venue"].assets = _with(retired_zzz, RETIRED_AAA)

    plan = run_plan(staging)

    assert _resolved(plan) == {
        "count": 2,
        "resolved": [
            {
                "symbol": "AAA",
                "kept": "asset-aaa",
                "kept_status": "active",
                "set_aside": ["asset-aa0-retired"],
            },
            {
                "symbol": "ZZZ",
                "kept": "asset-zzz",
                "kept_status": "active",
                "set_aside": ["asset-zzz-0"],
            },
        ],
    }


def test_the_review_shows_how_many_symbols_were_resolved_and_the_first_of_them(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    staging["venue"].assets = _with(RETIRED_AAA)

    plan = run_plan(staging)

    assert "- Repeated symbols: 1, each resolved to its one active asset" in plan.review
    assert ": AAA. Every resolution is listed under" in plan.review


def test_the_instrument_list_fingerprint_covers_the_rows_set_aside(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    alone = run_plan(staging, out=staging["out"].parent / "active-row-alone")
    staging["venue"].assets = _with(RETIRED_AAA)
    resolved = run_plan(staging, out=staging["out"].parent / "resolved")
    staging["venue"].assets = _with({**RETIRED_AAA, "exchange": "NYSE"})

    edited = run_plan(staging)

    fingerprints = {
        plan.manifest["evidence"]["assets"]["fingerprint"] for plan in (alone, resolved, edited)
    }
    assert len(fingerprints) == 3


def test_resolving_a_repeat_still_makes_only_two_reads(
    paper_runtime: Any, staging: dict[str, Any]
) -> None:
    before = tree_digest(paper_runtime.root)
    staging["venue"].assets = _with(RETIRED_AAA)

    plan = run_plan(staging)

    assert [(row["method"], row["path"]) for row in plan.venue.calls] == [
        ("GET", "/v2/account"),
        ("GET", "/v2/assets"),
    ]
    assert tree_digest(paper_runtime.root) == before
