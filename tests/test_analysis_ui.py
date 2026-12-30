"""The analysis panel in the real Streamlit app: default view, expanders, escaping, gates, errors."""
import json
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from jota import analysis, config, connectors, gemini, learn
from tests.test_analysis import KEY, VID, client, good, reply
from tests.test_app_smoke import APP, body, button, go, texts

KEYED = "GEMINI_API_KEY"


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setattr(connectors, "has_secret", lambda n: n == KEYED)
    monkeypatch.setattr(connectors, "secret", lambda n, env_file=None: KEY if n == KEYED else (_ for _ in ()).throw(RuntimeError("no")))


def seeded(env, mutate=None):
    rid, _ = learn.save_ref(env, f"https://www.youtube.com/shorts/{VID}", "manual")
    d = good()
    if mutate:
        mutate(d)
    aid, _ = analysis.run_analysis(env, learn.get_ref(env, rid), [], client=client((200, reply(json.dumps(d)))))
    return rid, aid


def open_entry(at):
    at = AppTest.from_file(APP, default_timeout=30).run()
    return go(at, "Learnings")


def test_default_view_and_expanders(env, keyed):
    seeded(env)
    at = open_entry(AppTest.from_file(APP))
    t = body(at).replace("\\", "")
    for h in ("1. Why this is interesting", "2. What I can learn", "3. How I can apply it"):
        assert h in t
    labels = [e.label for e in at.expander]
    for want in ("Psychology", "Scene timeline", "Creative execution", "Audience response", "Supporting evidence"):
        assert want in labels
    assert "OBSERVED" in t and "Result-First Hook" in t
    assert "No comments were supplied" in texts(at)


def test_model_text_is_escaped(env, keyed):
    def evil(d):
        d["scenes"][0]["what"] = "<script>alert(1)</script> [click](http://evil.example)"
        d["lessons"][0]["technique"] = "<img src=x onerror=alert(1)>"
    seeded(env, evil)
    at = open_entry(AppTest.from_file(APP))
    b = body(at)
    assert not re.search(r"(?<!\\)<(script|img)", b) and "](http://evil.example)" not in b


def test_save_lesson_button_then_library(env, keyed):
    seeded(env)
    at = open_entry(AppTest.from_file(APP))
    next(b for b in at.button if b.label == "Save to my library").click().run()
    assert not at.exception
    assert len(analysis.saved_lessons(env)) == 1
    at.radio(key="learn_view").set_value("Library").run()
    assert not at.exception
    assert "Video analysis" in " ".join(e.label for e in at.expander)
    assert "Result-First Hook" in body(at).replace("\\", "")


def test_create_ideas_opens_a_draft_brief_without_choosing_goal_or_product(env, keyed):
    from jota import store
    _, aid = seeded(env)
    at = open_entry(AppTest.from_file(APP))
    button(at, "Create ideas for JOTA").click().run()
    assert not at.exception, at.exception
    assert at.radio(key="nav").value == "Create for JOTA"
    b = store.list_briefs(env)[0]
    assert b["goal"] is None and b["product"] == ""  # never chosen for the user
    src = store.list_sources(env, b["id"])[0]
    assert "AI video analysis by Gemini" in src["notes"] and "Result-First Hook" in src["notes"]


def test_no_key_shows_a_masked_entry_not_a_crash(env, monkeypatch):
    monkeypatch.setattr(connectors, "has_secret", lambda n: False)
    rid, _ = learn.save_ref(env, f"https://www.youtube.com/shorts/{VID}", "manual")
    at = open_entry(AppTest.from_file(APP))
    assert not at.exception
    assert any(t.proto.type == 1 for t in at.text_input)
    assert "Add a free Gemini key" in texts(at)


def test_instagram_entry_does_not_offer_gemini(env, keyed):
    learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/", "manual")
    at = open_entry(AppTest.from_file(APP))
    assert not at.exception
    assert "YouTube videos only" in texts(at)
    assert not [b for b in at.button if b.label.startswith("Analyse")]





def test_click_queues_one_job_and_shows_the_analysis_when_the_worker_finishes(env, keyed, monkeypatch):
    from jota import analysis_queue as aq
    from tests.test_pipeline import good2
    rid, _ = learn.save_ref(env, f"https://www.youtube.com/shorts/{VID}", "manual")
    calls = []

    def fake(parts, **k):
        calls.append(parts)
        return gemini.Reply(json.dumps(good2()), "gemini-test", {})
    monkeypatch.setattr(gemini, "generate", fake)
    at = open_entry(AppTest.from_file(APP))
    assert calls == []  # nothing runs on page load
    button(at, "Analyse this video").click().run()
    assert not at.exception and calls == []  # the click only queues; the worker does the work
    assert env.execute("SELECT status FROM analysis_jobs").fetchone()[0] == "queued"
    aq.run_pending(env)
    assert len(calls) == 1
    at = open_entry(AppTest.from_file(APP))
    assert not at.exception, at.exception
    t = body(at).replace("\\", "")
    for h in ("Why this is interesting", "What makes it work", "What I can learn", "How I could apply it"):
        assert h in t
    assert button(at, "Run a fresh analysis")
