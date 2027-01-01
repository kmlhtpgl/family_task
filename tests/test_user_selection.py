"""Shared selected-user styling across every person picker.

The Board and the classic workspace are separate documents with one palette, so
these checks cover both: the selected state must carry an accent tint, an accent
border, semibold text and a non-colour checkmark in both modes without moving
the layout when a selection changes.
"""

from pathlib import Path

import pytest

from tests.conftest import markdown_text, widget
from tests.test_classic_shell import open_page
from utils import styles

ROOT = Path(__file__).resolve().parent.parent

PICKERS = [
    ("app_pages/reading_library.py", 'st.radio("Choose reader"'),
    ("app_pages/surah_memorization.py", 'st.radio("Choose reader"'),
    ("app_pages/kids_profiles.py", 'st.selectbox('),
    ("app_pages/parents_profiles.py", 'st.selectbox('),
    ("app_pages/admin.py", 'st.segmented_control('),
    ("app_pages/admin.py", 'st.radio("Assign to"'),
    ("app_pages/admin.py", 'st.radio("Select"'),
]


@pytest.mark.parametrize("path, call", PICKERS)
def test_every_person_picker_is_in_the_shared_scope(path, call):
    lines = (ROOT / path).read_text().splitlines()
    matches = [i for i, line in enumerate(lines) if call in line]
    assert matches, f"{path} no longer has {call}"
    for index in matches:
        window = "\n".join(lines[max(0, index - 3):index])
        assert "render_user_select_scope()" in window, (
            f"{path}:{index + 1} is not marked as a person picker"
        )


def test_shared_css_is_installed_and_token_driven():
    css = styles._build_css()
    block = styles._USER_SELECT_CSS
    assert block in css
    assert "--accent-subtle" in block
    assert "--accent-border" in block
    assert "--weight-semibold" in block
    assert 'content: "✓"' in block
    assert "var(--transition)" in block
    assert ".user-card.is-selected" in block
    assert "#" not in block and "rgba(" not in block


@pytest.mark.parametrize("mode", ("night", "day"))
def test_board_selected_person_matches_the_app_palette(mode):
    css = (ROOT / "static/board/board.css").read_text()
    block = styles._TOKENS if mode == "night" else styles._TOKENS_DAY
    for token in ("--accent-subtle", "--accent-border"):
        value = block.split(token + ":")[1].split(";")[0].strip()
        assert f"{token}: {value}" in css, f"{mode}: board is missing {token}"

    selected = css.split('.person[aria-current="true"] {')[1].split("}")[0]
    assert "var(--accent-subtle)" in selected
    assert "var(--accent-border)" in selected
    check = css.split('.person[aria-current="true"]::after {')[1].split("}")[0]
    assert 'content: "✓"' in check
    assert "var(--accent)" in check
    assert "180ms" in css.split(".person {")[1].split("}")[0]


@pytest.mark.parametrize("page", ["parents", "kids", "reading", "quran", "admin"])
def test_classic_pages_render_with_shared_selection_scope(classic, page):
    at = classic.run()
    assert not at.exception, [str(e.value) for e in at.exception]

    open_page(at, page)
    assert not at.exception, [str(e.value) for e in at.exception]
    if page in ("parents", "kids", "reading", "quran"):
        assert "user-select-scope" in markdown_text(at)


def test_admin_profile_editor_marks_selected_user(classic):
    at = classic.run()
    open_page(at, "admin")

    widget(at.button, "edit_parent_1").click().run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert "user-card is-selected" in markdown_text(at)
