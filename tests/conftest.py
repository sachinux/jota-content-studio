import copy
import json
from pathlib import Path

import pytest

from jota import config, db, store

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "exports")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "jota.db")
    conn = db.connect()
    yield conn
    conn.close()


@pytest.fixture
def example_brief():
    return json.loads((ROOT / "examples" / "brief.json").read_text())


@pytest.fixture
def example_ideas():
    return json.loads((ROOT / "examples" / "ideas.json").read_text())


def make_brief(conn, goal="emotion", product="JOTA biscuits", feeling="Affection", link="https://www.instagram.com/reel/Cabc12345/",
               notes="Fictional test. One person quietly leaves the larger portion for another.", truths=("JOTA biscuits are the chosen product",)):
    bid = store.create_brief(conn)
    store.save_brief(conn, bid, goal=goal, product=product, feeling=feeling, language="Hinglish", audience="Siblings",
                     occasion="Late-night snack", crew="two people", location="Kitchen", time_budget="1 hour",
                     constraints="Kitchen, phone, two people, existing props", truths=list(truths))
    if link:
        store.add_source(conn, bid, link, notes=notes)
    return bid


@pytest.fixture
def packet(env):
    """A real exported packet. Ideas use the packet's real ID."""
    bid = make_brief(env)
    pid = store.export_packet(env, bid)
    return pid


def retarget(ideas, pid):
    d = copy.deepcopy(ideas)
    d["packet_id"] = pid
    return d


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """Any Gemini call a test forgot to mock fails to connect instead of using the real key. Mock transports ignore the host."""
    from jota import gemini
    monkeypatch.setattr(gemini, "BASE", "http://127.0.0.1:9/")


@pytest.fixture(autouse=True)
def no_background_worker(monkeypatch):
    """Tests drive the queue by hand. The real thread would read the real database."""
    monkeypatch.setattr(config, "AUTO_WORKER", False)
