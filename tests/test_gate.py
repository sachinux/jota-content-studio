from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui import gate


def test_compare_is_exact():
    assert gate.check("secret", "secret")
    assert not gate.check("secre", "secret")
    assert not gate.check("anything", "")


def test_local_runs_have_no_gate(monkeypatch):
    monkeypatch.delenv("JOTA_APP_PASSWORD", raising=False)
    monkeypatch.delenv("JOTA_HOSTED", raising=False)
    assert not gate.required()


def test_hosted_without_a_password_refuses_to_run(monkeypatch):
    monkeypatch.delenv("JOTA_APP_PASSWORD", raising=False)
    monkeypatch.setenv("JOTA_HOSTED", "1")
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=30).run()
    assert any("no password" in e.value for e in at.error)
    assert not at.button  # nothing from the app is shown


def test_password_blocks_then_opens(monkeypatch):
    monkeypatch.setenv("JOTA_APP_PASSWORD", "open-sesame")
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=30).run()
    assert at.text_input[0].label == "Password"
    assert not any(b.label == "Discover videos" for b in at.button)
    monkeypatch.setattr("ui.gate.time.sleep", lambda s: None)
    at.text_input[0].set_value("wrong")
    at.get("form_submit_button")[0].click().run()
    assert any("Wrong password" in e.value for e in at.error)
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=30).run()
    at.text_input[0].set_value("open-sesame")
    at.get("form_submit_button")[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any(b.label == "Discover videos" for b in at.button), ([b.label for b in at.button], [e.value for e in at.error])
