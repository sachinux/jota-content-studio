import copy
import json

import pytest

from jota import store
from jota.validate import validate_result
from tests.conftest import retarget

PACKET = {
    "packet_id": "TEST-01",
    "brief": {"goal": "emotion", "product": "JOTA biscuits", "feeling": "Affection",
              "truths": ["JOTA biscuits are the chosen product"]},
    "sources": [{"source_id": "S1"}],
}


def run(d, packet=PACKET):
    return validate_result(json.dumps(d), packet)


def video(d):
    return next(i for i in d["ideas"] if i["medium"] == "video")


def static(d):
    return next(i for i in d["ideas"] if i["medium"] == "static")


def test_example_fixture_is_valid(example_ideas):
    r = run(example_ideas)
    assert r.ok, r.errors


def test_malformed_json_and_non_object():
    assert not validate_result("{nope", PACKET).ok
    assert not validate_result("[]", PACKET).ok
    assert not validate_result("   ", PACKET).ok


def test_duplicate_keys_rejected(example_ideas):
    text = json.dumps(example_ideas).replace('"goal": "emotion",', '"goal": "emotion", "goal": "awareness",', 1)
    assert not validate_result(text, PACKET).ok


def test_fenced_json_accepted_with_warning(example_ideas):
    r = validate_result("```json\n" + json.dumps(example_ideas) + "\n```", PACKET)
    assert r.ok and r.warnings


@pytest.mark.parametrize("mut,msg", [
    (lambda d: d.update(packet_id="OTHER"), "packet_id"),
    (lambda d: d.update(goal="awareness"), "goal"),
    (lambda d: d.update(product="Gud"), "product"),
    (lambda d: d["analyses"][0].update(source_id="S9"), "unknown source_id"),
    (lambda d: d["analyses"].append(copy.deepcopy(d["analyses"][0])), "Schema"),
    (lambda d: d["ideas"][0].update(source_ids=["S2"]), "not in this packet"),
    (lambda d: d["shortlist"].__setitem__(1, {"format_id": "47", "hook": "Other"}), "unique"),
    (lambda d: d["ideas"][1].update(format_id="47"), "distinct"),
    (lambda d: d["ideas"][0].update(hook="Tere liye bada wala"), "hook"),
    (lambda d: d["ideas"].reverse(), "rank order"),
    (lambda d: d.update(recommended_id="I2"), "first idea"),
    (lambda d: d.update(recommended_id=None), "first idea"),
    (lambda d: d["ideas"][1].update(id="I1"), "unique"),
    (lambda d: d["ideas"][0].update(emotion="Anger"), "feeling"),
    (lambda d: d["shortlist"][0].update(format_id="51"), "Schema"),
])
def test_semantic_and_schema_rejections(example_ideas, mut, msg):
    d = copy.deepcopy(example_ideas)
    mut(d)
    r = run(d)
    assert not r.ok and any(msg in e for e in r.errors), r.errors


def test_each_source_must_be_analysed():
    r = validate_result(json.dumps(__import__("json").load(open("examples/ideas.json"))),
                        {**PACKET, "sources": [{"source_id": "S1"}, {"source_id": "S2"}]})
    assert any("S2" in e and "missing" in e for e in r.errors)


def test_static_with_music_rejected(example_ideas):
    d = copy.deepcopy(example_ideas)
    static(d)["music"] = video(d)["video"]["music"]
    assert not run(d).ok


def test_video_without_music_rejected(example_ideas):
    d = copy.deepcopy(example_ideas)
    del video(d)["video"]["music"]
    assert not run(d).ok


def test_both_static_and_video_objects_rejected(example_ideas):
    d = copy.deepcopy(example_ideas)
    static(d)["video"] = video(d)["video"]
    assert not run(d).ok


@pytest.mark.parametrize("mut,msg", [
    (lambda v: v["music"].update(bpm_min=100, bpm_max=80), "bpm_min"),
    (lambda v: v["music"]["cues"][-1].update(second=19), "beyond"),
    (lambda v: v["shots"][1].update(start_s=3), "contiguous"),
    (lambda v: v["shots"][0].update(end_s=3), "first shot must end at 2s"),
    (lambda v: v["shots"][0].update(start_s=1), "start at 0s"),
    (lambda v: v["shots"][-1].update(end_s=17), "duration_s"),
    (lambda v: v["shots"][1].update(end_s=2), "end after it starts"),
    (lambda v: v["music"]["cues"].reverse(), "time order"),
    (lambda v: [c.update(kind="start") for c in v["music"]["cues"][1:3]], "\u201cchange\u201d cue"),
    (lambda v: v["shots"][1].pop("start_s"), "Schema"),
    (lambda v: v.update(duration_s=30), "Schema"),
    (lambda v: v["music"].update(search_terms=["only one"]), "Schema"),
])
def test_video_rules(example_ideas, mut, msg):
    d = copy.deepcopy(example_ideas)
    mut(video(d)["video"])
    r = run(d)
    assert not r.ok and any(msg in e for e in r.errors), r.errors


def test_zero_one_and_three_ideas(example_ideas):
    d = copy.deepcopy(example_ideas)
    d.update(ideas=[], shortlist=[], recommended_id=None,
             decision_reason="Every format needs a cast or proof that the brief does not allow. Add a second person and retry.")
    assert run(d).ok
    d["decision_reason"] = "n/a"
    assert not run(d).ok
    # no explanation of shortfall
    one = copy.deepcopy(example_ideas)
    one["ideas"] = one["ideas"][:1]
    one["decision_reason"] = "ok"
    assert not run(one).ok
    one["decision_reason"] = "Only one concept survives because the others repeat the same gesture and need extra cast."
    assert run(one).ok
    # three ideas, five hooks: no shortfall explanation needed beyond schema minimum
    three = copy.deepcopy(example_ideas)
    extra = copy.deepcopy(static(three))
    extra.update(id="I3", format_id="15", hook="Raat ke 11 baje, do plates.", title="Two plates")
    three["ideas"].append(extra)
    three["decision_reason"] = "Static first."
    assert run(three).ok


def test_empty_ideas_with_shortlist_rejected(example_ideas):
    d = copy.deepcopy(example_ideas)
    d.update(ideas=[], recommended_id=None)
    assert not run(d).ok


def test_unknown_truth_is_warning_not_error(example_ideas):
    d = copy.deepcopy(example_ideas)
    d["ideas"][0]["truth_used"] = "Made with real almonds"
    r = run(d)
    assert r.ok and any("truth_used" in w for w in r.warnings)


def test_other_packet_rejected_against_real_packet(env, packet, example_ideas):
    r = store.preview_result(env, packet, json.dumps(example_ideas))  # still says TEST-01
    assert not r.ok and any("packet_id" in e for e in r.errors)
