"""AI sessions 数据源：取我在时间窗内和 AI 讨论的东西（我的 User turns）。

复用 contexts/ai_sessions 导出的 markdown，本源解析它。

时间戳：导出 markdown 的 turn 标题现在带逐条时间戳 `## User [HH:MM]`（见上游
export 改动）。本源用 frontmatter 的 `date` + turn 的 `HH:MM` 组合出真实 datetime，
按 [start, end] 精确过滤——每个窗口拿到的是该窗口真正发生的 turn，不再是当天全量。

向后兼容：旧格式 `## User`（无时间戳）的 turn 没有精确时间，按"当天背景"处理——
仅当窗口右端落在该 session 当天时纳入，时间戳记为窗口右端。

只留人说的话：导出的 "User" turn 里混有大量程序发的内容，按三层剔除——
1. 子 agent 会话（标题以 `(@xxx subagent)` 结尾）整场跳过；
2. 标题匹配 automated_title_regex 的会话，首条 User turn 是任务提示词，跳过；
   后续 turn 保留，因为人会直接在自动化会话里接着说话；
3. 工具自动注入的 turn（后台任务回执、压缩摘要等）以及匹配
   automated_turn_regex 的 turn（任务反复发送的提示词）一律跳过。
"""

from __future__ import annotations

import glob
import logging
import os
import re
import signal
import subprocess
from datetime import datetime
from pathlib import Path

from .base import ContextSnippet, Source, SourceResult


_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
# 可选时间戳的 turn 标题：## User / ## User [09:15]
_TURN_RE = re.compile(
    r"^## (User|Assistant)(?: \[(\d{2}):(\d{2})\])?\s*$", re.MULTILINE
)
_SUBAGENT_TITLE_RE = re.compile(r"\(@[^()]*\bsubagent\)\s*$")
# 各 AI 工具自己写进 User 角色的内容，不是人打的字。
_INJECTED_TURN_RE = re.compile(
    r"<task[ >]|<task-notification>|<system-reminder>"
    r"|<local-command-|<command-(?:name|message)>"
    r"|\[Image: (?:original|source)|\[Request interrupted by user|\[Cross-session "
    r"|This session is being continued from a previous conversation"
    r"|Base directory for this skill: "
    r"|Continue if you have next steps, or stop and ask for clarification"
)
logger = logging.getLogger(__name__)


def _run_fast_export(cmd: list[str], repo: Path, timeout: int) -> str:
    try:
        with subprocess.Popen(
            cmd, cwd=repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            try:
                status = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                reason = f"timed out after {timeout}s"
            else:
                if status == 0:
                    return "ai_sessions exported via sync_diary_sessions.sh (fast)"
                reason = f"exited with status {status}"
    except OSError:
        reason = "could not start"
    note = f"AI sessions fast export {reason}; using available archive"
    logger.warning(note)
    return note


def _auto_export_enabled() -> bool:
    raw = os.environ.get("DIARY_AI_SESSIONS_AUTO_EXPORT", "1")
    return raw.strip().lower() not in {"0", "false", "no"}


def export_ai_sessions(repo_dir: str | None) -> str | None:
    """Refresh exported AI session markdown before reading it.

    Returns a short status string when an export ran. Missing repo/export script is a
    no-op so the public package does not assume a private workspace layout.
    """
    if not repo_dir or not _auto_export_enabled():
        return None

    repo = Path(repo_dir)
    fast_script = repo / "sync_diary_sessions.sh"
    if fast_script.is_file():
        timeout = int(os.environ.get("DIARY_AI_SESSIONS_EXPORT_TIMEOUT", "90"))
        return _run_fast_export(["bash", str(fast_script.resolve())], repo, timeout)
    script = repo / "sync_sessions.sh"
    if not script.is_file():
        return None
    timeout = int(os.environ.get("DIARY_AI_SESSIONS_EXPORT_TIMEOUT", "300"))

    cmd = ["bash", str(script)]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(repo),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        output = ((exc.stderr or exc.stdout or b"") if exc.stderr or exc.stdout else b"")
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        output = output.strip()
        if len(output) > 1000:
            output = output[-1000:]
        detail = f": {output}" if output else ""
        raise RuntimeError(
            f"AI sessions export timed out after {timeout}s via {script.name}{detail}"
        ) from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or proc.stdout or "").strip()
        if len(stderr) > 1000:
            stderr = stderr[-1000:]
        raise RuntimeError(f"AI sessions export failed ({proc.returncode}): {stderr}")
    return f"ai_sessions exported via {script.name}"


def _parse_frontmatter(text: str) -> dict[str, str]:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}
    fm: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            fm[key.strip()] = val.strip().strip('"')
    return fm


def _iter_user_turns(text: str):
    """产出 (hour, minute or None, body) for each '## User' 段。

    用 finditer 切分：每个标题到下一个标题之间是正文。
    """
    matches = list(_TURN_RE.finditer(text))
    for idx, m in enumerate(matches):
        role = m.group(1)
        if role != "User":
            continue
        body_start = m.end()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        if not body:
            continue
        if m.group(2) is not None:
            yield int(m.group(2)), int(m.group(3)), body
        else:
            yield None, None, body


def _compile_rule(name: str, pattern: str | None) -> re.Pattern[str] | None:
    """编译用户配置的剔除规则；写错时报出变量名，而不是悄悄删掉人说的话。"""
    if not pattern:
        return None
    try:
        rule = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"{name} 不是合法的正则：{exc}") from exc
    if rule.match(""):
        raise ValueError(f"{name} 会匹配所有内容，检查是否有多余的 '|'")
    return rule


class AiSessionsSource(Source):
    name = "ai_sessions"

    def __init__(
        self,
        repo_dir: str | None,
        max_chars_per_turn: int = 280,
        automated_title_regex: str | None = None,
        automated_turn_regex: str | None = None,
    ):
        self.repo_dir = repo_dir
        self.max_chars = max_chars_per_turn
        self._automated_title = _compile_rule(
            "DIARY_AI_SESSIONS_AUTOMATED_TITLE_REGEX", automated_title_regex
        )
        self._automated_turn = _compile_rule(
            "DIARY_AI_SESSIONS_AUTOMATED_TURN_REGEX", automated_turn_regex
        )

    def _is_automated_turn(self, title: str, index: int, body: str) -> bool:
        """这条 User turn 是不是程序发的（index 是它在会话内的序号）。"""
        if _SUBAGENT_TITLE_RE.search(title) or _INJECTED_TURN_RE.match(body):
            return True
        if index == 0 and self._automated_title and self._automated_title.match(title):
            return True
        return bool(self._automated_turn and self._automated_turn.match(body))

    def _session_files(self) -> list[str]:
        if not self.repo_dir:
            return []
        files: list[str] = []
        for sub in ("opencode", "claude_code", "antigravity"):
            files.extend(glob.glob(os.path.join(self.repo_dir, sub, "*.md")))
        return files

    def _clip(self, body: str) -> str:
        s = body.replace("\n", " ").strip()
        if len(s) > self.max_chars:
            s = s[: self.max_chars] + "…"
        return s

    def collect(self, start: datetime, end: datetime) -> SourceResult:
        if not self.repo_dir:
            return self._unavailable("未配置 DIARY_AI_SESSIONS_REPO")
        files = self._session_files()
        if not files:
            return self._unavailable(f"未在 {self.repo_dir} 找到导出的 session markdown")

        snippets: list[ContextSnippet] = []
        excluded = 0
        for path in files:
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except OSError:
                continue
            fm = _parse_frontmatter(text)
            date_str = fm.get("date", "")
            try:
                sess_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                continue
            source_tag = fm.get("source", "ai")
            title = fm.get("title", "")

            for index, (hour, minute, body) in enumerate(_iter_user_turns(text)):
                # 只接受有精确时间戳的 turn。无时间戳的（旧格式 / 未补时间戳的导出）
                # 直接丢弃——"瞬间"要求精确时序，拿不到精确时间的内容不能进窗口。
                # （早期"当天背景"兜底被证明有毒：把一大坨无时间戳内容全灌进每个窗口、
                #   打上假整点时间戳，制造同质化。见 today_e2e_v2 的 66 条 [12:00] bug。）
                if hour is None:
                    continue
                ts = datetime(
                    sess_date.year, sess_date.month, sess_date.day, hour, minute
                )
                if not (start <= ts <= end):
                    continue
                if self._is_automated_turn(title, index, body):
                    excluded += 1
                    continue
                snippets.append(
                    ContextSnippet(
                        timestamp=ts, text=self._clip(body), label=source_tag
                    )
                )

        snippets.sort(key=lambda s: s.timestamp)
        result = self._ok(snippets)
        result.excluded = excluded
        return result
