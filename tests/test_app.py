from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def _btn(at, label):
    return [b for b in at.button if b.label == label][0]


def test_run_all_approve_and_claim():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    _btn(at, "Run all 3").click().run()
    assert not at.exception
    assert len(at.session_state.ledger.entries()) == 7
    assert len(at.session_state.runs) == 3
    assert len(at.session_state.pending) == 1          # OTP email waits for a human
    _btn(at, "Approve").click().run()
    assert not at.exception and not at.session_state.pending
    assert at.session_state.ledger.entries()[-1]["approved"] == 1
    _btn(at, "Submit claim").click().run()
    assert not at.exception and at.session_state.claim["d"].status in ("approved", "denied")


def test_single_run_and_custom_action():
    at = AppTest.from_file(APP, default_timeout=60).run()
    [b for b in at.button if b.label == "Run"][2].click().run()
    assert len(at.session_state.runs) == 1
    _btn(at, "Check this action").click().run()
    assert not at.exception and len(at.session_state.runs) == 2
