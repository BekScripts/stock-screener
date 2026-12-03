"""The concrete `OperationsEnvironment` for the certified Alpaca paper path.

P2.3 defined `OperationsEnvironment` as an injected protocol so the coordinator
could gate a system it did not know the shape of. This is the implementation it
was waiting for, and it orchestrates — it decides nothing.

Every authority it touches already exists and is already certified:

    S1.0 strategy          -> what exposure is wanted
    portfolio construction -> how those wants combine
    risk engine V1.2       -> what exposure is permitted
    execution engine V1.2  -> what orders achieve it
    Alpaca paper adapter   -> the only thing that talks to a venue
    accounting V2          -> what the fills did to the book
    reconciliation         -> whether the three records agree

This module calls them in that order and reimplements none of them. It holds no
ranking rule, no sizing rule, no order constructor and no fill logic. The one
thing it adds is the part that is genuinely operational: knowing which of those
authorities to involve for *this* slot's purpose, and refusing when the runtime
it was handed does not match the records on disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from .errors import Code, RuntimeBindingError
from .settlement import OutstandingOrder, SettlementBand, outstanding_orders, settlement_bands

if TYPE_CHECKING:
    from pathlib import Path

    from stock_screener.paper_operations import OperationalInput

    from .binding import PaperOperationsRuntimeBinding

__all__ = [
    "RUNTIME_ENVIRONMENT_VERSION",
    "AlphaTraderPaperOperationsEnvironment",
]

#: The environment contract.
RUNTIME_ENVIRONMENT_VERSION = "ALPHATRADER_PAPER_OPERATIONS_ENVIRONMENT_V1"


@dataclass
class AlphaTraderPaperOperationsEnvironment:
    """Everything a run needs to be gated, read from one explicit binding.

    Attributes:
        root: The operations root this runtime owns.
        mapping: The authored venue symbol mapping, for translating a venue
            symbol back to the durable identity the book is keyed on.
        binding: The runtime binding. Authoritative for which account, which
            strategy, which ledger lineage and which journal lineage.
        adapter: The certified `AlpacaPaperAdapter`. The only object here that
            reaches a network, and it cannot be constructed against a live host.
        freshness_policies: The freshness bound for each required input, by
            name. Supplied rather than invented: a default freshness window is
            the one nobody meant.
        score_as_of: Which stored cross-section the strategy should read. The
            caller resolves it, because "the latest admissible one" is an
            operational judgement and not a property of the environment.
        slot: The slot this run is for. A `STRATEGY_DECISION` slot declares
            its session's score cross-section as a required input; the other
            purposes declare none.
        bundle_for: Reads the stored cross-section for a session — the same
            reader the strategy is handed, so the input the gate checks is the
            input the decision would read.
        settlement: Settles orders already at the venue into the book — the
            runtime's submission authority, whose `settle` owns the adapter,
            the fee declaration and the journals. `None` settles nothing.
    """

    root: Path
    binding: PaperOperationsRuntimeBinding
    adapter: Any = None
    mapping: Any = None
    freshness_policies: dict[str, int] = field(default_factory=dict)
    score_as_of: str = ""
    slot: Any = None
    bundle_for: Any = None
    settlement: Any = None
    _account: Any = field(default=None, init=False, repr=False)
    _settlement_refusal: str = field(default="", init=False, repr=False)

    @property
    def version(self) -> str:
        """This environment's contract version."""
        return RUNTIME_ENVIRONMENT_VERSION

    # -- the OperationsEnvironment protocol -------------------------------

    def verify_local_integrity(self) -> dict[str, Any]:
        """Verify this runtime's own execution journal and accounting ledger.

        Both are opened at the *bound* generation, not at whatever the directory
        happens to hold. That is the check that stops a run from verifying the
        canary's book and reporting it healthy — those records are valid and
        belong to something else.

        Returns:
            What the coordinator's health gate expects: whether each verified,
            and a sanitised detail when one did not.
        """
        result: dict[str, Any] = {
            "execution_journal_verified": False,
            "accounting_ledger_verified": False,
            "execution_detail": "",
            "accounting_detail": "",
        }
        try:
            execution = self._execution_store()
            journal = execution.load_journal().verify()
            result["execution_journal_verified"] = bool(journal.get("verified", False))
            if not journal.get("verified", False):
                result["execution_detail"] = str(journal.get("failure", "chain not verified"))
        except Exception as exc:
            result["execution_detail"] = f"{type(exc).__name__}: execution journal did not verify"
        try:
            portfolio = self._portfolio_store()
            store = portfolio.verify()
            result["accounting_ledger_verified"] = bool(store.get("verified", False))
            if not store.get("verified", False):
                result["accounting_detail"] = str(
                    store.get("truncation_detected", "ledger not verified")
                )
        except Exception as exc:
            result["accounting_detail"] = f"{type(exc).__name__}: accounting ledger did not verify"
        return result

    def prove_paper_environment(self) -> dict[str, Any]:
        """Prove the venue is the bound paper account.

        **Identity only.** What is compared is provider, environment and the
        account fingerprint — never the capabilities declared beside them. A
        runtime binding that records an `account_identity_fingerprint` is proven
        against that; one that does not is proven exactly as it always was,
        against the whole binding digest, so a V1, V2 or V3 root keeps its
        historical semantics unchanged.

        The distinction is the whole point of P2.3.1J. A deployment that proves
        fractional support for its own universe legitimately widens the
        adapter's capability, which moves the full binding digest — and under
        the old comparison that read as *"the venue answered for an account this
        runtime is not bound to"* about the correct account. Identity and
        execution capability are different authorities; only the first belongs
        in this check.

        Returns:
            Whether it is proven, the fingerprint the venue answered for, which
            authority was compared, and a sanitised detail.

        Raises:
            Exception: Whatever the transport raises when the venue cannot be
                reached. Deliberately not caught here: the coordinator's health
                gate distinguishes "unreachable" from "reachable and wrong", and
                collapsing them would let an outage read as a mismatch.
        """
        if self.adapter is None:
            raise RuntimeBindingError(
                Code.RUNTIME_BINDING_INVALID,
                "this environment has no broker adapter, so the paper venue cannot be "
                "proven. An unproven venue is never assumed to be the right one",
            )
        from stock_screener.execution.external import account_identity_of

        evidence = self.adapter.account_evidence()
        account = evidence.value
        self._account = account
        # The venue's own account id was already checked against the bound one
        # by the adapter when it read the account — `require_account` inside
        # `account_evidence()`. Not repeated here: a second copy of that check
        # is a second thing to keep in step with the first.
        expected_identity = str(getattr(self.binding, "account_identity_fingerprint", "") or "")
        if expected_identity:
            answered = account_identity_of(self.adapter.binding).fingerprint()
            authority = "EXTERNAL_BROKER_ACCOUNT_IDENTITY_V1"
        else:
            # A binding from before identity was separated. Compared exactly as
            # it was, because reinterpreting a recorded fingerprint to mean
            # something narrower would make old evidence say something it never
            # said.
            answered = self.adapter.binding.binding_fingerprint()
            expected_identity = self.binding.account_binding_fingerprint
            authority = "ACCOUNT_BINDING_DIGEST_LEGACY"
        proven = answered == expected_identity
        return {
            "proven": proven,
            # The account binding this runtime is *bound to*, which is what an
            # operating grant was issued against and what a run id is derived
            # from. Deliberately not the digest the comparison used: overloading
            # this key with an identity digest would make every arming grant
            # stop matching the moment identity got its own authority, which is
            # the same conflation one layer further out.
            "account_binding_fingerprint": self.binding.account_binding_fingerprint,
            "account_identity_fingerprint": answered,
            "account_identity_expected": expected_identity,
            "account_identity_authority": authority,
            "detail": (
                "" if proven else "the venue answered for an account this runtime is not bound to"
            ),
            "status": getattr(account, "status", ""),
            "trading_blocked": bool(getattr(account, "trading_blocked", False)),
        }

    def settle_outstanding_fills(
        self, *, run_id: str, now: str, journal: Any = None, clock: Any = None
    ) -> dict[str, Any]:
        """Settle orders an earlier run left at the venue, before anything is judged.

        Called by the coordinator at the start of every run, so a batch that
        settled after the run that sent it reaches the book before this run's
        reconciliation compares the book with the venue. Booking what the venue
        already filled is not a broker mutation, so it happens in every mode.

        A refusal is held rather than raised: the reconciliation then reports
        it as a blocking reason, so the run is blocked by name and the book is
        left exactly as it was.

        Args:
            run_id: The run.
            now: The operational instant.
            journal: The operations journal, for the fill records.
            clock: The operational clock.

        Returns:
            The settlement outcome, or the refusal.
        """
        self._settlement_refusal = ""
        if self.settlement is None:
            return {"settled": None, "detail": "no settlement authority is composed"}
        if not self._outstanding_orders():
            return {"settled": True, "detail": "no order awaits settlement"}
        # The gates have not run yet, so the venue is proven here before
        # anything it says reaches the book. An unproven or unreachable venue
        # settles nothing and is left for the health gate to report.
        try:
            proven = bool(self.prove_paper_environment().get("proven", False))
        except Exception:
            proven = False
        if not proven:
            return {"settled": None, "detail": "the paper venue is not proven; nothing settled"}
        for attribute, value in (("journal", journal), ("clock", clock)):
            if value is not None and getattr(self.settlement, attribute, None) is None:
                setattr(self.settlement, attribute, value)
        try:
            outcome = self.settlement.settle(binding=self.binding, run_id=run_id, now=now)
            if outcome.settled:
                self._complete_settled_decisions(now=now)
        except RuntimeBindingError as exc:
            self._settlement_refusal = str(exc)
            return {"settled": False, "refusal": self._settlement_refusal}
        except Exception as exc:
            # Fail closed through the reconciliation rather than crash the run:
            # a settlement that could not run leaves the book short of the venue,
            # and that has to block rather than read as agreement.
            self._settlement_refusal = f"{type(exc).__name__}: settlement did not complete"
            return {"settled": False, "refusal": self._settlement_refusal}
        result: dict[str, Any] = outcome.as_json()
        return result

    def _complete_settled_decisions(self, *, now: str) -> None:
        """Mark a decision complete once every order of its batch has settled.

        `EXECUTION_SUBMITTED` exists for exactly this: the orders reached the
        venue and the book was still owed their fills. Called only when no
        order is outstanding, so nothing of any batch is still owed.
        """
        from .decisions import DecisionStatus, StrategyDecisionStore

        store = StrategyDecisionStore(self.root)
        for record in store.all():
            if record.status.awaits_settlement:
                store.update(
                    record.advanced(
                        DecisionStatus.EXECUTION_COMPLETED,
                        at=now,
                        why="every order of its batch settled into the book",
                    )
                )

    def reconcile(self) -> dict[str, Any]:
        """Reconcile the three records for this runtime's epoch.

        Only activity from the bootstrap epoch onward is this runtime's. Orders
        and fills that predate it — the P2.2E canary's among them — are
        historical evidence at the venue and are not runtime activity. Counting
        them would report a break on the runtime's first day for something that
        happened before the book existed.

        Positions are matched by security, not by ticker. The book is keyed by
        durable identity, so each venue symbol is resolved to an identity
        through the bound symbol mapping and compared with the book's holding
        under that key, exactly, by `position_breaks` — the same comparison
        `reconcile_external` uses. Each kind of position break is counted on its
        own, and every one blocks — except a difference an outstanding order
        explains. While the runtime's orders have not settled into the book,
        the venue may lead it on their securities by up to their quantity, and
        that is reported as pending against those orders rather than as a
        break. Once they settle, any remaining difference is a break.

        The journal is the third record. Every order the execution journal
        holds is compared with the venue's answer for it by the reviewed order
        comparison (`journal_comparison.compare_journal`): a blocking finding,
        or a journal that cannot be trusted, blocks; an unsettled order's
        difference is pending, as it is for positions. Cash is not compared.

        Returns:
            The three-way verdict, whether the run may execute, and the counts
            the coordinator's gates read.

        Raises:
            Exception: Whatever the transport raises when the venue cannot be
                reached. Not caught, for the reason `prove_paper_environment`
                gives.
        """
        if self.adapter is None:
            raise RuntimeBindingError(
                Code.RUNTIME_BINDING_INVALID,
                "this environment has no broker adapter, so nothing can be reconciled",
            )
        positions = self.adapter.positions_evidence().value
        working = self.adapter.open_orders_evidence().value
        epoch = self.binding.bootstrap_epoch
        owned = self._owned_client_ids()
        ours = [order for order in working if self._is_runtime_order(order, owned)]
        foreign = [order for order in working if not self._is_runtime_order(order, owned)]
        state, book_error = self._accounting_state()
        outstanding = self._outstanding_orders()
        comparison = self._compare_positions(
            state,
            tuple(positions),
            book_error=book_error,
            bands=settlement_bands(outstanding),
        )
        blocking_reasons = list(comparison["blocking_reasons"])
        if self._settlement_refusal:
            blocking_reasons.append(
                f"fill settlement refused: {self._settlement_refusal}. The book is "
                "unchanged and the positions are not reconciled"
            )
        # The third record: what this runtime sent and had filled, from its
        # execution journal, against what the venue says about each order.
        journal = self._compare_journal()
        blocking_reasons.extend(
            f"journal comparison: {reason}" for reason in journal.blocking_reasons
        )
        breaks = (
            len(foreign)
            + comparison["unexplained_remote_positions"]
            + comparison["position_quantity_mismatches"]
            + comparison["missing_remote_positions"]
        )

        # Derived, not asserted. An intent is written before the request and a
        # resolution only once the venue's answer settles it, so an intent with
        # no resolution *is* an unresolved remote state. This was a hardcoded
        # `False` while the evidence sat on disk unread.
        unresolved = self._unresolved_submissions()
        clean = breaks == 0 and not unresolved and not blocking_reasons and journal.may_execute
        verdict = (
            "BREAKS_BLOCKING"
            if not clean
            else "PENDING_SETTLEMENT"
            if outstanding
            else "RECONCILED"
        )
        return {
            "verdict": verdict,
            # Never executable with a submission whose fate is unknown: a clean
            # verdict there is exactly what would let the next run submit over
            # an order the venue may already hold.
            "may_execute": clean,
            "remote_state_unknown": bool(unresolved),
            "unresolved_submissions": list(unresolved),
            "unexpected_remote_orders": len(foreign),
            "unexplained_remote_positions": comparison["unexplained_remote_positions"],
            "position_quantity_mismatches": comparison["position_quantity_mismatches"],
            "missing_remote_positions": comparison["missing_remote_positions"],
            "positions_compared": comparison["positions_compared"],
            "position_comparison": comparison["position_comparison"],
            "position_breaks": comparison["position_breaks"],
            "blocking_reasons": blocking_reasons,
            "pending_settlement_orders": sorted(row.order_id for row in outstanding),
            "positions_pending_settlement": comparison["positions_pending_settlement"],
            "pending_position_findings": comparison["pending_position_findings"],
            "runtime_open_orders": len(ours),
            **journal.report(),
            "bootstrap_epoch": epoch,
            "epoch_note": (
                "activity before the bootstrap epoch is historical evidence at the "
                "venue and is not runtime activity"
            ),
        }

    def persist_reconciliation(self, *, result: dict[str, Any], run_id: str, now: str) -> None:
        """Keep the reconciliation report itself, beside the journal entry.

        `PortfolioStore.write_reconciliation` has existed since P1 with no
        caller, which is why no soak gate could read a reconciliation result.
        The journal entry records the verdict and links it to the run; this
        keeps the report, including the breaks — a store that only kept clean
        reconciliations would show an unblemished record of exactly what it
        failed to record.

        Args:
            result: What `reconcile` returned.
            run_id: The run it belongs to.
            now: The operational instant.
        """
        from stock_screener.paper_operations import atomic_write_verified

        from .binding import RUNTIME_DIRECTORY

        atomic_write_verified(
            self.root / RUNTIME_DIRECTORY / "reconciliations" / f"{run_id}.json",
            {
                "version": "OPERATIONAL_RECONCILIATION_RECORD_V1",
                "run_id": run_id,
                "evaluated_at": now,
                "runtime_binding_fingerprint": self.binding.fingerprint(),
                "account_binding_fingerprint": self.binding.account_binding_fingerprint,
                "accounting_generation": self.binding.accounting_generation,
                "execution_journal_generation": self.binding.execution_journal_generation,
                "accounting_head": self.accounting_state_fingerprint(),
                "bootstrap_epoch": self.binding.bootstrap_epoch,
                # Nested, not splatted. Flattening the provider-derived result
                # into this record would let a future reconcile key — `run_id`,
                # `version` — silently overwrite the record's own provenance,
                # and the overwritten field is exactly the one a reader would
                # trust to say which run this belonged to.
                "result": {str(key): value for key, value in result.items()},
            },
        )

    def required_inputs(self) -> tuple[OperationalInput, ...]:
        """The inputs this run depends on, with their real freshness state.

        No input is fabricated to satisfy the coordinator. The score
        cross-section's own `as_of` and its digest are reported as they are, so
        a stale or missing cross-section blocks rather than passing a check it
        did not meet.

        A decision slot declares the score cross-section for its own session,
        read through the strategy's reader and fresh only for that session. The
        other purposes declare nothing, and the coordinator says so rather than
        passing silently.

        Returns:
            The operational inputs.
        """
        from stock_screener.paper_operations import FreshnessPolicy, OperationalInput
        from stock_screener.paper_operations.strategy_schedule import RunPurpose

        if getattr(self.slot, "purpose", None) is RunPurpose.STRATEGY_DECISION:
            return (self._decision_cross_section(),)
        if not self.score_as_of:
            return ()
        return (
            OperationalInput(
                name="compounder_score_cross_section",
                as_of=self.score_as_of,
                source_fingerprint=self.binding.strategy_fingerprint,
                policy=FreshnessPolicy(
                    name="compounder_score_cross_section",
                    max_age_seconds=self.freshness_policies.get(
                        "compounder_score_cross_section", 0
                    ),
                ),
            ),
        )

    def _decision_cross_section(self) -> OperationalInput:
        """The score cross-section a decision slot depends on, as stored.

        Read through `bundle_for`, the same reader the strategy is handed, and
        digested with the bundle's own fingerprint, so what the gate checked is
        what the decision would read. Nothing here is defaulted: a reader that
        is absent, refuses or returns no rows yields an input with no source,
        which `REQUIRED_INPUTS_PRESENT` blocks on. The input says which, because
        each needs a different repair: no reader is a composition fault, an
        unreadable store needs its database fixed, and a session with no
        snapshot needs its daily pass run.

        Returns:
            The input. `as_of` is the session the stored rows describe — every
            date they carry, joined, when they disagree — and its freshness
            rule is that it equals this slot's session. No seconds window is
            involved.
        """
        from stock_screener.paper_operations import OperationalInput, SessionFreshnessPolicy
        from stock_screener.strategies import Code as StrategyCode
        from stock_screener.strategies import StrategyError

        name = "compounder_score_cross_section"
        session = str(getattr(self.slot, "session", ""))
        policy = SessionFreshnessPolicy(name=name, session=session)
        no_snapshot = (
            f"the score store holds no snapshot for session {session}; run the daily "
            "pass for that session, then rerun"
        )
        if self.bundle_for is None:
            return OperationalInput(
                name=name,
                as_of="",
                source_fingerprint="",
                policy=policy,
                missing_reason=(
                    "no score reader was composed for this run, so the stored "
                    "cross-section was never read; the composition is at fault, not "
                    "the data"
                ),
            )
        try:
            bundle = self.bundle_for(session)
        except StrategyError as exc:
            if exc.code != StrategyCode.STRATEGY_INPUT_INCOMPLETE:
                return OperationalInput(
                    name=name,
                    as_of="",
                    source_fingerprint="",
                    policy=policy,
                    missing_reason=(
                        f"the score store could not be read as a cross-section "
                        f"[{exc.code}]; the stored data is not usable as it stands"
                    ),
                )
            bundle = None
        except Exception as exc:
            # The exception's type, never its message: a database error can
            # carry a connection string.
            return OperationalInput(
                name=name,
                as_of="",
                source_fingerprint="",
                policy=policy,
                missing_reason=(
                    f"the score store could not be read ({type(exc).__name__}); repair "
                    "access to the database, then rerun"
                ),
            )
        if bundle is None or not bundle.records:
            return OperationalInput(
                name=name,
                as_of="",
                source_fingerprint="",
                policy=policy,
                missing_reason=no_snapshot,
            )
        dates = {str(bundle.as_of)} | {str(row.score_date) for row in bundle.records}
        return OperationalInput(
            name=name,
            as_of=",".join(sorted(dates)),
            source_fingerprint=str(bundle.fingerprint()),
            policy=policy,
        )

    def accounting_state_fingerprint(self) -> str:
        """This runtime's accounting state digest, at the bound generation.

        Returns:
            The digest, or `""` when the ledger could not be read — which the
            coordinator treats as a missing input rather than as an empty book.
        """
        try:
            return str(self._portfolio_store().load_ledger().verify().get("head_hash", ""))
        except Exception:
            return ""

    # -- helpers ----------------------------------------------------------

    def require_generations(self) -> None:
        """Refuse unless the records on disk are the bound lineages.

        Raises:
            RuntimeBindingError: `RUNTIME_GENERATION_MISMATCH`.
        """
        # The stores refuse a mismatched lineage themselves, and earlier than
        # this comparison would — opening one at the wrong generation raises
        # before `verify` returns. That refusal is correct and is translated
        # here rather than leaked, so an operator sees one code for "the records
        # on disk are not the ones this runtime is bound to" however it was
        # detected.
        try:
            accounting = str(self._portfolio_store().verify().get("generation", ""))
            execution = self._execution_store().generation
        except Exception as exc:
            raise RuntimeBindingError(
                Code.RUNTIME_GENERATION_MISMATCH,
                f"{type(exc).__name__}: the records on disk are not this runtime's "
                f"bound lineage ({self.binding.accounting_generation!r} / "
                f"{self.binding.execution_journal_generation!r}). The run is refused "
                "rather than proceeding against whichever book it found",
            ) from exc
        self.binding.require_matches(
            accounting_generation=accounting,
            execution_journal_generation=execution,
        )

    def _portfolio_store(self) -> Any:
        """Open this runtime's accounting store at its bound generation."""
        from stock_screener.portfolio_accounting import PortfolioStore

        from .binding import RUNTIME_DIRECTORY

        return PortfolioStore(
            self.root / RUNTIME_DIRECTORY / "portfolio",
            accounting_version=self.binding.accounting_engine_version,
            generation=self.binding.accounting_generation,
        )

    def _execution_store(self) -> Any:
        """Open this runtime's execution store at its bound generation."""
        from stock_screener.execution import ExecutionStore

        from .binding import RUNTIME_DIRECTORY

        return ExecutionStore(
            self.root / RUNTIME_DIRECTORY / "execution",
            generation=self.binding.execution_journal_generation,
        )

    def _unresolved_submissions(self) -> tuple[str, ...]:
        """Client order ids whose fate the submission log never settled.

        The log has recorded this since P2.2 — an intent before the request, a
        resolution only once the answer settles it — and nothing read it, which
        is why the operational reconciliation reported `remote_state_unknown`
        as a literal `False`.

        Returns:
            The ids, sorted. An unreadable log reports none rather than
            claiming cleanliness: the integrity check is what reports a log
            that cannot be opened, and inventing unknowns here would block
            every run on a missing directory.
        """
        from stock_screener.execution.external import SubmissionIntentLog

        try:
            return tuple(SubmissionIntentLog(self.root / "submissions").unresolved_intents())
        except Exception:
            return ()

    def _compare_journal(self) -> Any:
        """Compare this runtime's execution journal with the venue, order by order.

        Returns:
            The `JournalComparison`. A journal or intent log that cannot be
            opened at all is a blocking comparison, never an empty one.
        """
        from stock_screener.execution.external import SubmissionIntentLog

        from .journal_comparison import JournalComparison, compare_journal

        try:
            store = self._execution_store()
            intent_log = SubmissionIntentLog(self.root / "submissions")
        except Exception as exc:
            return JournalComparison(
                verdict="BREAKS_BLOCKING",
                blocking_reasons=(
                    f"the execution journal could not be opened at its bound generation "
                    f"({type(exc).__name__}), so the orders it holds are not compared "
                    "and are not read as none",
                ),
            )
        return compare_journal(
            store=store,
            intent_log=intent_log,
            adapter=self.adapter,
            epoch=self.binding.bootstrap_epoch,
        )

    def _outstanding_orders(self) -> tuple[OutstandingOrder, ...]:
        """The runtime's orders that have not settled into the book.

        Returns:
            The outstanding orders, or none when the execution journal cannot be
            read — which grants no tolerance, so every difference stays a break.
        """
        try:
            derived = self._execution_store().load_journal().derive()
        except Exception:
            return ()
        return outstanding_orders(derived)

    def _accounting_state(self) -> tuple[Any, str]:
        """This runtime's book, replayed from its bound ledger.

        Replayed under the bound accounting engine version, which is how a
        `PortfolioState` is produced — a ledger carries records, not a state.

        Returns:
            The `PortfolioState` and `""`; or, when the ledger cannot be loaded
            or replayed, an empty state and the exception's type name. The
            failure is returned rather than swallowed: the integrity check
            verifies only the hash chain, so a chain that verifies and a replay
            that raises would otherwise read as an empty book — and an empty
            book against an empty venue is a clean verdict nobody earned.
        """
        from stock_screener.portfolio_accounting import PortfolioState, replay

        try:
            ledger = self._portfolio_store().load_ledger()
            state = replay(ledger, accounting_version=self.binding.accounting_engine_version)
        except Exception as exc:
            return PortfolioState(), type(exc).__name__
        return state, ""

    def _compare_positions(
        self,
        state: Any,
        positions: tuple[Any, ...],
        *,
        book_error: str = "",
        bands: dict[tuple[str, int], SettlementBand] | None = None,
    ) -> dict[str, Any]:
        """Compare the book's holdings with the venue's, by security.

        Every finding of `position_breaks` is counted under exactly one kind,
        and every kind blocks:

        * `unexplained_remote_positions` — a venue position with no mapped
          identity, or whose identity the book does not hold;
        * `position_quantity_mismatches` — a security both hold in different
          quantities;
        * `missing_remote_positions` — a security the book holds and the venue
          does not.

        Args:
            state: The replayed book.
            positions: The venue's `ExternalPosition`s.
            book_error: The exception type that stopped the book being loaded
                or replayed, or `""` when it was read.
            bands: Per security, how far the venue may lead the book while
                outstanding orders settle. A finding within its band is
                pending, not a break.

        Returns:
            The counts, the findings, and any reason the comparison could not be
            made at all.
        """
        if book_error:
            # Fail closed whatever the venue holds. A book that could not be
            # read is not an empty book, and comparing against it would report
            # every match as a break and every absence as agreement.
            return {
                "unexplained_remote_positions": len(positions),
                "position_quantity_mismatches": 0,
                "missing_remote_positions": 0,
                "positions_compared": 0,
                "position_comparison": "BLOCKED_BOOK_UNREADABLE",
                "position_breaks": [],
                "blocking_reasons": [
                    f"{book_error}: the accounting book could not be loaded or replayed, "
                    "so the positions are not reconciled"
                ],
                "positions_pending_settlement": 0,
                "pending_position_findings": [],
            }
        from stock_screener.execution.external import (
            ExternalPaperAccountSnapshot,
            position_breaks,
        )

        held = dict(state.positions)
        if self.mapping is None:
            # Fail closed. Without the mapping no venue symbol can be attributed
            # to an identity, so nothing can be matched — and matching on the
            # display ticker instead is the routing error the mapping exists to
            # prevent. Only "both sides hold nothing" is checkable without it.
            reasons = (
                [
                    "no bound symbol mapping: venue positions cannot be matched to "
                    "the book's securities, so the positions are not reconciled"
                ]
                if held or positions
                else []
            )
            return {
                "unexplained_remote_positions": len(positions),
                "position_quantity_mismatches": 0,
                "missing_remote_positions": 0,
                "positions_compared": 0,
                "position_comparison": (
                    "BLOCKED_NO_SYMBOL_MAPPING" if reasons else "NOTHING_HELD_ON_EITHER_SIDE"
                ),
                "position_breaks": [],
                "blocking_reasons": reasons,
                "positions_pending_settlement": 0,
                "pending_position_findings": [],
            }

        # The snapshot only carries the positions into the reviewed comparison,
        # which reads nothing else from it; the account id is never reported.
        remote = ExternalPaperAccountSnapshot(account_id="", positions=positions)
        findings, compared = position_breaks(state, remote, self.mapping)
        venue_held: dict[tuple[str, int], Decimal] = {}
        for row in positions:
            if self.mapping.knows_symbol(row.symbol):
                key = self.mapping.identity_key_for(row.symbol)
                venue_held[key] = venue_held.get(key, Decimal(0)) + Decimal(row.quantity)
        at_venue = set(venue_held)
        labels = {f"{kind}:{identity_id}": (kind, identity_id) for kind, identity_id in held}
        bands = bands or {}
        securities = {f"{kind}:{identity_id}": (kind, identity_id) for kind, identity_id in bands}
        unexplained = mismatched = missing = 0
        breaks: list[Any] = []
        pending: list[dict[str, Any]] = []
        for finding in findings:
            security = securities.get(finding.subject)
            band = bands.get(security) if security is not None else None
            if band is not None and security is not None:
                book = held[security].quantity if security in held else Decimal(0)
                difference = venue_held.get(security, Decimal(0)) - Decimal(book)
                if band.admits(difference):
                    # Explained by orders that have not settled: pending
                    # against them, not a break. A difference outside what
                    # they could explain still is one.
                    pending.append({**finding.as_json(), "pending_orders": list(band.order_ids)})
                    continue
            breaks.append(finding)
            key = labels.get(finding.subject)
            if key is None:
                # An unmapped venue symbol, or a mapped identity the book does
                # not hold.
                unexplained += 1
            elif key in at_venue:
                mismatched += 1
            else:
                missing += 1
        return {
            "unexplained_remote_positions": unexplained,
            "position_quantity_mismatches": mismatched,
            "missing_remote_positions": missing,
            "positions_compared": compared,
            "position_comparison": "BY_SECURITY_THROUGH_SYMBOL_MAPPING",
            "position_breaks": [finding.as_json() for finding in breaks],
            "blocking_reasons": [],
            "positions_pending_settlement": len(pending),
            "pending_position_findings": pending,
        }

    def _is_runtime_order(self, order: Any, owned: frozenset[str] = frozenset()) -> bool:
        """Whether a working order was minted by this runtime.

        A client order id this adapter derived is the only evidence of
        ownership. An order without one belongs to somebody else — which on a
        shared paper account is a real possibility and is exactly what the
        unexpected-order gate exists to catch.

        The adapter derives a client id from the local order id alone, as
        `ssx1-` and a digest, so it carries no runtime prefix. It was matched
        against the runtime id, which no derived id ever starts with, so every
        order this runtime left working at the venue counted as somebody
        else's. Ownership is now the derived id of an order in this runtime's
        own execution journal.

        Args:
            order: An external order.
            owned: The client ids derived from this runtime's journalled orders.

        Returns:
            True only when the client order id is one this runtime derived.
        """
        client_id = str(getattr(order, "client_order_id", "") or "")
        return bool(client_id) and client_id in owned

    def _owned_client_ids(self) -> frozenset[str]:
        """The client order ids this runtime derived for its journalled orders.

        Returns:
            The ids, or none when the journal or the adapter cannot say — which
            treats every working order as foreign, the fail-closed reading.
        """
        from stock_screener.execution.external import client_order_id_for

        try:
            limit = int(self.adapter.binding.capabilities.client_order_id_limit)
            derived = self._execution_store().load_journal().derive()
            return frozenset(
                client_order_id_for(order_id, limit=limit) for order_id in derived.statuses
            )
        except Exception:
            return frozenset()

    def manifest(self) -> dict[str, Any]:
        """Describe what this environment is bound to. Carries no credential."""
        return {
            "environment_version": RUNTIME_ENVIRONMENT_VERSION,
            "runtime_id": self.binding.runtime_id,
            "binding_fingerprint": self.binding.fingerprint(),
            "account_binding_fingerprint": self.binding.account_binding_fingerprint,
            "strategy_id": self.binding.strategy_id,
            "strategy_version": self.binding.strategy_version,
            "strategy_fingerprint": self.binding.strategy_fingerprint,
            "accounting_engine_version": self.binding.accounting_engine_version,
            "accounting_generation": self.binding.accounting_generation,
            "execution_engine_version": self.binding.execution_engine_version,
            "execution_journal_generation": self.binding.execution_journal_generation,
            "bootstrap_epoch": self.binding.bootstrap_epoch,
            "score_as_of": self.score_as_of,
            "orchestrates_only": True,
            "reimplements": [],
            "live_trading": "NOT_IMPLEMENTED_NOT_AUTHORIZED",
        }
