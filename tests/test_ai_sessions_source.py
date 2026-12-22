"""AI sessions 源 offline 测试：用 fake 导出 markdown。"""

from __future__ import annotations

from datetime import datetime

import pytest

from eink_diary.collector import build_sources
from eink_diary.config import Config
from eink_diary.sources.ai_sessions import AiSessionsSource, export_ai_sessions

FAKE_SESSION = '''---
source: opencode
title: "fake session"
date: "2026-06-06"
---

# fake session

## User

帮我看一下这个项目结构。

## Assistant

好的，我先列目录。

## User

再帮我写个 CLI。
'''

OTHER_DAY = '''---
source: claude_code
date: "2026-06-05"
---

## User

这是昨天的，不该被选中。
'''


def _setup_repo(tmp_path, files: dict[str, str]) -> str:
    for sub in ("opencode", "claude_code"):
        (tmp_path / sub).mkdir()
    for rel, content in files.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")
    return str(tmp_path)


def test_no_timestamp_turns_are_discarded(tmp_path):
    # 无时间戳的 turn（旧格式）一律丢弃，不再"当天背景"兜底（防同质化污染）。
    repo = _setup_repo(
        tmp_path,
        {
            "opencode/today.md": FAKE_SESSION,
            "claude_code/yesterday.md": OTHER_DAY,
        },
    )
    src = AiSessionsSource(repo)
    result = src.collect(
        datetime(2026, 6, 6, 8, 0), datetime(2026, 6, 6, 10, 0)
    )
    assert result.available
    assert result.snippets == []   # 全是无时间戳格式 → 全丢弃


def test_truncates_long_turn(tmp_path):
    long_turn = "啊" * 500
    content = f'---\ndate: "2026-06-06"\nsource: opencode\n---\n\n## User [09:00]\n\n{long_turn}\n'
    repo = _setup_repo(tmp_path, {"opencode/x.md": content})
    src = AiSessionsSource(repo, max_chars_per_turn=50)
    result = src.collect(datetime(2026, 6, 6, 8, 0), datetime(2026, 6, 6, 10, 0))
    assert result.snippets[0].text.endswith("…")
    assert len(result.snippets[0].text) <= 51


def test_unavailable_when_no_repo():
    result = AiSessionsSource(None).collect(datetime.now(), datetime.now())
    assert not result.available


# ── 带逐条时间戳的精确窗口过滤（核心新行为）──────────────────

TIMESTAMPED = '''---
source: opencode
date: "2026-06-06"
---

## User [09:15]

窗口内的话A

## Assistant [09:16]

回复

## User [11:40]

窗口外的话（11点多）

## User [09:50]

窗口内的话B
'''


def test_timestamp_filters_to_window(tmp_path):
    repo = _setup_repo(tmp_path, {"opencode/t.md": TIMESTAMPED})
    src = AiSessionsSource(repo)
    # 窗口 09:00–10:00：只应拿到 09:15 和 09:50，不要 11:40
    result = src.collect(datetime(2026, 6, 6, 9, 0), datetime(2026, 6, 6, 10, 0))
    texts = [s.text for s in result.snippets]
    assert texts == ["窗口内的话A", "窗口内的话B"]   # 已按时间排序
    assert all("窗口外" not in t for t in texts)
    # 时间戳是真实的，不是窗口右端
    assert result.snippets[0].timestamp == datetime(2026, 6, 6, 9, 15)


def test_timestamp_excludes_other_window(tmp_path):
    repo = _setup_repo(tmp_path, {"opencode/t.md": TIMESTAMPED})
    src = AiSessionsSource(repo)
    # 窗口 11:00–12:00：只应拿到 11:40
    result = src.collect(datetime(2026, 6, 6, 11, 0), datetime(2026, 6, 6, 12, 0))
    assert [s.text for s in result.snippets] == ["窗口外的话（11点多）"]


def test_two_windows_get_different_turns(tmp_path):
    """回归：修复同质化 bug——不同窗口拿到不同 turn，不再是当天全量。"""
    repo = _setup_repo(tmp_path, {"opencode/t.md": TIMESTAMPED})
    src = AiSessionsSource(repo)
    w1 = src.collect(datetime(2026, 6, 6, 9, 0), datetime(2026, 6, 6, 10, 0))
    w2 = src.collect(datetime(2026, 6, 6, 11, 0), datetime(2026, 6, 6, 12, 0))
    assert [s.text for s in w1.snippets] != [s.text for s in w2.snippets]


def test_export_ai_sessions_runs_repo_sync_script(tmp_path):
    marker = tmp_path / "ran.txt"
    script = tmp_path / "sync_sessions.sh"
    script.write_text(f'#!/bin/bash\nprintf ran > "{marker}"\n', encoding="utf-8")

    status = export_ai_sessions(str(tmp_path))

    assert marker.read_text(encoding="utf-8") == "ran"
    assert status == "ai_sessions exported via sync_sessions.sh"


def test_export_ai_sessions_can_be_disabled(tmp_path, monkeypatch):
    script = tmp_path / "sync_sessions.sh"
    script.write_text("#!/bin/bash\nexit 7\n", encoding="utf-8")
    monkeypatch.setenv("DIARY_AI_SESSIONS_AUTO_EXPORT", "false")

    assert export_ai_sessions(str(tmp_path)) is None


def test_export_ai_sessions_reports_timeout_separately(tmp_path, monkeypatch):
    script = tmp_path / "sync_sessions.sh"
    script.write_text("#!/bin/bash\nsleep 2\n", encoding="utf-8")
    monkeypatch.setenv("DIARY_AI_SESSIONS_EXPORT_TIMEOUT", "1")

    try:
        export_ai_sessions(str(tmp_path))
    except RuntimeError as exc:
        assert "timed out after 1s" in str(exc)
        assert "sync_sessions.sh" in str(exc)
    else:
        raise AssertionError("expected export timeout")


def test_export_prefers_fast_entrypoint_and_does_not_retry_legacy(tmp_path, caplog):
    legacy = tmp_path / "sync_sessions.sh"
    legacy.write_text("touch legacy-ran\n", encoding="utf-8")
    fast = tmp_path / "sync_diary_sessions.sh"
    fast.write_text("touch fast-ran\n", encoding="utf-8")
    assert export_ai_sessions(str(tmp_path)) == "ai_sessions exported via sync_diary_sessions.sh (fast)"
    assert (tmp_path / "fast-ran").exists()
    fast.write_text("exit 9\n", encoding="utf-8")
    assert "using available archive" in export_ai_sessions(str(tmp_path))
    assert "status 9" in caplog.text
    assert not (tmp_path / "legacy-ran").exists()


def test_fast_timeout_stops_export_descendants(tmp_path, monkeypatch):
    import sys
    import shlex
    import time

    fast = tmp_path / "sync_diary_sessions.sh"
    child = "from pathlib import Path; import time; time.sleep(1.5); Path('escaped').touch()"
    fast.write_text(f"{shlex.quote(sys.executable)} -c {shlex.quote(child)} &\nwait\n", encoding="utf-8")
    monkeypatch.setenv("DIARY_AI_SESSIONS_EXPORT_TIMEOUT", "1")
    assert "timed out after 1s; using available archive" in export_ai_sessions(str(tmp_path))
    time.sleep(0.75)
    assert not (tmp_path / "escaped").exists()


# ── 剔除自动化内容，只留人说的话 ──────────────────────────────


def _session(title: str, *turns: str) -> str:
    body = "".join(f"## User [09:{i:02d}]\n\n{t}\n\n" for i, t in enumerate(turns))
    return f'---\nsource: opencode\ntitle: "{title}"\ndate: "2026-06-06"\n---\n\n{body}'


def _collect_window(tmp_path, content: str, **kwargs):
    src = AiSessionsSource(_setup_repo(tmp_path, {"opencode/s.md": content}), **kwargs)
    result = src.collect(datetime(2026, 6, 6, 8, 0), datetime(2026, 6, 6, 10, 0))
    return [s.text for s in result.snippets], result.excluded


def test_subagent_session_is_dropped_entirely(tmp_path):
    content = _session("Shard 01 (@worker subagent)", "process shard", "recheck shard")
    assert _collect_window(tmp_path, content) == ([], 2)


def test_title_only_mentioning_subagents_is_kept(tmp_path):
    content = _session("Discuss subagent routing", "怎么分配 subagent？")
    assert _collect_window(tmp_path, content) == (["怎么分配 subagent？"], 0)


def test_automated_session_drops_prompt_but_keeps_human_followup(tmp_path):
    content = _session("nightly_job 0606", "You run the nightly job.", "为什么失败了？重试一下")
    assert _collect_window(tmp_path, content, automated_title_regex="nightly_job ") == (
        ["为什么失败了？重试一下"], 1,
    )


def test_title_regex_matches_only_at_start(tmp_path):
    content = _session("调研 nightly_job 的模型", "看一下 nightly_job 用的模型")
    texts, excluded = _collect_window(
        tmp_path, content, automated_title_regex="nightly_job "
    )
    assert (len(texts), excluded) == (1, 0)


def test_recurring_prompt_and_injected_turns_are_dropped(tmp_path):
    content = _session(
        "人工会话",
        "帮我查一下",
        '<task id="x" state="completed"> done',
        "<task-notification> done",
        "[Image: original 100x100, displayed at 50x50.]",
        "POLL: check again",
        "好的，就这么改",
    )
    assert _collect_window(tmp_path, content, automated_turn_regex="POLL:") == (
        ["帮我查一下", "好的，就这么改"], 4,
    )


def test_excluded_counts_only_turns_inside_window(tmp_path):
    content = _session("Shard (@worker subagent)", "a").replace("[09:00]", "[15:00]")
    assert _collect_window(tmp_path, content) == ([], 0)


@pytest.mark.parametrize("pattern", ["nightly_job |", "a||b", "("])
@pytest.mark.parametrize(
    ("argument", "variable"),
    [
        ("automated_title_regex", "DIARY_AI_SESSIONS_AUTOMATED_TITLE_REGEX"),
        ("automated_turn_regex", "DIARY_AI_SESSIONS_AUTOMATED_TURN_REGEX"),
    ],
)
def test_broken_rule_is_rejected_by_name(argument, variable, pattern):
    with pytest.raises(ValueError, match=variable):
        AiSessionsSource("/fake", **{argument: pattern})


@pytest.mark.parametrize(
    "injected",
    [
        "<system-reminder>x</system-reminder>",
        "<command-name>/model</command-name>",
        "<local-command-stdout>ok</local-command-stdout>",
        "[Image: source: /tmp/a.png]",
        "[Request interrupted by user]",
        "[Cross-session delivery notice] x",
        "This session is being continued from a previous conversation that ran out",
        "Base directory for this skill: /tmp/skill",
        "Continue if you have next steps, or stop and ask for clarification if unsure",
    ],
)
def test_builtin_injected_shapes_are_dropped(tmp_path, injected):
    assert _collect_window(tmp_path, _session("chat", "hi", injected)) == (["hi"], 1)


def test_rules_flow_from_env_to_source(tmp_path, monkeypatch):
    repo = _setup_repo(
        tmp_path, {"opencode/s.md": _session("JOB 1", "prompt", "POLL again", "人说的话")}
    )
    for name in ("DIARY_WECHAT_MSG_DIR", "DIARY_RESEND_SKILL_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DIARY_AI_SESSIONS_REPO", repo)
    monkeypatch.setenv("DIARY_AI_SESSIONS_AUTOMATED_TITLE_REGEX", "JOB ")
    monkeypatch.setenv("DIARY_AI_SESSIONS_AUTOMATED_TURN_REGEX", "POLL ")
    result = build_sources(Config.from_env())["ai_sessions"].collect(
        datetime(2026, 6, 6, 8, 0), datetime(2026, 6, 6, 10, 0)
    )
    assert ([s.text for s in result.snippets], result.excluded) == (["人说的话"], 2)
