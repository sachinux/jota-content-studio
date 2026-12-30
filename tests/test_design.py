"""Design review implementation (docs/design/DESIGN-REVIEW.md): chips, paging, thumbnails, navigation, tokens."""
import json
import re
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from jota import config, connectors, learn
from tests.test_app_smoke import APP, body, button, fresh, go, many_videos_get, texts, yt_only

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- tokens and theme
def test_theme_matches_the_brand_tokens():
    toml = (ROOT / ".streamlit" / "config.toml").read_text()
    for tok in ("#182416", "#F7F8F4", "#74816F", 'toolbarMode = "minimal"', 'baseRadius = "12px"'):
        assert tok in toml
    for launcher in ("Open-JOTA.command", "Open-JOTA.bat"):  # local-only binding lives in the launchers, so a host can set its own
        assert "--server.address 127.0.0.1" in (ROOT / launcher).read_text()


def test_primary_action_is_lime_with_forest_text_not_white():
    css = (ROOT / "app.py").read_text()
    block = css[css.index('button[data-testid="stBaseButton-primary"]'):][:400]
    assert "#C8F16A" in css and "var(--lime)" in block and "color:var(--forest)" in block.replace(" ", "")
    assert "min-height:44px" in css.replace(" ", "")


def contrast(a, b):
    def lum(h):
        h = h.lstrip("#")
        r, g, bl = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(bl)
    x, y = lum(a), lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def test_token_pairs_meet_contrast():
    assert contrast("#182416", "#C8F16A") >= 4.5   # primary action
    assert contrast("#543988", "#F0EBFF") >= 4.5   # interpretation label on mist
    assert contrast("#182416", "#F7F8F4") >= 4.5   # body on canvas
    assert contrast("#74816F", "#FFFFFF") >= 3.0   # control boundary
    assert contrast("#FFFFFF", "#9B83E8") < 4.5    # why small white text on brand lilac is never used


# ---------------------------------------------------------------- navigation
def test_navigation_shows_notebook_create_settings_but_keeps_stable_ids(env):
    at = fresh()
    r = at.radio(key="nav")
    assert r.options == ["Explore", "Notebook", "Create", "Settings"]
    assert at.radio(key="nav").set_value("Learnings").run().radio(key="nav").value == "Learnings"


def test_settings_has_help_connections_and_data(env, monkeypatch):
    monkeypatch.setattr(connectors, "has_secret", lambda n: False)
    at = go(fresh(), "Guide")
    assert [t.label for t in at.tabs] == ["Help", "Connections", "Automation", "Data"]
    t = texts(at)
    assert "Your first session" in t and "no key yet" in t and "Where your work lives" in t
    assert any(x.proto.type == 1 for x in at.text_input)  # masked key entry


# ---------------------------------------------------------------- Explore
def test_explore_shows_six_cards_then_more_on_request(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", many_videos_get)
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception, at.exception
    saves = [b for b in at.button if b.label == "Learn from this"]
    assert len(saves) == 6
    assert "Showing 6 of" in texts(at)
    button(at, "Show more").click().run()
    assert len([b for b in at.button if b.label == "Learn from this"]) > 6


def test_card_has_one_primary_action_and_a_thumbnail_built_from_the_id(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", many_videos_get)
    at = fresh()
    button(at, "Discover videos").click().run()
    first = next(b for b in at.button if b.label == "Learn from this")
    assert first.proto.type == "primary"
    imgs = [im.proto.imgs[0].url for im in at.get("image")]
    assert imgs and all(re.fullmatch(r"https://i\.ytimg\.com/vi/[A-Za-z0-9_-]{11}/mqdefault\.jpg", u) for u in imgs)
    # the score is no longer the first thing on the card: it sits in the explanation
    assert not any("<span class='pill'>#1" in m.value for m in at.markdown)


def test_nothing_from_a_search_is_stored_including_thumbnails(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", many_videos_get)
    at = fresh()
    button(at, "Discover videos").click().run()
    dump = json.dumps([dict(r) for t in ("lib_refs", "app_meta") for r in env.execute(f"SELECT * FROM {t}")])
    assert "ytimg" not in dump and "Clip" not in dump


def test_source_readiness_is_visible_beside_discover(env, monkeypatch):
    monkeypatch.setattr(connectors, "has_secret", lambda n: False)
    assert "YouTube needs a key" in body(fresh())
    monkeypatch.setattr(connectors, "has_secret", lambda n: n == "YOUTUBE_API_KEY")
    assert "YouTube ready" in body(fresh())


# ---------------------------------------------------------------- Notebook
def test_unsure_reaction_is_always_visible_and_a_normal_choice(env):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref)
    at = go(fresh(), "Learnings")
    pills = at.pills(key=f"rx_{sid}")
    opts = [o.content for o in pills.proto.options]
    assert learn.REACTIONS["liked_dont_know_why"] in opts and len(opts) == 5  # four quick reactions plus the unsure one
    assert any(e.label == "More reactions" for e in at.expander)
    pills.select("liked_dont_know_why").run()
    assert not at.exception
    assert json.loads(learn.sessions_for(env, ref)[0]["reactions_json"]) == ["liked_dont_know_why"]  # stored by key, not label
    at.pills(key=f"rx2_{sid}").select("moved_on").run()
    assert json.loads(learn.sessions_for(env, ref)[0]["reactions_json"]) == ["liked_dont_know_why", "moved_on"]


def test_lesson_is_the_first_thing_on_the_entry_and_try_for_jota_is_one_click(env):
    from tests.test_learn import make_lesson
    ex = json.loads((ROOT / "examples" / "lesson.example.json").read_text())
    ref, lid = make_lesson(env, 1, lesson_ex=ex)
    at = go(fresh(), "Learnings")
    t = body(at).replace("\\", "")
    heads = [h.value for h in at.subheader]
    assert "Lessons" in heads and "Analyse with Gemini" not in heads  # an Instagram entry has no Gemini panel at all
    assert "One possible explanation" in t
    assert "One possible explanation" in t and "What I noticed" in t
    assert any(b.label == "Try this for JOTA" and b.proto.type == "primary" for b in at.button)
    assert not any(b.label == "Create brief" for b in at.button)  # nothing is asked until you choose to try it
    assert any(e.label == "Another explanation" for e in at.expander) and any(e.label == "Try a replay exercise" for e in at.expander)


def test_interpretation_panel_is_labelled_and_escaped():
    from ui.common import interp
    out = interp("One possible explanation", "<script>alert(1)</script> & more")
    assert "One possible explanation" in out and "<script>" not in out and "&lt;script&gt;" in out


# ---------------------------------------------------------------- Create
def test_goal_labels_follow_the_guidelines_and_values_are_unchanged(env):
    assert config.GOAL_LABEL == {"awareness": "Remember JOTA", "attention": "Stop the scroll",
                                 "product_promotion": "Want the product", "emotion": "Feel something"}
    assert set(config.GOAL_LABEL) == set(config.GOALS)
    from jota import store
    from tests.test_app_smoke import create_page
    store.create_brief(env)
    at = create_page(fresh())
    g = next(r for r in at.radio if r.key and r.key.endswith("goal"))
    assert g.value is None and any("Remember JOTA" in o for o in g.options) and any("Feel something" in o for o in g.options)


def test_create_brief_starts_with_goal_and_product_and_hides_the_rest(env):
    from jota import store
    from tests.test_app_smoke import create_page
    store.create_brief(env)
    at = create_page(fresh())
    assert any(e.label == "More details (optional)" for e in at.expander)
    assert not any("Which feeling" in t.label for t in at.text_input)  # only after Feel something


def test_safe_shows_quotes_apostrophes_and_ampersands_as_typed():
    from ui.common import esc, safe
    for t in ['POV: boss says "Nobody leaves!" & more', "Don't stop", "Khaane & Baat"]:
        out = safe(t)
        assert "&quot;" not in out and "&#x27;" not in out and "&amp;" not in out  # the bug: these printed literally
        assert out.replace("\\", "") == t
    hostile = safe("<script>alert(1)</script> <img src=x onerror=1> [x](http://e.vil) **b**")
    assert not re.search(r"(?<!\\)<", hostile) and "](http://e.vil)" not in hostile
    assert esc('<b a="1">&') == "&lt;b a=&quot;1&quot;&gt;&amp;"  # raw HTML contexts still use real HTML escaping
