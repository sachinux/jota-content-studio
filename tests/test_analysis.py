"""Gemini video analysis: validation rules, cache, failure handling, privacy. No real network calls."""
import copy
import json
from pathlib import Path

import httpx
import pytest

from jota import analysis, config, connectors, db, gemini, learn
from jota.formats import load_formats

FIX = Path(__file__).parent / "fixtures" / "analysis.real.json"
KEY = "AQ.test-secret-key-never-log"
VID = "4G8GPhvmvkI"


def good() -> dict:
    return json.loads(FIX.read_text(encoding="utf-8"))


def check(d, comments=None):
    return analysis.validate_analysis(json.dumps(d), comments or [])


@pytest.fixture
def key(monkeypatch):
    real = connectors.secret

    def fake(name, env_file=None):
        if name == "GEMINI_API_KEY":
            return KEY
        return real(name, env_file) if name != "YOUTUBE_API_KEY" else (_ for _ in ()).throw(RuntimeError("not set"))
    monkeypatch.setattr(connectors, "secret", fake)
    monkeypatch.setattr(connectors, "has_secret", lambda n: n == "GEMINI_API_KEY")


def ref_for(conn, link=f"https://www.youtube.com/shorts/{VID}"):
    rid, _ = learn.save_ref(conn, link, "manual")
    return learn.get_ref(conn, rid)


def reply(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"totalTokenCount": 10}}


def client(*responses, log=None):
    """responses: (status, json) in order. The last one repeats."""
    seq = list(responses)

    def handler(request: httpx.Request):
        if log is not None:
            log.append(request)
        status, body = seq.pop(0) if len(seq) > 1 else seq[0]
        return httpx.Response(status, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


# ------------------------------------------------------------------ the real fixture and the schema
def test_real_output_is_valid():
    r = check(good())
    assert r.ok, r.errors
    assert len(r.data["lessons"]) == 3 and r.data["audience"]["comments_analysed"] == 0


def test_prompt_and_schema_files_exist_and_match():
    t = analysis.prompt_text()
    assert "OBSERVED" in t and "Never invent" in t and '"$defs"' in t
    assert len(analysis.prompt_hash()) == 16


def test_extra_keys_and_bad_json_rejected():
    d = good(); d["bonus"] = 1
    assert not check(d).ok
    assert not analysis.validate_analysis("not json").ok
    assert not analysis.validate_analysis("[]").ok


def test_unavailable_is_valid_and_needs_a_reason():
    ok = {"status": "unavailable", "unavailable_reason": "Video is private", "duration_seconds": None, "language": None}
    assert check(ok).ok
    assert not check({**ok, "unavailable_reason": None}).ok


# ------------------------------------------------------------------ intelligence rules
def mutate(fn, comments=None):
    d = good(); fn(d)
    return check(d, comments)


def test_observed_needs_timestamp():
    r = mutate(lambda d: d["opening"].update(t=None))
    assert any("OBSERVED point needs a timestamp" in e for e in r.errors)


def test_timestamp_beyond_duration_rejected():
    r = mutate(lambda d: d["opening"].update(t="0:50"))
    assert any("beyond" in e for e in r.errors)


def test_backwards_range_rejected():
    r = mutate(lambda d: d["opening"].update(t="0:10-0:05"))
    assert any("forwards" in e for e in r.errors)


def test_psychology_can_never_be_observed():
    r = mutate(lambda d: d["psychology"]["primary_emotion"].update(basis="OBSERVED", t="0:01"))
    assert any("psychology.primary_emotion" in e and "not allowed" in e for e in r.errors)


def test_evidenced_without_comments_rejected():
    r = mutate(lambda d: d["psychology"]["primary_emotion"].update(basis="EVIDENCED", quote="so good"))
    assert any("no comments" in e for e in r.errors)


def test_evidenced_quote_must_be_in_the_comments():
    def make(quote):
        def fn(d):
            d["audience"]["comments_analysed"] = 2
            d["audience"]["purchase_intent"] = [{"basis": "EVIDENCED", "text": "A viewer asks where to buy it.", "t": None, "quote": quote}]
        return fn
    comments = ["Where can I buy this roll?", "Looks great"]
    assert mutate(make("where can i buy this roll"), comments).ok
    r = mutate(make("I want to order ten"), comments)
    assert any("not found in the supplied comments" in e for e in r.errors)


def test_only_evidenced_may_carry_a_quote():
    r = mutate(lambda d: d["opening"].update(quote="hello"))
    assert any("only EVIDENCED" in e for e in r.errors)


def test_comment_count_must_match():
    r = mutate(lambda d: d["audience"].update(comments_analysed=3), ["one", "two"])
    assert any("comments_analysed" in e for e in r.errors)


def test_without_comments_audience_is_unknown_only():
    r = mutate(lambda d: d["audience"].update(recurring_reactions=[{"basis": "INFERRED", "text": "People loved it", "t": None, "quote": None}]))
    assert any("no comments supplied" in e for e in r.errors)


@pytest.mark.parametrize("claim", ["Retention was high after the hook.", "Strong watch time signals.", "A good click-through rate.",
                                   "About 70% of viewers stayed to the end."])
def test_unknowable_metrics_rejected(claim):
    r = mutate(lambda d: d["attention"]["rewatch_potential"].update(basis="INFERRED", text=claim))
    assert any("cannot see" in e for e in r.errors)


def test_unknowable_metric_allowed_when_unknown():
    r = mutate(lambda d: d["attention"]["rewatch_potential"].update(basis="UNKNOWN", t=None, text="Retention is not visible to the app."))
    assert r.ok, r.errors


def test_scene_overlap_and_order():
    def fn(d):
        d["scenes"][2]["start"] = "0:01"
    assert any("overlaps" in e for e in mutate(fn).errors)


def test_scene_past_the_end():
    def fn(d):
        d["scenes"][-1]["end"] = "0:59"
    assert any("beyond" in e for e in mutate(fn).errors)


def test_lessons_must_be_three_and_distinct():
    r = mutate(lambda d: d["lessons"][1].update(technique=d["lessons"][0]["technique"]))
    assert any("repeated" in e for e in r.errors)
    d = good(); d["lessons"].pop()
    assert not check(d).ok


def test_lesson_timestamp_checked():
    assert not mutate(lambda d: d["lessons"][0].update(timestamp="0:55")).ok


def test_long_text_is_an_error_but_slightly_long_is_a_warning():
    long = " ".join(["word"] * 40)
    r = mutate(lambda d: d["why_interesting"][0].update(text=long))
    assert r.ok and any("35" in w for w in r.warnings)
    r = mutate(lambda d: d["why_interesting"][0].update(text=" ".join(["word"] * 80)))
    assert not r.ok


# ------------------------------------------------------------------ run, cache, failures, privacy
def test_run_saves_then_serves_from_cache(env, key):
    ref, log = ref_for(env), []
    c = client((200, reply(json.dumps(good()))), log=log)
    aid, cached = analysis.run_analysis(env, ref, [], client=c)
    assert not cached and len(log) == 1
    aid2, cached2 = analysis.run_analysis(env, ref, [], client=c)
    assert cached2 and aid2 == aid and len(log) == 1  # no second request
    aid3, cached3 = analysis.run_analysis(env, ref, [], force=True, client=c)
    assert not cached3 and aid3 != aid and len(log) == 2
    assert len(analysis.analyses_for_ref(env, ref["id"])) == 2  # versions kept


def test_changed_comments_are_a_new_analysis(env, key):
    ref, log = ref_for(env), []
    d = good(); d["audience"]["comments_analysed"] = 1
    c = client((200, reply(json.dumps(good()))), log=log)
    analysis.run_analysis(env, ref, [], client=c)
    c2 = client((200, reply(json.dumps(d))), log=log)
    _, cached = analysis.run_analysis(env, ref, ["Great video"], client=c2)
    assert not cached and len(log) == 2


def test_request_shape_and_key_handling(env, key):
    ref, log = ref_for(env), []
    analysis.run_analysis(env, ref, ["Nice <b>roll</b>"], client=client((200, reply(json.dumps({**good(), "audience": {**good()["audience"], "comments_analysed": 1}}))), log=log))
    req = log[0]
    assert req.headers["x-goog-api-key"] == KEY and KEY not in str(req.url)
    body = json.loads(req.content)
    parts = body["contents"][0]["parts"]
    assert parts[0]["file_data"]["file_uri"] == f"https://www.youtube.com/watch?v={VID}"
    assert parts[0]["video_metadata"]["end_offset"] == "180s"
    comment_part = parts[2]["text"]
    assert "BEGIN DATA" in comment_part and "untrusted" in comment_part and "<b>" not in comment_part and "\\u003cb\\u003e" in comment_part
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_repair_pass_then_success(env, key):
    ref, log = ref_for(env), []
    bad = good(); bad["opening"]["t"] = None
    c = client((200, reply(json.dumps(bad))), (200, reply(json.dumps(good()))), log=log)
    aid, _ = analysis.run_analysis(env, ref, [], client=c)
    assert len(log) == 2 and aid
    second = json.loads(log[1].content)["contents"][0]["parts"]
    assert "failed validation" in second[-1]["text"] and "needs a timestamp" in second[-1]["text"]


def test_invalid_twice_saves_nothing(env, key):
    ref = ref_for(env)
    bad = good(); bad["opening"]["t"] = None
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(bad)))))
    assert e.value.kind == "invalid" and e.value.details
    assert analysis.analyses_for_ref(env, ref["id"]) == []


def test_unavailable_footage_is_reported_not_saved(env, key):
    ref = ref_for(env)
    un = {"status": "unavailable", "unavailable_reason": "The video is private.", "duration_seconds": None, "language": None}
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(un)))))
    assert e.value.kind == "video" and "private" in str(e.value)
    assert analysis.analyses_for_ref(env, ref["id"]) == []


@pytest.mark.parametrize("status,kind", [(400, "video"), (403, "key"), (401, "key"), (500, "server")])
def test_api_failures_map_to_safe_messages(env, key, status, kind):
    ref = ref_for(env)
    err = {"error": {"message": f"boom {KEY} youtube video", "status": "X"}}
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref, [], client=client((status, err)))
    assert e.value.kind == kind and KEY not in str(e.value) and "boom" not in str(e.value)
    assert analysis.analyses_for_ref(env, ref["id"]) == []


def test_quota_on_every_model_is_a_quota_error(env, key):
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref_for(env), [], client=client((429, {"error": {"message": "quota"}})))
    assert e.value.kind == "quota"


def test_falls_back_to_the_next_model(env, key):
    ref, log = ref_for(env), []
    c = client((503, {"error": {"message": "busy"}}), (200, reply(json.dumps(good()))), log=log)
    aid, _ = analysis.run_analysis(env, ref, [], client=c)
    assert log[0].url.path.endswith("gemini-3.5-flash:generateContent") and log[1].url.path.endswith("gemini-3.5-flash-lite:generateContent")
    assert analysis.get_analysis(env, aid)["model"] == "gemini-3.5-flash-lite"


def test_timeout_is_a_network_error(env, key):
    def boom(request):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref_for(env), [], client=httpx.Client(transport=httpx.MockTransport(boom)))
    assert e.value.kind == "network"


def test_truncated_and_blocked_answers(env, key):
    trunc = {"candidates": [{"content": {"parts": [{"text": "{"}]}, "finishReason": "MAX_TOKENS"}]}
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref_for(env), [], client=client((200, trunc)))
    assert e.value.kind == "incomplete"
    blocked = {"promptFeedback": {"blockReason": "SAFETY"}}
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref_for(env), [], client=client((200, blocked)))
    assert e.value.kind == "blocked"


def test_missing_key_is_a_clear_error(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", lambda n, env_file=None: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, ref_for(env), [], client=client((200, reply("{}"))))
    assert e.value.kind == "key"


def test_instagram_is_refused_without_a_request(env, key):
    log = []
    rid, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    with pytest.raises(analysis.AnalysisError) as e:
        analysis.run_analysis(env, learn.get_ref(env, rid), [], client=client((200, reply("{}")), log=log))
    assert e.value.kind == "input" and log == []


def test_bad_video_id_never_reaches_the_network():
    with pytest.raises(gemini.GeminiError):
        gemini.video_part("not-an-id/../x")


def test_key_never_stored_or_in_the_database(env, key):
    ref = ref_for(env)
    aid, _ = analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(good())))))
    row = analysis.get_analysis(env, aid)
    assert KEY not in json.dumps(dict(row))


def test_comment_cleaning_caps_and_dedupes():
    out = analysis.clean_comments(["  hi   there ", "HI THERE", "", "x" * 500] + [f"c{i}" for i in range(80)])
    assert out[0] == "hi there" and len(out) == analysis.MAX_COMMENTS and len(out[1]) == analysis.MAX_COMMENT_CHARS


# ------------------------------------------------------------------ saved lessons
def test_save_lesson_is_idempotent_and_cascades_with_the_entry(env, key):
    ref = ref_for(env)
    aid, _ = analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(good())))))
    first = analysis.save_lesson(env, aid, 2, "try on my next reel")
    assert analysis.save_lesson(env, aid, 2, "changed note") == first
    rows = analysis.saved_lessons(env)
    assert len(rows) == 1 and rows[0]["note"] == "changed note"
    assert json.loads(rows[0]["payload_json"])["technique"] == good()["lessons"][1]["technique"]
    with pytest.raises(Exception):
        analysis.save_lesson(env, aid, 4)
    learn.delete_ref(env, ref["id"])
    assert analysis.saved_lessons(env) == [] and env.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0


# ------------------------------------------------------------------ JOTA adaptation
def concept(**kw):
    fmt = next(iter(load_formats().values()))
    base = {"format": fmt, "marketing_objective": "Emotion", "creative_concept": "Two flatmates argue over the last piece of gud.",
            "psychological_mechanism": {"basis": "INFERRED", "text": "Small rivalry feels familiar.", "t": None, "quote": None},
            "medium": "Video", "medium_reason": "The back and forth needs timing.", "opening_hook": "Who touched the gud box?",
            "script_or_composition": "One kitchen, two people, a half empty box.", "visual_direction": "Warm window light, handheld.",
            "music": {"mood": "Playful", "genre": "Lo-fi", "bpm": 92, "timing": "Enters at the first reveal"},
            "production_requirements": "Phone, two people, one kitchen.",
            "expected_audience_response": {"basis": "RECOMMENDED", "text": "Aim for a smile and a tag.", "t": None, "quote": None},
            "success_metrics": [{"metric": "Replies naming the feeling", "how_measured": "Count in comments"}],
            "originality_note": "New situation and payoff."}
    base.update(kw)
    return base


def adapt_check(c, goal="emotion", product="Gud"):
    d = {"goal": config.GOALS[goal], "product": product, "concepts": [c]}
    return analysis.validate_adaptation(json.dumps(d), good(), goal, product)


def test_valid_concept_passes():
    r = adapt_check(concept())
    assert r.ok, r.errors


def test_goal_and_product_must_match_the_users_choice():
    d = {"goal": "Awareness", "product": "Gud", "concepts": [concept()]}
    r = analysis.validate_adaptation(json.dumps(d), good(), "emotion", "Gud")
    assert any("you chose" in e for e in r.errors)


def test_unknown_goal_or_product_is_refused(env, key):
    ref = ref_for(env)
    aid, _ = analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(good())))))
    for g, p in (("", "Gud"), ("emotion", ""), ("invented", "Gud")):
        with pytest.raises(analysis.AnalysisError) as e:
            analysis.adapt(env, aid, g, p, client=client((200, reply("{}"))))
        assert e.value.kind == "input"


@pytest.mark.parametrize("change,needle", [
    ({"format": "Made Up Format"}, "not in Formats.md"),
    ({"marketing_objective": "Awareness"}, "marketing_objective"),
    ({"music": None}, "needs music"),
    ({"medium": "Static"}, "no music"),
    ({"psychological_mechanism": {"basis": "OBSERVED", "text": "x", "t": "0:01", "quote": None}}, "INFERRED"),
    ({"expected_audience_response": {"basis": "RECOMMENDED", "text": "Expect 20% more shares", "t": None, "quote": None}}, "no numbers"),
    ({"creative_concept": "A box of gud for \u20b9 80 only."}, "price"),
])
def test_concept_rules(change, needle):
    r = adapt_check(concept(**change))
    assert any(needle in e for e in r.errors), r.errors


def test_static_concept_without_music_passes():
    assert adapt_check(concept(medium="Static", music=None)).ok


def test_copying_the_source_is_rejected():
    line = good()["scenes"][8]["what"] + " " + good()["scenes"][8]["action"]
    r = adapt_check(concept(creative_concept=line))
    assert any("six-word run" in e for e in r.errors)


def test_health_claims_warn_not_block():
    r = adapt_check(concept(visual_direction="Show the protein and immunity story."))
    assert r.ok and any("immunity" in w for w in r.warnings)


def test_adapt_saves_and_never_sends_comments(env, key):
    ref, log = ref_for(env), []
    aid, _ = analysis.run_analysis(env, ref, [], client=client((200, reply(json.dumps(good())))))
    out = {"goal": "Emotion", "product": "Gud", "concepts": [concept()]}
    analysis.adapt(env, aid, "emotion", "Gud", "Hinglish", client=client((200, reply(json.dumps(out))), log=log))
    sent = json.loads(log[0].content)["contents"][0]["parts"][0]["text"]
    assert "Gud" in sent and "Hinglish" in sent and "Feel the Flow" in sent and "audience_comments" not in sent
    assert len(analysis.adaptations_for(env, aid)) == 1
