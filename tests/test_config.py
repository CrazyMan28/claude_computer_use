"""ccu config: own paths/port (never the original), token generation, rotation."""

from __future__ import annotations

import importlib

import pytest
import yaml


@pytest.fixture
def cfgmod(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    from claude_computer_use import config

    return importlib.reload(config)


def test_defaults_are_ccu_specific(cfgmod):
    cfg = cfgmod.load_config()
    assert cfg["port"] == 8830 != 8794  # 8794 is the original engine
    assert cfg["host"] == "127.0.0.1"
    assert cfgmod.config_file().parent.name == "home"
    assert len(cfg["bearer_token"]) >= 32


def test_default_paths_do_not_touch_other_servers(monkeypatch):
    monkeypatch.delenv("CCU_HOME", raising=False)
    monkeypatch.delenv("CCU_DATA_DIR", raising=False)
    from claude_computer_use import config

    assert config.config_dir().name == ".ccu"
    assert config.data_dir().name == "ccu"
    assert ".computer-use" not in str(config.config_dir())


def test_token_is_persisted_and_stable(cfgmod):
    t1 = cfgmod.get_bearer_token()
    assert cfgmod.get_bearer_token() == t1
    on_disk = yaml.safe_load(cfgmod.config_file().read_text())
    assert on_disk["bearer_token"] == t1


def test_rotate_and_save(cfgmod):
    t1 = cfgmod.get_bearer_token()
    t2 = cfgmod.rotate_token()
    assert t2 != t1 and cfgmod.get_bearer_token() == t2
    cfgmod.save_config({"port": 8840})
    assert cfgmod.get_server_config() == ("127.0.0.1", 8840)


def test_a_reader_never_sees_half_a_file(cfgmod):
    """Or it would take the tokens for missing, and make new ones."""
    import threading
    import time

    first, stop, seen = cfgmod.load_config()["bearer_token"], threading.Event(), set()

    def read():
        while not stop.is_set():
            seen.add(cfgmod.load_config()["bearer_token"])
            time.sleep(0.001)

    readers = [threading.Thread(target=read) for _ in range(3)]
    for t in readers:
        t.start()
    for i in range(60):
        cfgmod.save_config({"port": 9000 + i})
    stop.set()
    for t in readers:
        t.join()
    assert seen == {first} and cfgmod.load_config()["port"] == 9059
    assert [p.name for p in cfgmod.config_file().parent.iterdir()] == ["config.yaml"]


def test_empty_token_is_regenerated(cfgmod):
    cfgmod.config_file().parent.mkdir(parents=True)
    cfgmod.config_file().write_text(yaml.safe_dump({"bearer_token": ""}))
    assert cfgmod.get_bearer_token()
