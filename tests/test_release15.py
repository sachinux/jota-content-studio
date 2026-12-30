"""Release 1.5: strategy evidence, measured results, Gemini idea generation, the shorter workflow."""
import json
from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from jota import config, connectors, discovery_plan as dp, gemini, generate, learn, performance, store, strategy
from tests.conftest import make_brief, retarget
from tests.test_analysis import KEY, VID, client, key, reply  # noqa: F401  (key is a fixture)
from tests.test_analysis_ui import KEYED, keyed, open_entry, seeded  # noqa: F401
from tests.test_app_smoke import APP, button, go, texts


# ------------------------------------------------------------------ strategy

def test_brand_basis_quotes_really_appear_in_brand_md():
    brand = (config.CONTEXT_DIR / "Brand.md").read_text()
    for g, phrase in strategy.BRAND_BASIS.items():
        assert phrase in brand, g


def test_empty_database_recommends_nothing(env):
    r = strategy.rank(env)
    assert [x["goal"] for x in r] == list(config.GOALS)
    assert not any(x["recommended"] for x in r) and all(x["evidence"] == [] for x in r)


def test_reactions_and_lessons_become_evidence_never_a_choice(env):
    rid, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/", "manual")
    learn.start_session(env, rid, ["wanted_product", "stopped_scrolling"])
    r = {x["goal"]: x for x in strategy.rank(env)}
    assert r["product_promotion"]["recommended"] and "wanted the product" in r["product_promotion"]["evidence"][0]
    assert r["attention"]["recommended"] and not r["emotion"]["recommended"]
    assert strategy.rank(env)[0]["count"] >= strategy.rank(env)[-1]["count"]


# ------------------------------------------------------------------ performance

def approved_idea(env, example_ideas, goal="emotion", feeling="Affection"):
    bid = make_brief(env, goal=goal, feeling=feeling, link="https://www.instagram.com/reel/C%s/" % ("x" * 10))
    pid = store.export_packet(env, bid)
    store.save_result(env, pid, json.dumps({**retarget(example_ideas, pid), "goal": goal}))
    idea = store.list_ideas(env, pid)[0]
    store.record_decision(env, pid, idea["id"], "approve", "Shootable.")
    return idea["id"]


def test_nothing_is_claimed_below_three_results(env, example_ideas):
    i = approved_idea(env, example_ideas)
    store.log_result(env, i, date.today() - timedelta(days=3), "instagram", "reach", 500)
    s = performance.summary(env)
    assert s["n"] == 1 and s["findings"] == [] and s["tags"] == [] and s["need"] == 2


def test_different_metrics_are_never_compared(env, example_ideas):
    for n, metric in enumerate(("reach", "saves", "shares")):
        store.log_result(env, approved_idea(env, example_ideas), date.today() - timedelta(days=3), "instagram", metric, 10 * (n + 1))
    assert performance.summary(env)["findings"] == []


def test_three_results_of_one_metric_give_a_labelled_small_sample_finding(env, example_ideas):
    for v in (100, 900, 300):
        store.log_result(env, approved_idea(env, example_ideas), date.today() - timedelta(days=3), "instagram", "reach", v)
    f = performance.summary(env)["findings"]
    assert len(f) == 1 and f[0]["n"] == 3 and "not proof" in f[0]["note"] and f[0]["best_goal"] == "emotion"
    assert any("Your best post" in e for e in strategy.rank(env)[0]["evidence"])


def test_zero_is_a_real_result_and_denominator_normalises(env, example_ideas):
    for v, den in ((0, 100), (50, 100), (10, 1000)):
        store.log_result(env, approved_idea(env, example_ideas), date.today() - timedelta(days=3), "instagram", "saves", v, 48, "", "reach", den)
    assert performance.summary(env)["findings"][0]["metric"] == "saves on instagram per reach"


def test_performer_tags_reach_the_discovery_prompt_not_provider_data(env):
    text = dp.build_prompt({"emerging": 1}, [], ["hook"], [], "2026-12-29", ["pacing"])
    assert '"PERFORMER_TAGS": ["pacing"]' in text and "youtube.com" not in text


# ------------------------------------------------------------------ Gemini ideas through the existing validators

def test_ideas_for_packet_returns_validated_text_and_saves_nothing(env, packet, example_ideas, key):
    ok = json.dumps(retarget(example_ideas, packet))
    text, report = generate.ideas_for_packet(env, packet, client=client((200, reply(ok))))
    assert report.ok and json.loads(text)["packet_id"] == packet
    assert store.get_packet(env, packet)["result_json"] is None  # the caller previews and saves


def test_one_repair_request_then_nothing(env, packet, example_ideas, key):
    bad = json.dumps({**retarget(example_ideas, packet), "goal": "attention"})
    log = []
    with pytest.raises(generate.GenerateError) as e:
        generate.ideas_for_packet(env, packet, client=client((200, reply(bad)), log=log))
    assert e.value.kind == "invalid" and len(log) == 2 and e.value.details
    assert store.get_packet(env, packet)["result_json"] is None


def test_repair_succeeds_on_second_try(env, packet, example_ideas, key):
    bad = json.dumps({**retarget(example_ideas, packet), "goal": "attention"})
    good = json.dumps(retarget(example_ideas, packet))
    text, report = generate.ideas_for_packet(env, packet, client=client((200, reply(bad)), (200, reply(good))))
    assert report.ok


def test_gemini_failure_is_reported_not_raised_raw(env, packet, key):
    with pytest.raises(generate.GenerateError) as e:
        generate.ideas_for_packet(env, packet, client=client((429, {"error": {"message": "quota"}})))
    assert e.value.kind in ("quota", "server")


def test_a_saved_packet_cannot_be_regenerated(env, packet, example_ideas, key):
    store.save_result(env, packet, json.dumps(retarget(example_ideas, packet)))
    with pytest.raises(generate.GenerateError):
        generate.ideas_for_packet(env, packet, client=client((200, reply("{}"))))


def test_brief_from_analysis_leaves_goal_and_product_empty(env, keyed):
    _, aid = seeded(env)
    bid = generate.brief_from_analysis(env, aid)
    b = store.get_brief(env, bid)
    assert b["goal"] is None and b["product"] == ""
    assert "AI video analysis by Gemini" in store.list_sources(env, bid)[0]["notes"]


# ------------------------------------------------------------------ the shorter workflow in the real app

def test_create_has_three_steps_and_goal_suggestions_never_preselect(env):
    bid = store.create_brief(env)
    at = AppTest.from_file(APP, default_timeout=30).run()
    go(at, "Create for JOTA")
    assert [t.label for t in at.tabs][:3] == ["1 \u00b7 Brief", "2 \u00b7 Ideas", "3 \u00b7 Choose and track"]
    assert any("Which goals fit JOTA" in e.label for e in at.expander)
    assert at.radio(key=f"b{bid}_goal").value is None  # no goal chosen for the user


def test_use_goal_button_sets_it_only_when_clicked(env):
    rid, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/", "manual")
    learn.start_session(env, rid, ["got_emotional"])
    bid = store.create_brief(env)
    at = AppTest.from_file(APP, default_timeout=30).run()
    go(at, "Create for JOTA")
    assert at.radio(key=f"b{bid}_goal").value is None
    button(at, "Use Feel something").click().run()
    assert not at.exception, at.exception
    assert at.radio(key=f"b{bid}_goal").value == "emotion" and store.get_brief(env, bid)["goal"] == "emotion"


def test_generate_in_app_previews_then_saves_only_on_confirm(env, example_ideas, key, monkeypatch):
    make_brief(env)
    at = AppTest.from_file(APP, default_timeout=30).run()
    go(at, "Create for JOTA")

    def fake(conn, pid, client=None):
        data = json.dumps(retarget(example_ideas, pid))
        return data, store.preview_result(conn, pid, data)
    monkeypatch.setattr(generate, "ideas_for_packet", fake)
    monkeypatch.setattr(gemini, "ready", lambda: True)
    button(at, "Generate ideas with Gemini").click().run()
    assert not at.exception, at.exception
    pid = at.session_state["gen"]["pid"]
    assert store.get_packet(env, pid)["result_json"] is None and "Valid." in texts(at)
    button(at, "Save to this packet").click().run()
    assert store.get_packet(env, pid)["result_json"] is not None and len(store.list_ideas(env, pid)) == 2


def test_failed_generation_saves_nothing_and_says_so(env, key, monkeypatch):
    make_brief(env)
    at = AppTest.from_file(APP, default_timeout=30).run()
    go(at, "Create for JOTA")

    def boom(conn, pid, client=None):
        raise generate.GenerateError("invalid", "Gemini\u2019s ideas failed the checks twice, so nothing was kept.", ["goal: wrong"])
    monkeypatch.setattr(generate, "ideas_for_packet", boom)
    monkeypatch.setattr(gemini, "ready", lambda: True)
    button(at, "Generate ideas with Gemini").click().run()
    assert not at.exception and any("Nothing was saved" in e.value for e in at.error)
    assert not any(p["result_json"] for p in store.list_packets(env))


def test_learn_from_this_requests_analysis_only_on_the_click(env, monkeypatch):
    from tests.test_design import many_videos_get, yt_only
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", many_videos_get)
    monkeypatch.setattr(gemini, "ready", lambda: True)
    at = AppTest.from_file(APP, default_timeout=30).run()
    button(at, "Discover videos").click().run()
    assert "auto_analyse" not in at.session_state  # discovery alone never calls a model on a video
    next(b for b in at.button if b.label == "Learn from this").click().run()
    assert at.radio(key="nav").value == "Learnings"
