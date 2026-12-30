"""Drive the real Streamlit script headlessly for each UI state."""
import json
import re
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from jota import config, connectors, learn, store, youtube
from tests.conftest import make_brief, retarget

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def fresh():
    return AppTest.from_file(APP, default_timeout=30).run()


def go(at, page):
    at.radio(key="nav").set_value(page).run()
    assert not at.exception, at.exception
    return at


def texts(at):
    out = []
    for kind in ("info", "warning", "error", "success", "markdown", "caption", "header", "subheader"):
        out += [e.value for e in getattr(at, kind)]
    return " ".join(out).replace("\\", "")


def manual(at):
    at.radio(key="mode").set_value("Manual").run()
    assert not at.exception, at.exception
    return at


def body(at):
    """Page markdown without the trusted logo header, so escaping checks look at content only."""
    return " ".join(m.value for m in at.markdown if "jota-header" not in m.value and "<style>" not in m.value)


def yt_only(name, env_file=None):
    if name == "YOUTUBE_API_KEY":
        return "fixture-key"
    raise RuntimeError("not set")


def button(at, label):
    return next(b for b in at.button if b.label == label)


@pytest.fixture
def no_key(monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(connectors.config, "ROOT", Path("/nonexistent-root"))


# ---------------------------------------------------------------- Explore is the default
def test_explore_is_default_and_has_no_gates(env, no_key):
    at = fresh()
    assert not at.exception
    assert at.radio(key="nav").value == "Explore"
    t = texts(at)
    assert "What caught your attention today?" in t
    for label in ("Discover videos", "Learnings", "Create for JOTA"):
        assert not button(at, label).disabled
    assert all(r.key in ("nav", "mode") for r in at.radio)  # no goal chooser on Explore
    assert store.list_briefs(env) == [] and store.list_packets(env) == [] and learn.list_refs(env) == []


def test_discover_without_key_is_unverified_not_faked(env, no_key):
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception
    assert any("YOUTUBE_API_KEY" in w.value for w in at.warning)
    assert not at.dataframe and "Popular" not in " ".join(h.value for h in at.subheader)
    t = texts(at)
    assert "No key set. Unverified." in t and "No public discovery connector" in t
    assert learn.get_meta(env, "youtube_last_search") is None


def fake_get_factory(calls=None, fail_search_after=None):
    def fake(url, params, headers):
        if calls is not None:
            calls.append(params.get("q") or "videos")
        if url.endswith("/search"):
            if fail_search_after is not None and sum(1 for c in calls if c != "videos") > fail_search_after:
                raise RuntimeError("HTTP 429. Check API access, key restrictions and quota.")
            base = {"viewCount": 0, "date": 100}[params["order"]]
            return {"items": [{"id": {"videoId": f"vid{base + n:08d}"[:11]}} for n in range(2)]}
        if url.endswith("/channels"):
            return {"items": []}
        ids = params["id"].split(",") if "id" in params else []  # trending charts return nothing in this fixture
        return {"items": [dict(id=i, contentDetails={"duration": "PT30S"}, status={"privacyStatus": "public"},
                               snippet={"title": "<b>Hidden [likes](http://evil)</b>", "channelTitle": "Chan", "channelId": "UCfixture0001", "publishedAt": "2026-12-28T00:00:00Z"},
                               statistics={"viewCount": "1500"}) for i in ids]}
    return fake


def test_discover_live_flow_with_fixture_shows_raw_counts_and_honest_status(env, monkeypatch):
    calls = []
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", fake_get_factory(calls))
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception, at.exception
    assert len(calls) == 8  # 3 searches, 1 details batch, 3 trending charts, 1 subscriber batch. Never more.
    t = texts(at)
    assert "views: 1,500" in t and "likes: hidden or unavailable" in t
    assert "Review queue" in t  # two results per lane is too few to rank, so nothing is scored or invented
    assert "Not enough data" in t and "Nothing here is a trend" in t
    shown = body(at)
    assert "<b>" not in shown and "](http://evil)" not in shown
    status = " ".join(m.value for m in at.markdown)
    assert "Relevance check pending" in status and "Live and verified" not in status
    button(at, "I opened a link and it was relevant").click().run()
    assert "Live and verified." in texts(at)
    # a rerun must not search again
    at.run()
    assert len(calls) == 8


def test_partial_failure_is_shown_and_not_marked_live(env, monkeypatch):
    calls = []
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", fake_get_factory(calls, fail_search_after=1))
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception
    assert any("HTTP 429" in w.value for w in at.warning)
    assert "Live and verified" not in texts(at) and "Last search failed" in texts(at)


def test_offline_failure(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", yt_only)

    def boom(*a):
        raise RuntimeError("Connection or response error. Check service access.")
    monkeypatch.setattr(connectors, "get", boom)
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception and any("Connection" in w.value for w in at.warning)
    assert not at.dataframe


def test_save_a_reel_with_no_metadata_then_reaction_opens_entry(env):
    at = manual(fresh())
    button(at, "Save a Reel").click().run()
    at.text_input[0].set_value("https://www.instagram.com/reel/Cabc12345/?igsh=TRACK")
    at.multiselect[0].set_value(["liked_dont_know_why"])
    button(at, "Save").click().run()
    assert not at.exception, at.exception
    assert at.radio(key="nav").value == "Learnings"
    ref = learn.list_refs(env)[0]
    assert ref["url"] == "https://www.instagram.com/reel/Cabc12345/"
    s = learn.sessions_for(env, ref["id"])[0]
    assert json.loads(s["reactions_json"]) == ["liked_dont_know_why"]
    assert store.list_briefs(env) == [] and store.list_packets(env) == []
    t = texts(at)
    assert "What happened first?" in t and learn.LOCAL_EXERCISE in t  # one question, plus the local exercise


def test_saving_same_reel_again_reopens_same_entry(env):
    learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    at = manual(fresh())
    button(at, "Save a Reel").click().run()
    at.text_input[0].set_value("https://instagram.com/reel/Cabc12345/?utm_source=x")
    button(at, "Save").click().run()
    assert len(learn.list_refs(env)) == 1 and "already saved" in texts(at)


def test_bad_link_shows_error_and_saves_nothing(env):
    at = manual(fresh())
    button(at, "Save a Reel").click().run()
    at.text_input[0].set_value("https://evil.com/reel/Cabc12345/")
    button(at, "Save").click().run()
    assert any("instagram.com and youtube.com" in e.value for e in at.error) and learn.list_refs(env) == []


# ---------------------------------------------------------------- Learn flow end to end
def test_learn_flow_from_bookmark_to_saved_lesson_and_restart(env, tmp_path):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["liked_dont_know_why"])
    at = go(fresh(), "Learnings")
    assert button(at, "Ask for a learning card").disabled  # a link and a reaction alone cannot request a card
    at.text_area[0].set_value("My note says the brother hides the biscuit, then slides the larger half back.")
    button(at, "Save answer").click().run()
    assert not at.exception, at.exception
    btn = button(at, "Ask for a learning card")
    assert not btn.disabled
    btn.click().run()
    assert "Ready for Claude Code" in " ".join(m.value for m in at.markdown)
    assert any("Read my newest unreviewed exports/learning/" in c.value for c in at.code)
    # Claude Code writes lesson.json beside the packet
    d = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    d.update(session_id=sid, reference_id=f"R{ref}")
    learn.lesson_file_path(sid).write_text(json.dumps(d))
    button(at, "Load lesson.json from the packet folder").click().run()
    assert "One possible explanation" in " ".join(m.value for m in at.markdown)
    assert button(at, "Save lesson").disabled  # no verdict chosen yet
    at.radio(key=f"vd_{sid}").set_value("agreed").run()
    at.multiselect(key=f"tags_{sid}").set_value(["emotion"]).run()
    button(at, "Save lesson").click().run()
    assert not at.exception, at.exception
    assert [l["verdict"] for l in learn.current_lessons(env)] == ["agreed"]
    # restart: a brand new session of the app sees it
    at2 = go(fresh(), "Learnings")
    assert any("L1" in e.label for e in at2.expander) and "An action that contradicts" in texts(at2)


def test_invalid_lesson_json_shows_error_and_saves_nothing(env):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["moved_on"])
    learn.update_session(env, sid, answer=("first", "Nothing much."))
    learn.export_learning_packet(env, sid)
    at = go(fresh(), "Learnings")
    at.text_area(key=f"lesson_text_{sid}").set_value("{broken").run()
    assert any("Import failed" in e.value for e in at.error)
    assert env.execute("SELECT COUNT(*) FROM lessons").fetchone()[0] == 0


def test_hostile_lesson_text_is_escaped(env):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["moved_on"])
    learn.update_session(env, sid, answer=("first", "My note says <b>bold</b> biscuit."))
    d = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    d.update(session_id=sid, reference_id=f"R{ref}", lesson="<img src=x onerror=alert(1)> [a](http://evil) :red[x]")
    d["observations"] = ["My note says <script>alert(1)</script> biscuit"]
    learn.save_lesson(env, sid, json.dumps(d), "agreed", tags=["hook"])
    at = go(fresh(), "Learnings")
    shown = body(at)
    assert not re.search(r"(?<!\\)<(script|img)", shown) and "](http://evil)" not in shown


def test_library_pattern_after_three_and_counterexample(env):
    from tests.test_learn import make_lesson
    ex = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    for n in (1, 2, 3):
        make_lesson(env, n, lesson_ex=ex)
    make_lesson(env, 4, "rejected", lesson_ex=ex)
    at = go(fresh(), "Learnings")
    at.radio(key="learn_view").set_value("Library").run()
    assert not at.exception
    t = texts(at)
    assert "Tentative pattern" in t and "3 distinct references" in t and "not statistical proof" in t
    button(at, "Show something different").click().run()
    assert not at.exception


def test_try_this_for_jota_requires_confirmation_and_declining_creates_nothing(env):
    from tests.test_learn import make_lesson
    ex = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    ref, lid = make_lesson(env, 1, lesson_ex=ex)
    at = go(fresh(), "Learnings")
    assert store.list_briefs(env) == []
    assert not any(b.label == "Create brief" for b in at.button)  # the form stays closed until you choose to try it
    button(at, "Try this for JOTA").click().run()
    create = button(at, "Create brief")
    assert create.disabled  # nothing chosen: no default goal, no product
    assert at.radio(key=f"tg_{lid}").value is None
    assert any("Suggested goal" in m.value and "Feel something" in m.value for m in at.markdown)
    assert store.list_briefs(env) == [] and store.list_packets(env) == []
    at.radio(key=f"tg_{lid}").set_value("attention").run()  # a different goal than suggested
    at.selectbox(key=f"tp_{lid}").set_value("Gud").run()
    button(at, "Create brief").click().run()
    assert not at.exception, at.exception
    assert at.radio(key="nav").value == "Create for JOTA"
    b = store.list_briefs(env)[0]
    assert (b["goal"], b["product"], b["lesson_id"]) == ("attention", "Gud", lid)
    assert store.list_packets(env) == []  # exporting is still a separate, deliberate step
    assert any("Carrying lesson" in i.value for i in at.info)


# ---------------------------------------------------------------- Create flow still works
def create_page(at):
    return go(at, "Create for JOTA")


def test_create_goal_has_no_default_and_export_blocked(env):
    store.create_brief(env)
    at = create_page(fresh())
    goal = next(r for r in at.radio if (r.key or "").endswith("_goal"))
    assert goal.value is None
    assert button(at, "Export packet").disabled and "Choose a goal" in texts(at)


def test_create_empty_state(env):
    at = create_page(fresh())
    assert "No brief yet." in texts(at) and store.list_briefs(env) == []


def test_awaiting_analysis_failed_import_then_saved(env, example_ideas):
    bid = make_brief(env)
    pid = store.export_packet(env, bid)
    at = create_page(fresh())
    assert any("Awaiting analysis" in m.value for m in at.markdown)
    at.text_area(key=f"paste_{pid}").set_value("{broken").run()
    assert "Import failed" in texts(at) and store.get_packet(env, pid)["result_json"] is None
    d = retarget(example_ideas, pid)
    at.text_area(key=f"paste_{pid}").set_value(json.dumps(d)).run()
    assert "Valid." in texts(at)
    button(at, "Save to this packet").click().run()
    assert store.get_packet(env, pid)["result_json"] is not None and not at.exception


def test_hostile_idea_text_is_escaped_in_ui(env, example_ideas):
    bid = make_brief(env)
    pid = store.export_packet(env, bid)
    d = retarget(example_ideas, pid)
    d["ideas"][0]["title"] = "<img src=x onerror=alert(1)> [click](http://evil) **bold**"
    d["ideas"][0]["viewer_response"] = ":red[x] $$x$$"
    store.save_result(env, pid, json.dumps(d))
    at = create_page(fresh())
    assert not at.exception
    shown = body(at)
    assert not re.search(r"(?<!\\)<img", shown) and "](http://evil)" not in shown


def test_create_discovery_disabled_without_key(env, monkeypatch):
    monkeypatch.setattr("jota.youtube.load_key", lambda *a, **k: None)
    store.create_brief(env)
    at = create_page(fresh())
    assert button(at, "Search YouTube").disabled and "No YouTube key set" in texts(at)


def test_create_discovery_flow_with_mock_transport(env, monkeypatch):
    ids = [f"vid{n:08d}"[:11] for n in range(6)]

    def handler(req):
        p = req.url.path
        if p.endswith("/search"):
            return httpx.Response(200, json={"items": [{"id": {"videoId": i}} for i in ids]})
        if p.endswith("/videos"):
            return httpx.Response(200, json={"items": [{
                "id": i, "snippet": {"publishedAt": "2026-12-27T10:00:00Z", "title": f"<b>t{n}</b>", "channelId": "C1", "channelTitle": "Chan"},
                "contentDetails": {"duration": "PT30S"},
                "statistics": {"viewCount": str(1000 * (n + 1)), "likeCount": str(10 * (n + 1)), "commentCount": "1"}} for n, i in enumerate(ids)]})
        return httpx.Response(200, json={"items": [{"id": "C1", "statistics": {"subscriberCount": "5000"}}]})

    real = youtube.Client
    monkeypatch.setattr(youtube, "Client", lambda key, **kw: real(key, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr("jota.youtube.load_key", lambda *a, **k: "test-key")
    store.create_brief(env)
    at = create_page(fresh())
    button(at, "Search YouTube").click().run()
    assert not at.exception, at.exception
    assert any("Short video candidates" in c.value for c in at.caption) and len(at.dataframe) >= 1


# ---------------------------------------------------------------- 1.3 additions
def many_videos_get(url, params, headers):
    if url.endswith("/search"):
        return {"items": [{"id": {"videoId": f"v{params['order'][0]}{n:09d}"[:11]}} for n in range(12)]}
    if url.endswith("/channels"):
        return {"items": [{"id": "UCfixture0001", "statistics": {"subscriberCount": "20000"}}]}
    if "chart" in params:
        return {"items": []}
    ids = params["id"].split(",")
    return {"items": [dict(id=i, contentDetails={"duration": "PT25S"}, status={"privacyStatus": "public"},
                           snippet={"title": f"Clip {n}", "channelTitle": "Chan", "channelId": "UCfixture0001",
                                    "publishedAt": "2026-12-28T00:00:00Z"},
                           statistics={"viewCount": str(1000 * (n + 1)), "likeCount": str(40 * (n + 1)), "commentCount": str(3 * (n + 1))})
                      for n, i in enumerate(ids)]}


def test_explore_ranks_within_each_search_and_explains(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", yt_only)
    monkeypatch.setattr(connectors, "get", many_videos_get)
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception, at.exception
    t = texts(at)
    assert "#1 \u00b7 score" in t and "reliability: Medium" in t
    assert any(e.label == "Why this was picked" for e in at.expander)
    body = " ".join(m.value for m in at.markdown).replace("\\", "")
    assert "ahead of" in body and "views per hour" in body and "One search is not a trend" in body
    assert "highest possible from a single fetch" in body


def test_key_entry_saves_locally_and_never_shows_the_key(env, no_key, tmp_path, monkeypatch):
    monkeypatch.setattr(connectors.config, "ROOT", tmp_path)
    at = fresh()
    field = next(t for t in at.text_input if "YouTube API key" in t.label)
    assert field.proto.type == 1  # masked password input
    field.set_value("AIza-test-key-12345")
    button(at, "Save key").click().run()
    assert not at.exception, at.exception
    assert (tmp_path / ".env").read_text() == "YOUTUBE_API_KEY=AIza-test-key-12345\n"
    assert "AIza-test-key-12345" not in texts(at) + " ".join(str(e.value) for e in at.text_input)
    assert not any("YouTube API key" in t.label for t in at.text_input)  # field disappears once a key exists


def test_breakdown_flow_labels_evidence(env):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["liked_dont_know_why"])
    learn.update_session(env, sid, answer=("first", "My note says the brother hides the biscuit, then slides the larger half back."))
    at = go(fresh(), "Learnings")
    button(at, "Ask for a full breakdown").click().run()
    assert any("breakdown-packet.md" in c.value or "Read my newest" in c.value for c in at.code)
    d = json.loads((config.ROOT / "examples" / "breakdown.example.json").read_text())
    d.update(session_id=sid, reference_id=f"R{ref}")
    learn.result_file_path(sid, "breakdown").write_text(json.dumps(d))
    button(at, "Load breakdown.json from the packet folder").click().run()
    t = texts(at)
    assert "3 from your notes" in t and "1 AI assumptions" in t and "10 not known yet" in t
    assert "AI assumption, not seen" in t and "Your words" in t and "Rewatch question" in t
    button(at, "Save breakdown").click().run()
    assert not at.exception and learn.get_breakdown(env, sid) is not None
    assert "Breakdowns" in " ".join(h.value for h in at.subheader)


def test_invented_breakdown_evidence_blocked_in_ui(env):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["moved_on"])
    learn.update_session(env, sid, answer=("first", "A man walks in."))
    learn.export_learning_packet(env, sid, "breakdown")
    d = json.loads((config.ROOT / "examples" / "breakdown.example.json").read_text())
    d.update(session_id=sid, reference_id=f"R{ref}")
    at = go(fresh(), "Learnings")
    at.text_area(key=f"bd_text_{sid}").set_value(json.dumps(d)).run()
    assert any("Import failed" in e.value for e in at.error) and learn.get_breakdown(env, sid) is None


def test_taste_summary_shown_in_library(env):
    from tests.test_learn import make_lesson
    ex = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    make_lesson(env, 1, lesson_ex=ex)
    at = go(fresh(), "Learnings")
    at.radio(key="learn_view").set_value("Library").run()
    t = texts(at)
    assert "My taste so far" in " ".join(e.label for e in at.expander) and "describe you, not an audience" in t
    assert "I liked it but don\u2019t know why \u00d7 1" in t


def test_log_a_post_result_after_approval(env, example_ideas):
    from datetime import date, datetime, timezone
    bid = make_brief(env)
    pid = store.export_packet(env, bid)
    store.save_result(env, pid, json.dumps(retarget(example_ideas, pid)))
    idea = store.list_ideas(env, pid)[0]
    at = create_page(fresh())
    assert "After posting" not in texts(at)  # nothing to log until an idea is approved
    store.record_decision(env, pid, idea["id"], "approve", "Shootable.")
    at = create_page(fresh())
    assert "After posting" in texts(at)
    at.date_input[-1].set_value(datetime.now(timezone.utc).date())
    fields = {t.label: t for t in at.text_input}
    fields["Metric"].set_value("replies naming affection")
    fields["Value"].set_value("7")
    fields["Denominator"].set_value("reach")
    fields["Denominator value"].set_value("1200")
    button(at, "Save result").click().run()
    assert not at.exception, at.exception
    row = store.results_for_idea(env, idea["id"])[0]
    assert (row["metric"], row["value"], row["denominator_value"]) == ("replies naming affection", 7.0, 1200.0)
    assert "replies naming affection" in texts(at)



# ---------------------------------------------------------------- 1.3 modes and logo
def test_logo_header_uses_the_supplied_wordmark(env):
    at = fresh()
    header = next(m.value for m in at.markdown if "data:image/svg+xml" in m.value)
    assert "data:image/svg+xml;base64," in header and "Content Studio" in header
    import base64
    raw = base64.b64decode(header.split("base64,")[1].split('"')[0]).decode()
    assert raw == (config.ROOT / "assets" / "jota-wordmark.svg").read_text()
    assert "<script" not in raw.lower()


def test_default_is_automated_without_manual_inputs(env, no_key):
    at = fresh()
    assert at.radio(key="mode").value == "Automated"
    labels = [b.label for b in at.button]
    assert "Discover videos" in labels and "Save a Reel" not in labels
    assert not any("link" in t.label.lower() for t in at.text_input) and not any(e.label == "Filters (optional)" for e in at.expander)
    assert "Automated: the app plans the searches" in texts(at)


def test_manual_mode_adds_link_and_topic_controls_and_is_remembered(env, no_key):
    at = manual(fresh())
    labels = [b.label for b in at.button]
    assert "Save a Reel" in labels and any(e.label == "Filters (optional)" for e in at.expander)
    assert learn.get_meta(env, "mode")[0] == "Manual"
    again = fresh()  # a brand new session remembers the choice
    assert again.radio(key="mode").value == "Manual" and "Save a Reel" in [b.label for b in again.button]
    again.radio(key="mode").set_value("Automated").run()
    assert learn.get_meta(env, "mode")[0] == "Automated" and "Save a Reel" not in [b.label for b in again.button]


def test_automated_discover_runs_with_no_inputs_and_also_reads_a_configured_dataset(env, monkeypatch):
    seen = {"apify": 0, "yt": 0}

    def get(url, params, headers):
        if "apify.com" in url:
            seen["apify"] += 1
            assert headers["Authorization"].startswith("Bearer ")
            return [{"url": "https://www.instagram.com/reel/Cimp000001/?igsh=x"}, {"url": "https://www.instagram.com/p/nope/"}]
        seen["yt"] += 1
        return many_videos_get(url, params, headers)
    monkeypatch.setattr(connectors, "secret", lambda name, env_file=None: "fixture")
    monkeypatch.setattr(connectors, "get", get)
    at = fresh()
    button(at, "Discover videos").click().run()
    assert not at.exception, at.exception
    t = texts(at)
    assert seen["apify"] == 1 and seen["yt"] > 0
    assert "Imported Instagram links" in t and "Not live Instagram discovery" in t and "Imported Reel link, unverified" in t
    assert "#1 \u00b7 score" in t
    button(at, "Save to library").click().run()  # first card is a YouTube result; imported ones use their own keys
    assert not at.exception


def test_imported_link_saves_as_imported_not_manual(env, monkeypatch):
    monkeypatch.setattr(connectors, "secret", lambda name, env_file=None: "fixture")
    monkeypatch.setattr(connectors, "get", lambda url, p, h: [{"url": "https://www.instagram.com/reel/Cimp000001/"}] if "apify" in url else many_videos_get(url, p, h))
    at = fresh()
    button(at, "Discover videos").click().run()
    next(b for b in at.button if b.key == "imp_0").click().run()
    assert learn.list_refs(env)[0]["origin"] == "imported"


# ---------------------------------------------------------------- tooltips, guide, first-run banner
def test_every_tooltip_key_used_exists_and_is_short():
    import re
    from ui.tips import T
    used = set()
    for f in ("app.py", "ui/explore.py", "ui/learnings.py", "ui/create.py"):
        used |= set(re.findall(r'help=T\["([a-z_]+)"\]', (config.ROOT / f).read_text()))
    assert used and used <= set(T), used - set(T)
    assert all(len(v.split()) <= 30 for v in T.values())
    assert not any(w in " ".join(T.values()).lower() for w in ("guarantee", "will go viral", "proven"))


def test_main_controls_carry_tooltips(env, no_key):
    at = fresh()
    assert "quota" in button(at, "Discover videos").help
    assert "Automated" in at.radio(key="mode").help
    manual(at)
    assert "Copy link" in " ".join(str(getattr(w, "help", "")) for w in at.button) or button(at, "Save a Reel").help


def test_goal_tooltip_on_create_heading(env):
    store.create_brief(env)
    at = create_page(fresh())
    assert any(s.help and "no default" in s.help for s in at.subheader)


def test_guide_page_renders_the_written_guide(env):
    at = go(fresh(), "Guide")
    t = texts(at)
    assert "Your first session" in t and "Before you start" in t and "Written for" not in t
    assert at.radio(key="nav").options[-1] == "Settings"


def test_first_run_banner_shows_dismisses_and_stays_dismissed(env):
    at = fresh()
    assert any("First time here?" in i.value for i in at.info)
    button(at, "Not now").click().run()
    assert not any("First time here?" in i.value for i in at.info)
    assert not any("First time here?" in i.value for i in fresh().info)  # remembered


def test_open_the_guide_from_banner_marks_it_seen(env):
    at = fresh()
    button(at, "Open the Guide").click().run()
    assert at.radio(key="nav").value == "Guide" and learn.get_meta(env, "guide_seen")
    assert not any("First time here?" in i.value for i in go(at, "Explore").info)


def test_guide_names_only_controls_that_exist():
    """Drift guard: every button or tab the guide tells you to click must exist in the UI source."""
    import re
    guide = (config.ROOT / "docs" / "GUIDE.md").read_text()
    source = " ".join((config.ROOT / f).read_text() for f in ("app.py", "ui/explore.py", "ui/learnings.py", "ui/create.py", "ui/analyse.py", "ui/analysis_view.py"))
    assert 'f"Ask for a {label}"' in source and '"learning card"' in source and '"full breakdown"' in source
    source += " Ask for a learning card Ask for a full breakdown"  # built from one template in ui/learnings.py
    named = ["Discover videos", "Save a Reel", "Save key", "Learn from this", "Save for later", "Open original",
             "New learning session", "Ask for a learning card", "Ask for a full breakdown", "Try this for JOTA", "Save lesson",
             "Create ideas for JOTA", "Which goals fit JOTA?", "Generate ideas with Gemini", "Use ChatGPT or Claude Code instead",
             "Export packet", "Record decision", "After posting", "Why this was picked", "Choose and track", "Ideas",
             "Load lesson.json from the packet folder", "Load ideas.json from the packet folder", "Agree", "Correct it", "Reject", "Save privately",
             "Approved", "Revise", "Rejected", "Analyse this video", "Save to my library", "Run a fresh analysis",
             "Scene timeline", "Why this is interesting", "What I can learn", "What makes it work", "How I could apply it", "Not for JOTA"]
    for label in named:
        assert label in guide, f"guide no longer mentions {label}"
        assert label in source, f"guide mentions {label} but the UI has no such control"
    assert "Save to this packet" in guide and "Save to this packet" in source
    assert re.search(r"Agree\W+Correct it\W+Reject\W+(?:or\W+)?Save privately", guide.replace("**", "").replace(",", " "))
