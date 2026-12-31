"""Bounding which daily bars a run may fetch, store and score.

A score that has to rest on completed sessions cannot assume a vendor returns
only completed sessions. Asked before the open, a vendor may already hold a
partial bar dated today, and a bar stored by an earlier run may be one. Every
stage therefore takes the same exclusive bound, `bars_before`, and applies it
itself: the request, the write and the read.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from data_access import BenchmarkPriceRepository, PriceHistoryRepository
from domain import normalise_ticker

if TYPE_CHECKING:
    from datetime import date

    from sqlalchemy.orm import Session

    from stock_screener.config import Settings

__all__ = ["last_bar_day", "newest_bars_line"]


def last_bar_day(bars_before: date | None) -> date | None:
    """Turn an exclusive bound into the last day a bar may carry.

    Providers and repositories take an inclusive last day, so the bound is
    converted here, once.

    Args:
        bars_before: No bar dated on or after this day may be used. None means
            unbounded.

    Returns:
        The day before the bound, or None when there is no bound.
    """
    return None if bars_before is None else bars_before - timedelta(days=1)


def newest_bars_line(session: Session, settings: Settings, bars_before: date) -> str:
    """Name the newest stored bars a bounded score reads.

    Args:
        session: Open database session.
        settings: Supplies the benchmark symbol.
        bars_before: The bound the score runs under.

    Returns:
        One line with the bound and the newest company and benchmark bar dates
        inside it, each `none` when no such bar is stored.
    """
    last = last_bar_day(bars_before)
    symbol = normalise_ticker(settings.benchmark_symbol)
    company = PriceHistoryRepository(session).newest_date(until=last)
    benchmark = BenchmarkPriceRepository(session).list_bars(symbol, until=last)
    return (
        f"price bars: only those before {bars_before}; newest company "
        f"{company or 'none'}, newest benchmark {symbol} "
        f"{benchmark[-1].date if benchmark else 'none'}"
    )
