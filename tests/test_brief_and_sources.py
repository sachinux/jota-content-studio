import pytest

from jota import store
from tests.conftest import make_brief


def test_empty_database_has_no_records(env):
    assert store.list_briefs(env) == [] and store.list_packets(env) == []


@pytest.mark.parametrize("goal", ["awareness", "attention", "product_promotion", "emotion"])
def test_all_four_goals_export(env, goal):
    bid = make_brief(env, goal=goal, feeling="Affection" if goal == "emotion" else "")
    pid = store.export_packet(env, bid)
    assert store.packet_data(store.get_packet(env, pid))["brief"]["goal"] == goal


def test_block_export_without_goal_product_or_source(env):
    with pytest.raises(store.StoreError, match="goal"):
        store.export_packet(env, make_brief(env, goal=None))
    with pytest.raises(store.StoreError, match="product"):
        store.export_packet(env, make_brief(env, product=""))
    with pytest.raises(store.StoreError, match="reference"):
        store.export_packet(env, make_brief(env, link=None))


def test_emotion_requires_feeling(env):
    with pytest.raises(store.StoreError, match="feeling"):
        store.export_packet(env, make_brief(env, feeling=""))


def test_drafts_persist_across_connections(env):
    from jota import db
    bid = make_brief(env, goal="attention", feeling="")
    env.close()
    c2 = db.connect()
    b = store.get_brief(c2, bid)
    assert b["goal"] == "attention" and b["occasion"] == "Late-night snack"
    assert len(store.list_sources(c2, bid)) == 1
    c2.close()


def test_manual_link_with_notes_and_no_metrics(env):
    bid = make_brief(env, link=None)
    store.add_source(env, bid, "https://www.instagram.com/reel/Cabc12345/", notes="Quiet gesture, no sound.")
    assert env.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 0


def test_alternate_links_collapse(env):
    bid = make_brief(env, link=None)
    store.add_source(env, bid, "https://youtu.be/dQw4w9WgXcQ", notes="n")
    with pytest.raises(store.StoreError, match="already"):
        store.add_source(env, bid, "https://www.youtube.com/shorts/dQw4w9WgXcQ", notes="n")


def test_notes_required_and_wrong_host_rejected(env):
    bid = make_brief(env, link=None)
    with pytest.raises(store.StoreError):
        store.add_source(env, bid, "https://www.instagram.com/reel/Cabc12345/", notes="  ")
    with pytest.raises(store.StoreError):
        store.add_source(env, bid, "https://evil.com/reel/Cabc12345/", notes="x")


def test_null_and_zero_stay_distinct(env):
    bid = make_brief(env, link=None)
    sid = store.add_source(env, bid, "https://www.instagram.com/reel/Cabc12345/", notes="n",
                           metrics={"views": store.parse_count("", "v"), "likes": store.parse_count("0", "l")})
    row = store.snapshots_for(env, sid)[0]
    assert row["views"] is None and row["likes"] == 0
    pid = store.export_packet(env, bid)
    m = store.packet_data(store.get_packet(env, pid))["sources"][0]["metrics"]
    assert m["views"] is None and m["likes"] == 0
    assert "views unknown" in store.packet_data(store.get_packet(env, pid))["sources"][0]["evidence_gaps"]


def test_snapshots_are_appended_never_replaced(env):
    bid = make_brief(env, link=None)
    sid = store.add_source(env, bid, "https://www.instagram.com/reel/Cabc12345/", notes="n", metrics={"views": 10})
    store.add_snapshot(env, sid, {"views": 25})
    assert [s["views"] for s in store.snapshots_for(env, sid)] == [10, 25]


def test_at_most_ten_sources(env):
    bid = make_brief(env, link=None)
    for n in range(10):
        store.add_source(env, bid, f"https://www.instagram.com/reel/Cabc{n:05d}/", notes="n")
    with pytest.raises(store.StoreError, match="at most"):
        store.add_source(env, bid, "https://www.instagram.com/reel/Czzzz99999/", notes="n")


@pytest.mark.parametrize("raw", ["-1", "1.5", "abc", "1e3"])
def test_bad_counts_rejected(raw):
    with pytest.raises(store.StoreError):
        store.parse_count(raw, "views")
