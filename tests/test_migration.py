import json
import sqlite3

import pytest

from jota import config, db, store
from tests.conftest import make_brief, retarget


def build_v1(path):
    """A genuine 1.0/1.1 database with a reviewed idea and a decision."""
    conn = sqlite3.connect(path)
    conn.executescript(db.SCHEMA)
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()


def test_fresh_install_is_current_and_not_backed_up(env):
    assert env.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    names = {r[0] for r in env.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"briefs", "sources", "snapshots", "packets", "ideas", "decisions", "lib_refs", "learn_sessions", "lessons", "app_meta", "breakdowns", "post_results"} <= names
    assert not (config.DATA_DIR / "backups").exists()


def test_existing_v1_database_is_backed_up_then_migrated_with_data_intact(tmp_path, monkeypatch, example_ideas):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "exports")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "jota.db")
    (tmp_path / "data").mkdir()
    build_v1(config.DB_PATH)
    # fill it through the old schema only
    old = sqlite3.connect(config.DB_PATH)
    old.execute("PRAGMA foreign_keys=ON")
    old.execute("INSERT INTO briefs (goal, product, created_at, updated_at) VALUES ('emotion','JOTA biscuits','t','t')")
    old.execute("INSERT INTO packets (id, brief_id, version, goal, product, data_json, sha256, created_at, result_json) "
                "VALUES ('P1',1,1,'emotion','JOTA biscuits','{}','x','t','{}')")
    old.execute("INSERT INTO ideas (packet_id, idea_id, rank, format_id, medium, hook, title, payload_json) "
                "VALUES ('P1','I1',1,'47','static','Tere liye bada wala.','The bigger half','{}')")
    old.execute("INSERT INTO decisions (packet_id, idea_row_id, verdict, reason, decided_at) VALUES ('P1',1,'approve','Shootable','t')")
    old.commit()
    old.close()

    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT title FROM ideas").fetchone()[0] == "The bigger half"
    assert conn.execute("SELECT verdict, reason FROM decisions").fetchone()[:] == ("approve", "Shootable")
    assert conn.execute("SELECT lesson_id FROM briefs").fetchone()[0] is None
    backups = list((config.DATA_DIR / "backups").glob("jota-v1-*.db"))
    assert len(backups) == 1
    b = sqlite3.connect(backups[0])
    assert b.execute("PRAGMA user_version").fetchone()[0] == 1
    assert b.execute("SELECT COUNT(*) FROM ideas").fetchone()[0] == 1
    b.close()
    conn.close()
    db.connect().close()  # reopening does not back up or migrate again
    assert len(list((config.DATA_DIR / "backups").glob("*.db"))) == 1


def test_failed_migration_rolls_back_and_keeps_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "jota.db")
    (tmp_path / "data").mkdir()
    build_v1(config.DB_PATH)
    monkeypatch.setattr(db, "MIGRATION_V3", db.MIGRATION_V3 + ["THIS IS NOT SQL"])
    with pytest.raises(sqlite3.Error):
        db.connect()
    raw = sqlite3.connect(config.DB_PATH)
    assert raw.execute("PRAGMA user_version").fetchone()[0] == 1
    assert "lib_refs" not in {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
    raw.close()
    assert list((config.DATA_DIR / "backups").glob("*.db"))


def test_newer_or_unversioned_database_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "x.db")
    raw = sqlite3.connect(tmp_path / "x.db")
    raw.execute("CREATE TABLE stranger (a)")
    raw.commit()
    raw.close()
    with pytest.raises(RuntimeError, match="no schema version"):
        db.connect()
    raw = sqlite3.connect(tmp_path / "y.db")
    raw.execute("PRAGMA user_version = 9")
    raw.close()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "y.db")
    with pytest.raises(RuntimeError, match="newer"):
        db.connect()


def test_v2_database_is_backed_up_and_upgraded_with_lessons_intact(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "jota.db")
    (tmp_path / "data").mkdir()
    raw = sqlite3.connect(config.DB_PATH)
    for stmt in db._v1_statements() + db.MIGRATION_V2:
        raw.execute(stmt)
    raw.execute("PRAGMA user_version = 2")
    raw.execute("INSERT INTO lib_refs (platform, content_id, url, origin, saved_at) VALUES ('instagram','Cabc12345','u','manual','t')")
    raw.commit()
    raw.close()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT content_id FROM lib_refs").fetchone()[0] == "Cabc12345"
    assert "breakdown_exported_at" in [r[1] for r in conn.execute("PRAGMA table_info(learn_sessions)")]
    assert len(list((config.DATA_DIR / "backups").glob("jota-v2-*.db"))) == 1
    conn.close()


def test_v3_database_is_backed_up_and_gains_analysis_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data" / "jota.db")
    (tmp_path / "data").mkdir()
    raw = sqlite3.connect(config.DB_PATH)
    for stmt in db._v1_statements() + db.MIGRATION_V2 + db.MIGRATION_V3:
        raw.execute(stmt)
    raw.execute("PRAGMA user_version = 3")
    raw.execute("INSERT INTO lib_refs (platform, content_id, url, origin, saved_at) VALUES ('youtube','4G8GPhvmvkI','u','manual','t')")
    raw.commit()
    raw.close()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT content_id FROM lib_refs").fetchone()[0] == "4G8GPhvmvkI"
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"analyses", "analysis_lessons", "analysis_adaptations"} <= names
    assert len(list((config.DATA_DIR / "backups").glob("jota-v3-*.db"))) == 1
    conn.close()
