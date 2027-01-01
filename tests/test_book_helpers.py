"""Elapsed-time formatting for the reading shelf and archive.

format_elapsed borrows across month boundaries, so a book assigned in December
and viewed on January 1 used to ask date() for month 13 and take down the whole
Reading page. These cases pin the boundary arithmetic down.
"""

import pytest

import utils.book_helpers as bh
from tests.conftest import markdown_text, widget


@pytest.mark.parametrize(
    "start, end, expected",
    [
        ("2026-12-10T16:43:29.003243", "2027-01-01", "22 days"),
        ("2025-12-20", "2026-01-05", "16 days"),
        ("2026-11-15", "2027-01-01", "1 month, 17 days"),
        ("2026-01-31", "2026-03-01", "1 month, 1 day"),
        ("2026-01-30", "2027-03-01", "1 year, 1 month, 1 day"),
        ("2026-04-26", "2027-04-26", "1 year, 0 days"),
        ("2026-01-01", "2026-01-01", "0 days"),
        ("2026-12-10", "2026-12-01", ""),
    ],
)
def test_format_elapsed(start, end, expected):
    assert bh.format_elapsed(start, end) == expected


def test_format_elapsed_defaults_to_today(monkeypatch):
    class FixedDate(bh.date):
        @classmethod
        def today(cls):
            return bh.date(2027, 1, 1)

    monkeypatch.setattr(bh, "date", FixedDate)
    assert bh.format_elapsed("2026-12-10T10:00:00") == "22 days"


def test_reading_page_renders_january_borrow(classic, store, monkeypatch):
    class FixedDate(bh.date):
        @classmethod
        def today(cls):
            return bh.date(2027, 1, 1)

    monkeypatch.setattr(bh, "date", FixedDate)
    store.data["books"][0]["created_at"] = "2026-12-10T10:00:00"
    store.data["books"][1]["created_at"] = "2026-12-10T10:00:00"
    store.data["books"][1]["language"] = "English"
    store.data["books"][1]["finished_date"] = "2027-01-01"

    at = classic.run()
    widget(at.button, "nav_reading").click().run()

    assert not at.exception, [str(e.value) for e in at.exception]
    assert "22 days ago" in markdown_text(at)
