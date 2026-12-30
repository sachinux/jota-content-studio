"""Release 1.6: autonomous analysis queue, governance, evidence validation, creative memory, recommendations.
The Gemini payload fixture is a real answer for a real public Short that passed every check."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jota import (analysis, analysis_engine as eng, analysis_queue as aq, config, creative_memory as mem, evidence_validator as ev,
                  gemini, gemini_client, governance, learn, recommendation_engine as rec)
from tests.test_analysis import KEY, client, key, reply  # noqa: F401  (key is a fixture)

FIX = Path(__file__).parent / "fixtures" / "analysis_v2.real.json"
CFG = None


def good2() -> dict:
    return json.loads(FIX.read_text(encoding="utf-8"))


def cfg():
    return governance.load_config()


def vid(n: int) -> str:
    return f"vid{n:08d}"[-11:].replace(" ", "0").ljust(11, "x")[:11]


def item(n: int, duration=25, public=True):
    v = vid(n)
    return {"video_id": v, "url": f"https://www.youtube.com/watch?v={v}", "duration": duration, "public": public}


def ok_client(d=None, log=None):
    return client((200, reply(json.dumps(d or good2()))), log=log)


def mutated(fn):
    d = good2()
    fn(d)
    return d


# ------------------------------------------------------------------ config and no paid fallback

def test_config_parses_and_env_overrides(monkeypatch):
    c = cfg()
    assert c["automation"]["per_discovery"] == 5 and c["automation"]["per_day"] == 15 and c["models"]["paid_fallback"] is False
    monkeypatch.setenv("JOTA_ANALYSIS_PER_DISCOVERY", "2")
    monkeypatch.setenv("JOTA_ANALYSIS_PER_DAY", "9")
    c = cfg()
    assert c["automation"]["per_discovery"] == 2 and c["automation"]["per_day"] == 9


def test_malformed_config_is_refused():
    with pytest.raises(ValueError):
        governance.parse_config("automation:\n  per_day 5\n")
    with pytest.raises(ValueError):
        governance.parse_config("  orphan: 1\n")


def test_paid_fallback_is_refused_and_unknown_models_dropped():
    c = cfg()
    c["models"]["paid_fallback"] = True
    with pytest.raises(gemini_client.PaidFallbackRefused):
        gemini_client.allowed_models(c)
    c["models"]["paid_fallback"] = False
    c["models"]["allowed"] = ["gemini-3.5-flash", "gemini-ultra-paid"]
    assert gemini_client.allowed_models(c) == ["gemini-3.5-flash"]


# ------------------------------------------------------------------ evidence validator

def test_the_real_answer_is_clean():
    v = ev.validate(json.dumps(good2()), [], cfg())
    assert v.clean, v.messages()


@pytest.mark.parametrize("change,needle", [
    (lambda d: d["sections"]["opening_hook"][0].update(timestamp=None), "OBSERVED needs a timestamp"),
    (lambda d: d["sections"]["opening_hook"][0].update(timestamp="0:20-0:40"), "outside the 28 s video"),
    (lambda d: d["sections"]["opening_hook"][0].update(timestamp="0:05-0:02"), "ends before it starts"),
    (lambda d: d["sections"]["opening_hook"][0].update(classification="EVIDENCED", evidence="great hook"), "EVIDENCED needs supplied comments"),
    (lambda d: d["sections"]["psychological_triggers"][0].update(classification="OBSERVED", confidence="High"), "cannot be OBSERVED"),
    (lambda d: d["sections"]["attention_mechanisms"][0].update(insight="Fast cuts raise viewer retention and prevent drop-off."), "cannot know"),
    (lambda d: d["sections"]["creative_lessons"][0].update(classification="INFERRED", alternative_explanation="Another way to see it."), "must be RECOMMENDED"),
    (lambda d: d["sections"]["psychological_triggers"][0].update(confidence="High"), "High confidence is not allowed"),
    (lambda d: d["sections"]["psychological_triggers"][0].update(alternative_explanation=""), "alternative explanation"),
    (lambda d: d["sections"]["psychological_triggers"][0].update(insight="Clear pricing creates a feeling of value in viewers."), "worded as fact"),
    (lambda d: d["sections"]["content_summary"][0].update(evidence=""), "evidence is missing"),
    (lambda d: d["sections"]["attention_mechanisms"][0].update(insight="Engaging content captures attention."), "generic"),
    (lambda d: d["sections"]["attention_mechanisms"][0].update(creative_takeaway="This will go viral for sure."), "as fact"),
])
def test_each_rule_catches_its_failure(change, needle):
    v = ev.validate(json.dumps(mutated(change)), [], cfg())
    assert any(needle in m for m in v.messages()), v.messages()


def test_evidenced_needs_a_quote_that_is_in_the_comments():
    d = mutated(lambda d: d["sections"]["sharing_motivation"][0].update(classification="EVIDENCED", evidence="so relatable", confidence="Medium"))
    assert not any("quote" in m for m in ev.validate(json.dumps(d), ["Honestly so relatable, sent it to my brother"], cfg()).messages())
    assert any("quote was not found" in m for m in ev.validate(json.dumps(d), ["First!"], cfg()).messages())


def test_heat_retention_is_not_mistaken_for_viewer_retention():
    d = mutated(lambda d: d["sections"]["timestamped_observations"][1].update(alternative_explanation="Foil keeps heat retention better."))
    assert ev.validate(json.dumps(d), [], cfg()).clean


def test_missing_section_and_bad_schema_are_fatal_not_patched():
    d = good2()
    del d["sections"]["music_sound"]
    v = ev.validate(json.dumps(d), [], cfg())
    assert not v.usable and v.schema_errors
    assert governance.judge(v, cfg()).status == "failed"
    assert not ev.validate("not json", [], cfg()).usable


def test_repetition_and_contradiction_and_all_unknown_are_flagged():
    d = good2()
    d["sections"]["editing_pacing"][0] = copy.deepcopy(d["sections"]["attention_mechanisms"][0])
    assert any("repeats" in m for m in ev.validate(json.dumps(d), [], cfg()).messages())
    d = good2()
    d["sections"]["music_sound"] = [copy.deepcopy(d["sections"]["music_sound"][0]), copy.deepcopy(d["sections"]["music_sound"][0])]
    d["sections"]["music_sound"][0]["insight"] = "There is no background music at all."
    d["sections"]["music_sound"][1]["insight"] = "An upbeat music track drives the cuts."
    assert any("contradicts itself" in m for m in ev.validate(json.dumps(d), [], cfg()).messages())
    d = good2()
    for sec in d["sections"].values():
        for x in sec:
            x.update(classification="UNKNOWN", confidence="Low", evidence="not available to me", timestamp=None)
    assert any("nothing was actually analysed" in m for m in ev.validate(json.dumps(d), [], cfg()).messages())


def test_unknown_formats_and_prices_are_brand_problems():
    d = mutated(lambda d: d["jota_opportunities"][0].update(format_id="99"))
    assert any("not in Formats.md" in m for m in ev.validate(json.dumps(d), [], cfg()).messages())
    d = mutated(lambda d: d["sections"]["creative_lessons"][0].update(creative_takeaway="Show the price tag Rs 80 big"))
    assert any("price" in w for w in ev.validate(json.dumps(d), [], cfg()).warnings)


def test_judge_ready_partial_failed():
    c = cfg()
    assert governance.judge(ev.validate(json.dumps(good2()), [], c), c).status == "ready"
    d = mutated(lambda d: d["sections"]["psychological_triggers"][0].update(confidence="High"))
    v = ev.validate(json.dumps(d), [], c)
    j = governance.judge(v, c)
    assert j.status == "partial" and any("psychological_triggers" in r for r in j.reasons)
    d = mutated(lambda d: d["sections"]["content_summary"][0].update(evidence=""))
    assert governance.judge(ev.validate(json.dumps(d), [], c), c).status == "failed"


# ------------------------------------------------------------------ queue: limits, duplicates, restarts

def test_pilot_then_five_per_discovery_then_daily_limit(env, key):
    out = aq.enqueue(env, [item(i) for i in range(8)])
    assert out["pilot"] and out["queued"] == 1
    governance.mark_verified(env)
    out = aq.enqueue(env, [item(i) for i in range(10, 18)])
    assert not out["pilot"] and out["queued"] == 5 and any("per-discovery" in r for _, r in out["skipped"])
    out = aq.enqueue(env, [item(i) for i in range(20, 30)])
    assert out["queued"] == 5  # 1 + 5 + 5 = 11 of 15
    out = aq.enqueue(env, [item(i) for i in range(30, 40)])
    assert out["queued"] == 4 and any("daily" in r for _, r in out["skipped"])  # room for 15 - 11 = 4
    assert env.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 15


def test_limits_are_configurable(env, key, monkeypatch):
    monkeypatch.setenv("JOTA_ANALYSIS_PER_DISCOVERY", "2")
    governance.mark_verified(env)
    assert aq.enqueue(env, [item(i) for i in range(6)])["queued"] == 2


def test_reruns_never_duplicate_a_video(env, key):
    governance.mark_verified(env)
    first = aq.enqueue(env, [item(1), item(2)])
    again = aq.enqueue(env, [item(1), item(2)])
    assert first["queued"] == 2 and again["queued"] == 0
    assert env.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 2


def test_auto_saved_videos_are_hidden_until_kept(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1)])
    ref = learn.list_refs(env)[0]
    assert ref["kept"] == 0 and ref["origin"] == "discover"
    learn.keep_ref(env, ref["id"])
    assert learn.list_refs(env)[0]["kept"] == 1


def test_disabled_queues_nothing(env):
    governance.set_enabled(env, False)
    assert aq.enqueue(env, [item(1)])["disabled"] and env.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 0


def test_instagram_and_inaccessible_candidates_are_refused_with_a_reason(env):
    governance.mark_verified(env)
    out = aq.enqueue(env, [item(1, duration=400), item(2, public=False), {"video_id": "bad", "url": "https://www.youtube.com/watch?v=bad", "duration": 10, "public": True}])
    assert out["queued"] == 0 and len(out["skipped"]) == 3
    reasons = " ".join(r for _, r in out["skipped"])
    assert "outside 1 to 180" in reasons and "not public" in reasons and "valid platform video ID" in reasons


# ------------------------------------------------------------------ processing

def run_one(env, c, **kw):
    return aq.run_pending(env, client=c, **kw)


def test_full_success_saves_validated_analysis_memory_and_verifies_pipeline(env, key):
    aq.enqueue(env, [item(1)])
    log = []
    assert run_one(env, ok_client(log=log)) == ["ready"]
    job = env.execute("SELECT * FROM analysis_jobs").fetchone()
    a = env.execute("SELECT * FROM analyses WHERE id=?", (job["analysis_id"],)).fetchone()
    assert job["status"] == "ready" and job["calls"] == 1 and a["schema_version"] == 2 and a["status"] == "ready"
    assert len(log) == 1 and governance.verified(env)
    assert mem.items(env, kind="observed_technique") and mem.items(env, kind="psychological_hypothesis")
    stages = {r["stage"] for r in env.execute("SELECT stage FROM governance_log")}
    assert stages == {"pre", "call", "post"}


def test_second_request_for_the_same_video_reuses_the_analysis(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    log = []
    out = aq.enqueue(env, [item(1)])
    assert out["reused"] == 1 and out["queued"] == 0
    assert run_one(env, ok_client(log=log)) == [] and log == []


def test_invalid_answer_gets_one_repair_then_saves_nothing(env, key):
    bad = json.dumps(mutated(lambda d: d["sections"]["content_summary"][0].update(evidence="")))
    log = []
    aq.enqueue(env, [item(1)])
    assert run_one(env, client((200, reply(bad)), log=log)) == ["failed"]
    assert len(log) == 2  # the answer and exactly one repair request
    assert env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0  # no dummy content
    assert "evidence checks" in env.execute("SELECT reason FROM analysis_jobs").fetchone()[0]
    assert not governance.verified(env)


def test_repair_can_fix_it(env, key):
    bad = json.dumps(mutated(lambda d: d["sections"]["psychological_triggers"][0].update(confidence="High")))
    aq.enqueue(env, [item(1)])
    assert run_one(env, client((200, reply(bad)), (200, reply(json.dumps(good2()))))) == ["ready"]


def test_partial_analysis_keeps_what_passed_and_lists_what_did_not(env, key):
    bad = json.dumps(mutated(lambda d: d["sections"]["psychological_triggers"][0].update(confidence="High")))
    aq.enqueue(env, [item(1)])
    assert run_one(env, client((200, reply(bad)))) == ["partial"]
    a = env.execute("SELECT * FROM analyses").fetchone()
    assert a["status"] == "partial" and "psychological_triggers" in a["issues_json"]
    assert json.loads(a["payload_json"])["sections"]["psychological_triggers"] == []  # the failing point is left out, not rewritten
    assert governance.verified(env)  # a saved partial analysis still proves the pipeline end to end


def test_inaccessible_footage_is_reported_and_not_saved(env, key):
    d = good2()
    d["status"] = "unavailable"
    d["unavailable_reason"] = "The video is private."
    aq.enqueue(env, [item(1)])
    assert run_one(env, client((200, reply(json.dumps(d))))) == ["failed"]
    j = env.execute("SELECT * FROM analysis_jobs").fetchone()
    assert "private" in j["reason"] and env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0


def test_gemini_rejects_the_video_so_nothing_is_saved(env, key):
    aq.enqueue(env, [item(1)])
    assert run_one(env, client((400, {"error": {"message": "Cannot fetch video content from the youtube uri"}}))) == ["failed"]
    assert env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0


def test_quota_pauses_everything_and_resumes_later(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1), item(2)])
    now = datetime.now(timezone.utc)
    out = aq.run_pending(env, client=client((429, {"error": {"message": "quota"}})), now=now)
    assert out == ["quota_reached"]  # the second job is not even attempted
    st = {r["content_id"]: r["status"] for r in env.execute("SELECT content_id, status FROM analysis_jobs")}
    assert sorted(st.values()) == ["queued", "quota_reached"]
    assert governance.quota_blocked_until(env, now) and aq.run_pending(env, client=ok_client(), now=now) == []
    later = now + timedelta(minutes=61)
    assert aq.run_pending(env, client=ok_client(), now=later) == ["ready", "ready"]


def test_daily_budget_is_enforced_before_any_request(env, key):
    c = cfg()
    c["automation"]["per_day"] = 1
    governance.mark_verified(env)
    aq.enqueue(env, [item(1), item(2)])
    log = []
    got = []
    for _ in range(2):
        job = aq.claim(env)
        got.append(aq.process(env, job, client=ok_client(log=log), cfg=c))
    assert got == ["ready", "quota_reached"] and len(log) == 1
    nxt = env.execute("SELECT next_attempt_at FROM analysis_jobs WHERE status='quota_reached'").fetchone()[0]
    assert nxt and nxt > datetime.now(timezone.utc).isoformat()


def test_transient_errors_retry_then_fail_at_the_limit(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1)])
    now = datetime.now(timezone.utc)
    boom = client((500, {"error": {"message": "boom"}}))
    assert aq.run_pending(env, client=boom, now=now) == ["queued"]
    j = env.execute("SELECT * FROM analysis_jobs").fetchone()
    assert j["attempts"] == 1 and j["next_attempt_at"] > now.isoformat(timespec="seconds")
    assert aq.run_pending(env, client=boom, now=now) == []  # backing off
    assert aq.run_pending(env, client=boom, now=now + timedelta(minutes=6)) == ["queued"]  # second attempt, still allowed
    assert aq.run_pending(env, client=boom, now=now + timedelta(minutes=12)) == ["failed"]
    assert env.execute("SELECT attempts, status FROM analysis_jobs").fetchone()[:] == (3, "failed")
    assert aq.enqueue(env, [item(1)])["skipped"][0][1].startswith("failed earlier")


def test_restart_recovers_a_half_finished_job_without_losing_it(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1)])
    job = aq.claim(env)  # the app dies here, mid-analysis
    assert job["status"] == "analysing"
    env.close()
    from jota import db
    c2 = db.connect()
    assert aq.recover(c2) == 1
    assert aq.run_pending(c2, client=ok_client()) == ["ready"]
    assert c2.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 1


def test_two_workers_cannot_claim_the_same_job(env, key):
    governance.mark_verified(env)
    aq.enqueue(env, [item(1)])
    assert aq.claim(env) is not None and aq.claim(env) is None


def test_no_key_means_nothing_is_queued_and_a_running_job_fails_clearly(env, monkeypatch):
    monkeypatch.setattr(gemini, "ready", lambda: False)
    governance.mark_verified(env)
    out = aq.enqueue(env, [item(1)])
    assert out["queued"] == 0 and "No Gemini key" in out["skipped"][0][1]
    monkeypatch.setattr(gemini, "ready", lambda: True)
    aq.enqueue(env, [item(2)])
    monkeypatch.setattr(gemini, "ready", lambda: False)  # the key disappears before the worker gets there
    assert run_one(env, ok_client()) == ["failed"]
    assert "No Gemini key" in env.execute("SELECT reason FROM analysis_jobs").fetchone()[0]
    assert env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0


def test_the_key_and_private_notes_never_reach_logs_or_the_database(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    dump = json.dumps([dict(r) for t in ("governance_log", "analysis_jobs", "analyses", "memory_items") for r in env.execute(f"SELECT * FROM {t}")])
    assert KEY not in dump and "x-goog-api-key" not in dump.lower()


def test_prompt_carries_brand_and_formats_but_no_titles_or_counts(env):
    text = eng.prompt_text()
    assert "Feel the Flow" in text and "01 " in text and "50 " in text
    for banned in ("viewCount", "channelTitle", "subscriber"):
        assert banned not in text


def test_background_worker_starts_once_and_is_off_in_tests():
    assert aq.ensure_worker() is False  # config.AUTO_WORKER is False under test


# ------------------------------------------------------------------ memory and recommendations

def test_memory_is_idempotent_and_separates_the_stores(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    aid = env.execute("SELECT id FROM analyses").fetchone()[0]
    n = env.execute("SELECT COUNT(*) FROM memory_items").fetchone()[0]
    assert mem.record_analysis(env, aid) == 0 and env.execute("SELECT COUNT(*) FROM memory_items").fetchone()[0] == n
    snap = mem.snapshot(env)
    assert set(snap) == {"observed_techniques", "psychological_hypotheses", "storytelling_patterns", "personal_preferences",
                         "approved_learnings", "rejected_recommendations", "published_performance"}
    assert all(i["kind"] == "psychological_hypothesis" and i["classification"] in ("INFERRED", "EVIDENCED") for i in snap["psychological_hypotheses"])


def test_an_ai_hypothesis_is_never_promoted_to_verified_knowledge(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    h = mem.items(env, kind="psychological_hypothesis")[0]
    mem.decide(env, h["id"], "approved")
    after = env.execute("SELECT * FROM memory_items WHERE id=?", (h["id"],)).fetchone()
    assert after["status"] == "approved" and after["kind"] == "psychological_hypothesis"
    assert "verified" not in " ".join(mem.STATUS_LABEL.values()).replace("not verified", "")
    assert "not verified fact" in mem.STATUS_LABEL["approved"]
    with pytest.raises(mem.MemoryError_):
        mem.decide(env, h["id"], "verified")


def test_rejected_recommendations_steer_future_suggestions(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    aid = env.execute("SELECT id FROM analyses").fetchone()[0]
    before = rec.opportunities(env, aid)
    assert before and all(o["basis"] == "RECOMMENDED" for o in before)
    mem.reject_recommendation(env, before[0]["key"], aid, "jota_opportunities")
    assert not [o for o in rec.opportunities(env, aid) if o["key"] == before[0]["key"]]
    assert before[0]["key"] in mem.rejected_texts(env)


def test_goal_suggestions_never_select_a_goal(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    aid = env.execute("SELECT id FROM analyses").fetchone()[0]
    goals = rec.suggest_goals(env, aid)
    assert goals and all(g["goal"] in config.GOALS and g["basis"] == "INFERRED" for g in goals)
    from jota import store
    assert store.list_briefs(env) == []  # suggesting created nothing and chose nothing


def test_brief_from_a_v2_analysis_has_labelled_notes_and_no_goal(env, key):
    from jota import generate, store
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    aid = env.execute("SELECT id FROM analyses").fetchone()[0]
    bid = generate.brief_from_analysis(env, aid)
    b = store.get_brief(env, bid)
    assert b["goal"] is None and b["product"] == ""
    notes = store.list_sources(env, bid)[0]["notes"]
    assert "AI video analysis by Gemini" in notes and "Techniques:" in notes


def test_saving_a_v2_lesson_reaches_the_library_shape(env, key):
    aq.enqueue(env, [item(1)])
    run_one(env, ok_client())
    aid = env.execute("SELECT id FROM analyses").fetchone()[0]
    analysis.save_lesson(env, aid, 2)
    ls = json.loads(analysis.saved_lessons(env)[0]["payload_json"])
    assert {"technique", "what_creator_did", "timestamp", "difficulty", "how_to_practise"} <= set(ls)


# ------------------------------------------------------------------ the real app: Discover -> queue -> analysis on the card

from streamlit.testing.v1 import AppTest  # noqa: E402
from tests.test_app_smoke import APP, body, button, many_videos_get, texts, yt_only  # noqa: E402


def gemini_and_youtube(monkeypatch):
    def secret(name, env_file=None):
        if name in ("YOUTUBE_API_KEY", "GEMINI_API_KEY"):
            return "k" * 39
        raise RuntimeError("no")
    monkeypatch.setattr(connectors_mod(), "secret", secret)
    monkeypatch.setattr(connectors_mod(), "get", many_videos_get)

    def fake(parts, **k):
        return gemini.Reply(json.dumps(good2()), "gemini-test", {"totalTokenCount": 9})
    monkeypatch.setattr(gemini, "generate", fake)


def connectors_mod():
    from jota import connectors
    return connectors


def discover(monkeypatch):
    gemini_and_youtube(monkeypatch)
    at = AppTest.from_file(APP, default_timeout=60).run()
    button(at, "Discover videos").click().run()
    assert not at.exception, at.exception
    return at


def test_first_discover_queues_a_single_pilot_video(env, monkeypatch):
    at = discover(monkeypatch)
    assert env.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 1
    assert "first one as a pilot" in texts(at) and "Queued" in texts(at)


def test_after_the_pilot_five_are_queued_and_all_five_finish(env, monkeypatch):
    governance.mark_verified(env)
    at = discover(monkeypatch)
    assert env.execute("SELECT COUNT(*) FROM analysis_jobs WHERE status='queued'").fetchone()[0] == 5
    assert at.session_state["explore_result"]["auto"]["queued"] == 5
    assert aq.run_pending(env) == ["ready"] * 5
    assert env.execute("SELECT COUNT(*) FROM analyses WHERE schema_version=2").fetchone()[0] == 5


def test_ready_analysis_shows_default_blocks_and_expanders_on_the_card(env, monkeypatch):
    governance.mark_verified(env)
    gemini_and_youtube(monkeypatch)
    at = AppTest.from_file(APP, default_timeout=60).run()
    button(at, "Discover videos").click().run()
    aq.run_pending(env)
    at.run()  # the page refreshes (the live fragment triggers this in the browser)
    t = body(at).replace("\\", "")
    for h in ("Why this is interesting", "What makes it work", "What I can learn", "How I could apply it"):
        assert h in t
    labels = [e.label for e in at.expander]
    for want in ("Scene-by-scene breakdown", "Psychology", "Creative execution", "Evidence and uncertainty",
                 "JOTA adaptation opportunities", "Advanced: governance and usage"):
        assert want in labels
    assert "Ready" in t and not any(b.label == "Analyse this video" for b in at.button)  # no per-video button was needed


def test_disabled_automation_queues_nothing_and_says_so(env, monkeypatch):
    governance.set_enabled(env, False)
    at = discover(monkeypatch)
    assert env.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 0
    assert "Auto-analysis is off" in texts(at)


def test_quota_state_is_visible_and_nothing_is_billed(env, monkeypatch):
    governance.mark_verified(env)
    gemini_and_youtube(monkeypatch)
    at = AppTest.from_file(APP, default_timeout=60).run()
    button(at, "Discover videos").click().run()
    monkeypatch.setattr(gemini, "generate", lambda *a, **k: (_ for _ in ()).throw(gemini.GeminiError("quota", "q")))
    aq.run_pending(env)
    at.run()
    assert any("quota reached" in w.value.lower() and "Nothing is billed" in w.value for w in at.warning)
    assert "Quota reached" in body(at)


def test_failed_job_shows_a_reason_not_dummy_content(env, monkeypatch):
    governance.mark_verified(env)
    gemini_and_youtube(monkeypatch)
    bad = json.dumps(mutated(lambda d: d["sections"]["content_summary"][0].update(evidence="")))
    monkeypatch.setattr(gemini, "generate", lambda *a, **k: gemini.Reply(bad, "gemini-test", {}))
    at = AppTest.from_file(APP, default_timeout=60).run()
    button(at, "Discover videos").click().run()
    aq.run_pending(env)
    at.run()
    assert "Failed" in body(at) and "evidence checks" in texts(at)
    assert env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0


def test_notebook_hides_auto_saved_videos_until_asked(env, monkeypatch):
    governance.mark_verified(env)
    at = discover(monkeypatch)
    from tests.test_app_smoke import go
    go(at, "Learnings")
    assert "Nothing saved yet" in texts(at)
    assert any("auto-analysed" in c.label for c in at.checkbox)
    at.checkbox(key="show_auto").check().run()
    assert not at.exception and "Entry" in " ".join(s.label for s in at.selectbox)


def test_settings_automation_tab_shows_limits_and_toggles(env):
    at = AppTest.from_file(APP, default_timeout=30).run()
    from tests.test_app_smoke import go
    go(at, "Guide")
    assert "Automation" in [t.label for t in at.tabs]
    assert "5" in texts(at) and "15" in texts(at) and "A paid fallback does not exist" in texts(at)
    at.toggle(key="auto_on").set_value(False).run()
    assert not governance.enabled(env, cfg())


def test_only_one_worker_can_own_a_database(tmp_path):
    a = aq._lock_file(tmp_path / ".w.lock")
    assert a is not None and aq._lock_file(tmp_path / ".w.lock") is None  # a second worker is refused
    a.close()
    b = aq._lock_file(tmp_path / ".w.lock")
    assert b is not None
    b.close()


def test_gemini_text_after_the_json_is_ignored():
    from jota import gemini
    out = gemini._first_object('Here you go:\n{"a": {"b": 1}}\n{"a": 2} trailing words')
    assert out == '{"a": {"b": 1}}'
    assert gemini._first_object("not json at all") == "not json at all"
