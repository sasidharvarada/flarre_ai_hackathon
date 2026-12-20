from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_app_runs_all_scenarios_and_claim():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    for sid in ("inbox", "shop", "train"):
        at.selectbox[0].select(sid).run()
        [b for b in at.button if b.label.startswith("▶")][0].click().run()
        assert not at.exception
    assert len(at.session_state.ledger.entries()) == 7
    at.tabs  # all tabs render
    claim_btn = [b for b in at.button if b.label == "Submit claim"][0]
    claim_btn.click().run()
    assert not at.exception
