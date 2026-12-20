from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _btn(at, prefix):
    return [b for b in at.button if b.label.startswith(prefix)][0]


def test_run_all_history_and_claim():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    _btn(at, "▶▶ Run all").click().run()
    assert not at.exception
    assert len(at.session_state.ledger.entries()) == 7
    assert len(at.session_state.runs) == 3
    _btn(at, "▶ Run this").click().run()
    assert len(at.session_state.runs) == 4      # history grows, nothing overwritten
    _btn(at, "Submit claim").click().run()
    assert not at.exception and at.session_state.claim["d"].status in ("approved", "denied")


def test_custom_case():
    at = AppTest.from_file(APP, default_timeout=60).run()
    _btn(at, "Score and run").click().run()
    assert not at.exception and len(at.session_state.runs) == 1
