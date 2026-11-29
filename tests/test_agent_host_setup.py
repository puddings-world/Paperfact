"""Connecting Antigravity writes only agy's own two files, and only what is needed."""

import json
from datetime import datetime

import pytest

from paper_daily import agent_host_setup as setup
from paper_daily import integration_config

ENTRY = {"command": "paperfact-cli", "args": ["mcp", "--workspace", "W"]}
NOW = datetime(2026, 11, 29, 16, 30, 5)


@pytest.fixture(autouse=True)
def entry(monkeypatch):
    monkeypatch.setattr(
        integration_config, "host_config", lambda: {"mcpServers": {"paperfact": dict(ENTRY)}}
    )
    monkeypatch.setattr(setup, "host_config", integration_config.host_config)


def test_a_first_connection_creates_the_entry_and_the_skill(tmp_path):
    done = setup.connect_antigravity(tmp_path, NOW)
    config_path, skill_path = setup.antigravity_paths(tmp_path)
    assert (done.config_path, done.skill_path) == (config_path, skill_path)
    assert config_path == tmp_path / ".gemini" / "config" / "mcp_config.json"
    assert json.loads(config_path.read_text(encoding="utf-8")) == {
        "mcpServers": {"paperfact": ENTRY}
    }
    skill = skill_path.read_text(encoding="utf-8")
    assert skill.startswith("---\nname: paperfact-mcp\ndescription: ")
    for tool in (
        "research.tasks.pending",
        "research.dive.task",
        "research.dive.save",
        "research.citations.task",
        "research.citations.save",
        "research.ask.task",
        "research.ask.save",
        "papers.read",
        "imports.commit",
    ):
        assert tool in skill
    assert done.config_written and done.skill_written and done.backup_path is None


def test_other_servers_and_extra_fields_survive_and_the_old_file_is_backed_up(tmp_path):
    config_path, _ = setup.antigravity_paths(tmp_path)
    config_path.parent.mkdir(parents=True)
    before = {
        "theme": "dark",
        "mcpServers": {
            "hub": {"command": "hub", "env": {"TOKEN": "secret"}},
            "paperfact": {"command": "old", "args": [], "disabled": True, "timeout": 9},
        },
    }
    config_path.write_text(json.dumps(before), encoding="utf-8")
    done = setup.connect_antigravity(tmp_path, NOW)
    after = json.loads(config_path.read_text(encoding="utf-8"))
    assert after["theme"] == "dark" and after["mcpServers"]["hub"] == before["mcpServers"]["hub"]
    assert after["mcpServers"]["paperfact"] == {**ENTRY, "timeout": 9}
    assert done.backup_path.name == "mcp_config.json.paperfact-20261129-163005.bak"
    assert json.loads(done.backup_path.read_text(encoding="utf-8")) == before
    assert not list(config_path.parent.glob("*.paperfact-tmp"))


def test_connecting_again_changes_nothing(tmp_path):
    setup.connect_antigravity(tmp_path, NOW)
    config_path, skill_path = setup.antigravity_paths(tmp_path)
    stamps = config_path.stat().st_mtime_ns, skill_path.stat().st_mtime_ns
    done = setup.connect_antigravity(tmp_path, NOW)
    assert not done.config_written and not done.skill_written and done.backup_path is None
    assert (config_path.stat().st_mtime_ns, skill_path.stat().st_mtime_ns) == stamps
    assert not list(config_path.parent.glob("*.bak"))


def test_a_byte_order_mark_is_read(tmp_path):
    config_path, _ = setup.antigravity_paths(tmp_path)
    config_path.parent.mkdir(parents=True)
    config_path.write_text('{"mcpServers": {}}', encoding="utf-8-sig")
    setup.connect_antigravity(tmp_path, NOW)
    assert json.loads(config_path.read_text(encoding="utf-8"))["mcpServers"]["paperfact"] == ENTRY


@pytest.mark.parametrize("text", ["{not json", "[]", '{"mcpServers": []}'])
def test_a_config_it_cannot_understand_is_left_alone(tmp_path, text):
    config_path, skill_path = setup.antigravity_paths(tmp_path)
    config_path.parent.mkdir(parents=True)
    config_path.write_text(text, encoding="utf-8")
    with pytest.raises(setup.UnreadableHostConfig):
        setup.connect_antigravity(tmp_path, NOW)
    assert config_path.read_text(encoding="utf-8") == text
    assert not skill_path.exists() and not list(config_path.parent.glob("*.bak"))
