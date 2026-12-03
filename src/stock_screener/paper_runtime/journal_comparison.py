"""What this runtime sent and had filled, compared with what the venue says.

The runtime's reconciliation compared two of the three records P2.2 defined:
the book with the venue's positions. The third, the journal of what this
runtime submitted and what it believes filled, was reported as
`NOT_AVAILABLE_REQUIRES_DURABLE_ORDER_RECORD`, on the reading that nothing
durable held it.

Something does. The runtime's execution journal records each order before it is
sent (`ORDER_CREATED`, carrying the order and its quantity) and each execution
once its batch settles (`ORDER_FILLED`, carrying the fill), in a hash chain
with a head anchor, at the generation the binding names. Its derived ledger
answers "order X was sent for Q and N of it has filled" for every order since
the bootstrap. What the journal still holds no quantity of is the application
of a fill to the book (`FILL_APPLIED`): the position lives in the accounting
book alone, so the journal is not a second ledger. So no record is added here.

The comparison is the reviewed one, `order_breaks`, which
`reconcile_external` uses too, run over every order the journal holds against
the venue's answer for each. The answers come from one paginated listing of the
orders submitted since the bootstrap epoch, not one request per order: the
journal never forgets an order, and asking about each on every reconciliation
grows without bound against an account's per-minute request limit. Only an order
the listing does not answer for is asked about by itself. Venue orders the
journal does not hold are not compared here, as they were not before; open
ones are the operational reconciliation's own check. Three things are the
runtime's own:

- **Unsettled orders are pending, not breaks.** Fills are admitted a batch at a
  time, once every order of it is terminal at the venue, so the venue leads the
  journal on an outstanding order by design. Only a difference on an order the
  journal holds settled is a break, as for positions.
- **An acknowledged order the venue does not know blocks.** The reviewed
  comparison flags a local order the venue lacks only once it has fills. One
  the journal shows the venue acknowledging, and the venue now says does not
  exist, is a break whether or not anything filled.
- **A record that cannot be trusted is never "no orders".** A missing lineage
  marker, a chain or anchor that does not verify, a submission the intent log
  recorded and the journal lacks, an order history page that cannot be read, or
  a venue that cannot be asked about an order each block by name.

Cash is not compared. The runtime has never compared it, and the reviewed
comparison's tolerance is zero, so comparing it here would make every cent of
difference block. Choosing otherwise is an owner decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = [
    "JournalComparison",
    "compare_journal",
]

#: Where the journal's orders came from. Reported so a reader does not have to
#: know which of the runtime's records the comparison was made against.
JOURNAL_SOURCE = "RUNTIME_EXECUTION_JOURNAL"

#: The journal states that can only follow the venue acknowledging an order.
#: `CANCELLED` and `REJECTED` are absent: both can follow a submission the venue
#: never accepted, so the venue not knowing such an order is no contradiction.
_ACKNOWLEDGED_STATES = frozenset({"ACKNOWLEDGED", "PARTIALLY_FILLED", "FILLED", "EXPIRED"})

_SEVERITY_RANK = {"BLOCKING": 0, "WARNING": 1, "INFO": 2}


@dataclass(frozen=True)
class JournalComparison:
    """The journal compared with the venue, order by order.

    Attributes:
        verdict: `RECONCILED`, `PENDING_SETTLEMENT` when every difference is an
            unsettled order's, `BREAKS_WARNING`, or `BREAKS_BLOCKING`.
        orders_compared: How many of the journal's orders were compared.
        breaks: Findings that stand, most severe first.
        pending: Findings explained by an order that has not settled, each
            naming that order.
        blocking_reasons: Why the comparison could not be trusted, where it
            could not.
    """

    verdict: str
    orders_compared: int = 0
    breaks: tuple[Any, ...] = ()
    pending: tuple[dict[str, Any], ...] = ()
    blocking_reasons: tuple[str, ...] = ()

    @property
    def blocking(self) -> tuple[Any, ...]:
        """The findings that stop execution."""
        return tuple(row for row in self.breaks if str(row.severity) == "BLOCKING")

    @property
    def may_execute(self) -> bool:
        """Whether this comparison permits execution."""
        return not self.blocking and not self.blocking_reasons

    def report(self) -> dict[str, Any]:
        """The fields the runtime's reconciliation report carries.

        Returns:
            The verdict under `journal_comparison`, where the unavailable marker
            was, and the findings beside it.
        """
        from stock_screener.execution.external import EXTERNAL_RECONCILIATION_POLICY

        return {
            "journal_comparison": self.verdict,
            "journal_comparison_policy": EXTERNAL_RECONCILIATION_POLICY,
            "journal_source": JOURNAL_SOURCE,
            "journal_orders_compared": self.orders_compared,
            "journal_breaks": [row.as_json() for row in self.breaks],
            "journal_blocking_breaks": len(self.blocking),
            "journal_pending_findings": list(self.pending),
            "journal_blocking_reasons": list(self.blocking_reasons),
        }


def compare_journal(*, store: Any, intent_log: Any, adapter: Any, epoch: str) -> JournalComparison:
    """Compare the runtime's execution journal with the venue.

    Args:
        store: The runtime's `ExecutionStore`, opened at the bound generation.
        intent_log: The runtime's `SubmissionIntentLog`. Every intent recorded
            from the bootstrap epoch on names an order the journal must hold.
        adapter: The certified paper adapter. Its order history since the
            epoch is listed once, and only a journaled order the listing does
            not answer for is asked about by its derived client id. The
            requests one comparison makes are the listing's pages, one per 500
            orders since the epoch, plus one per such order.
        epoch: The bootstrap epoch, ISO 8601. Intents before it belong to
            something else, such as the P2.2E canary, and the venue is listed
            from it.

    Returns:
        The comparison. Never raises for a record or a venue answer it cannot
        trust: each becomes a blocking reason.
    """
    derived, refused = _read_journal(store)
    if derived is None:
        return JournalComparison(verdict="BREAKS_BLOCKING", blocking_reasons=refused)
    reasons = _unjournaled_intents(intent_log, derived=derived, epoch=epoch)
    statuses = dict(derived.statuses)
    if not statuses:
        # Nothing was sent, so the venue is not asked about anything. The intent
        # check above still holds this to the submission log.
        return JournalComparison(
            verdict=_verdict([], pending=[], reasons=reasons), blocking_reasons=tuple(reasons)
        )
    try:
        limit = int(adapter.binding.capabilities.client_order_id_limit)
    except (AttributeError, TypeError, ValueError):
        reasons.append(
            "the adapter declares no client order id length, so the venue's orders "
            "cannot be matched to the journal's and are not compared"
        )
        return JournalComparison(verdict="BREAKS_BLOCKING", blocking_reasons=tuple(reasons))

    listed, why = _venue_listing(adapter, epoch)
    if why:
        reasons.append(why)
        return JournalComparison(verdict="BREAKS_BLOCKING", blocking_reasons=tuple(reasons))
    answers = _listed_answers(listed, statuses=statuses, client_order_id_limit=limit)

    snapshots: dict[str, Any] = {}
    for order_id in statuses:
        if order_id in answers:
            snapshots[order_id] = answers[order_id]
            continue
        snapshot, why = _venue_answer(adapter, order_id)
        if why:
            reasons.append(why)
        elif snapshot is not None:
            snapshots[order_id] = snapshot

    findings = _findings(statuses=statuses, snapshots=snapshots, client_order_id_limit=limit)
    breaks, pending = _settle_pending(findings, derived=derived)
    return JournalComparison(
        verdict=_verdict(breaks, pending=pending, reasons=reasons),
        orders_compared=len(statuses),
        breaks=tuple(breaks),
        pending=tuple(pending),
        blocking_reasons=tuple(reasons),
    )


def _read_journal(store: Any) -> tuple[Any, tuple[str, ...]]:
    """Load and verify the execution journal, or say why it cannot be trusted.

    Returns:
        The derived `OrderLedger`, or `None` with the reasons it is refused.
    """
    from stock_screener.execution.persistence import GENERATION_FILENAME

    if not (store.root / GENERATION_FILENAME).is_file():
        return None, (
            "the execution journal's lineage marker is missing. The bootstrap writes it "
            "so that a runtime that has not traded and one whose journal is gone can be "
            "told apart, and its absence is not read as a runtime with no orders",
        )
    try:
        journal = store.load_journal()
        anchor = store.classify()
        derived = journal.derive()
    except Exception as exc:
        return None, (
            f"the execution journal could not be read or failed its chain check "
            f"({type(exc).__name__}), so the orders it holds are not compared and are "
            "not read as none",
        )
    if not anchor.get("recoverable", False):
        return None, (
            f"the execution journal's head anchor classifies as {anchor.get('status')}, "
            "so its completeness is unestablished and the orders it holds are not "
            "compared or read as none",
        )
    return derived, ()


def _unjournaled_intents(intent_log: Any, *, derived: Any, epoch: str) -> list[str]:
    """Each submission recorded since the epoch whose order the journal lacks.

    Every order the runtime sends is journaled before the intent is written, so
    an intent with no journaled order means the journal is missing orders.
    """
    try:
        intents = tuple(intent_log.recorded_intents())
    except Exception as exc:
        return [
            f"the submission intent log could not be read ({type(exc).__name__}), so "
            "whether the execution journal holds every order sent is unknown"
        ]
    missing = sorted(
        intent.order_id
        for intent in intents
        if _since(intent.recorded_at, epoch) and intent.order_id not in derived.statuses
    )
    if not missing:
        return []
    return [
        f"the submission intent log recorded sending {len(missing)} order(s) the "
        f"execution journal does not hold ({', '.join(missing[:5])}). The journal is "
        "missing orders, and what is missing is not compared as absent"
    ]


def _since(recorded_at: str, epoch: str) -> bool:
    """Whether an intent was recorded at or after the epoch.

    An intent whose time cannot be read counts as this runtime's: excluding it
    would let an unreadable timestamp hide an order from the check.
    """
    try:
        return datetime.fromisoformat(recorded_at) >= datetime.fromisoformat(epoch)
    except (TypeError, ValueError):
        return True


def _venue_listing(adapter: Any, epoch: str) -> tuple[tuple[Any, ...], str]:
    """Every order the venue lists as submitted since the epoch, or why not.

    One listing, paginated, in place of one request per journaled order. A
    page that cannot be read blocks, as a refused single read does, and is never
    followed by asking about each order instead: that is the request count the
    listing exists to avoid.
    """
    from stock_screener.execution import ExecutionError

    try:
        return tuple(adapter.orders_submitted_after(epoch)), ""
    except ExecutionError as exc:
        return (), (
            f"the venue's order history since the bootstrap epoch could not be read "
            f"[{exc.code}]. Not knowing what the venue holds is not agreement with it"
        )


def _listed_answers(
    listed: Iterable[Any], *, statuses: dict[str, Any], client_order_id_limit: int
) -> dict[str, Any]:
    """The listing's one answer for each journaled order it gives one for.

    An order the listing does not carry is asked about directly, since a missing
    row is not the venue saying it has no such order. So is an order the
    listing carries twice with different content: the pages were read at
    different moments, and neither row is chosen over the other. A row the
    listing repeats unchanged is one answer.
    """
    from stock_screener.execution.external import client_order_id_for

    by_client_id = {
        client_order_id_for(order_id, limit=client_order_id_limit): order_id
        for order_id in statuses
    }
    rows: dict[str, list[Any]] = {}
    for snapshot in listed:
        order_id = by_client_id.get(snapshot.client_order_id.strip())
        if order_id is None:
            continue
        seen = rows.setdefault(order_id, [])
        if snapshot not in seen:
            seen.append(snapshot)
    return {order_id: seen[0] for order_id, seen in rows.items() if len(seen) == 1}


def _venue_answer(adapter: Any, order_id: str) -> tuple[Any, str]:
    """The venue's snapshot of one order, `None` when it has none, or why not asked."""
    from stock_screener.execution import ExecutionError

    try:
        return adapter.read_order(order_id), ""
    except ExecutionError as exc:
        return None, (
            f"the venue could not be asked about order {order_id} [{exc.code}]. Not "
            "knowing what the venue holds is not agreement with it"
        )


def _findings(
    *, statuses: dict[str, Any], snapshots: dict[str, Any], client_order_id_limit: int
) -> list[Any]:
    """The reviewed order comparison, and the venue denying an acknowledged order."""
    from stock_screener.execution import Code
    from stock_screener.execution.external import (
        ExternalBreak,
        ExternalBreakSeverity,
        order_breaks,
    )
    from stock_screener.portfolio_accounting import quantise_quantity

    filled = {order_id: status.cumulative_filled_quantity for order_id, status in statuses.items()}
    findings = order_breaks(
        [status.order for status in statuses.values()],
        tuple(snapshots.values()),
        filled,
        client_order_id_limit=client_order_id_limit,
    )
    for order_id, status in statuses.items():
        if order_id in snapshots or str(status.state) not in _ACKNOWLEDGED_STATES:
            continue
        if filled[order_id] > 0:
            # The reviewed comparison already reports a journal with fills the
            # venue has no order for.
            continue
        findings.append(
            ExternalBreak(
                code=Code.REMOTE_ORDER_NOT_FOUND,
                severity=ExternalBreakSeverity.BLOCKING,
                subject=order_id,
                journal=f"{status.state}, {quantise_quantity(filled[order_id])} filled",
                remote="the venue reports no order under this client order id",
                likely_causes=(
                    "a paper account reset since the order was acknowledged",
                    "a venue account that is not the one the order was sent to",
                    "a journal restored from another runtime",
                ),
            )
        )
    return findings


def _settle_pending(
    findings: Iterable[Any], *, derived: Any
) -> tuple[list[Any], list[dict[str, Any]]]:
    """Split the findings an unsettled order explains from the ones that stand.

    The venue leads the journal on an order whose batch has not settled: its
    fills are admitted only when every order of the batch is terminal at the
    venue. That, and the venue reporting such an order closed short, is pending
    against it. Outstanding means what settlement means by it, including an
    order whose journaled fill has not reached the book. A journal holding more
    than the venue never is pending, and nothing on a settled order is.
    """
    from stock_screener.execution import Code

    from .settlement import outstanding_orders

    outstanding = {row.order_id for row in outstanding_orders(derived)}
    explained = {Code.REMOTE_FILL_MISSING_LOCAL, Code.REMOTE_ORDER_MISMATCH}
    breaks: list[Any] = []
    pending: list[dict[str, Any]] = []
    for finding in findings:
        if finding.subject in outstanding and finding.code in explained:
            pending.append({**finding.as_json(), "pending_orders": [finding.subject]})
            continue
        breaks.append(finding)
    breaks.sort(key=lambda row: (_SEVERITY_RANK[str(row.severity)], row.code, row.subject))
    return breaks, pending


def _verdict(breaks: list[Any], *, pending: list[dict[str, Any]], reasons: list[str]) -> str:
    """The comparison's verdict."""
    severities = {str(row.severity) for row in breaks}
    if reasons or "BLOCKING" in severities:
        return "BREAKS_BLOCKING"
    if "WARNING" in severities:
        return "BREAKS_WARNING"
    if pending:
        return "PENDING_SETTLEMENT"
    return "RECONCILED"
