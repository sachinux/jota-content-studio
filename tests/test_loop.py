import json
import sqlite3

import pytest

from jota import store
from tests.conftest import make_brief, retarget


def counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("packets", "ideas", "decisions")}


def test_preview_does_not_write_and_save_is_transactional(env, packet, example_ideas):
    d = retarget(example_ideas, packet)
    before = counts(env)
    assert store.preview_result(env, packet, json.dumps(d)).ok
    assert counts(env) == before and store.get_packet(env, packet)["result_json"] is None
    assert store.save_result(env, packet, json.dumps(d)) == 2
    assert store.packet_status(store.get_packet(env, packet)) == "analysed"
    assert [i["idea_id"] for i in store.list_ideas(env, packet)] == ["I1", "I2"]


def test_invalid_import_leaves_everything_intact(env, packet, example_ideas):
    store.save_result(env, packet, json.dumps(retarget(example_ideas, packet)))
    snap = counts(env)
    bad = retarget(example_ideas, packet)
    bad["goal"] = "attention"
    with pytest.raises(store.StoreError):
        store.save_result(env, packet, json.dumps(bad))
    with pytest.raises(store.StoreError):
        store.save_result(env, packet, "{broken")
    assert counts(env) == snap


def test_duplicate_import_cannot_overwrite(env, packet, example_ideas):
    d = retarget(example_ideas, packet)
    store.save_result(env, packet, json.dumps(d))
    d2 = json.loads(json.dumps(d))
    d2["ideas"][0]["title"] = "Changed"
    with pytest.raises(store.StoreError):
        store.save_result(env, packet, json.dumps(d2))
    assert store.list_ideas(env, packet)[0]["title"] == "The bigger half"


def test_failure_midway_rolls_back(env, packet, example_ideas, monkeypatch):
    d = retarget(example_ideas, packet)
    env.execute("CREATE TRIGGER boom BEFORE INSERT ON ideas WHEN NEW.idea_id='I2' BEGIN SELECT RAISE(ABORT,'boom'); END")
    with pytest.raises(store.StoreError):
        store.save_result(env, packet, json.dumps(d))
    assert counts(env)["ideas"] == 0 and store.get_packet(env, packet)["result_json"] is None


def test_zero_idea_result_saves_as_no_fit(env, packet, example_ideas):
    d = retarget(example_ideas, packet)
    d.update(ideas=[], shortlist=[], recommended_id=None,
             decision_reason="No format works with one person and no spoken lines. Add a second person and retry.")
    assert store.save_result(env, packet, json.dumps(d)) == 0
    assert store.get_result(store.get_packet(env, packet))["recommended_id"] is None


def test_ideas_file_beside_packet(env, packet, example_ideas):
    assert store.read_ideas_file(packet) is None
    (store.packet_path(packet).parent / "ideas.json").write_text(json.dumps(retarget(example_ideas, packet)))
    assert store.preview_result(env, packet, store.read_ideas_file(packet)).ok


def test_approve_revise_reject_persist_after_restart(env, packet, example_ideas):
    from jota import db
    store.save_result(env, packet, json.dumps(retarget(example_ideas, packet)))
    i1, i2 = store.list_ideas(env, packet)
    with pytest.raises(store.StoreError):
        store.record_decision(env, packet, i1["id"], "approve", "  ")
    store.record_decision(env, packet, i1["id"], "approve", "One person, shootable tonight.")
    store.record_decision(env, packet, i2["id"], "reject", "Needs two people and dialogue.")
    with pytest.raises(store.StoreError, match="change"):
        store.record_decision(env, packet, i1["id"], "revise", "Too plain", "")
    child = store.record_decision(env, packet, i1["id"], "revise", "Make it warmer.", "same goal, one actor, no dialogue")
    assert child and child != packet
    env.close()
    c2 = db.connect()
    got = {d["verdict"]: d["reason"] for d in store.decisions_for_idea(c2, i1["id"])}
    assert got == {"approve": "One person, shootable tonight.", "revise": "Make it warmer."}
    assert store.decisions_for_idea(c2, i2["id"])[0]["reason"] == "Needs two people and dialogue."
    row = store.get_packet(c2, child)
    assert row["parent_packet_id"] == packet and row["version"] == 2
    assert store.packet_path(child).exists()
    text = store.packet_path(child).read_text()
    assert "same goal, one actor, no dialogue" in text and "Tere liye bada wala." in text
    assert store.packet_data(row)["brief"] == store.packet_data(store.get_packet(c2, packet))["brief"]
    c2.close()


def test_prior_feedback_in_next_export_max_five_and_relevant(env, example_ideas):
    # six decided ideas for the same goal/product, one for another goal/product
    pids = []
    for n in range(6):
        bid = make_brief(env)
        pid = store.export_packet(env, bid)
        d = retarget(example_ideas, pid)
        d["ideas"] = d["ideas"][:1]
        d["decision_reason"] = "Only one concept survives because the others repeat the same gesture."
        store.save_result(env, pid, json.dumps(d))
        idea = store.list_ideas(env, pid)[0]
        store.record_decision(env, pid, idea["id"], "reject" if n % 2 else "approve", f"reason {n}")
        pids.append(pid)
    other = make_brief(env, goal="attention", product="Gud", feeling="")
    opid = store.export_packet(env, other)
    next_bid = make_brief(env)
    nxt = store.export_packet(env, next_bid)
    fb = store.packet_data(store.get_packet(env, nxt))["prior_feedback"]
    assert len(fb) == 5
    assert all(f["goal"] == "emotion" and f["product"] == "JOTA biscuits" for f in fb)
    assert [f["reason"] for f in fb] == [f"reason {n}" for n in (5, 4, 3, 2, 1)]
    text = store.packet_path(nxt).read_text()
    assert "reason 5" in text and "reason 0" not in text
    # an unrelated goal and product gets none
    unrelated = make_brief(env, goal="awareness", product="Buffalo Ghee", feeling="")
    assert store.packet_data(store.get_packet(env, store.export_packet(env, unrelated)))["prior_feedback"] == []


def test_production_brief_contains_script_and_cues(env, packet, example_ideas):
    store.save_result(env, packet, json.dumps(retarget(example_ideas, packet)))
    data = store.packet_data(store.get_packet(env, packet))
    ideas = {i["idea_id"]: json.loads(i["payload_json"]) for i in store.list_ideas(env, packet)}
    s = store.production_brief(data, ideas["I1"])
    assert "Line on image: Tere liye bada wala." in s and "Alt text:" in s and "MUSIC" not in s
    v = store.production_brief(data, ideas["I2"])
    for needle in ("2\u20138s", "Key turns", "84\u201392 BPM", "gentle brushed swing instrumental", "8s  change", "Ambient fallback", "Caption:", "Format: 36 Comedy sketch"):
        assert needle in v, needle


# ---------------------------------------------------------------- published results
from datetime import date, datetime, timedelta, timezone


def approved_idea(env, example_ideas):
    bid = make_brief(env)
    pid = store.export_packet(env, bid)
    store.save_result(env, pid, json.dumps(retarget(example_ideas, pid)))
    idea = store.list_ideas(env, pid)[0]
    return pid, idea


def test_results_only_for_approved_ideas(env, example_ideas):
    pid, idea = approved_idea(env, example_ideas)
    with pytest.raises(store.StoreError, match="approved"):
        store.log_result(env, idea["id"], datetime.now(timezone.utc).date(), "instagram", "saves", 10)
    store.record_decision(env, pid, idea["id"], "approve", "Shootable tonight.")
    rid = store.log_result(env, idea["id"], datetime.now(timezone.utc).date(), "instagram", "replies naming affection", 7, 48,
                           link="https://www.instagram.com/reel/Cabc12345/?igsh=x", denominator_label="reach", denominator_value="1,200")
    row = store.results_for_idea(env, idea["id"])[0]
    assert row["post_url"] == "https://www.instagram.com/reel/Cabc12345/" and row["denominator_value"] == 1200 and row["id"] == rid


@pytest.mark.parametrize("kw,msg", [
    ({"value": "-1"}, "negative"), ({"value": "abc"}, "number"), ({"metric": " "}, "Name the metric"),
    ({"denominator_value": "0", "denominator_label": "reach"}, "above zero"), ({"denominator_value": "5"}, "what the denominator"),
    ({"window_hours": 0}, "positive"), ({"posted_on": datetime.now(timezone.utc).date() + timedelta(days=2)}, "future"),
    ({"link": "https://evil.com/reel/Cabc12345/"}, "instagram.com"), ({"platform": "tiktok"}, "Choose"),
])
def test_result_validation(env, example_ideas, kw, msg):
    pid, idea = approved_idea(env, example_ideas)
    store.record_decision(env, pid, idea["id"], "approve", "ok")
    args = dict(posted_on=datetime.now(timezone.utc).date(), platform="instagram", metric="saves", value=5, window_hours=48)
    args.update(kw)
    with pytest.raises(store.StoreError, match=msg):
        store.log_result(env, idea["id"], **args)
    assert store.results_for_idea(env, idea["id"]) == []


def test_zero_is_a_real_result_and_feeds_next_packet_separately_from_reason(env, example_ideas):
    pid, idea = approved_idea(env, example_ideas)
    store.record_decision(env, pid, idea["id"], "approve", "I loved the note.")
    store.log_result(env, idea["id"], datetime.now(timezone.utc).date(), "instagram", "shares", 0, 48, denominator_label="reach", denominator_value=900)
    nxt = store.export_packet(env, make_brief(env))
    fb = store.packet_data(store.get_packet(env, nxt))["prior_feedback"][0]
    assert fb["reason"] == "I loved the note." and fb["measured_results"][0]["value"] == 0.0
    assert fb["measured_results"][0]["denominator"] == "reach" and fb["measured_results"][0]["review_window_hours"] == 48
