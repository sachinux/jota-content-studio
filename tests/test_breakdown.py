import copy
import json
import stat

import pytest

from jota import config, connectors, learn, store

NOTES = "My note says the brother hides the biscuit, then slides the larger half back."


@pytest.fixture
def bd_ex():
    return json.loads((config.ROOT / "examples" / "breakdown.example.json").read_text())


def setup(env, notes=NOTES):
    ref, _ = learn.save_ref(env, "https://www.instagram.com/reel/Cabc12345/")
    sid = learn.start_session(env, ref, ["liked_dont_know_why"])
    if notes:
        learn.update_session(env, sid, answer=("first", notes))
    return ref, sid


def fit(d, sid, ref):
    d = copy.deepcopy(d)
    d["session_id"], d["reference_id"] = sid, f"R{ref}"
    return d


def test_example_is_valid_and_covers_fourteen_dimensions(env, bd_ex):
    ref, sid = setup(env)
    rep = learn.preview_breakdown(env, sid, json.dumps(fit(bd_ex, sid, ref)))
    assert rep.ok, rep.errors
    assert len(learn.DIMENSIONS) == 14 and set(bd_ex["dimensions"]) == set(learn.DIMENSIONS)
    assert learn.breakdown_counts(rep.data) == {"your_notes": 3, "assumption": 1, "unknown": 10}


def test_invented_evidence_is_rejected(env, bd_ex):
    ref, sid = setup(env)
    d = fit(bd_ex, sid, ref)
    d["dimensions"]["hook"]["evidence"] = "a dog barks at the camera"
    rep = learn.preview_breakdown(env, sid, json.dumps(d))
    assert not rep.ok and any("not in your notes" in e for e in rep.errors)
    with pytest.raises(store.StoreError):
        learn.save_breakdown(env, sid, json.dumps(d))
    assert env.execute("SELECT COUNT(*) FROM breakdowns").fetchone()[0] == 0


def test_quote_matching_ignores_case_and_punctuation(env, bd_ex):
    ref, sid = setup(env)
    d = fit(bd_ex, sid, ref)
    d["dimensions"]["hook"]["evidence"] = "The brother HIDES the biscuit,"
    assert learn.preview_breakdown(env, sid, json.dumps(d)).ok


@pytest.mark.parametrize("mut,msg", [
    (lambda d: d["dimensions"]["camera_movement"].update(basis="your_notes", finding="Handheld.", evidence=""), "Schema"),
    (lambda d: d["dimensions"]["camera_movement"].update(finding="Guess"), "Schema"),            # unknown must be empty
    (lambda d: d["dimensions"]["curiosity"].update(basis="assumption", finding="x", follow_up=""), "Schema"),
    (lambda d: d["dimensions"].pop("shareability"), "Schema"),
    (lambda d: d["dimensions"].update(extra={"basis": "unknown", "finding": "", "evidence": "", "follow_up": "q"}), "Schema"),
    (lambda d: d["dimensions"]["hook"].update(finding=" ".join(["word"] * 41)), "over 40 words"),
    (lambda d: d.update(summary=" ".join(["w"] * 61)), "summary is over"),
    (lambda d: d.update(session_id="L20200101-000000-abcd"), "session_id"),
    (lambda d: d.update(reference_id="R99"), "reference_id"),
    (lambda d: d.update(status="needs_observation"), "every dimension unknown"),
])
def test_rejections(env, bd_ex, mut, msg):
    ref, sid = setup(env)
    d = fit(bd_ex, sid, ref)
    mut(d)
    rep = learn.preview_breakdown(env, sid, json.dumps(d))
    assert not rep.ok and any(msg in e for e in rep.errors), rep.errors


def test_takeaway_cannot_claim_notes_when_nothing_else_does(env, bd_ex):
    ref, sid = setup(env)
    d = fit(bd_ex, sid, ref)
    for k in ("hook", "storytelling"):
        d["dimensions"][k] = {"basis": "unknown", "finding": "", "evidence": "", "follow_up": "What did you see?"}
    rep = learn.preview_breakdown(env, sid, json.dumps(d))
    assert not rep.ok and any("Creative takeaway" in e for e in rep.errors)


def test_no_notes_means_no_breakdown_and_no_packet(env, bd_ex):
    ref, sid = setup(env, notes=None)
    with pytest.raises(store.StoreError):
        learn.export_learning_packet(env, sid, "breakdown")
    rep = learn.preview_breakdown(env, sid, json.dumps(fit(bd_ex, sid, ref)))
    assert not rep.ok and any("Insufficient evidence" in e for e in rep.errors)


def test_breakdown_packet_is_separate_private_and_immutable(env):
    ref, sid = setup(env)
    p = learn.export_learning_packet(env, sid, "breakdown")
    assert p.name == "breakdown-packet.md" and not learn.learning_packet_path(sid, "card").exists()
    text = p.read_text()
    assert (config.CONTEXT_DIR / "Breakdown-Prompt.md").read_text().rstrip() in text
    assert (config.CONTEXT_DIR / "Breakdown.schema.json").read_text().rstrip() in text
    assert "approved_lessons" not in text and "instagram.com" not in text and "Cabc12345" not in text and "igsh" not in text
    before = p.read_text()
    assert learn.export_learning_packet(env, sid, "breakdown").read_text() == before
    with pytest.raises(store.StoreError, match="follow-up"):
        learn.update_session(env, sid, answer=("turn", "more"))
    # the card can still be requested for the same locked session
    card = learn.export_learning_packet(env, sid, "card")
    assert card.name == "packet.md" and store.list_packets(env) == []


def test_save_once_and_survive_restart(env, bd_ex):
    from jota import db
    ref, sid = setup(env)
    text = json.dumps(fit(bd_ex, sid, ref))
    learn.save_breakdown(env, sid, text)
    with pytest.raises(store.StoreError):
        learn.save_breakdown(env, sid, text)
    env.close()
    c2 = db.connect()
    assert learn.breakdown_counts(json.loads(learn.get_breakdown(c2, sid)["payload_json"]))["your_notes"] == 3
    learn.delete_breakdown(c2, sid)
    assert learn.get_breakdown(c2, sid) is None
    c2.close()


def test_instructions_come_from_start_here():
    assert learn.learning_instruction(kind="breakdown").startswith("Read my newest unreviewed exports/learning/<session_id>/breakdown-packet.md")
    assert learn.learning_instruction(kind="card").startswith("Read my newest unreviewed exports/learning/<session_id>/packet.md")


def test_taste_summary_counts_only_my_own_data(env, bd_ex):
    ex = json.loads((config.ROOT / "examples" / "lesson.example.json").read_text())
    from tests.test_learn import make_lesson
    make_lesson(env, 1, lesson_ex=ex)
    make_lesson(env, 2, "rejected", tags=("sound",), lesson_ex=ex)
    t = learn.taste_summary(env)
    assert t["references"] == 2 and t["reactions"]["I liked it but don\u2019t know why"] == 2
    assert t["tags"] == {"hook": 1, "sound": 1} and t["verdicts"] == {"agreed": 1, "rejected": 1}


# ---------------------------------------------------------------- connector additions
def test_trending_lane_subscribers_and_hidden_counts():
    def fake(url, p, h):
        if url.endswith("/search"):
            return {"items": [{"id": {"videoId": "a" * 11}}]}
        if url.endswith("/channels"):
            return {"items": [{"id": "UC" + "x" * 10, "statistics": {"subscriberCount": "5000"}},
                              {"id": "UC" + "y" * 10, "statistics": {"hiddenSubscriberCount": True}}]}
        items = [dict(id=("a" * 11) if "chart" not in p else ("t" * 10 + str(p["videoCategoryId"])[-1]), contentDetails={"duration": "PT20S"},
                      status={"privacyStatus": "public"}, snippet={"title": "x", "channelId": "UC" + "x" * 10 if "chart" not in p else "UC" + "y" * 10})]
        return {"items": items}
    r = connectors.discover(fetch=fake, key="k", include_trending=True)
    lanes = {x["lane"] for x in r["rows"]}
    assert "Trending" in lanes and "Popular" in lanes
    pop = next(x for x in r["rows"] if x["lane"] == "Popular")
    hid = next(x for x in r["rows"] if x["lane"] == "Trending")
    assert pop["subscribers"] == 5000 and hid["subscribers"] is None


def test_trending_failure_is_a_partial_error_not_a_crash():
    def fake(url, p, h):
        if "chart" in p:
            raise RuntimeError("HTTP 400.")
        return {"items": []}
    r = connectors.discover(fetch=fake, key="k", include_trending=True)
    assert len([e for e in r["errors"] if e.startswith("Trending chart")]) == 3 and r["rows"] == []


def test_save_secret_merges_without_touching_other_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# keep me\nAPIFY_TOKEN=abc\nYOUTUBE_API_KEY=\n")
    connectors.save_secret("YOUTUBE_API_KEY", " AIza-fake-key_123 ", env)
    lines = env.read_text().splitlines()
    assert lines == ["# keep me", "APIFY_TOKEN=abc", "YOUTUBE_API_KEY=AIza-fake-key_123"]
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert connectors.secret("YOUTUBE_API_KEY", env) in ("AIza-fake-key_123", __import__("os").environ.get("YOUTUBE_API_KEY", "").strip())


@pytest.mark.parametrize("name,val", [("YOUTUBE_API_KEY", "has space"), ("YOUTUBE_API_KEY", ""), ("YOUTUBE_API_KEY", "a\nb"),
                                       ("PATH", "x"), ("YOUTUBE_API_KEY", "x" * 400)])
def test_save_secret_rejects_bad_input(tmp_path, name, val):
    with pytest.raises(RuntimeError):
        connectors.save_secret(name, val, tmp_path / ".env")
    assert not (tmp_path / ".env").exists()
