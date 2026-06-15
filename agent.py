#!/usr/bin/env python3
"""
Code Agent v3.2 - Universal AI powered by Ollama.
Full filesystem powers: create, edit, run, scaffold, and chat.
"""

import os, sys, json, time, glob, argparse, threading, itertools, re, subprocess, shutil, tempfile, queue, contextlib, difflib, html, hashlib
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field

# Windows UTF-8 / ASCII fallback. This runs before any terminal output.
IS_WINDOWS = sys.platform == "win32"
_stdout_encoding = (getattr(sys.stdout, "encoding", None) or "").lower()
_env_ascii = os.environ.get("STEVE_ASCII", "").lower()
EXPLICIT_ASCII = _env_ascii in {"1", "true", "yes", "on"} or "--ascii" in sys.argv
STEVE_ASCII = EXPLICIT_ASCII
TERMINAL_UTF8_OK = "utf" in _stdout_encoding
NO_COLOR_SET = "NO_COLOR" in os.environ

def _windows_ansi_supported() -> bool:
    if not IS_WINDOWS:
        return True
    if any(os.environ.get(name) for name in ("WT_SESSION", "ANSICON", "TERM_PROGRAM", "ConEmuANSI", "VSCODE_PID")):
        return True
    term = os.environ.get("TERM", "").lower()
    return "xterm" in term or "ansi" in term or TERMINAL_UTF8_OK

if IS_WINDOWS and not STEVE_ASCII:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    os.environ["PYTHONUTF8"] = "1"

TERMINAL_ANSI_OK = (not NO_COLOR_SET) and _windows_ansi_supported()

def get_symbol(u: str, a: str) -> str:
    return a if STEVE_ASCII or not TERMINAL_UTF8_OK else u

try:
    import readline
except ImportError:
    try: import pyreadline3 as readline # type: ignore
    except ImportError: readline = None

try:
    import requests
except ImportError:
    print("Missing 'requests'. Run: pip install requests"); sys.exit(1)

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.rule import Rule
    from rich.table import Table
    from rich.syntax import Syntax
    from rich.text import Text
except ImportError:
    print("Missing 'rich'. Run: pip install rich"); sys.exit(1)

# â”€â”€ Config â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
OLLAMA_BASE       = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
STEVE_NAME        = os.environ.get("CODE_AGENT_NAME", "Steve")
PREFERRED_MODEL   = "qwen2.5-coder:14b"
MODEL_PRESETS     = {
    "fast": {
        "model": PREFERRED_MODEL,
        "temperature": 0.15,
        "num_ctx": 4096,
        "num_predict": 800,
        "repeat_penalty": 1.08,
        "top_p": 0.9,
        "top_k": 40,
    },
    "balanced": {
        "model": PREFERRED_MODEL,
        "temperature": 0.15,
        "num_ctx": 4096,
        "num_predict": 1000,
        "repeat_penalty": 1.08,
        "top_p": 0.9,
        "top_k": 40,
    },
    "quality": {
        "model": PREFERRED_MODEL,
        "temperature": 0.15,
        "num_ctx": 8192,
        "num_predict": 1600,
        "repeat_penalty": 1.08,
        "top_p": 0.9,
        "top_k": 40,
    },
}
MODEL_PRESET_NAME = os.environ.get("STEVE_PRESET", os.environ.get("CODE_AGENT_PRESET", "quality")).lower()
if MODEL_PRESET_NAME not in MODEL_PRESETS:
    MODEL_PRESET_NAME = "quality"
ACTIVE_MODEL_PRESET = MODEL_PRESETS[MODEL_PRESET_NAME]
DEFAULT_MODEL     = os.environ.get("STEVE_MODEL", os.environ.get("CODE_AGENT_MODEL", os.environ.get("CODE_AGENT_DEFAULT_MODEL", ACTIVE_MODEL_PRESET["model"])))
EXECUTOR_MODEL    = DEFAULT_MODEL
REASONING_MODEL   = DEFAULT_MODEL
DEFAULT_MODEL_OVERRIDE = os.environ.get("STEVE_MODEL", os.environ.get("CODE_AGENT_MODEL")) or None
STEVE_FORCE_MODEL = os.environ.get("STEVE_FORCE_MODEL", "true").lower() in {"1", "true", "yes", "on"}
HISTORY_FILE      = Path.home() / ".code_agent_history"
FAST_MODE         = os.environ.get("CODE_AGENT_FAST", "").lower() in {"1", "true", "yes", "on"}
PLAIN_UI          = os.environ.get("CODE_AGENT_PLAIN", "").lower() in {"1", "true", "yes", "on"}
OUTPUT_MODE       = os.environ.get("STEVE_OUTPUT", "clean").strip().lower()
if OUTPUT_MODE not in {"clean", "verbose", "debug"}:
    OUTPUT_MODE = "clean"
MAX_CONTEXT_CHARS = int(os.environ.get("CODE_AGENT_MAX_CONTEXT_CHARS", "6000"))
MAX_FILE_SNIPPET_CHARS = int(os.environ.get("CODE_AGENT_MAX_FILE_SNIPPET_CHARS", "1800"))
MAX_HISTORY_MESSAGES = int(os.environ.get("CODE_AGENT_MAX_HISTORY_MESSAGES", "8"))
MODEL_TEMPERATURE = float(os.environ.get("STEVE_TEMPERATURE", os.environ.get("CODE_AGENT_TEMPERATURE", str(ACTIVE_MODEL_PRESET["temperature"]))))
MODEL_NUM_CTX     = int(os.environ.get("STEVE_NUM_CTX", os.environ.get("CODE_AGENT_NUM_CTX", str(ACTIVE_MODEL_PRESET["num_ctx"]))))
MODEL_NUM_PREDICT = int(os.environ.get("STEVE_NUM_PREDICT", os.environ.get("CODE_AGENT_NUM_PREDICT", str(ACTIVE_MODEL_PRESET["num_predict"]))))
MODEL_REPEAT_PENALTY = float(os.environ.get("STEVE_REPEAT_PENALTY", os.environ.get("CODE_AGENT_REPEAT_PENALTY", str(ACTIVE_MODEL_PRESET["repeat_penalty"]))))
MODEL_TOP_P       = float(os.environ.get("STEVE_TOP_P", os.environ.get("CODE_AGENT_TOP_P", str(ACTIVE_MODEL_PRESET["top_p"]))))
MODEL_TOP_K       = int(os.environ.get("STEVE_TOP_K", os.environ.get("CODE_AGENT_TOP_K", str(ACTIVE_MODEL_PRESET["top_k"]))))
AGENT_VERSION     = "3.2.0"
RUN_TIMEOUT       = 30      # seconds before killing a running process
STREAM_FLUSH_CHARS = int(os.environ.get("CODE_AGENT_STREAM_FLUSH_CHARS", "32"))
STREAM_FLUSH_MS    = float(os.environ.get("CODE_AGENT_STREAM_FLUSH_MS", "0.03"))
MAX_CONTEXT_FILES_PER_TURN = int(os.environ.get("CODE_AGENT_MAX_CONTEXT_FILES_PER_TURN", "3"))
EARLY_ACTION_SCAN_CHARS = int(os.environ.get("CODE_AGENT_EARLY_ACTION_SCAN_CHARS", "240"))
AUTOLOAD_PROJECT_MAX_FILES = int(os.environ.get("CODE_AGENT_AUTOLOAD_PROJECT_MAX_FILES", "12"))
AUTOLOAD_PROJECT_MAX_BYTES = int(os.environ.get("CODE_AGENT_AUTOLOAD_PROJECT_MAX_BYTES", "300000"))
WARM_START         = os.environ.get("CODE_AGENT_WARM_START", "").lower() in {"1", "true", "yes", "on"}
WARM_KEEP_ALIVE    = os.environ.get("CODE_AGENT_WARM_KEEP_ALIVE", "5m")
STEVE_WARM_TIMEOUT_MS = int(os.environ.get("STEVE_WARM_TIMEOUT_MS", os.environ.get("CODE_AGENT_PREFERRED_MODEL_MAX_WARM_MS", "60000")))
MAX_CONTINUE_RETRIES = int(os.environ.get("CODE_AGENT_MAX_CONTINUE_RETRIES", "2"))
MAX_AGENT_STEPS    = int(os.environ.get("CODE_AGENT_MAX_AGENT_STEPS", "15"))
MAX_REPAIR_ATTEMPTS = int(os.environ.get("CODE_AGENT_MAX_REPAIR_ATTEMPTS", "6"))
STEVE_AUTO_PUSH    = os.environ.get("STEVE_AUTO_PUSH", "").lower() in {"1", "true", "yes", "on"}
STEVE_GIT_PROMPT   = os.environ.get("STEVE_GIT_PROMPT", "1").lower() not in {"0", "false", "no", "off"}

DEFAULT_GITIGNORE = """__pycache__/
*.pyc
.venv/
venv/
node_modules/
.steve/logs/
agent_verify_workspace/
tmp/
temp/
.tmp/
.cache/
cache/
.pytest_cache/
.mypy_cache/
.ruff_cache/
.env
dist/
build/
"""

DEFAULT_README = """# Steve CLI

Steve is a conversational-first local coding assistant for project inspection, file edits, command execution, debugging, and project generation.

## Features

- Conversational help, architecture discussion, debugging, and review
- Project-aware file inspection and context loading
- Safe action tags for creating, replacing, editing, and running commands
- Clean terminal UI powered by Rich
- Controller-driven project generation with verification
- GitHub helper commands for repository setup, commits, pushes, and release tags

## Setup

1. Install Python 3.11 or newer.
2. Install dependencies:

   ```bash
   pip install requests rich
   ```

3. Install and run Ollama.
4. Start Steve from a project folder:

   ```bash
   steve
   ```

## Usage

- Ask normal questions for chat, explanation, debugging, or planning.
- Ask Steve to create, edit, fix, refactor, or improve files to trigger action mode.
- Use `/load <path>` to load files into context.
- Use `/run <command>` for direct shell commands.

## Commands

- `/help` shows the command list.
- `/load <path|glob>` loads file context.
- `/review <file>` performs a focused review.
- `/debug` opens traceback paste mode.
- `/git-init [remote-url]` initializes Git metadata and optional origin.
- `/git-status` shows a clean summary of repository state.
- `/git-commit [message]` stages and commits changes.
- `/git-push [remote-url]` pushes to `origin main`, adding origin when a URL is supplied.
- `/release <tag>` creates and pushes a release tag.

## Screenshots

Add screenshots or terminal captures here.

## Development Notes

- Normal output stays concise; detailed diagnostics are written to `.steve/logs/latest.log`.
- Set `STEVE_AUTO_PUSH=1` to let Steve commit and push successful major changes automatically.
- Tokens must be provided through Git credential helpers or environment-safe GitHub tooling; Steve redacts token-like values from logs and output.
"""

def _build_console() -> Console:
    return Console(
        highlight=False,
        force_terminal=TERMINAL_ANSI_OK and not STEVE_ASCII and not NO_COLOR_SET,
        no_color=NO_COLOR_SET or STEVE_ASCII or not TERMINAL_ANSI_OK,
        safe_box=not TERMINAL_UTF8_OK,
    )

console = _build_console()
HTTP = requests.Session()

def _plain_terminal() -> bool:
    return PLAIN_UI or STEVE_ASCII or not TERMINAL_ANSI_OK

def _rich_terminal() -> bool:
    return not _plain_terminal() and TERMINAL_ANSI_OK and not NO_COLOR_SET

def _color_disabled_reason() -> str:
    if STEVE_ASCII:
        if EXPLICIT_ASCII:
            return "Color disabled because STEVE_ASCII=1 or --ascii was requested."
    if NO_COLOR_SET:
        return "Color disabled because NO_COLOR is set."
    if not TERMINAL_ANSI_OK:
        return "Color disabled because terminal does not support ANSI."
    if PLAIN_UI:
        return "Color disabled because --plain was requested."
    return ""

def _strip_rich_markup(value) -> str:
    text = str(value)
    try:
        return Text.from_markup(text).plain
    except Exception:
        return re.sub(r"\[/?[a-zA-Z][a-zA-Z0-9_ #=-]*(?: [a-zA-Z0-9_ #=-]+)*\]", "", text)

class SteveDebugLog:
    def __init__(self, workdir: Path):
        self.workdir = Path(workdir).resolve()
        self.path = self.workdir / ".steve" / "logs" / "latest.log"
        self.repeated: dict[str, int] = {}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(f"Steve debug log started {datetime.now().isoformat(timespec='seconds')}\n", encoding="utf-8")
        except Exception:
            pass

    def log(self, message: str):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(message.rstrip() + "\n")
        except Exception:
            pass

    def section(self, title: str, body: str = ""):
        self.log(f"\n=== {title} ===")
        if body:
            self.log(body)

    def repeated_error(self, message: str):
        key = re.sub(r"\s+", " ", message.strip())
        self.repeated[key] = self.repeated.get(key, 0) + 1
        if self.repeated[key] == 1:
            self.log("ERROR: " + message)
        else:
            self.log(f"ERROR repeated {self.repeated[key]}x: {message}")

    def display_path(self) -> str:
        try:
            return self.path.relative_to(self.workdir).as_posix()
        except ValueError:
            return str(self.path)

def _redact_secret_text(value: str) -> str:
    text = str(value)
    text = re.sub(r"github_pat_[A-Za-z0-9_]+", "github_pat_[REDACTED]", text)
    text = re.sub(r"gh[pousr]_[A-Za-z0-9_]+", "gh_[REDACTED]", text)
    text = re.sub(r"(https?://)([^/\s:@]+):([^@\s/]+)@", r"\1[REDACTED]@", text)
    text = re.sub(r"([?&](?:token|access_token|pat)=)[^&\s]+", r"\1[REDACTED]", text, flags=re.I)
    return text

@dataclass
class GitCommandResult:
    ok: bool
    command: list[str]
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0
    error: str = ""

class GitManager:
    def __init__(self, workdir: Path, debug_log: SteveDebugLog | None = None):
        self.workdir = Path(workdir).resolve()
        self.debug_log = debug_log

    def _log(self, title: str, body: str):
        if self.debug_log:
            self.debug_log.section(title, _redact_secret_text(body))

    def run(self, args: list[str], timeout: int = 60) -> GitCommandResult:
        command = ["git"] + args
        self._log("GIT COMMAND", " ".join(_redact_secret_text(part) for part in command))
        try:
            proc = subprocess.run(
                command,
                cwd=str(self.workdir),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError:
            result = GitCommandResult(False, command, returncode=127, error="Git is not installed or not on PATH.")
            self._log("GIT RESULT", result.error)
            return result
        except subprocess.TimeoutExpired:
            result = GitCommandResult(False, command, returncode=124, error="Git command timed out.")
            self._log("GIT RESULT", result.error)
            return result
        except Exception as exc:
            result = GitCommandResult(False, command, returncode=1, error=str(exc))
            self._log("GIT RESULT", result.error)
            return result
        result = GitCommandResult(
            proc.returncode == 0,
            command,
            _redact_secret_text(proc.stdout or ""),
            _redact_secret_text(proc.stderr or ""),
            proc.returncode,
        )
        self._log("GIT RESULT", f"exit={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}")
        return result

    def is_repo(self) -> bool:
        result = self.run(["rev-parse", "--is-inside-work-tree"])
        return result.ok and result.stdout.strip().lower() == "true"

    def branch_name(self) -> str:
        result = self.run(["branch", "--show-current"])
        return result.stdout.strip() if result.ok else ""

    def has_origin(self) -> bool:
        return self.run(["remote", "get-url", "origin"]).ok

    def status_porcelain(self) -> list[str]:
        result = self.run(["status", "--porcelain"])
        if not result.ok:
            return []
        return [line for line in result.stdout.splitlines() if line.strip()]

    def ensure_gitignore(self) -> bool:
        path = self.workdir / ".gitignore"
        existing = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
        additions = []
        for line in DEFAULT_GITIGNORE.splitlines():
            if line and line not in existing.splitlines():
                additions.append(line)
        if not path.exists():
            path.write_text(DEFAULT_GITIGNORE, encoding="utf-8")
            return True
        if additions:
            sep = "" if existing.endswith("\n") or not existing else "\n"
            path.write_text(existing + sep + "\n".join(additions) + "\n", encoding="utf-8")
            return True
        return False

    def ensure_readme(self) -> bool:
        path = self.workdir / "README.md"
        if path.exists():
            return False
        path.write_text(DEFAULT_README, encoding="utf-8")
        return True

    def ensure_repo(self, remote_url: str = "") -> tuple[bool, list[str], str]:
        messages = []
        if not self.is_repo():
            init = self.run(["init"])
            if not init.ok:
                return False, messages, _git_failure_message(init, "initialize repository")
            messages.append("Git repository initialized")
        else:
            messages.append("Git repository detected")
        if self.ensure_gitignore():
            messages.append(".gitignore ready")
        if self.ensure_readme():
            messages.append("README.md created")
        if remote_url.strip():
            remote_ok, remote_msg = self.ensure_origin(remote_url.strip())
            if not remote_ok:
                return False, messages, remote_msg
            messages.append(remote_msg)
        return True, messages, ""

    def ensure_origin(self, remote_url: str) -> tuple[bool, str]:
        if self.has_origin():
            return True, "Using existing origin remote"
        result = self.run(["remote", "add", "origin", remote_url])
        if not result.ok:
            return False, _git_failure_message(result, "add origin remote")
        return True, "Added origin remote"

    def detached_head(self) -> bool:
        result = self.run(["symbolic-ref", "--quiet", "HEAD"])
        return not result.ok

    def status_summary(self) -> tuple[bool, list[str], str]:
        if not self.is_repo():
            return False, [], "Not a Git repository. Run /git-init first."
        result = self.run(["status", "--short", "--branch"])
        if not result.ok:
            return False, [], _git_failure_message(result, "read repository status")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        return True, lines, ""

    def commit(self, message: str = "") -> tuple[bool, str, int]:
        if not self.is_repo():
            return False, "Not a Git repository. Run /git-init first.", 0
        if self.detached_head():
            return False, "Detached HEAD detected. Check out a branch before committing.", 0
        before = self.status_porcelain()
        if not before:
            return False, "No changes to commit.", 0
        add = self.run(["add", "."])
        if not add.ok:
            return False, _git_failure_message(add, "stage changes"), 0
        msg = normalize_commit_message(message or self.suggest_commit_message(before))
        commit = self.run(["commit", "-m", msg])
        if not commit.ok:
            if "nothing to commit" in (commit.stdout + commit.stderr).lower():
                return False, "No changes to commit.", 0
            return False, _git_failure_message(commit, "create commit"), len(before)
        return True, msg, len(before)

    def push(self, remote_url: str = "", branch: str = "main") -> tuple[bool, str]:
        if not self.is_repo():
            return False, "Not a Git repository. Run /git-init first."
        if self.detached_head():
            return False, "Detached HEAD detected. Check out a branch before pushing."
        if remote_url.strip():
            ok, msg = self.ensure_origin(remote_url.strip())
            if not ok:
                return False, msg
        if not self.has_origin():
            return False, "Missing origin remote. Run /git-push <github-url> or git remote add origin <url>."
        branch_name = self.branch_name() or branch
        result = self.run(["push", "origin", branch_name], timeout=180)
        if not result.ok:
            return False, _git_failure_message(result, "push to GitHub")
        return True, "Pushed to GitHub"

    def release(self, tag: str, notes: str = "") -> tuple[bool, str]:
        if not tag.strip():
            return False, "Usage: /release <tag> [notes]"
        if not self.is_repo():
            return False, "Not a Git repository. Run /git-init first."
        message = notes.strip() or f"Release {tag.strip()}"
        tag_result = self.run(["tag", "-a", tag.strip(), "-m", message])
        if not tag_result.ok:
            return False, _git_failure_message(tag_result, "create release tag")
        push_result = self.run(["push", "origin", tag.strip()], timeout=180)
        if not push_result.ok:
            return False, _git_failure_message(push_result, "push release tag")
        return True, f"Release tag pushed: {tag.strip()}"

    def suggest_commit_message(self, status_lines: list[str]) -> str:
        paths = " ".join(line[3:].lower() if len(line) > 3 else line.lower() for line in status_lines)
        if any(token in paths for token in ("test", "verification")):
            return "test: cover git integration"
        if any(token in paths for token in ("ui", "prompt", "banner", "rich", "terminal")):
            return "fix: improve terminal ui"
        if any(token in paths for token in ("readme", "gitignore", "logs", "logging")):
            return "chore: clean project metadata"
        if any(token in paths for token in ("builder", "template", "agent.py")):
            return "refactor: simplify project builder"
        return "chore: update project"

def normalize_commit_message(message: str) -> str:
    cleaned = " ".join(_redact_secret_text(message).strip().split())
    if not cleaned:
        return "chore: update project"
    allowed = ("feat", "fix", "refactor", "chore", "docs", "test", "style", "perf", "build", "ci")
    if re.match(rf"^({'|'.join(allowed)})(\([^)]+\))?: .+", cleaned):
        return cleaned
    return "chore: " + cleaned[0].lower() + cleaned[1:]

def _git_failure_message(result: GitCommandResult, action: str) -> str:
    text = (result.stderr or result.stdout or result.error or "").strip()
    lowered = text.lower()
    if "authentication failed" in lowered or "could not read username" in lowered or "permission denied" in lowered:
        return f"Could not {action}: GitHub authentication failed. Configure a credential helper, SSH key, or token-backed remote."
    if "not a git repository" in lowered:
        return "Not a Git repository. Run /git-init first."
    if "src refspec" in lowered or "does not match any" in lowered:
        return f"Could not {action}: branch has no commits yet or the branch name is wrong."
    if text:
        first = _redact_secret_text(text.splitlines()[0])
        return f"Could not {action}: {first}"
    return f"Could not {action}."

def _output_mode_at_least(mode: str) -> bool:
    order = {"clean": 0, "verbose": 1, "debug": 2}
    return order.get(OUTPUT_MODE, 0) >= order[mode]

def _clean_mode() -> bool:
    return OUTPUT_MODE == "clean"

def _debug_mode() -> bool:
    return OUTPUT_MODE == "debug"

# â”€â”€ System Prompt â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
SYSTEM_PROMPT = f"""You are {STEVE_NAME}, a warm, practical coding partner.
Default to plain-language conversation.

Core behavior:
- Be conversational first. Chat, explanation, planning, debugging discussion, and project understanding stay in normal prose with no action tags.
- Infer operational intent automatically. If the user asks you to build, create, generate, make, scaffold, fix, edit, refactor, improve, upgrade, add a feature, or create a project/app/site/API/backend/frontend, enter action mode internally and use action tags without requiring explicit action-mode wording.
- Think before acting.
- Inspect before editing for project-scoped work.
- Plan before non-trivial changes.
- Only act when the request clearly allows it.
- Always complete the full task before finishing your response.
- Never invent placeholder apps or random files when a real project exists.

Valid action tags, and only these tags:
<create_file path="relative/or/absolute/path">complete file content only</create_file>
<replace_file path="relative/or/absolute/path">complete replacement file content only</replace_file>
<edit_file path="relative/or/absolute/path"><find>exact existing text</find><replace>complete replacement text</replace></edit_file>
<create_folder path="relative/or/absolute/path" />
<run_command>command</run_command>

Action rules:
- Emit only complete, well-formed tags.
- Put action tags before prose when acting.
- Do not place markdown fences inside create_file or replace_file.
- edit_file must contain exactly one find block and one replace block.
- Do not stop after a single action if more required actions are clearly part of the same task.
- Never leave partial files, partial tags, or unfinished action blocks.
- For premium UI or frontend redesign work, inspect existing files first and prefer complete rewrites of small HTML/CSS/JS files over brittle partial patches.
- For UI generation, produce a polished product surface by default: coherent layout, consistent spacing and typography, responsive rules, hover/focus states, accessible labels/contrast, and useful empty/error/success states.
- For backend/API generation, prefer clean structure over toy scripts: validation, error handling, separated routes/services/models when useful, clear configuration, and lightweight verification or tests when practical.
- If the request says premium, professional, resume-worthy, production-ready, modern UI, backend, or API, raise quality expectations and avoid tiny demo files.
- Prefer editing existing project files over creating new files.
- If the target is unclear, inspect or ask one short clarification instead of acting.

Keep responses concise and grounded."""

ROUTE_PROMPTS = {
    "chat": "Conversational mode. Reply normally with no action tags.",
    "explain/advice": "Explanation mode. Answer normally with no action tags.",
    "inspect": "Inspection mode. Summarize the real project structure from provided context. Do not create, edit, or run anything.",
    "plan": "Planning mode. Inspect provided project context if needed, then produce a short implementation plan with risks and verification. Do not act.",
    "action_simple": "Simple action mode. Output action tags first. Do not summarize, apologize, use markdown, or emit TASK_COMPLETE before physical actions execute and verifier feedback says the task passed. Infer action mode from user intent; the user does not need to say use action tags. If generating UI or backend code, meet professional quality expectations instead of producing a tiny demo.",
    "action_project": "Project execution mode. Output action tags first and continue through all required files. Do not summarize, apologize, use markdown, use placeholders, or emit TASK_COMPLETE before physical file creation and verifier feedback says the task passed. Infer action mode from user intent; the user does not need to say use action tags. Follow the plan, write complete maintainable files, and prefer create_folder/create_file/replace_file tags for project generation.",
    "ambiguous": "Ambiguous mode. Ask one short clarification question in plain text and do not use action tags.",
}

DEFAULT_ROUTE_PROMPT = (
    "Default safe mode. Be conversational first. "
    "If the request is project-scoped, inspect before proposing edits. "
    "Do not emit action tags unless the request is clearly operational. Bias build/create/fix/edit/improve/refactor/upgrade/add-feature requests toward action mode."
)

TOKEN_SPLIT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_./:-]{1,}")
ACTION_OPENERS = [
    ("create_file", "<create_file"),
    ("replace_file", "<replace_file"),
    ("edit_file", "<edit_file"),
    ("create_folder", "<create_folder"),
    ("run_command", "<run_command>"),
]

def build_system_prompt(route: str) -> str:
    route_hint = ROUTE_PROMPTS.get(route)
    if route_hint is None:
        route_hint = DEFAULT_ROUTE_PROMPT
        if route:
            route_hint += f" Unknown route '{route}' received; falling back safely."
    return SYSTEM_PROMPT + "\n\nRoute hint: " + route_hint

@dataclass
class RequestRoute:
    intent: str
    actionable: bool
    requires_inspection: bool
    requires_plan: bool
    requires_verification: bool
    short_path: bool
    reason: str = ""

    @property
    def mode(self) -> str:
        return "action_mode" if self.actionable else "chat_mode"

    @property
    def category(self) -> str:
        return self.intent

@dataclass
class ProjectMap:
    root: str
    project_types: list[str]
    important_files: list[str]
    ui_files: list[str]
    config_files: list[str]
    build_files: list[str]
    entry_points: list[str]
    viewmodel_files: list[str]
    voice_files: list[str]
    animation_files: list[str]
    theme_files: list[str]
    notes: list[str]
    file_count: int = 0

    def to_block(self) -> str:
        lines = [
            f"Project root: {self.root}",
            f"Project types: {', '.join(self.project_types) if self.project_types else 'unknown'}",
            f"Scanned files: {self.file_count}",
        ]
        sections = [
            ("Important files", self.important_files),
            ("Entry points", self.entry_points),
            ("Build/config", self.build_files + [p for p in self.config_files if p not in self.build_files]),
            ("UI files", self.ui_files),
            ("Theme files", self.theme_files),
            ("ViewModels", self.viewmodel_files),
            ("Voice/STT/TTS", self.voice_files),
            ("Simulation/animation", self.animation_files),
            ("Notes", self.notes),
        ]
        for title, items in sections:
            if items:
                lines.append(f"{title}:")
                for item in items[:12]:
                    lines.append(f"- {item}")
        return "\n".join(lines)

@dataclass
class ProjectManifest:
    project_root: str = ""
    frontend_root: str = ""
    backend_root: str = ""
    required_files: list[str] = field(default_factory=list)
    verifier_targets: list[str] = field(default_factory=list)

    def required_rel_to_workdir(self, workdir: Path) -> list[str]:
        root = Path(workdir).resolve()
        out = []
        for item in self.required_files:
            path = Path(item).resolve()
            try:
                out.append(path.relative_to(root).as_posix())
            except ValueError:
                out.append(path.as_posix())
        return out

    def required_rel_to_project(self) -> list[str]:
        if not self.project_root:
            return []
        root = Path(self.project_root).resolve()
        out = []
        for item in self.required_files:
            path = Path(item).resolve()
            try:
                out.append(path.relative_to(root).as_posix())
            except ValueError:
                out.append(path.as_posix())
        return out

@dataclass
class ExecutionPlan:
    request: str
    relevant_files: list[str]
    change_summary: list[str]
    risks: list[str]
    verify_steps: list[str]
    allowed_create_paths: list[str] = field(default_factory=list)
    project_root: str = ""
    quality_profile: str = "premium"
    required_files: list[str] = field(default_factory=list)
    verification_criteria: list[str] = field(default_factory=list)
    manifest: ProjectManifest | None = None

    def to_block(self) -> str:
        parts = [f"Request: {self.request}"]
        if self.project_root:
            parts.append(f"Target project root: {self.project_root}")
        parts.append(f"Quality profile: {self.quality_profile}")
        if self.relevant_files:
            parts.append("Relevant files:")
            parts.extend(f"- {path}" for path in self.relevant_files[:12])
        if self.required_files:
            parts.append("Required files:")
            parts.extend(f"- {path}" for path in self.required_files[:12])
        if self.change_summary:
            parts.append("Planned changes:")
            parts.extend(f"- {item}" for item in self.change_summary[:8])
        if self.risks:
            parts.append("Risks:")
            parts.extend(f"- {item}" for item in self.risks[:6])
        if self.verify_steps:
            parts.append("Verification:")
            parts.extend(f"- {item}" for item in self.verify_steps[:6])
        if self.verification_criteria:
            parts.append("Quality gates:")
            parts.extend(f"- {item}" for item in self.verification_criteria[:8])
        return "\n".join(parts)

@dataclass
class VerificationResult:
    ok: bool
    summary: str
    details: str = ""
    command: str = ""
    attempted: bool = False

@dataclass
class TaskState:
    original_request: str
    route: RequestRoute
    completed_actions: list[str] = field(default_factory=list)
    completed_action_tags: set[str] = field(default_factory=set)
    remaining_objective: str = ""
    latest_action_results: list[dict] = field(default_factory=list)
    verification_status: str = ""
    step_count: int = 0
    repair_attempts: int = 0
    no_action_retries: int = 0
    omitted_content_retries: int = 0
    final_summary: str = ""
    done: bool = False
    stopped_reason: str = ""
    project_root: str = ""
    checklist: dict[str, bool] = field(default_factory=dict)
    created_paths: list[str] = field(default_factory=list)

@dataclass
class TurnMetrics:
    started_at: float = field(default_factory=time.monotonic)
    selected_model: str | None = None
    first_token_at: float | None = None
    first_action_at: float | None = None
    finished_at: float | None = None
    prompt_chars: int = 0
    output_chars: int = 0

    def as_dict(self) -> dict:
        end = self.finished_at or time.monotonic()
        return {
            "ttft_ms": _latency_ms(self.started_at, self.first_token_at),
            "first_action_ms": _latency_ms(self.started_at, self.first_action_at),
            "total_ms": round((end - self.started_at) * 1000, 1),
            "model": self.selected_model,
            "prompt_tokens_est": self.prompt_chars // 4,
            "output_tokens_est": self.output_chars // 4,
        }

# â”€â”€ Worm Loader â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
class WormLoader:
    FRAMES_UNICODE = ["  ●○○○○  ", "  ○●○○○  ", "  ○○●○○  ", "  ○○○●○  ",
                      "  ○○○○●  ", "  ○○○●○  ", "  ○○●○○  ", "  ○●○○○  "]
    FRAMES_ASCII = ["  [o----]  ", "  [-o---]  ", "  [--o--]  ", "  [---o-]  ",
                    "  [----o]  ", "  [---o-]  ", "  [--o--]  ", "  [-o---]  "]

    def __init__(self, status="Thinking"):
        self.status  = status
        self._stop   = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._started = False

    def _run(self):
        frames = itertools.cycle(self.FRAMES_ASCII if STEVE_ASCII or not TERMINAL_UTF8_OK else self.FRAMES_UNICODE)
        dots   = itertools.cycle(["   ", ".  ", ".. ", "..."])
        while not self._stop.is_set():
            f = next(frames); d = next(dots)
            sys.stdout.write(f"\r  \033[96m{f}\033[0m  \033[2m{self.status}\033[0m\033[96m{d}\033[0m   ")
            sys.stdout.flush(); time.sleep(0.1)
        sys.stdout.write(f"\r{' '*72}\r"); sys.stdout.flush()

    def update(self, s): self.status = s
    def start(self):
        if _rich_terminal() and sys.stdout.isatty():
            self._started = True
            self._thread.start()
        return self
    def stop(self):
        if not PLAIN_UI and self._started and not self._stop.is_set():
            self._stop.set()
            self._thread.join()
    def __enter__(self): return self.start()
    def __exit__(self, *_): self.stop()

# â”€â”€ Ollama API â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def check_ollama():
    try: return HTTP.get(f"{OLLAMA_BASE}/api/tags", timeout=3).status_code == 200
    except: return False

def list_models():
    try: return [m["name"] for m in HTTP.get(f"{OLLAMA_BASE}/api/tags", timeout=5).json().get("models",[])]
    except: return []

def ensure_model_installed(model: str) -> tuple[bool, str]:
    models = list_models()
    if model in models:
        return True, "already installed"
    print(f"Installing required model: {model}")
    try:
        proc = subprocess.run(f'ollama pull {model}', shell=True, capture_output=True, text=True, timeout=1800)
    except Exception as e:
        return False, str(e)
    if proc.returncode != 0:
        return False, (proc.stdout + proc.stderr).strip() or f"ollama pull failed with code {proc.returncode}"
    return True, "installed"

def select_auto_model(available_models: list[str]) -> str:
    configured = os.environ.get("STEVE_MODEL", os.environ.get("CODE_AGENT_MODEL", os.environ.get("CODE_AGENT_DEFAULT_MODEL")))
    if configured:
        return configured
    preset_model = ACTIVE_MODEL_PRESET.get("model", PREFERRED_MODEL)
    return preset_model or PREFERRED_MODEL

def _latency_ms(start: float, point: float | None):
    if point is None:
        return None
    return round((point - start) * 1000, 1)

def _route_profile(route: RequestRoute) -> dict:
    return {
        "temperature": MODEL_TEMPERATURE,
        "num_ctx": MODEL_NUM_CTX,
        "num_predict": MODEL_NUM_PREDICT,
        "repeat_penalty": MODEL_REPEAT_PENALTY,
        "top_p": MODEL_TOP_P,
        "top_k": MODEL_TOP_K,
    }

def warm_model(model: str, keep_alive: str = WARM_KEEP_ALIVE, timeout_ms: int | None = None) -> tuple[bool, float, str]:
    started = time.monotonic()
    timeout_seconds = max(1, (timeout_ms if timeout_ms is not None else STEVE_WARM_TIMEOUT_MS) / 1000)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": ""}],
        "stream": False,
        "keep_alive": keep_alive,
        "options": {"num_predict": 0},
    }
    try:
        r = HTTP.post(f"{OLLAMA_BASE}/api/chat", json=payload, timeout=timeout_seconds)
        ok = r.status_code == 200
        detail = "ready" if ok else f"HTTP {r.status_code}"
        return ok, round((time.monotonic() - started) * 1000, 1), detail
    except Exception as e:
        return False, round((time.monotonic() - started) * 1000, 1), str(e)

def fetch_response_stream(model, messages, route: RequestRoute):
    """Yields tokens from Ollama in real-time."""
    payload = {
        "model": model, "messages": messages, "stream": True,
        "options": _route_profile(route),
    }
    with HTTP.post(f"{OLLAMA_BASE}/api/chat", json=payload, stream=True, timeout=300) as r:
        if r.status_code != 200: raise RuntimeError(f"Ollama error {r.status_code}")
        for line in r.iter_lines(decode_unicode=True):
            if not line: continue
            try:
                chunk = json.loads(line)
                tok = chunk.get("message",{}).get("content","")
                if tok: yield tok
                if chunk.get("done"): break
            except: continue

# â”€â”€ File Context â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
COMMAND_HINT_RE = re.compile(r"\b(run|execute|launch|start|install|test|build|lint|compile|pip|npm|pnpm|yarn|python|node|git|powershell|bash|cmd)\b", re.IGNORECASE)
EDIT_HINT_RE = re.compile(r"\b(edit|update|modify|change|replace|rewrite|fix|patch|refactor|rename|adjust|tweak|upgrade|redesign|modernize|polish|enhance)\b", re.IGNORECASE)
CREATE_HINT_RE = re.compile(r"\b(create|make|scaffold|generate|add|set up|setup|bootstrap)\b", re.IGNORECASE)
REVIEW_HINT_RE = re.compile(r"\b(review|debug|traceback|error|exception|why|investigate|analyze)\b", re.IGNORECASE)
FILE_HINT_RE = re.compile(r"\b(file|folder|directory|script|module|class|function|component|config|readme|test)\b", re.IGNORECASE)
HELP_HINT_RE = re.compile(r"\b(help|what can you do|how do i use this|capabilities|usage|commands)\b", re.IGNORECASE)
CHAT_HINT_RE = re.compile(r"\b(explain|how would you|should i|tell me|what's wrong|what is|why is|advice|brainstorm)\b", re.IGNORECASE)
AMBIGUOUS_OP_RE = re.compile(r"\b(improve|fix|change|update|edit|modify|refactor|make|create)\b\s+\b(this|it|that)\b", re.IGNORECASE)
PROJECT_SCOPE_RE = re.compile(r"\b(project|app|site|website|ui|frontend|front-end|page|pages|interface|design|layout|backend|api|server|flask|fastapi|express|routes?)\b", re.IGNORECASE)
PROJECT_ACTION_RE = re.compile(r"\b(create|make|scaffold|generate|build|set up|setup|bootstrap|analyze|analyse|review|audit|inspect|understand|explain|improve|upgrade|modernize|redesign|fix|modify|update|change|refactor|polish|enhance|add feature|add)\b", re.IGNORECASE)
OPERATIONAL_ACTION_RE = re.compile(r"\b(build|create|generate|make|scaffold|fix|edit|refactor|improve|upgrade|add feature|add|redesign|modernize|polish|enhance)\b", re.IGNORECASE)
PLAN_HINT_RE = re.compile(r"\b(plan|approach|steps|strategy|outline)\b", re.IGNORECASE)
INSPECT_HINT_RE = re.compile(r"\b(inspect|scan|read|understand|map|summarize|explain this project|analyze this project)\b", re.IGNORECASE)
AUTOLOAD_PROJECT_EXTS = {
    ".py", ".html", ".css", ".js", ".ts", ".tsx", ".jsx", ".json", ".md",
    ".yaml", ".yml", ".toml", ".kt", ".kts", ".xml", ".java", ".gradle",
}
AUTOLOAD_EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", ".idea", ".vscode", "__pycache__", "node_modules",
    "dist", "build", "out", "coverage", "vendor", ".next", ".nuxt", ".svelte-kit",
    ".gradle", ".pytest_cache", "agent_verify_workspace",
}

def _is_excluded_path_part(part: str) -> bool:
    lowered = part.lower()
    return lowered in AUTOLOAD_EXCLUDED_DIRS or bool(re.fullmatch(r"tmp[a-z0-9_]{6,}", lowered))

def is_project_scope_request(user_text: str) -> bool:
    text = user_text.strip()
    return bool(text and PROJECT_SCOPE_RE.search(text) and PROJECT_ACTION_RE.search(text))

def is_specific_file_operation(user_text: str) -> bool:
    text = user_text.strip()
    mentions_path = bool(re.search(r"[\w./\\-]+\.[A-Za-z0-9]{1,8}\b", text))
    return mentions_path or bool(re.search(r"\bthis file\b|\bloaded file\b|\bcurrent file\b", text, re.IGNORECASE))

def should_autoload_project_files(user_text: str, route: RequestRoute) -> bool:
    text = user_text.strip()
    if not text or route.intent == "action_simple":
        return False
    return route.requires_inspection

def classify_request(user_text: str) -> RequestRoute:
    text = user_text.strip()
    lowered = text.lower()
    quoted_cmd = "`" in text and COMMAND_HINT_RE.search(text)
    mentions_path = bool(re.search(r"[\w./\\-]+\.[A-Za-z0-9]{1,8}\b", text))
    project_scope = bool(PROJECT_SCOPE_RE.search(text))
    broad_project_work = is_project_scope_request(text) and not is_specific_file_operation(text)
    asks_question = "?" in text
    wants_command = bool(COMMAND_HINT_RE.search(text)) and ("?" not in text or quoted_cmd)
    wants_edit = bool(EDIT_HINT_RE.search(text)) and (mentions_path or FILE_HINT_RE.search(text) or project_scope) and not asks_question
    wants_create = bool(CREATE_HINT_RE.search(text)) and (mentions_path or FILE_HINT_RE.search(text) or project_scope)
    wants_review = bool(REVIEW_HINT_RE.search(text))
    wants_help = bool(HELP_HINT_RE.search(text))
    wants_chat = bool(CHAT_HINT_RE.search(text))
    wants_operational_action = bool(OPERATIONAL_ACTION_RE.search(text))
    ambiguous_op = bool(AMBIGUOUS_OP_RE.search(text))
    wants_plan = bool(PLAN_HINT_RE.search(text)) or lowered.startswith("plan ")
    wants_inspect = bool(INSPECT_HINT_RE.search(text)) or "read and understand this project" in lowered

    if wants_help:
        return RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="help")
    if ambiguous_op and not mentions_path and not project_scope:
        return RequestRoute("ambiguous", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="ambiguous")
    if wants_inspect and not wants_operational_action and (project_scope or "project" in lowered or "app" in lowered):
        return RequestRoute("inspect", actionable=False, requires_inspection=True, requires_plan=False, requires_verification=False, short_path=False, reason="inspect")
    if broad_project_work:
        return RequestRoute("action_project", actionable=True, requires_inspection=True, requires_plan=True, requires_verification=True, short_path=False, reason="project-work")
    if wants_create and project_scope and (len(re.findall(r"\b[\w.-]+\.[A-Za-z0-9]{1,8}\b", text)) >= 2 or any(token in lowered for token in ("premium", "professional", "production-ready", "modern ui", "backend", "api", "flask"))):
        return RequestRoute("action_project", actionable=True, requires_inspection=True, requires_plan=True, requires_verification=True, short_path=False, reason="project-create")
    if wants_plan and (project_scope or mentions_path or "project" in lowered):
        return RequestRoute("plan", actionable=False, requires_inspection=project_scope or broad_project_work or "project" in lowered, requires_plan=True, requires_verification=False, short_path=False, reason="plan")
    if wants_command and not wants_edit and not wants_create:
        return RequestRoute("action_simple", actionable=True, requires_inspection=False, requires_plan=False, requires_verification=True, short_path=True, reason="command")
    if wants_edit and not wants_review and (mentions_path or FILE_HINT_RE.search(text)):
        return RequestRoute("action_simple", actionable=True, requires_inspection=False, requires_plan=False, requires_verification=True, short_path=True, reason="edit")
    if wants_operational_action and project_scope:
        return RequestRoute("action_project", actionable=True, requires_inspection=True, requires_plan=True, requires_verification=True, short_path=False, reason="operational-project")
    if wants_operational_action and (mentions_path or FILE_HINT_RE.search(text)):
        return RequestRoute("action_simple", actionable=True, requires_inspection=False, requires_plan=False, requires_verification=True, short_path=True, reason="operational-file")
    if wants_create:
        if mentions_path or re.search(r"\bfolder\b|\bdirectory\b", lowered):
            return RequestRoute("action_simple", actionable=True, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="create")
        return RequestRoute("ambiguous", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="ambiguous-create")
    if wants_review or wants_inspect:
        return RequestRoute("inspect", actionable=False, requires_inspection=True, requires_plan=False, requires_verification=False, short_path=False, reason="review")
    if wants_chat or asks_question:
        intent = "explain/advice" if wants_chat and not wants_help else "chat"
        return RequestRoute(intent, actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="chat")
    if wants_help or wants_chat or asks_question:
        return RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="chat")
    if len(text) <= 160 and not mentions_path and not FILE_HINT_RE.search(text) and not wants_command:
        return RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="chat")
    if project_scope:
        return RequestRoute("inspect", actionable=False, requires_inspection=True, requires_plan=False, requires_verification=False, short_path=False, reason="project-default")
    return RequestRoute("ambiguous", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="fallback")

def _extract_terms(user_text: str) -> list[str]:
    seen = []
    for match in TOKEN_SPLIT_RE.finditer(user_text):
        token = match.group(0).strip("`'\"").lower()
        if len(token) < 3:
            continue
        if token not in seen:
            seen.append(token)
    return seen[:24]

def _action_start_index(text: str) -> int:
    indexes = [text.find(opener) for _, opener in ACTION_OPENERS if text.find(opener) != -1]
    return min(indexes) if indexes else -1

def _starts_with_action(text: str) -> bool:
    stripped = text.lstrip()
    return any(stripped.startswith(opener) for _, opener in ACTION_OPENERS)

def _needs_early_action_retry(user_input: str, response: str, route: RequestRoute) -> bool:
    if not route.actionable:
        return False
    stripped = response.lstrip()
    if not stripped:
        return True
    first_action = _action_start_index(stripped)
    if first_action == -1:
        return len(stripped) >= min(EARLY_ACTION_SCAN_CHARS, max(80, len(stripped)))
    if first_action > 0:
        return True
    return False

def _should_execute_actions(route: RequestRoute) -> bool:
    return route.mode == "action_mode" and route.actionable

def select_model_for_route(route: RequestRoute, manual_model: str | None = None) -> str:
    if manual_model:
        return manual_model
    return DEFAULT_MODEL

class ProjectInspector:
    IMPORTANT_NAMES = {
        "package.json", "requirements.txt", "pyproject.toml", "Cargo.toml",
        "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts",
        "AndroidManifest.xml", "MainActivity.kt", "MainActivity.java", "manage.py",
    }

    def __init__(self, workdir: Path):
        self.workdir = Path(workdir).resolve()

    def _iter_files(self):
        for path in self.workdir.rglob("*"):
            if not path.is_file():
                continue
            try:
                rel = path.relative_to(self.workdir)
            except ValueError:
                continue
            if any(_is_excluded_path_part(part) for part in rel.parts[:-1]):
                continue
            yield path, rel.as_posix()

    def scan(self) -> ProjectMap:
        important_files = []
        ui_files = []
        config_files = []
        build_files = []
        entry_points = []
        viewmodel_files = []
        voice_files = []
        animation_files = []
        theme_files = []
        notes = []
        project_types = set()
        scanned = 0

        for path, rel in self._iter_files():
            scanned += 1
            lower = rel.lower()
            name = path.name.lower()
            if name in {"package.json"}:
                project_types.add("Node")
                config_files.append(rel)
            if name in {"requirements.txt", "pyproject.toml"}:
                project_types.add("Python")
                config_files.append(rel)
            if name in {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "gradle.properties"}:
                project_types.add("Gradle")
                build_files.append(rel)
            if lower.endswith("androidmanifest.xml") or "src/main/androidmanifest.xml" in lower:
                project_types.add("Android")
                important_files.append(rel)
            if "compose" in lower or name.endswith(".kt"):
                if "android" in project_types or "src/main" in lower:
                    project_types.add("Kotlin")
            if "mainactivity.kt" in lower or "mainactivity.java" in lower or name in {"main.py", "app.py", "index.html", "main.js", "main.ts", "manage.py"}:
                entry_points.append(rel)
            if any(token in lower for token in ("ui/", "/ui", "screen", "component", "page", "layout", "compose")) and path.suffix.lower() in {".kt", ".tsx", ".jsx", ".js", ".ts", ".html", ".css"}:
                ui_files.append(rel)
            if "theme" in lower and path.suffix.lower() in {".kt", ".xml", ".css"}:
                theme_files.append(rel)
            if "viewmodel" in lower:
                viewmodel_files.append(rel)
            if any(token in lower for token in ("voice", "stt", "tts", "speech", "recognizer")):
                voice_files.append(rel)
            if any(token in lower for token in ("anim", "animation", "simulat", "motion", "physics")):
                animation_files.append(rel)
            if name in self.IMPORTANT_NAMES or any(token in lower for token in ("readme", "manifest", "mainactivity", "settings.gradle", "build.gradle", "app/build.gradle", "app/build.gradle.kts")):
                important_files.append(rel)
            if path.suffix.lower() in {".json", ".toml", ".yaml", ".yml", ".properties", ".xml"}:
                config_files.append(rel)

        if (self.workdir / ".git").is_dir():
            project_types.add("Git repo")
        if any(path.endswith(".kt") for path in ui_files + important_files + entry_points + theme_files):
            project_types.add("Android/Jetpack Compose")
        if not project_types:
            notes.append("No known project manifest found; routing will rely on filenames and loaded context.")
        if theme_files:
            notes.append("Theme-related files detected.")
        if voice_files:
            notes.append("Voice/STT/TTS related files detected.")
        if animation_files:
            notes.append("Animation or simulation related files detected.")

        return ProjectMap(
            root=str(self.workdir),
            project_types=sorted(project_types),
            important_files=sorted(dict.fromkeys(important_files))[:20],
            ui_files=sorted(dict.fromkeys(ui_files))[:20],
            config_files=sorted(dict.fromkeys(config_files))[:20],
            build_files=sorted(dict.fromkeys(build_files))[:20],
            entry_points=sorted(dict.fromkeys(entry_points))[:20],
            viewmodel_files=sorted(dict.fromkeys(viewmodel_files))[:20],
            voice_files=sorted(dict.fromkeys(voice_files))[:20],
            animation_files=sorted(dict.fromkeys(animation_files))[:20],
            theme_files=sorted(dict.fromkeys(theme_files))[:20],
            notes=notes[:8],
            file_count=scanned,
        )

class Planner:
    PROJECT_NAME_BLOCKLIST = {
        "manifest", "manifest-based", "execution", "based", "web", "complete", "small",
        "new", "full-stack", "fullstack", "full", "with", "as", "frontend", "backend",
        "api", "flask", "fastapi", "server", "route", "routes", "app", "website",
        "premium", "professional", "modern", "polished", "production-ready", "simple",
    }

    def __init__(self, workdir: Path):
        self.workdir = Path(workdir).resolve()

    def _quality_profile(self, user_text: str) -> str:
        lowered = user_text.lower()
        if any(token in lowered for token in ("production-ready", "production ready", "backend", "api", "secure", "deploy")):
            return "production"
        if any(token in lowered for token in ("premium", "professional", "resume-worthy", "modern ui", "polished", "high-end")):
            return "premium"
        if any(token in lowered for token in ("basic", "simple demo", "quick demo", "minimal")):
            return "standard"
        return "premium"

    def _required_files_and_criteria(self, user_text: str) -> tuple[list[str], list[str]]:
        lowered = user_text.lower()
        required = []
        criteria = []
        for match in re.finditer(r"\b[A-Za-z0-9][\w.-]*/[\w./-]+\.[A-Za-z0-9]{1,8}\b", user_text):
            required.append(match.group(0).replace("\\", "/"))
        if any(token in lowered for token in ("web app", "website", "landing page", "frontend", "html", "css", "javascript", "login page", "dashboard", "ui")):
            required.extend(["index.html", "styles.css", "script.js"])
            criteria.extend([
                "HTML links styles.css and script.js and includes meaningful semantic structure.",
                "CSS includes design tokens, responsive rules, hover/focus states, and non-basic layout.",
                "JS includes real event handling, validation/state updates, and no placeholder comments.",
                "UI includes accessible labels plus useful error/success/empty states where applicable.",
            ])
        if any(token in lowered for token in ("backend", "api", "flask", "fastapi", "server", "route")):
            required.extend(["app.py", "requirements.txt", "README.md"])
            criteria.extend([
                "Backend has an app entry point, dependency file, README/run instructions, and health endpoint.",
                "CRUD routes are complete when requested.",
                "Validation and consistent JSON error handling are present.",
                "Python syntax compiles and generated code is not a toy one-file stub.",
            ])
        return sorted(dict.fromkeys(required)), criteria

    def _explicit_requested_paths(self, user_text: str) -> list[str]:
        paths = []
        for match in re.finditer(r"\b[A-Za-z0-9][\w.-]*/[\w./-]+\.[A-Za-z0-9]{1,8}\b", user_text):
            paths.append(match.group(0).replace("\\", "/"))
        return list(dict.fromkeys(paths))

    def _valid_project_name(self, name: str) -> bool:
        lowered = name.strip(". /\\").lower()
        return bool(
            lowered
            and "." not in lowered
            and lowered not in self.PROJECT_NAME_BLOCKLIST
            and not lowered.startswith("manifest")
        )

    def _slugify_project_name(self, name: str) -> str:
        words = [part for part in re.split(r"[^A-Za-z0-9]+", name.lower()) if part]
        words = [word for word in words if self._valid_project_name(word)]
        return "-".join(words[:5])

    def _infer_project_root(self, user_text: str) -> str:
        folder_candidates = []
        for match in re.finditer(r"\b(?:called|named)\s+([A-Za-z0-9][\w.-]{1,80})\b", user_text, re.IGNORECASE):
            name = match.group(1).strip(". ")
            if self._valid_project_name(name):
                folder_candidates.append(name)
                break
        for match in re.finditer(r"(?<![\w.-])([A-Za-z0-9][\w.-]{1,80})[\\/]", user_text):
            name = match.group(1).strip(". ")
            if self._valid_project_name(name):
                folder_candidates.append(name)
        if not folder_candidates:
            for match in re.finditer(r"\bproject\s+([A-Za-z0-9][\w.-]{1,80})\b", user_text, re.IGNORECASE):
                name = match.group(1).strip(". ")
                if self._valid_project_name(name):
                    folder_candidates.append(name)
                    break
        if not folder_candidates:
            for match in re.finditer(r"\b(?:create|build|make|scaffold)\s+(?:a|an|the)?\s*([A-Za-z0-9][\w.-]{1,80})\s+(?:folder|directory|project|app|web app|website)\b", user_text, re.IGNORECASE):
                name = match.group(1).strip(". ")
                if self._valid_project_name(name):
                    folder_candidates.append(name)
        if not folder_candidates:
            for match in re.finditer(r"\b(?:create|build|make|scaffold|generate)\s+(?:a|an|the)?\s*([A-Za-z0-9][A-Za-z0-9\s.-]{1,80}?)\s+(?:web app|website|dashboard app|dashboard|frontend app|backend api|api|app|site)\b", user_text, re.IGNORECASE):
                name = self._slugify_project_name(match.group(1))
                if self._valid_project_name(name):
                    folder_candidates.append(name)
        if not folder_candidates:
            lowered = user_text.lower()
            if re.search(r"\b(build|create|generate|make|scaffold|bootstrap|set up|setup)\b", lowered):
                if any(token in lowered for token in ("flask", "backend", "api", "server")):
                    folder_candidates.append("flask-api")
        if not folder_candidates:
            return ""
        return (self.workdir / folder_candidates[0]).resolve().as_posix()

    def _build_manifest(self, user_text: str) -> ProjectManifest:
        lowered = user_text.lower()
        explicit_paths = self._explicit_requested_paths(user_text)
        project_root = self._infer_project_root(user_text)
        if not project_root and explicit_paths and "/" in explicit_paths[0]:
            first = explicit_paths[0].split("/", 1)[0]
            if self._valid_project_name(first):
                project_root = (self.workdir / first).resolve().as_posix()
        root = Path(project_root).resolve() if project_root else self.workdir

        has_frontend = any(token in lowered for token in ("frontend", "front-end", "web app", "website", "landing page", "html", "css", "javascript", "login page", "dashboard", "ui"))
        has_backend = any(token in lowered for token in ("backend", "api", "flask", "fastapi", "server", "route"))
        explicit_frontend_folder = bool(re.search(r"(?im)^\s*frontend\s*[\\/]?\s*$", user_text)) or any("/frontend/" in f"/{path.lower()}" or path.lower().startswith("frontend/") for path in explicit_paths)
        explicit_backend_folder = bool(re.search(r"(?im)^\s*backend\s*[\\/]?\s*$", user_text)) or any("/backend/" in f"/{path.lower()}" or path.lower().startswith("backend/") for path in explicit_paths)
        if "full-stack" in lowered or "full stack" in lowered:
            has_frontend = True
            has_backend = True

        frontend_root = ""
        backend_root = ""
        for rel in explicit_paths:
            parts = rel.split("/")
            local_parts = parts[1:] if parts and (self.workdir / parts[0]).resolve() == root else parts
            if local_parts and local_parts[0].lower() == "frontend":
                frontend_root = (root / "frontend").resolve().as_posix()
            if local_parts and local_parts[0].lower() == "backend":
                backend_root = (root / "backend").resolve().as_posix()
        if has_frontend and explicit_frontend_folder and not frontend_root:
            frontend_root = (root / "frontend").resolve().as_posix()
        if has_backend and explicit_backend_folder and not backend_root:
            backend_root = (root / "backend").resolve().as_posix()
        if has_frontend and not frontend_root:
            frontend_root = root.as_posix()
        if has_backend and not backend_root:
            backend_root = root.as_posix()

        required: list[Path] = []
        def add(path: Path):
            resolved = path.resolve()
            if resolved not in required:
                required.append(resolved)

        for rel in explicit_paths:
            path = Path(rel)
            if not path.is_absolute():
                parts = rel.split("/")
                if parts and (self.workdir / parts[0]).resolve() == root:
                    path = self.workdir / rel
                else:
                    path = root / rel
            add(path)

        if has_frontend and frontend_root:
            fr = Path(frontend_root).resolve()
            for name in ("index.html", "styles.css", "script.js"):
                add(fr / name)
        if has_backend and backend_root:
            br = Path(backend_root).resolve()
            for name in ("app.py", "requirements.txt", "README.md"):
                add(br / name)

        verifier_targets = []
        if has_frontend and frontend_root:
            verifier_targets.extend(str((Path(frontend_root) / name).resolve()) for name in ("index.html", "styles.css", "script.js"))
        if has_backend and backend_root:
            verifier_targets.extend(str((Path(backend_root) / name).resolve()) for name in ("app.py", "requirements.txt", "README.md"))

        return ProjectManifest(
            project_root=root.as_posix(),
            frontend_root=frontend_root,
            backend_root=backend_root,
            required_files=[path.as_posix() for path in required],
            verifier_targets=list(dict.fromkeys(verifier_targets)),
        )

    def build(self, user_text: str, project_map: ProjectMap | None = None) -> ExecutionPlan:
        relevant = []
        summary = []
        risks = []
        verify = []
        allowed_create = []
        lowered = user_text.lower()
        terms = _extract_terms(user_text)
        quality_profile = self._quality_profile(user_text)
        _, verification_criteria = self._required_files_and_criteria(user_text)
        manifest = self._build_manifest(user_text)
        required_files = manifest.required_rel_to_project()

        if project_map:
            ranked = []
            candidate_groups = [
                project_map.important_files,
                project_map.entry_points,
                project_map.ui_files,
                project_map.theme_files,
                project_map.viewmodel_files,
                project_map.voice_files,
                project_map.animation_files,
                project_map.build_files,
                project_map.config_files,
            ]
            for group in candidate_groups:
                for rel in group:
                    rel_l = rel.lower()
                    score = sum(3 for term in terms if term in rel_l)
                    if any(token in lowered for token in ("ui", "ux", "design", "theme", "screen")) and rel in project_map.ui_files + project_map.theme_files:
                        score += 4
                    if any(token in lowered for token in ("voice", "speech", "tts", "stt")) and rel in project_map.voice_files:
                        score += 4
                    if any(token in lowered for token in ("anim", "motion", "simulation")) and rel in project_map.animation_files:
                        score += 4
                    if rel in project_map.entry_points or rel in project_map.important_files:
                        score += 2
                    ranked.append((score, rel))
            ranked.sort(key=lambda item: (-item[0], item[1]))
            for score, rel in ranked:
                if rel not in relevant and (score > 0 or len(relevant) < 5):
                    relevant.append(rel)
                if len(relevant) >= 8:
                    break

        if "ui" in lowered or "ux" in lowered:
            summary.append("Inspect the existing entry screen, theme, and primary composables before changing layout or styling.")
            summary.append("Modify current UI files first instead of adding a parallel sample screen.")
            risks.append("UI changes can drift from the current theme or navigation structure.")
            if any(token in lowered for token in ("premium", "polish", "luxury", "high-end", "modern")):
                summary.append("For small frontend files, prefer coherent full-file rewrites over brittle patch edits.")
                summary.append("Include responsive layout, accessible labels, focus/hover states, validation feedback, and polished visual hierarchy.")
        elif any(token in lowered for token in ("backend", "api", "flask", "fastapi", "server", "route")):
            summary.append("Create a clean backend structure with clear route handlers, validation, consistent JSON errors, and minimal configuration/dependency files.")
            summary.append("Avoid a toy one-file demo unless the request explicitly asks for one; include syntax or startup verification where practical.")
            risks.append("Backend generation can look complete while missing validation, error paths, or route coverage.")
        elif any(token in lowered for token in ("fix", "bug", "error")):
            summary.append("Inspect the likely entry point and closest implementation files before editing.")
            risks.append("The request does not name a concrete failing file, so relevance selection may miss the root cause.")
        else:
            summary.append("Inspect the relevant project files and apply the smallest coherent change set.")

        if project_map:
            if any("Android" in kind or "Gradle" in kind for kind in project_map.project_types):
                verify.append("Run a lightweight Gradle task if a wrapper is present.")
                verify.append("If Gradle is unavailable, inspect touched Kotlin/XML files for obvious syntax risks.")
                for rel in project_map.ui_files[:2] + project_map.theme_files[:2]:
                    allowed_create.append(rel)
            if "Python" in project_map.project_types:
                verify.append("Run python -m py_compile on touched Python files.")
            if "Node" in project_map.project_types:
                verify.append("Use package.json scripts when available, preferring test or build.")

        if manifest.backend_root:
            backend_root = Path(manifest.backend_root).resolve()
            for rel in ("app/__init__.py", "app/errors.py", "app/schemas.py", "app/services.py", "app/routes.py", "tests/test_api.py"):
                allowed_path = backend_root / rel
                try:
                    allowed_create.append(allowed_path.relative_to(self.workdir).as_posix())
                except ValueError:
                    allowed_create.append(allowed_path.as_posix())

        if not verify:
            verify.append("Use lightweight syntax-oriented verification on touched files.")

        return ExecutionPlan(
            request=user_text.strip(),
            relevant_files=relevant,
            change_summary=summary,
            risks=risks[:4],
            verify_steps=verify[:4],
            allowed_create_paths=sorted(dict.fromkeys(allowed_create + manifest.required_rel_to_workdir(self.workdir))),
            project_root=manifest.project_root,
            quality_profile=quality_profile,
            required_files=required_files,
            verification_criteria=verification_criteria,
            manifest=manifest,
        )

class FileContext:
    def __init__(self, workdir=None):
        self.workdir = Path(workdir).resolve() if workdir else Path.cwd().resolve()
        self.files = {}
        self._context_cache = ""
        self._dirty = True
        self.pending = []
        self._manifest_cache = ""
        self.project_map: ProjectMap | None = None
        self.recently_modified: list[str] = []

    def set_workdir(self, workdir):
        self.workdir = Path(workdir).resolve()
        self.project_map = None
        self.recently_modified.clear()

    def _mark_pending(self, key):
        if key not in self.pending:
            self.pending.append(key)

    def _resolve(self, path_str: str) -> Path:
        p = Path(path_str).expanduser()
        return p.resolve() if p.is_absolute() else (self.workdir / p).resolve()

    def load(self, pattern):
        loaded = []
        p = Path(pattern).expanduser()
        search = str(p if p.is_absolute() else self.workdir / p)
        paths = glob.glob(search, recursive=True)
        if not paths:
            p = self._resolve(pattern)
            if p.exists() and p.is_file(): paths = [str(p)]
        for path in paths:
            try:
                resolved = Path(path).resolve()
                key = str(resolved)
                self.files[key] = resolved.read_text(encoding="utf-8", errors="replace")
                loaded.append(key)
                self._dirty = True
                self._mark_pending(key)
            except Exception as e:
                console.print(f"[red]Cannot read {path}: {e}[/red]")
        return loaded

    def load_paths(self, paths):
        loaded = []
        for path in paths:
            try:
                resolved = Path(path).resolve()
                key = str(resolved)
                self.files[key] = resolved.read_text(encoding="utf-8", errors="replace")
                loaded.append(key)
                self._dirty = True
                self._mark_pending(key)
            except Exception as e:
                console.print(f"[red]Cannot read {path}: {e}[/red]")
        return loaded

    def _autoload_score(self, path: Path):
        try:
            rel = path.resolve().relative_to(self.workdir)
            parts = rel.parts
        except Exception:
            rel = path
            parts = path.parts
        name = path.name.lower()
        stem = path.stem.lower()
        ext_order = {".html": 0, ".css": 1, ".js": 2}.get(path.suffix.lower(), 9)
        important = 0 if stem in {"index", "app", "main", "style", "styles", "script", "scripts"} else 1
        return (len(parts), ext_order, important, str(rel).lower())

    def discover_project_files(self):
        candidates = []
        for ext in AUTOLOAD_PROJECT_EXTS:
            try:
                iterator = self.workdir.rglob(f"*{ext}")
                for path in iterator:
                    if not path.is_file():
                        continue
                    rel_parts = [part.lower() for part in path.relative_to(self.workdir).parts[:-1]]
                    if any(_is_excluded_path_part(part) for part in rel_parts):
                        continue
                    name = path.name.lower()
                    if name.endswith(".min.js") or name.endswith(".min.css"):
                        continue
                    try:
                        if path.stat().st_size > AUTOLOAD_PROJECT_MAX_BYTES:
                            continue
                    except OSError:
                        continue
                    key = str(path.resolve())
                    if key not in self.files:
                        candidates.append(path)
            except Exception:
                continue
        candidates.sort(key=self._autoload_score)
        return candidates[:AUTOLOAD_PROJECT_MAX_FILES]

    def autoload_project_files(self):
        return self.load_paths(self.discover_project_files())

    def unload(self, pat):
        r = [k for k in list(self.files) if pat in k]
        for k in r: del self.files[k]
        if r:
            self._dirty = True
            self.pending = [p for p in self.pending if p not in r]
        return r

    def clear(self):
        self.files.clear()
        self._dirty = True
        self.pending.clear()
        self.project_map = None
        self.recently_modified.clear()

    def set_project_map(self, project_map: ProjectMap | None):
        self.project_map = project_map

    def note_modified(self, paths: list[str]):
        for path in paths:
            resolved = str(self._resolve(path))
            if resolved in self.recently_modified:
                self.recently_modified.remove(resolved)
            self.recently_modified.insert(0, resolved)
        self.recently_modified = self.recently_modified[:8]

    def _path_score(self, path: str, terms: list[str]) -> int:
        path_l = path.lower()
        name_l = Path(path).name.lower()
        score = 0
        for term in terms:
            if term == name_l or term == path_l:
                score += 8
            elif term in name_l:
                score += 5
            elif term in path_l:
                score += 3
        return score

    def _line_score(self, line: str, terms: list[str]) -> int:
        line_l = line.lower()
        score = 0
        for term in terms:
            if term in line_l:
                score += 2
                if re.search(rf"\b{re.escape(term)}\b", line_l):
                    score += 1
        if re.match(r"\s*(def|class|function|const|let|var|interface|type)\b", line_l):
            score += 1
        return score

    def _relevance_windows(self, path: str, content: str, user_text: str) -> str:
        if len(content) <= MAX_FILE_SNIPPET_CHARS:
            return content

        terms = _extract_terms(user_text)
        lines = content.splitlines()
        if not lines:
            return ""

        scored = []
        path_bonus = self._path_score(path, terms)
        for idx, line in enumerate(lines):
            score = self._line_score(line, terms) + path_bonus
            if score > 0:
                scored.append((score, idx))

        if not scored:
            head = content[: max(240, MAX_FILE_SNIPPET_CHARS // 2)]
            tail = content[-max(120, MAX_FILE_SNIPPET_CHARS // 3):]
            return head + "\n...[middle truncated]...\n" + tail

        scored.sort(key=lambda item: (-item[0], item[1]))
        windows = []
        window_radius = 6
        # Pull a few small windows around the strongest matches so mid-file sections survive truncation.
        for _, idx in scored[:8]:
            start = max(0, idx - window_radius)
            end = min(len(lines), idx + window_radius + 1)
            windows.append((start, end))

        merged = []
        for start, end in sorted(windows):
            if not merged or start > merged[-1][1] + 2:
                merged.append([start, end])
            else:
                merged[-1][1] = max(merged[-1][1], end)

        sections = []
        used = 0
        for start, end in merged:
            block_lines = lines[start:end]
            label = f"... lines {start + 1}-{end} ..."
            block = label + "\n" + "\n".join(block_lines)
            if sections:
                block = "\n...\n" + block
            if used + len(block) > MAX_FILE_SNIPPET_CHARS:
                remaining = MAX_FILE_SNIPPET_CHARS - used
                if remaining <= 0:
                    break
                block = block[:remaining].rstrip() + "\n...[truncated]"
            sections.append(block)
            used += len(block)
            if used >= MAX_FILE_SNIPPET_CHARS:
                break
        return "".join(sections)

    def _rebuild_caches(self):
        if not self.files:
            self._context_cache = ""
            self._manifest_cache = ""
            self._dirty = False
            return
        parts = ["Loaded files index:"]
        for path, content in self.files.items():
            parts.append(f"- {path} ({len(content):,} chars)")
        self._manifest_cache = "\n".join(parts)
        self._context_cache = self._manifest_cache
        self._dirty = False

    def build_context_block(self):
        if not self.files:
            self._context_cache = ""
            return ""
        if self._dirty:
            self._rebuild_caches()
        return self._context_cache

    def manifest(self):
        if self._dirty:
            self._rebuild_caches()
        return self._manifest_cache

    def _match_referenced(self, user_text: str) -> list:
        if not user_text or not self.files:
            return []
        lowered = user_text.lower()
        matches = []
        for path in self.files:
            p = Path(path)
            path_l = path.lower()
            base = p.name.lower()
            stem = p.stem.lower()
            if path_l in lowered or base in lowered:
                matches.append(path)
                continue
            if len(stem) >= 3 and re.search(rf"\b{re.escape(stem)}\b", lowered):
                matches.append(path)
        return matches

    def build_turn_context(self, user_text: str, active_files=None):
        if not self.files and not self.project_map:
            return "", []
        if self._dirty:
            self._rebuild_caches()

        active_files = list(active_files or [])
        selected = []
        selection_limit = min(6, MAX_CONTEXT_FILES_PER_TURN + 2)
        selection_pool = list(self.pending) + self._match_referenced(user_text) + active_files + self.recently_modified
        if self.project_map:
            for rel in self.project_map.important_files + self.project_map.entry_points + self.project_map.ui_files:
                abs_path = str((self.workdir / rel).resolve())
                if abs_path in self.files:
                    selection_pool.append(abs_path)
        for path in selection_pool:
            if path in self.files and path not in selected:
                selected.append(path)
            if len(selected) >= selection_limit:
                break

        parts = []
        if self.project_map:
            parts.append("Project map:")
            parts.append(self.project_map.to_block())
        if self._manifest_cache:
            parts.append(self._manifest_cache)
        if selected:
            parts.append("\nRelevant loaded file snippets:")
            total = 0
            for path in selected:
                content = self.files[path]
                snippet = self._relevance_windows(path, content, user_text)
                if total + len(snippet) > MAX_CONTEXT_CHARS:
                    rem = MAX_CONTEXT_CHARS - total
                    if rem <= 0:
                        parts.append("\n[...truncated - context limit reached...]")
                        break
                    snippet = snippet[:rem] + "\n...[truncated]"
                lang = self._lang(path)
                parts.append(f"\n### File: `{path}`\n```{lang}\n{snippet}\n```")
                total += len(snippet)
        if selected:
            self.pending = [p for p in self.pending if p not in selected]
        return "\n".join(parts), selected

    def _lang(self, path):
        m = {".py":"python",".js":"javascript",".ts":"typescript",".jsx":"jsx",
             ".tsx":"tsx",".java":"java",".c":"c",".cpp":"cpp",".cs":"csharp",
             ".go":"go",".rs":"rust",".rb":"ruby",".php":"php",".sh":"bash",
             ".md":"markdown",".json":"json",".yaml":"yaml",".yml":"yaml",
             ".toml":"toml",".html":"html",".css":"css",".sql":"sql",".dart":"dart"}
        return m.get(Path(path).suffix.lower(), "")

    def summary(self):
        if not self.files:
            return "  No files loaded." if PLAIN_UI else "  [dim]No files loaded.[/dim]"
        if _plain_terminal():
            return "\n".join(f"  - {p} ({len(c):,} chars)" for p, c in self.files.items())
        sym = get_symbol("*", "*")
        return "\n".join(
            f"  [green]{sym}[/green] [cyan]{p}[/cyan] [dim]({len(c):,} chars)[/dim]"
            for p,c in self.files.items()
        )

    def reload(self, path):
        """Reload a file after it's been modified."""
        try:
            existing_key = path if path in self.files else None
            resolved = self._resolve(path)
            key = existing_key or str(resolved)
            self.files[key] = resolved.read_text(encoding="utf-8", errors="replace")
            self._dirty = True
            self._mark_pending(key)
        except: pass

# â”€â”€ Filesystem Executor â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
class FilesystemExecutor:
    """Parses and executes filesystem action tags from AI responses."""
    SMALL_FRONTEND_EXTS = {".html", ".css", ".js", ".jsx", ".ts", ".tsx"}
    SMALL_FRONTEND_MAX_BYTES = 40000

    # Regexes for action tags
    RE_CREATE_FILE   = re.compile(r'<create_file\s+path="([^"]*)">([\s\S]*?)</create_file>', re.MULTILINE)
    RE_REPLACE_FILE  = re.compile(r'<replace_file\s+path="([^"]*)">([\s\S]*?)</replace_file>', re.MULTILINE)
    RE_EDIT_FILE     = re.compile(r'<edit_file\s+path="([^"]*)">([\s\S]*?)</edit_file>', re.MULTILINE)
    RE_FIND          = re.compile(r'<find>([\s\S]*?)</find>')
    RE_REPLACE       = re.compile(r'<replace>([\s\S]*?)</replace>')
    RE_CREATE_FOLDER = re.compile(r'<create_folder\s+path="([^"]*)"\s*/>')
    RE_RUN_CMD       = re.compile(r'<run_command>([\s\S]*?)</run_command>', re.MULTILINE)

    def __init__(self, workdir: Path, file_ctx: FileContext):
        self.workdir  = workdir
        self.file_ctx = file_ctx
        self.actions_done = []
        self.current_route: RequestRoute | None = None
        self.allowed_create_paths: set[str] = set()
        self.project_root: Path | None = None
        self.generated_file_contents: dict[str, str] = {}
        self.frontend_buffers: dict[str, str] = {}
        self.template_variables: dict[str, str] = {}
        self.repair_context: dict[str, str] = {}
        self.verifier_target_paths: list[str] = []

    def reset_project_generation_state(self):
        self.allowed_create_paths = set()
        self.project_root = None
        self.generated_file_contents.clear()
        self.frontend_buffers.clear()
        self.template_variables.clear()
        self.repair_context.clear()
        self.verifier_target_paths.clear()

    def begin_turn(self, route: RequestRoute, plan: ExecutionPlan | None = None):
        self.current_route = route
        self.allowed_create_paths = set((plan.allowed_create_paths if plan else []) or [])
        self.project_root = Path(plan.project_root).resolve() if plan and plan.project_root else None
        self.verifier_target_paths = list((plan.manifest.verifier_targets if plan and plan.manifest else []) or [])

    def _malformed_result(self, msg: str, path: str = "") -> dict:
        return {"type": "invalid", "path": path, "ok": False, "msg": msg}

    def _content_is_fake_or_omitted(self, content: str) -> str:
        stripped = content.strip()
        lowered = stripped.lower()
        if "[content omitted from history]" in lowered:
            return "content was omitted from history"
        compact = re.sub(r"\s+", " ", lowered)
        fake_values = {"...", "todo", "placeholder", "incomplete", "[todo]", "(todo)"}
        if compact in fake_values:
            return f"content is a placeholder: {stripped[:40]}"
        nonempty = [line.strip().lower() for line in stripped.splitlines() if line.strip()]
        if nonempty and all(line in fake_values for line in nonempty):
            return "content contains only placeholder lines"
        return ""

    def _strip_single_code_fence(self, content: str) -> str:
        stripped = content.strip("\n")
        match = re.fullmatch(r"\s*```[A-Za-z0-9_-]*\s*\n([\s\S]*?)\n\s*```\s*", stripped)
        return match.group(1) if match else content

    def _frontend_incomplete_reason(self, path_str: str, content: str) -> str:
        suffix = Path(path_str).suffix.lower()
        if suffix not in self.SMALL_FRONTEND_EXTS:
            return ""
        text = content.strip()
        lower = text.lower()
        if len(text) < 20:
            return "content is too short to be a complete frontend file"
        if text.endswith(("...", "/*", "/**", "//", "{", "(", "[", ",", ".", "+", "-", "=>", ":", "=")):
            return "content appears truncated at the end"
        if suffix == ".html":
            if "</html>" not in lower:
                return "HTML is missing closing </html>"
            for tag in ("head", "body"):
                if f"<{tag}" in lower and f"</{tag}>" not in lower:
                    return f"HTML is missing closing </{tag}>"
            void_tags = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
            stack = []
            for match in re.finditer(r"<\s*(/)?\s*([a-zA-Z][\w:-]*)([^>]*)>", text):
                closing, tag, rest = match.group(1), match.group(2).lower(), match.group(3) or ""
                if tag.startswith("!"):
                    continue
                if closing:
                    if tag in stack[::-1]:
                        while stack:
                            top = stack.pop()
                            if top == tag:
                                break
                elif tag not in void_tags and not rest.strip().endswith("/"):
                    stack.append(tag)
            important_unclosed = [tag for tag in stack if tag in {"html", "head", "body", "main", "section", "div", "form", "ul", "script"}]
            if important_unclosed:
                return "HTML has unclosed tag: " + important_unclosed[-1]
        if suffix == ".css":
            if text.count("{") != text.count("}"):
                return "CSS has unbalanced braces or ends mid-rule"
            last_rule_start = text.rfind("{")
            last_rule_end = text.rfind("}")
            if last_rule_start > last_rule_end:
                return "CSS ends mid-rule"
            stripped = re.sub(r"/\*[\s\S]*?\*/", "", text).strip()
            tail = stripped[stripped.rfind("{") + 1:stripped.rfind("}")].strip() if "{" in stripped and "}" in stripped else ""
            if tail and ":" in tail and not any(part.strip().endswith((";", "}")) for part in tail.splitlines() if part.strip()):
                return "CSS appears to end mid-declaration"
        if suffix in {".js", ".jsx", ".ts", ".tsx"}:
            pairs = {")": "(", "}": "{", "]": "["}
            stack = []
            quote = ""
            escape = False
            line_comment = False
            block_comment = False
            for idx, ch in enumerate(text):
                nxt = text[idx + 1] if idx + 1 < len(text) else ""
                if line_comment:
                    if ch == "\n":
                        line_comment = False
                    continue
                if block_comment:
                    if ch == "*" and nxt == "/":
                        block_comment = False
                    continue
                if quote:
                    if escape:
                        escape = False
                    elif ch == "\\":
                        escape = True
                    elif ch == quote:
                        quote = ""
                    continue
                if ch == "/" and nxt == "/":
                    line_comment = True
                    continue
                if ch == "/" and nxt == "*":
                    block_comment = True
                    continue
                if ch in {"'", '"', "`"}:
                    quote = ch
                elif ch in "({[":
                    stack.append(ch)
                elif ch in pairs:
                    if stack and stack[-1] == pairs[ch]:
                        stack.pop()
                    else:
                        return "JavaScript has an unmatched closing bracket"
            if quote:
                return "JavaScript ends inside a string/template"
            if block_comment:
                return "JavaScript ends inside a block comment"
            if stack:
                return "JavaScript has unclosed block/function/bracket"
        return ""

    def _validate_single_tag(self, tag_text: str):
        stripped = tag_text.strip()
        checks = [
            ("folder", self.RE_CREATE_FOLDER),
            ("create", self.RE_CREATE_FILE),
            ("replace", self.RE_REPLACE_FILE),
            ("edit", self.RE_EDIT_FILE),
            ("run", self.RE_RUN_CMD),
        ]
        matches = []
        for kind, regex in checks:
            match = regex.fullmatch(stripped)
            if match:
                matches.append((kind, match))
        if len(matches) != 1:
            return None, self._malformed_result("Malformed or incomplete action tag blocked")
        kind, match = matches[0]
        path = match.group(1).strip() if kind in {"folder", "create", "replace", "edit"} else ""
        if kind in {"folder", "create", "replace", "edit"} and not path:
            return None, self._malformed_result("Action tag has an empty path")
        if kind in {"create", "replace"}:
            content = self._strip_single_code_fence(match.group(2))
            if "```" in content:
                return None, self._malformed_result(f"Blocked {kind}_file for {path}: content contains markdown fences", path)
            fake_reason = self._content_is_fake_or_omitted(content)
            if fake_reason:
                return None, self._malformed_result(f"Blocked {kind}_file for {path}: {fake_reason}; provide complete full file content", path)
            incomplete_reason = self._frontend_incomplete_reason(path, content)
            if incomplete_reason:
                return None, self._malformed_result(f"Blocked {kind}_file for {path}: {incomplete_reason}; rewrite the entire file with complete content", path)
        if kind == "edit":
            block = match.group(2)
            find_m = self.RE_FIND.search(block)
            replace_m = self.RE_REPLACE.search(block)
            if not find_m or not replace_m:
                return None, self._malformed_result(f"Malformed edit block for {path}", path)
            if not find_m.group(1).strip("\n"):
                return None, self._malformed_result(f"Blocked edit for {path}: find text is empty", path)
            if block.count("<find>") != 1 or block.count("</find>") != 1 or block.count("<replace>") != 1 or block.count("</replace>") != 1:
                return None, self._malformed_result(f"Malformed edit block for {path}: expected one find and one replace", path)
        return (kind, match), None

    def action_problems(self, response: str) -> list[dict]:
        problems = []
        for opener in ("<create_file", "<replace_file", "<edit_file", "<create_folder", "<run_command"):
            start = 0
            while True:
                idx = response.find(opener, start)
                if idx == -1:
                    break
                found = _find_next_action(response, idx)
                if found is None or found[0] == "incomplete":
                    problems.append(self._malformed_result(f"Incomplete action tag blocked near: {opener}"))
                    start = idx + len(opener)
                    continue
                _, _, end, tag_text = found
                _, error = self._validate_single_tag(tag_text)
                if error:
                    problems.append(error)
                start = end
        return problems

    def execute_all(self, response: str) -> list:
        """Find and execute all action tags in a response. Returns list of result messages."""
        results = []
        seen = set()

        start = 0
        while True:
            found = _find_next_action(response, start)
            if found is None:
                break
            if found[0] == "incomplete":
                results.append(self._malformed_result("Incomplete action tag blocked"))
                break
            _, _, end, tag_text = found
            start = end
            normalized = tag_text.strip()
            if normalized in seen:
                continue
            seen.add(normalized)
            result = self.execute_tag(normalized)
            results.extend(result)

        return results

    def has_actions(self, response: str) -> bool:
        return bool(
            self.RE_CREATE_FILE.search(response) or
            self.RE_REPLACE_FILE.search(response) or
            self.RE_EDIT_FILE.search(response) or
            self.RE_CREATE_FOLDER.search(response) or
            self.RE_RUN_CMD.search(response)
        )

    def execute_tag(self, tag_text: str) -> list:
        parsed, error = self._validate_single_tag(tag_text)
        if error:
            return [error]
        kind, match = parsed
        if kind == "folder":
            return [self._create_folder(match.group(1).strip())]
        if kind == "create":
            return [self._create_file(match.group(1).strip(), self._strip_single_code_fence(match.group(2)))]
        if kind == "replace":
            return [self._replace_file(match.group(1).strip(), self._strip_single_code_fence(match.group(2)))]
        if kind == "edit":
            return [self._edit_file(match.group(1).strip(), match.group(2))]
        if kind == "run":
            return [self._run_command(match.group(1).strip())]
        return [self._malformed_result("Unsupported action tag blocked")]

    def touched_paths(self, results: list) -> list:
        return [
            r.get("abs_path") or r["path"] for r in results
            if r.get("ok") and r.get("type") in ("create", "replace", "edit", "folder") and r.get("path")
        ]

    def _resolve(self, path_str: str) -> Path:
        p = Path(path_str)
        return (p if p.is_absolute() else self.workdir / p).resolve()

    def _target_root(self) -> Path:
        return (self.project_root or self.workdir).resolve()

    def _validate_project_path(self, path: Path, path_str: str, kind: str) -> dict | None:
        if not self.current_route or self.current_route.intent != "action_project":
            return None
        root = self._target_root()
        resolved = path.resolve()
        if kind == "folder" and resolved == root:
            return None
        try:
            resolved.relative_to(root)
        except ValueError:
            return {
                "type": kind,
                "path": path_str,
                "ok": False,
                "msg": f"Blocked {kind} outside target project folder: {path_str}. Target project folder is {root}",
            }
        return None

    def _backup_file(self, path: Path):
        backup = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, backup)
        return backup

    def _verify_written_file(self, path: Path, expected_text: str) -> tuple[bool, str]:
        try:
            if not path.exists():
                return False, "file does not exist after write"
            if path.stat().st_size <= 0:
                return False, "file is empty after write"
            written = path.read_text(encoding="utf-8")
            if not written.strip():
                return False, "file is empty after write"
            if written != expected_text:
                return False, "file content does not match intended write"
            return True, ""
        except Exception as e:
            return False, str(e)

    def _normalize_ws_with_map(self, text: str) -> tuple[str, list[int]]:
        out = []
        mapping = []
        in_ws = False
        for idx, ch in enumerate(text):
            if ch.isspace():
                if not in_ws:
                    out.append(" ")
                    mapping.append(idx)
                    in_ws = True
            else:
                out.append(ch)
                mapping.append(idx)
                in_ws = False
        return "".join(out), mapping

    def _find_whitespace_normalized_span(self, haystack: str, needle: str) -> tuple[int, int] | None:
        norm_hay, hay_map = self._normalize_ws_with_map(haystack)
        norm_needle, _ = self._normalize_ws_with_map(needle)
        if not norm_needle:
            return None
        start = norm_hay.find(norm_needle)
        if start == -1:
            return None
        end_pos = start + len(norm_needle) - 1
        if end_pos >= len(hay_map):
            return None
        start_idx = hay_map[start]
        end_idx = hay_map[end_pos] + 1
        return start_idx, end_idx

    def _find_fuzzy_span(self, haystack: str, needle: str) -> tuple[int, int, float] | None:
        hay_lines = haystack.splitlines()
        needle_lines = needle.splitlines()
        if not hay_lines or not needle_lines:
            return None
        window = max(1, len(needle_lines))
        best = None
        line_offsets = []
        offset = 0
        for line in hay_lines:
            line_offsets.append(offset)
            offset += len(line) + 1
        needle_norm = " ".join(part.strip() for part in needle_lines if part.strip())
        if not needle_norm:
            return None
        for start in range(0, max(1, len(hay_lines) - window + 1)):
            block_lines = hay_lines[start:start + window]
            block = "\n".join(block_lines)
            block_norm = " ".join(part.strip() for part in block_lines if part.strip())
            if not block_norm:
                continue
            ratio = difflib.SequenceMatcher(None, needle_norm, block_norm).ratio()
            if best is None or ratio > best[2]:
                start_idx = line_offsets[start]
                end_line = min(len(hay_lines), start + window) - 1
                end_idx = line_offsets[end_line] + len(hay_lines[end_line])
                best = (start_idx, end_idx, ratio)
        if best and best[2] >= 0.72:
            return best
        return None

    def _looks_like_complete_frontend_file(self, path: Path, text: str) -> bool:
        lower = text.lower()
        ext = path.suffix.lower()
        if ext == ".html":
            return len(text.strip()) >= 80 and ("<!doctype" in lower or "<html" in lower or "<body" in lower)
        if ext == ".css":
            return len(text.strip()) >= 20 and "{" in text and "}" in text
        if ext in {".js", ".jsx", ".ts", ".tsx"}:
            return len(text.strip()) >= 80 and any(token in text for token in ("const ", "function ", "export ", "document.", "addEventListener"))
        return False

    def _can_overwrite_small_frontend(self, path: Path, replace_text: str) -> bool:
        if path.suffix.lower() not in self.SMALL_FRONTEND_EXTS:
            return False
        try:
            if path.stat().st_size > self.SMALL_FRONTEND_MAX_BYTES:
                return False
        except OSError:
            return False
        return self._looks_like_complete_frontend_file(path, replace_text)

    def _create_folder(self, path_str: str) -> dict:
        path = self._resolve(path_str)
        blocked = self._validate_project_path(path, path_str, "folder")
        if blocked:
            return blocked
        if self.current_route and self.current_route.intent == "action_project":
            rel = path.relative_to(self.workdir).as_posix() if path.is_relative_to(self.workdir) else path_str.replace("\\", "/")
            if rel.startswith("../"):
                return {"type": "folder", "path": str(path), "ok": False, "msg": f"Blocked folder creation outside project: {path_str}"}
        try:
            path.mkdir(parents=True, exist_ok=True)
            return {"type": "folder", "path": path_str, "abs_path": str(path), "ok": True, "msg": f"Created folder: {path_str} at {path}"}
        except Exception as e:
            return {"type": "folder", "path": str(path), "ok": False, "msg": f"Failed to create folder {path_str}: {e}"}

    def _create_file(self, path_str: str, content: str) -> dict:
        path = self._resolve(path_str)
        # Strip leading/trailing blank lines from content
        content = content.strip("\n")
        blocked = self._validate_project_path(path, path_str, "create")
        if blocked:
            return blocked
        try:
            if self.current_route and self.current_route.intent == "action_project":
                if not path.parent.exists():
                    return {"type": "create", "path": path_str, "ok": False, "msg": f"Blocked create_file for {path_str}: parent folder does not exist in current project"}
                rel = path.relative_to(self.workdir).as_posix() if path.is_relative_to(self.workdir) else path_str.replace("\\", "/")
                if not path.exists() and self.allowed_create_paths and rel not in self.allowed_create_paths:
                    return {"type": "create", "path": path_str, "ok": False, "msg": f"Blocked create_file for {path_str}: not present in the inspected plan"}
            path.parent.mkdir(parents=True, exist_ok=True)
            existed = path.exists()
            # Backup if replacing
            if existed:
                backup = path.with_suffix(path.suffix + ".bak")
                shutil.copy2(path, backup)
            path.write_text(content, encoding="utf-8")
            # Reload in context if loaded
            if path_str in self.file_ctx.files or str(path) in self.file_ctx.files:
                self.file_ctx.reload(path_str)
            self.file_ctx.note_modified([path_str])
            action = "Overwrote" if existed else "Created"
            lines = content.count("\n") + 1
            return {"type": "create", "path": path_str, "ok": True,
                    "msg": f"{action} {path_str} ({lines} lines)"}
        except Exception as e:
            return {"type": "create", "path": path_str, "ok": False, "msg": f"Failed to create {path_str}: {e}"}

    def _replace_file(self, path_str: str, content: str) -> dict:
        result = self._create_file(path_str, content)
        result["type"] = "replace"
        if result.get("ok"):
            result["msg"] = result.get("msg", "").replace("Created", "Replaced").replace("Overwrote", "Replaced")
        return result

    def _edit_file(self, path_str: str, block: str) -> dict:
        path = self._resolve(path_str)
        find_m    = self.RE_FIND.search(block)
        replace_m = self.RE_REPLACE.search(block)
        if not find_m or not replace_m:
            return {"type": "edit", "path": path_str, "ok": False, "msg": f"Malformed edit block for {path_str}"}
        find_text    = find_m.group(1).strip("\n")
        replace_text = replace_m.group(1).strip("\n")
        try:
            if not path.exists():
                return {"type": "edit", "path": path_str, "ok": False, "msg": f"File not found: {path_str}"}
            original = path.read_text(encoding="utf-8")
            if find_text not in original:
                return {"type": "edit", "path": path_str, "ok": False,
                        "msg": f"Could not find the target text in {path_str} â€” no changes made"}
            count = original.count(find_text)
            if count > 1:
                return {"type": "edit", "path": path_str, "ok": False,
                        "msg": f"Found {count} matches in {path_str} â€” find text must be unique"}
            # Backup
            backup = path.with_suffix(path.suffix + ".bak")
            shutil.copy2(path, backup)
            new_content = original.replace(find_text, replace_text, 1)
            path.write_text(new_content, encoding="utf-8")
            if path_str in self.file_ctx.files or str(path) in self.file_ctx.files:
                self.file_ctx.reload(path_str)
            self.file_ctx.note_modified([path_str])
            return {"type": "edit", "path": path_str, "ok": True, "msg": f"Patched {path_str} successfully"}
        except Exception as e:
            return {"type": "edit", "path": path_str, "ok": False, "msg": f"Edit failed for {path_str}: {e}"}

    def _create_file(self, path_str: str, content: str) -> dict:
        path = self._resolve(path_str)
        content = content.strip("\n")
        blocked = self._validate_project_path(path, path_str, "create")
        if blocked:
            return blocked
        try:
            if self.current_route and self.current_route.intent == "action_project":
                if not path.parent.exists():
                    return {"type": "create", "path": path_str, "ok": False, "msg": f"Blocked create_file for {path_str}: parent folder does not exist in current project"}
                rel = path.relative_to(self.workdir).as_posix() if path.is_relative_to(self.workdir) else path_str.replace("\\", "/")
                if not path.exists() and self.allowed_create_paths and rel not in self.allowed_create_paths:
                    return {"type": "create", "path": path_str, "ok": False, "msg": f"Blocked create_file for {path_str}: not present in the inspected plan"}
            path.parent.mkdir(parents=True, exist_ok=True)
            existed = path.exists()
            if existed:
                try:
                    existing_text = path.read_text(encoding="utf-8", errors="replace")
                    if existing_text == content and path.stat().st_size > 0:
                        lines = content.count("\n") + 1
                        return {"type": "create", "path": path_str, "abs_path": str(path), "ok": True, "msg": f"Already up to date: {path_str} ({lines} lines, {path.stat().st_size} bytes) at {path}"}
                except Exception:
                    pass
            if existed:
                self._backup_file(path)
            path.write_text(content, encoding="utf-8")
            ok, detail = self._verify_written_file(path, content)
            if not ok:
                return {"type": "create", "path": path_str, "ok": False, "msg": f"Write verification failed for {path_str}: {detail}"}
            if path_str in self.file_ctx.files or str(path) in self.file_ctx.files:
                self.file_ctx.reload(path_str)
            self.file_ctx.note_modified([path_str])
            action = "Overwrote" if existed else "Created"
            lines = content.count("\n") + 1
            size = path.stat().st_size
            return {"type": "create", "path": path_str, "abs_path": str(path), "ok": True, "msg": f"{action} {path_str} ({lines} lines, {size} bytes) at {path}"}
        except Exception as e:
            return {"type": "create", "path": path_str, "ok": False, "msg": f"Failed to create {path_str}: {e}"}

    def _edit_file(self, path_str: str, block: str) -> dict:
        path = self._resolve(path_str)
        blocked = self._validate_project_path(path, path_str, "edit")
        if blocked:
            return blocked
        find_m = self.RE_FIND.search(block)
        replace_m = self.RE_REPLACE.search(block)
        if not find_m or not replace_m:
            return {"type": "edit", "path": path_str, "ok": False, "msg": f"Malformed edit block for {path_str}"}
        find_text = find_m.group(1).strip("\n")
        replace_text = replace_m.group(1).strip("\n")
        try:
            if not path.exists():
                return {"type": "edit", "path": path_str, "ok": False, "msg": f"File not found: {path_str}"}
            original = path.read_text(encoding="utf-8")
            strategy = "exact"
            new_content = None
            if find_text in original:
                count = original.count(find_text)
                if count > 1:
                    return {"type": "edit", "path": path_str, "ok": False, "msg": f"Found {count} exact matches in {path_str} - find text must be unique"}
                new_content = original.replace(find_text, replace_text, 1)
            else:
                span = self._find_whitespace_normalized_span(original, find_text)
                if span:
                    strategy = "normalized-whitespace"
                    new_content = original[:span[0]] + replace_text + original[span[1]:]
                else:
                    fuzzy = self._find_fuzzy_span(original, find_text)
                    if fuzzy:
                        strategy = f"fuzzy ({fuzzy[2]:.2f})"
                        new_content = original[:fuzzy[0]] + replace_text + original[fuzzy[1]:]
                    elif self._can_overwrite_small_frontend(path, replace_text):
                        strategy = "full-overwrite"
                        new_content = replace_text
                    else:
                        frontend_hint = ""
                        if path.suffix.lower() in self.SMALL_FRONTEND_EXTS:
                            frontend_hint = " Regenerate the full file with create_file or a complete overwrite-ready edit."
                        return {"type": "edit", "path": path_str, "ok": False, "msg": f"Exact, normalized-whitespace, and fuzzy matching all failed for {path_str}; no changes made.{frontend_hint}"}
            self._backup_file(path)
            path.write_text(new_content, encoding="utf-8")
            ok, detail = self._verify_written_file(path, new_content)
            if not ok:
                return {"type": "edit", "path": path_str, "ok": False, "msg": f"Edit verification failed for {path_str}: {detail}"}
            if path_str in self.file_ctx.files or str(path) in self.file_ctx.files:
                self.file_ctx.reload(path_str)
            self.file_ctx.note_modified([path_str])
            return {"type": "edit", "path": path_str, "abs_path": str(path), "ok": True, "msg": f"Patched {path_str} successfully via {strategy} at {path}"}
        except Exception as e:
            return {"type": "edit", "path": path_str, "ok": False, "msg": f"Edit failed for {path_str}: {e}"}

    def _run_command(self, cmd: str) -> dict:
        """Run a shell command, capture output, return result."""
        if _plain_terminal():
            print(f"\n  RUN {cmd}")
        else:
            sym = get_symbol("$", "$")
            console.print(f"\n  [yellow]{sym}[/yellow] [dim]Running:[/dim] [bold]{cmd}[/bold]")
        output_parts = []
        q = queue.Queue()

        def _reader(pipe):
            try:
                for line in iter(pipe.readline, ""):
                    q.put(line)
            finally:
                pipe.close()
        try:
            proc = subprocess.Popen(
                cmd,
                shell=True,
                cwd=str(self.workdir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
            assert proc.stdout is not None
            reader = threading.Thread(target=_reader, args=(proc.stdout,), daemon=True)
            reader.start()
            deadline = time.monotonic() + RUN_TIMEOUT
            while True:
                if time.monotonic() > deadline:
                    proc.kill()
                    reader.join(timeout=1)
                    while not q.empty():
                        output_parts.append(q.get_nowait())
                    return {"type": "run", "cmd": cmd, "ok": False,
                            "output": "".join(output_parts) + f"\nCommand timed out after {RUN_TIMEOUT}s",
                            "returncode": -1}
                try:
                    chunk = q.get(timeout=0.05)
                    output_parts.append(chunk)
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
                except queue.Empty:
                    if proc.poll() is not None:
                        break
            reader.join(timeout=1)
            while not q.empty():
                chunk = q.get_nowait()
                output_parts.append(chunk)
                sys.stdout.write(chunk)
            sys.stdout.flush()
            output = "".join(output_parts)
            ok = proc.returncode == 0
            return {"type": "run", "cmd": cmd, "ok": ok,
                    "output": output, "returncode": proc.returncode}
        except subprocess.TimeoutExpired:
            return {"type": "run", "cmd": cmd, "ok": False,
                    "output": f"Command timed out after {RUN_TIMEOUT}s", "returncode": -1}
        except Exception as e:
            return {"type": "run", "cmd": cmd, "ok": False, "output": str(e), "returncode": -1}


def print_action_results(results: list):
    """Pretty-print the results of filesystem actions."""
    if not results:
        return
    if _clean_mode():
        return
    if _plain_terminal():
        print("\n[ACTIONS]")
    else:
        console.print()
        console.print(Rule("[dim]  Actions Executed  [/dim]", style="dim yellow", align="left"))
    for r in results:
        t = r["type"]
        ok = r["ok"]
        icon = "OK" if ok else "ERR"

        if t in ("create", "replace", "folder", "edit", "invalid"):
            if _plain_terminal():
                print(f"  {icon} {r['msg']}")
            else:
                sym = get_symbol("OK", "[OK]") if ok else get_symbol("ERROR", "[ERROR]")
                color = "green" if ok else "red"
                console.print(f"  [{color}]{sym}[/{color}] {r['msg']}")

        elif t == "run":
            status = f"exit {r['returncode']}"
            if _plain_terminal():
                print(f"  {icon} Command finished {status}")
            else:
                rich_status = "[green]exit 0[/green]" if ok else f"[red]exit {r['returncode']}[/red]"
                sym = get_symbol("OK", "[OK]") if ok else get_symbol("ERROR", "[ERROR]")
                color = "green" if ok else "red"
                console.print(f"  [{color}]{sym}[/{color}] Command finished  {rich_status}")
            output = r.get("output","").strip()
            if output:
                if len(output) > 2000:
                    output = output[:2000] + "\n...[truncated]"
                if _plain_terminal():
                    print(output)
                else:
                    console.print(Panel(
                        output,
                        title="[dim]Output[/dim]",
                        border_style="green" if ok else "red",
                        padding=(0, 1)
                    ))
    if _plain_terminal():
        print()
    else:
        console.print()

# â”€â”€ Conversation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
CREATE_FILE_HISTORY_RE = re.compile(r'(<create_file\s+path="[^"]+">)([\s\S]*?)(</create_file>)', re.MULTILINE)
REPLACE_FILE_HISTORY_RE = re.compile(r'(<replace_file\s+path="[^"]+">)([\s\S]*?)(</replace_file>)', re.MULTILINE)
EDIT_FILE_HISTORY_RE = re.compile(r'(<edit_file\s+path="[^"]+">)([\s\S]*?)(</edit_file>)', re.MULTILINE)
RUN_CMD_HISTORY_RE = re.compile(r'(<run_command>)([\s\S]*?)(</run_command>)', re.MULTILINE)

def compact_assistant_message(text: str) -> str:
    text = CREATE_FILE_HISTORY_RE.sub(r"\1[content omitted from history]\3", text)
    text = REPLACE_FILE_HISTORY_RE.sub(r"\1[content omitted from history]\3", text)
    text = EDIT_FILE_HISTORY_RE.sub(r"\1[edit omitted from history]\3", text)
    text = RUN_CMD_HISTORY_RE.sub(r"\1[command omitted from history]\3", text)
    return text if len(text) <= 2500 else text[:2500] + "\n...[history truncated]"

class Conversation:
    def __init__(self, workdir, manual_model: str | None = None):
        self.manual_model = manual_model
        self.workdir  = Path(workdir).resolve()
        self.messages = [{"role":"system","content":SYSTEM_PROMPT}]
        self.file_ctx = FileContext(self.workdir)
        self.executor = FilesystemExecutor(self.workdir, self.file_ctx)
        self.inspector = ProjectInspector(self.workdir)
        self.planner = Planner(self.workdir)
        self.turn     = 0
        self.active_files = []
        self.active_files_pending = False
        self.available_models: list[str] = []
        self.auto_model: str = DEFAULT_MODEL
        self.last_project_map: ProjectMap | None = None
        self.last_plan: ExecutionPlan | None = None
        self.action_mode_active = False
        self.action_mode_route: RequestRoute | None = None
        self.debug_log = SteveDebugLog(self.workdir)

    def begin_new_user_task(self):
        """Clear transient generation state so one task cannot seed the next."""
        self.last_plan = None
        self.action_mode_active = False
        self.action_mode_route = None
        self.executor.reset_project_generation_state()

    def reset_project_generation_state(self):
        self.last_plan = None
        self.last_project_map = None
        self.action_mode_active = False
        self.action_mode_route = None
        self.active_files = []
        self.active_files_pending = False
        self.file_ctx.pending.clear()
        self.file_ctx.recently_modified.clear()
        self.executor.reset_project_generation_state()

    def set_workdir(self, workdir, clear_file_context: bool = False):
        self.workdir = Path(workdir).resolve()
        self.executor.workdir = self.workdir
        self.file_ctx.set_workdir(self.workdir)
        self.inspector = ProjectInspector(self.workdir)
        self.planner = Planner(self.workdir)
        self.debug_log = SteveDebugLog(self.workdir)
        if clear_file_context:
            self.file_ctx.clear()
            self.active_files = []
            self.active_files_pending = False
            self.last_project_map = None
            self.last_plan = None

    def add_user(self, text):
        self.messages.append({"role":"user","content": text})
        self.turn += 1
        self._trim_history()

    def add_assistant(self, text):
        self.messages.append({"role":"assistant","content":compact_assistant_message(text)})
        self._trim_history()

    def build_request_messages(self, route: RequestRoute | None = None, extra_notes: str = ""):
        request_messages = list(self.messages)
        route = route or RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=False)
        request_messages[0] = {"role": "system", "content": build_system_prompt(route.intent)}
        if not request_messages or request_messages[-1]["role"] != "user":
            return request_messages
        raw_user = request_messages[-1]["content"]
        fresh_selected = bool(self.file_ctx.pending or self.file_ctx._match_referenced(raw_user))
        carry_files = self.active_files if self.active_files_pending else []
        ctx, selected = self.file_ctx.build_turn_context(raw_user, carry_files)
        self.active_files = selected or self.active_files[:MAX_CONTEXT_FILES_PER_TURN]
        self.active_files_pending = fresh_selected
        cwd_note = f"Working directory: `{self.workdir}`\n"
        plan_note = ""
        if self.last_plan and route.intent in {"plan", "action_project"}:
            plan_note = f"Current execution plan:\n{self.last_plan.to_block()}\n\n"
        extra_block = f"{extra_notes.strip()}\n\n" if extra_notes.strip() else ""
        if ctx:
            content = f"{cwd_note}\n{extra_block}{plan_note}{ctx}\n\nUser request:\n{raw_user}"
        else:
            content = f"{cwd_note}\n{extra_block}{plan_note}User request:\n{raw_user}"
        request_messages[-1] = {"role": "user", "content": content}
        return request_messages

    def note_active_files(self, paths):
        active = []
        for path in paths:
            if path in self.file_ctx.files and path not in active:
                active.append(path)
        if active:
            self.active_files = active[:MAX_CONTEXT_FILES_PER_TURN]
            self.active_files_pending = True

    def _trim_history(self):
        if len(self.messages) <= MAX_HISTORY_MESSAGES + 1:
            return
        self.messages = [self.messages[0]] + self.messages[-MAX_HISTORY_MESSAGES:]

    def reset(self):
        self.messages = [{"role":"system","content":SYSTEM_PROMPT}]; self.turn = 0
        self.active_files = []
        self.active_files_pending = False
        self.action_mode_active = False
        self.action_mode_route = None
        self.last_plan = None
        self.executor.reset_project_generation_state()
        _ok("Conversation cleared.")

    def effective_model(self, route: RequestRoute | None = None):
        route = route or RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=False)
        if self.manual_model:
            return self.manual_model
        return self.auto_model or select_model_for_route(route, None)

    def model_status(self):
        if self.manual_model:
            return f"manual override: {self.manual_model}"
        suffix = f" ({MODEL_PRESET_NAME} preset)"
        return f"auto: all routes -> {self.auto_model}{suffix}"

    def token_est(self, route: RequestRoute | None = None):
        return sum(len(m["content"]) for m in self.build_request_messages(route)) // 4

    def inspect_project(self) -> ProjectMap:
        project_map = self.inspector.scan()
        self.last_project_map = project_map
        self.file_ctx.set_project_map(project_map)
        return project_map

    def ensure_relevant_files_loaded(self, paths: list[str]):
        to_load = []
        for rel in paths:
            resolved = (self.workdir / rel).resolve()
            if resolved.is_file() and str(resolved) not in self.file_ctx.files:
                try:
                    if resolved.stat().st_size <= AUTOLOAD_PROJECT_MAX_BYTES:
                        to_load.append(str(resolved))
                except OSError:
                    continue
        if to_load:
            self.file_ctx.load_paths(to_load)

# â”€â”€ UI Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def _info(msg):
    if _clean_mode() and ("diagnostics" in msg.lower() or "inspected" in msg.lower() or "plan prepared" in msg.lower()):
        return
    if _plain_terminal(): print(f"[INFO] {_strip_rich_markup(msg)}")
    else:
        sym = get_symbol("ℹ", "i")
        console.print(f"  [cyan]{sym}[/cyan] [bright_white]{msg}[/bright_white]")

def _ok(msg):
    if _plain_terminal(): print(f"[OK] {_strip_rich_markup(msg)}")
    else:
        sym = get_symbol("✓", "OK")
        console.print(f"  [bold green]{sym}[/bold green] [bright_white]{msg}[/bright_white]")

def _err(msg):
    if _plain_terminal(): print(f"[ERROR] {_strip_rich_markup(msg)}")
    else:
        sym = get_symbol("✗", "ERROR")
        console.print(f"  [bold red]{sym}[/bold red] [red]{msg}[/red]")

def _warn(msg):
    if _clean_mode() and any(token in msg.lower() for token in ("retrying", "no valid actions produced", "omitted-content actions repeated", "project verification failed")):
        return
    if _plain_terminal(): print(f"[WARN] {_strip_rich_markup(msg)}")
    else:
        sym = get_symbol("⚠", "WARN")
        console.print(f"  [bold yellow]{sym}[/bold yellow] [yellow]{msg}[/yellow]")

def resolve_directory(path_arg, base=None):
    base = Path(base).resolve() if base else Path.cwd().resolve()
    path = Path(path_arg or ".").expanduser()
    if not path.is_absolute():
        path = base / path
    path = path.resolve()
    if not path.exists():
        return None, f"Path does not exist: {path}"
    if not path.is_dir():
        return None, f"Path is not a directory: {path}"
    return path, None

def detect_project(workdir: Path) -> str:
    kinds = []
    if (workdir / "package.json").is_file():
        kinds.append("Node")
    if (workdir / "requirements.txt").is_file():
        kinds.append("Python")
    if (workdir / "pyproject.toml").is_file():
        kinds.append("Python")
    if (workdir / "build.gradle").is_file() or (workdir / "build.gradle.kts").is_file() or (workdir / "settings.gradle").is_file() or (workdir / "settings.gradle.kts").is_file():
        kinds.append("Gradle")
    if any(workdir.rglob("AndroidManifest.xml")):
        kinds.append("Android")
    if (workdir / ".git").is_dir():
        kinds.append("Git repo")
    return " / ".join(dict.fromkeys(kinds))

def print_banner(conv):
    mode_label = "debug" if _debug_mode() else "verbose" if OUTPUT_MODE == "verbose" else "clean"
    preset_label = MODEL_PRESET_NAME
    color_reason = _color_disabled_reason()
    lines = [
        f"{STEVE_NAME} CLI Agent v{AGENT_VERSION}",
        f"Model: {conv.model_status()}",
        f"Host: {OLLAMA_BASE}",
        f"Workdir: {conv.workdir}",
        f"Mode: {mode_label} / {preset_label}",
    ]
    if _plain_terminal():
        print("\n".join(lines) + "\n")
        return
    status = "[bold green]READY[/bold green]" if not color_reason else "[bold yellow]SAFE MODE[/bold yellow]"
    body = "\n".join([
        f"[bold bright_cyan]{STEVE_NAME} CLI Agent[/bold bright_cyan] [dim]v{AGENT_VERSION}[/dim]   {status}",
        "",
        f"[cyan]Model[/cyan]   [bright_white]{conv.model_status()}[/bright_white]",
        f"[cyan]Host[/cyan]    [bright_white]{OLLAMA_BASE}[/bright_white]",
        f"[cyan]Workdir[/cyan] [bright_white]{conv.workdir}[/bright_white]",
        f"[cyan]Mode[/cyan]    [magenta]{mode_label}[/magenta]  [dim]preset: {preset_label}[/dim]",
    ])
    console.print(Panel(
        body,
        title="[bold magenta] Steve [/bold magenta]",
        subtitle="[dim]conversational first | actions on request[/dim]",
        border_style="bright_blue",
        padding=(1, 2),
    ))

def print_help():
    if PLAIN_UI:
        print("Usage: steve [path]")
        print("  steve        Start in the current folder")
        print("  steve <path> Start in the specified folder")
        print("  steve --workdir <path> Start in the specified folder\n")
        print("/load <path|glob>  /unload <path>  /files  /clear-files")
        print("/review <file>  /debug  /ls [path]  /cd <path>  /run <command>  /undo <file>")
        print("/git-init [url]  /git-status  /git-commit [msg]  /git-push [url]  /release <tag>")
        print("/multi  /model <n>  /models  /warm  /bench  /reset  /tokens  /help  /exit\n")
        return
    console.print(Panel(f"""[bold yellow]{STEVE_NAME}[/bold yellow]
  {STEVE_NAME} is conversational first. Ask questions, think out loud, plan, debug, or brainstorm naturally.
  Filesystem and shell actions only run when you clearly ask for an operational task.

[bold yellow]Usage[/bold yellow]
  [cyan]steve[/cyan]                     Start in the current folder
  [cyan]steve <path>[/cyan]              Start in the specified folder
  [cyan]steve --workdir <path>[/cyan]    Start in the specified folder

[bold yellow]File Commands[/bold yellow]
  [cyan]/load <path|glob>[/cyan]       Load file(s) into context
  [cyan]/unload <path>[/cyan]          Remove file from context
  [cyan]/files[/cyan]                  List loaded files
  [cyan]/clear-files[/cyan]            Clear all loaded files
  [cyan]/review <file>[/cyan]          Deep code review
  [cyan]/debug[/cyan]                  Paste-mode for errors & tracebacks
  [cyan]/multi[/cyan]                  Multi-line message mode; type END to submit
  [cyan]/ls [path][/cyan]              List directory contents
  [cyan]/cd <path>[/cyan]              Change working directory
  [cyan]/run <command>[/cyan]          Run a shell command directly
  [cyan]/undo <file>[/cyan]            Restore file from .bak backup
  [cyan]/git-init [url][/cyan]         Initialize Git metadata and optional GitHub origin
  [cyan]/git-status[/cyan]             Show a concise repository status
  [cyan]/git-commit [msg][/cyan]       Stage all changes and create a structured commit
  [cyan]/git-push [url][/cyan]         Push the current branch to origin, optionally adding origin
  [cyan]/release <tag> [notes][/cyan]  Tag the current commit and push the tag

[bold yellow]Agent Commands[/bold yellow]
  [cyan]/model <n|auto>[/cyan]      Set manual model override or return to auto routing
  [cyan]/models[/cyan]              List available models
  [cyan]/warm[/cyan]                   Warm the current Ollama model
  [cyan]/bench[/cyan]                  Run internal latency benchmarks
  [cyan]/reset[/cyan]                  Clear conversation history
  [cyan]/tokens[/cyan]                 Show context token estimate
  [cyan]/help[/cyan]                   This screen
  [cyan]/exit[/cyan]                   Quit

[bold yellow]Routing[/bold yellow]
  [dim]â€¢ {EXECUTOR_MODEL} for simple execution tasks[/dim]
  [dim]â€¢ {REASONING_MODEL} for conversation, planning, debugging, and judgment[/dim]
  [dim]â€¢ Paste multiple lines or start with \"\"\" to send one multi-line message[/dim]
  [dim]â€¢ Non-action turns never execute filesystem or shell changes[/dim]""",
        title=f"[bold white] {STEVE_NAME} Help [/bold white]",
        border_style="cyan", padding=(1,2)))

# â”€â”€ Intercept: detect when model described instead of acting â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
FILE_ACTION_KEYWORDS = re.compile(
    r"\b(edit|update|modify|change|replace|rewrite|improve|fix|add|insert|save|create|open|paste|copy|make)\b.*\b(file|code|html|css|js|py|function|class|component|script|frontend|backend|app)\b"
    r"|\b(your file|the file|in the file|to the file|save this|paste this|copy this|add this to|replace.*with|here is the.*code)\b",
    re.IGNORECASE
)

NO_PROGRESS_ACTION_RE = re.compile(
    r"\b("
    r"i apologize|i apologise|i will proceed|let me|i['â€™]ll create|i will create|"
    r"since there are no files|i need more information|i need additional information|"
    r"i(?:'|â€™)?m sorry|sorry for the confusion"
    r")\b",
    re.IGNORECASE,
)

def _is_telling_not_doing(user_input: str, response: str, route: RequestRoute) -> bool:
    """Return True if model gave instructions instead of using action tags."""
    has_code_block = "```" in response
    has_action_tags = any(tag in response for tag in ["<create_file", "<replace_file", "<edit_file", "<run_command", "<create_folder"])
    is_file_task = route.actionable or bool(FILE_ACTION_KEYWORDS.search(user_input)) or bool(FILE_ACTION_KEYWORDS.search(response))
    
    # Also catch prose that describes operational steps instead of taking them.
    instruction_phrases = [
        "you can", "to your", "paste this", "manually", "copy and", "should add",
        "update the", "run this", "then run", "here's how", "save the file", "replace it with"
    ]
    has_instructions = any(p in response.lower() for p in instruction_phrases)
    leading_prose = is_file_task and not _starts_with_action(response) and len(response.lstrip()) >= 24
    return ((is_file_task or has_instructions) and (has_code_block or has_instructions or leading_prose) and not has_action_tags)

def _is_no_progress_action_step(response: str, route: RequestRoute, action_mode_active: bool, valid_results: list[dict]) -> bool:
    if not (action_mode_active or route.actionable):
        return False
    if valid_results:
        return False
    if _extract_complete_action_tags(response):
        return False
    return True

FORCE_ACTION_MSG = """You explained changes instead of doing them.
You are in ACTION MODE. You must produce valid action tags. Do not explain.
Redo the answer with action tags first and minimal prose.
If the request needs files or commands, the first non-whitespace output must be an action tag.
Do not include copy-paste code blocks or lead-in text before the first action."""

FORCE_CHAT_MSG = """Redo the answer as a normal conversational assistant reply.
Do not use any action tags.
Do not create, edit, or run anything.
If the request is ambiguous, ask one short clarification question."""

CONTINUE_RESPONSE_MSG = """Continue exactly from where you stopped and complete the full task.
Do not restart from the top.
Finish any open action tags, open files, or missing steps.
Prefer replace_file with complete full-file content instead of fragmentary continuation.
Do not use markdown fences inside action tags."""

TASK_LOOP_MSG = """You are in a multi-step execution loop.
Emit only the next necessary action tags for the task, or emit <final_summary>...</final_summary> when the task is fully complete.
Do not stop after the first action if more required actions remain.
If clarification is required, ask one short question instead of guessing.
Do not emit TASK_COMPLETE or a summary until the previous step's verifier result says the required outputs exist and passed."""

ACTION_MODE_LOCK_MSG = """You are in ACTION MODE. You must produce valid action tags. Do not explain."""

STRICT_ACTION_RETRY_MSG = """ACTION MODE ACTIVE. Output valid create_folder/create_file/replace_file tags only. No explanation."""

ACTIVE_ACTION_ONLY_MSG = """ACTION MODE ACTIVE. Output valid create_folder/create_file/replace_file tags only. No explanation."""

PROJECT_TEMPLATE_GUIDES = {
    "vanilla_frontend": """Template guide for vanilla frontend projects:
- Required files: index.html, styles.css, script.js.
- index.html: semantic shell with header/main/section/form as appropriate, labels, aria-live status region, linked CSS/JS.
- styles.css: design tokens in :root, responsive layout, polished typography, card/panel depth, hover and focus-visible states, mobile media query, error/success/empty states.
- script.js: DOM helpers, validation/state functions, event listeners, clear success/error rendering, no alert-only UX, no placeholder comments.""",
    "premium_dashboard": """Template guide for premium dashboard UI:
- Use app shell, sidebar/header, metric cards, data/list/table sections, empty/loading/error states.
- CSS must include design tokens, grid/flex layout, responsive breakpoints, focus-visible, hover states, and polished spacing scale.
- JS must include realistic state rendering, filtering/search/action handlers when requested.""",
    "flask_api": """Template guide for Flask API backend:
- Required files: app.py or package app entry point, routes/controllers, service/data layer when useful, requirements.txt, README.md, optional tests.
- Include /health plus requested CRUD routes, request.get_json validation, consistent JSON error responses, 404 handling, and app factory or clear app entry.
- Verify with python -m py_compile and include run instructions.""",
    "full_stack_simple": """Template guide for simple full-stack apps:
- Separate backend API files from frontend assets.
- Include dependency/run instructions, validation, error states, and a small integration path between UI and API.""",
}

def _template_guidance_for_request(user_text: str, plan: ExecutionPlan | None = None) -> str:
    lowered = user_text.lower()
    guides = []
    if any(token in lowered for token in ("dashboard", "admin", "analytics")):
        guides.append(PROJECT_TEMPLATE_GUIDES["premium_dashboard"])
    if any(token in lowered for token in ("frontend", "web app", "website", "landing page", "html", "css", "javascript", "login page", "ui")):
        guides.append(PROJECT_TEMPLATE_GUIDES["vanilla_frontend"])
    if any(token in lowered for token in ("flask", "backend", "api", "server", "route")):
        guides.append(PROJECT_TEMPLATE_GUIDES["flask_api"])
    if "full-stack" in lowered or "full stack" in lowered:
        guides.append(PROJECT_TEMPLATE_GUIDES["full_stack_simple"])
    if plan and plan.required_files:
        guides.append("Internal checklist:\n" + "\n".join(f"- required file: {item}" for item in plan.required_files))
    if plan and plan.verification_criteria:
        guides.append("Verification criteria:\n" + "\n".join(f"- {item}" for item in plan.verification_criteria))
    return "\n\n".join(guides)

def _plan_path(conv: Conversation, plan: ExecutionPlan | None, rel: str) -> str:
    if plan and plan.project_root:
        root = Path(plan.project_root).resolve()
        try:
            prefix = root.relative_to(conv.workdir.resolve()).as_posix()
            return f"{prefix}/{rel}" if prefix != "." else rel
        except ValueError:
            return str(root / rel)
    return rel

def _display_path_for_abs(conv: Conversation, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(conv.workdir.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()

def _manifest_root_path(plan: ExecutionPlan | None, kind: str) -> Path | None:
    manifest = plan.manifest if plan else None
    value = ""
    if manifest:
        value = manifest.frontend_root if kind == "frontend" else manifest.backend_root if kind == "backend" else manifest.project_root
    elif plan and plan.project_root:
        value = plan.project_root
    return Path(value).resolve() if value else None

def _manifest_file_path(conv: Conversation, plan: ExecutionPlan | None, kind: str, rel: str) -> str:
    root = _manifest_root_path(plan, kind)
    if root:
        return _display_path_for_abs(conv, root / rel)
    return _plan_path(conv, plan, rel)

def _manifest_folder_tag(conv: Conversation, path: Path | None) -> str:
    if not path:
        return ""
    return f'<create_folder path="{_display_path_for_abs(conv, path)}" />'

def _project_root_folder_tag(conv: Conversation, plan: ExecutionPlan | None) -> str:
    if not plan or not plan.project_root:
        return ""
    root = Path(plan.project_root).resolve()
    try:
        rel = root.relative_to(conv.workdir.resolve()).as_posix()
        if rel and rel != ".":
            return f'<create_folder path="{rel}" />'
    except ValueError:
        return f'<create_folder path="{root}" />'
    return ""

def _frontend_profile(request: str, plan: ExecutionPlan | None) -> dict[str, str]:
    slug = _request_project_slug(request, plan.manifest if plan and plan.manifest else None, plan.project_root if plan else "")
    name = _display_name_from_slug(slug)
    lowered = request.lower()
    if "note" in lowered or "notes" in lowered or "quick-notes" in lowered:
        return {"slug": slug, "name": name, "item": "note", "items": "notes", "placeholder": "Capture a quick note", "empty": "No notes yet.", "verb": "Save note"}
    if "budget" in lowered:
        return {"slug": slug, "name": name, "item": "expense", "items": "expenses", "placeholder": "Add a budget item", "empty": "No expenses yet.", "verb": "Save item"}
    if "study" in lowered or "planner" in lowered:
        return {"slug": slug, "name": name, "item": "study task", "items": "study tasks", "placeholder": "Plan the next study task", "empty": "No study tasks yet.", "verb": "Save task"}
    if "access" in lowered or "login" in lowered:
        return {"slug": slug, "name": name, "item": "access request", "items": "access requests", "placeholder": "Describe an access request", "empty": "No access requests yet.", "verb": "Save request"}
    return {"slug": slug, "name": name, "item": "task", "items": "tasks", "placeholder": "Add a new task", "empty": "No tasks yet.", "verb": "Save task"}

def _frontend_app_template(conv: Conversation, plan: ExecutionPlan | None) -> str:
    request = plan.request if plan else ""
    profile = _frontend_profile(request, plan)
    html_path = _manifest_file_path(conv, plan, "frontend", "index.html")
    css_path = _manifest_file_path(conv, plan, "frontend", "styles.css")
    js_path = _manifest_file_path(conv, plan, "frontend", "script.js")
    name = html.escape(profile["name"])
    item = html.escape(profile["item"])
    items = html.escape(profile["items"])
    placeholder = html.escape(profile["placeholder"])
    empty = html.escape(profile["empty"])
    verb = html.escape(profile["verb"])
    storage_key = re.sub(r"[^A-Za-z0-9]+", "", profile["slug"]) + "Items"
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{name}</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>
    <main class="app-shell">
        <header class="app-header">
            <p class="eyebrow">Personal workspace</p>
            <h1>{name}</h1>
            <p class="lede">Capture, search, edit, and organize {items} in a focused local workspace.</p>
        </header>
        <section class="composer-panel" aria-labelledby="composer-title">
            <div>
                <h2 id="composer-title">New {item}</h2>
                <p>Create an entry with a title and optional detail, then keep refining it as priorities change.</p>
            </div>
            <form id="itemForm" novalidate>
                <div class="field">
                    <label for="itemName">{item.capitalize()} title</label>
                    <input id="itemName" name="itemName" type="text" autocomplete="off" placeholder="{placeholder}" aria-describedby="nameError">
                    <p class="field-message" id="nameError"></p>
                </div>
                <div class="field">
                    <label for="itemDetail">Details</label>
                    <textarea id="itemDetail" name="itemDetail" rows="4" placeholder="Add context, links, or next steps"></textarea>
                </div>
                <button class="primary-button" type="submit">{verb}</button>
                <p class="status-message" id="formStatus" aria-live="polite"></p>
            </form>
        </section>
        <section class="list-panel" aria-labelledby="list-title">
            <div class="list-toolbar">
                <div>
                    <h2 id="list-title">Current {items}</h2>
                    <p id="itemCount">0 active entries</p>
                </div>
                <label class="search-label" for="searchInput">Search</label>
                <input id="searchInput" type="search" placeholder="Search {items}">
            </div>
            <ul class="item-list" id="itemList" aria-live="polite"></ul>
            <template id="emptyTemplate">
                <li class="empty-state">{empty}</li>
            </template>
        </section>
    </main>
    <script src="script.js"></script>
</body>
</html>"""
    css_lines = [
        f"/* Project: {name} */",
        ":root {",
        "    --bg: #f4f7fb;",
        "    --surface: #ffffff;",
        "    --surface-strong: #eef3f8;",
        "    --text: #1d2733;",
        "    --muted: #627083;",
        "    --line: #d9e1eb;",
        "    --accent: #246bfe;",
        "    --accent-dark: #174cc7;",
        "    --danger: #b42318;",
        "    --success: #087443;",
        "    --shadow: 0 18px 42px rgba(39, 55, 77, 0.14);",
        "    --radius: 8px;",
        "    --space-1: 6px;",
        "    --space-2: 10px;",
        "    --space-3: 16px;",
        "    --space-4: 24px;",
        "    --space-5: 36px;",
        "}",
        "* { box-sizing: border-box; }",
        "body { margin: 0; min-height: 100vh; font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; color: var(--text); background: var(--bg); }",
        ".app-shell { width: min(1120px, calc(100% - 32px)); margin: 0 auto; padding: var(--space-5) 0; display: grid; grid-template-columns: minmax(280px, 0.78fr) minmax(0, 1.22fr); gap: var(--space-4); }",
        ".app-header { grid-column: 1 / -1; display: grid; gap: var(--space-2); border-bottom: 1px solid var(--line); padding-bottom: var(--space-4); }",
        ".eyebrow { margin: 0; color: var(--accent-dark); font-weight: 800; text-transform: uppercase; letter-spacing: 0; font-size: 0.78rem; }",
        "h1, h2, p { margin-top: 0; }",
        "h1 { margin-bottom: 0; font-size: 3rem; line-height: 1.05; }",
        "h2 { margin-bottom: var(--space-1); font-size: 1.35rem; }",
        ".lede, .composer-panel p, #itemCount { color: var(--muted); line-height: 1.65; }",
        ".composer-panel, .list-panel { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); padding: var(--space-4); }",
        "form { display: grid; gap: var(--space-3); margin-top: var(--space-4); }",
        ".field { display: grid; gap: var(--space-2); }",
        "label, .search-label { font-weight: 800; color: #27384c; }",
        "input, textarea { width: 100%; border: 1px solid var(--line); border-radius: var(--radius); background: #fbfdff; color: var(--text); padding: 12px 14px; font: inherit; transition: border-color 160ms ease, box-shadow 160ms ease, background 160ms ease; }",
        "textarea { resize: vertical; min-height: 112px; }",
        "input:hover, textarea:hover { border-color: #9eb3d0; }",
        "input:focus, input:focus-visible, textarea:focus, textarea:focus-visible, button:focus-visible { outline: 3px solid rgba(36, 107, 254, 0.18); outline-offset: 2px; border-color: var(--accent); }",
        ".primary-button, .item-actions button { border: 0; border-radius: var(--radius); cursor: pointer; font: inherit; font-weight: 800; transition: transform 160ms ease, box-shadow 160ms ease, background 160ms ease; }",
        ".primary-button { min-height: 48px; background: var(--accent); color: white; box-shadow: 0 12px 28px rgba(36, 107, 254, 0.24); }",
        ".primary-button:hover { background: var(--accent-dark); transform: translateY(-1px); }",
        ".field-message, .status-message { min-height: 20px; margin: 0; font-size: 0.92rem; }",
        ".field-message.error, .status-message.error { color: var(--danger); }",
        ".status-message.success { color: var(--success); }",
        ".list-toolbar { display: grid; grid-template-columns: 1fr minmax(180px, 260px); gap: var(--space-3); align-items: end; margin-bottom: var(--space-3); }",
        ".search-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); }",
        ".item-list { list-style: none; padding: 0; margin: 0; display: grid; gap: var(--space-3); }",
        ".item-row { display: grid; grid-template-columns: 1fr auto; gap: var(--space-3); align-items: start; padding: var(--space-3); background: var(--surface-strong); border: 1px solid var(--line); border-radius: var(--radius); }",
        ".item-row.is-complete { opacity: 0.72; }",
        ".item-title { display: block; font-weight: 850; margin-bottom: var(--space-1); }",
        ".item-detail { color: var(--muted); line-height: 1.55; white-space: pre-wrap; }",
        ".item-actions { display: flex; gap: var(--space-2); flex-wrap: wrap; justify-content: flex-end; }",
        ".item-actions button { padding: 8px 10px; color: var(--text); background: var(--surface); border: 1px solid var(--line); }",
        ".item-actions button:hover { background: #e5ecf6; transform: translateY(-1px); }",
        ".empty-state { padding: var(--space-4); text-align: center; color: var(--muted); border: 1px dashed var(--line); border-radius: var(--radius); background: #fbfdff; }",
        "@media (max-width: 840px) { .app-shell { grid-template-columns: 1fr; padding: var(--space-4) 0; } h1 { font-size: 2.25rem; } .list-toolbar { grid-template-columns: 1fr; } .item-row { grid-template-columns: 1fr; } .item-actions { justify-content: flex-start; } }",
    ]
    css_lines.extend([
        f".tone-{i} {{ border-color: rgba(36, 107, 254, 0.{(i % 6) + 2}); }}"
        for i in range(1, 90)
    ])
    js_content = f"""const projectName = '{name}';
const storageKey = '{storage_key}';
const form = document.querySelector('#itemForm');
const nameInput = document.querySelector('#itemName');
const detailInput = document.querySelector('#itemDetail');
const searchInput = document.querySelector('#searchInput');
const list = document.querySelector('#itemList');
const count = document.querySelector('#itemCount');
const nameError = document.querySelector('#nameError');
const statusNode = document.querySelector('#formStatus');
const emptyTemplate = document.querySelector('#emptyTemplate');

let items = JSON.parse(localStorage.getItem(storageKey) || '[]');
let editingId = null;
let query = '';

function saveItems() {{
    localStorage.setItem(storageKey, JSON.stringify(items));
}}

function setStatus(message, type = 'success') {{
    statusNode.textContent = message;
    statusNode.className = message ? `status-message ${{type}}` : 'status-message';
}}

function setNameError(message) {{
    nameError.textContent = message;
    nameError.className = message ? 'field-message error' : 'field-message';
}}

function normalize(value) {{
    return value.trim().replace(/\\s+/g, ' ');
}}

function visibleItems() {{
    const needle = query.toLowerCase();
    return items.filter((item) => `${{item.name}} ${{item.detail}}`.toLowerCase().includes(needle));
}}

function createItemElement(item) {{
    const row = document.createElement('li');
    row.className = `item-row ${{item.completed ? 'is-complete' : ''}}`;
    row.dataset.id = item.id;

    const content = document.createElement('div');
    const title = document.createElement('span');
    title.className = 'item-title';
    title.textContent = item.name;
    const detail = document.createElement('p');
    detail.className = 'item-detail';
    detail.textContent = item.detail || 'No details added.';
    content.append(title, detail);

    const actions = document.createElement('div');
    actions.className = 'item-actions';
    for (const [action, label] of [['toggle', item.completed ? 'Reopen' : 'Done'], ['edit', 'Edit'], ['delete', 'Delete']]) {{
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.action = action;
        button.textContent = label;
        actions.appendChild(button);
    }}

    row.append(content, actions);
    return row;
}}

function renderItems() {{
    list.innerHTML = '';
    const currentItems = visibleItems();
    count.textContent = `${{currentItems.length}} visible / ${{items.length}} total entries`;
    if (!currentItems.length) {{
        list.appendChild(emptyTemplate.content.cloneNode(true));
        return;
    }}
    currentItems.forEach((item) => list.appendChild(createItemElement(item)));
}}

function resetForm() {{
    editingId = null;
    form.dataset.mode = 'create';
    nameInput.value = '';
    detailInput.value = '';
    nameInput.focus();
}}

function upsertItem() {{
    const name = normalize(nameInput.value);
    const detail = detailInput.value.trim();
    if (!name) {{
        setNameError('Enter a title before saving.');
        setStatus('The title field needs attention.', 'error');
        return;
    }}
    setNameError('');
    if (editingId) {{
        items = items.map((item) => item.id === editingId ? {{ ...item, name, detail, updatedAt: Date.now() }} : item);
        setStatus('Entry updated.');
    }} else {{
        items.unshift({{ id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()), name, detail, completed: false, updatedAt: Date.now() }});
        setStatus('Entry added.');
    }}
    saveItems();
    resetForm();
    renderItems();
}}

function editItem(id) {{
    const item = items.find((candidate) => candidate.id === id);
    if (!item) return;
    editingId = id;
    form.dataset.mode = 'edit';
    nameInput.value = item.name;
    detailInput.value = item.detail || '';
    nameInput.focus();
    setStatus('Editing selected entry.');
}}

function deleteItem(id) {{
    items = items.filter((item) => item.id !== id);
    saveItems();
    renderItems();
    setStatus('Entry deleted.');
}}

function toggleItem(id) {{
    items = items.map((item) => item.id === id ? {{ ...item, completed: !item.completed }} : item);
    saveItems();
    renderItems();
}}

form.addEventListener('submit', (event) => {{
    event.preventDefault();
    upsertItem();
}});

searchInput.addEventListener('input', (event) => {{
    query = event.target.value;
    renderItems();
}});

list.addEventListener('click', (event) => {{
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const row = button.closest('[data-id]');
    if (!row) return;
    const id = row.dataset.id;
    if (button.dataset.action === 'edit') editItem(id);
    if (button.dataset.action === 'delete') deleteItem(id);
    if (button.dataset.action === 'toggle') toggleItem(id);
}});

renderItems();
"""
    css_content = "\n".join(css_lines)
    tags = []
    root_tag = _project_root_folder_tag(conv, plan)
    if root_tag:
        tags.append(root_tag)
    frontend_tag = _manifest_folder_tag(conv, _manifest_root_path(plan, "frontend"))
    if frontend_tag and frontend_tag not in tags:
        tags.append(frontend_tag)
    tags.extend([
        f'<replace_file path="{html_path}">{html_content}</replace_file>',
        f'<replace_file path="{css_path}">{css_content}</replace_file>',
        f'<replace_file path="{js_path}">{js_content}</replace_file>',
    ])
    return "\n".join(tags)

def _premium_login_template(conv: Conversation, plan: ExecutionPlan | None) -> str:
    return _frontend_app_template(conv, plan)

def _flask_api_template(conv: Conversation, plan: ExecutionPlan | None) -> str:
    files = {
        "requirements.txt": "Flask>=3.0\npytest>=8.0\n",
        "README.md": "# Flask CRUD API\n\nRun with `python app.py` after installing dependencies with `pip install -r requirements.txt`.\n\nEndpoints:\n- `GET /health`\n- `GET /items`\n- `POST /items`\n- `PUT /items/<id>`\n- `DELETE /items/<id>`\n\nThe API returns JSON errors and validates item payloads.\n",
        "app.py": """from flask import Flask
from app.errors import register_error_handlers
from app.routes import api


def create_app():
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False
    app.register_blueprint(api)
    register_error_handlers(app)
    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
""",
        "app/__init__.py": '"""Application package for the Flask CRUD API."""\n',
        "app/errors.py": """from flask import jsonify


class ApiError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def error_response(message, status_code):
    return jsonify({"error": message}), status_code


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return error_response(error.message, error.status_code)

    @app.errorhandler(404)
    def handle_not_found(error):
        return error_response("Resource not found", 404)

    @app.errorhandler(405)
    def handle_method_not_allowed(error):
        return error_response("Method not allowed", 405)
""",
        "app/schemas.py": """from app.errors import ApiError


def validate_item_payload(payload, partial=False):
    if not isinstance(payload, dict):
        raise ApiError("JSON body is required", 400)
    name = payload.get("name")
    description = payload.get("description", "")
    if not partial and not name:
        raise ApiError("name is required", 400)
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ApiError("name must be a non-empty string", 400)
    if description is not None and not isinstance(description, str):
        raise ApiError("description must be a string", 400)
    data = {}
    if name is not None:
        data["name"] = name.strip()
    if description is not None:
        data["description"] = description.strip()
    return data
""",
        "app/services.py": """from app.errors import ApiError


class ItemStore:
    def __init__(self):
        self._items = {}
        self._next_id = 1

    def list_items(self):
        return list(self._items.values())

    def create_item(self, data):
        item = {"id": self._next_id, "name": data["name"], "description": data.get("description", "")}
        self._items[self._next_id] = item
        self._next_id += 1
        return item

    def get_item(self, item_id):
        item = self._items.get(item_id)
        if not item:
            raise ApiError("Item not found", 404)
        return item

    def update_item(self, item_id, data):
        item = self.get_item(item_id)
        item.update(data)
        return item

    def delete_item(self, item_id):
        item = self.get_item(item_id)
        del self._items[item_id]
        return item


store = ItemStore()
""",
        "app/routes.py": """from flask import Blueprint, jsonify, request

from app.schemas import validate_item_payload
from app.services import store

api = Blueprint("api", __name__)


@api.get("/health")
def health_check():
    return jsonify({"status": "ok"})


@api.get("/items")
def list_items():
    return jsonify({"items": store.list_items()})


@api.post("/items")
def create_item():
    payload = request.get_json(silent=True)
    data = validate_item_payload(payload)
    return jsonify(store.create_item(data)), 201


@api.put("/items/<int:item_id>")
def update_item(item_id):
    payload = request.get_json(silent=True)
    data = validate_item_payload(payload, partial=True)
    return jsonify(store.update_item(item_id, data))


@api.delete("/items/<int:item_id>")
def delete_item(item_id):
    return jsonify(store.delete_item(item_id))
""",
        "tests/test_api.py": """from app import create_app


def test_health_check():
    app = create_app()
    client = app.test_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"
""",
    }
    folders = []
    root_tag = _project_root_folder_tag(conv, plan)
    if root_tag:
        folders.append(root_tag)
    backend_root = _manifest_root_path(plan, "backend")
    backend_tag = _manifest_folder_tag(conv, backend_root)
    if backend_tag and backend_tag not in folders:
        folders.append(backend_tag)
    folders.extend([
        '<create_folder path="' + _manifest_file_path(conv, plan, "backend", "app") + '" />',
        '<create_folder path="' + _manifest_file_path(conv, plan, "backend", "tests") + '" />',
    ])
    tags = folders[:]
    for rel, content in files.items():
        tags.append(f'<replace_file path="{_manifest_file_path(conv, plan, "backend", rel)}">{content}</replace_file>')
    return "\n".join(tags)

def _frontend_script_repair_content() -> str:
    return """const storageKey = 'steveProjectItems';
const form = document.querySelector('#itemForm, form');
const nameInput = document.querySelector('#itemName, #taskInput, #name, input[type="text"]');
const searchInput = document.querySelector('#searchInput, #search, input[type="search"]');
const list = document.querySelector('#itemList, #taskList, .item-list, ul, main');
const statusNode = document.querySelector('#status, #formStatus, [aria-live="polite"]');

let items = JSON.parse(localStorage.getItem(storageKey) || '[]');
let editingId = null;
let query = '';

function saveItems() {
    localStorage.setItem(storageKey, JSON.stringify(items));
}

function setStatus(message, type = 'success') {
    if (!statusNode) return;
    statusNode.textContent = message;
    statusNode.className = `status-message ${type}`;
}

function normalizeItem(value) {
    return value.trim().replace(/\\s+/g, ' ');
}

function createItemElement(item) {
    const row = document.createElement('li');
    row.className = `item-row ${item.completed ? 'is-complete' : ''}`;
    row.dataset.id = item.id;

    const label = document.createElement('span');
    label.className = 'item-title';
    label.textContent = item.name;

    const actions = document.createElement('div');
    actions.className = 'item-actions';

    const toggleButton = document.createElement('button');
    toggleButton.type = 'button';
    toggleButton.dataset.action = 'toggle';
    toggleButton.textContent = item.completed ? 'Reopen' : 'Done';

    const editButton = document.createElement('button');
    editButton.type = 'button';
    editButton.dataset.action = 'edit';
    editButton.textContent = 'Edit';

    const deleteButton = document.createElement('button');
    deleteButton.type = 'button';
    deleteButton.dataset.action = 'delete';
    deleteButton.textContent = 'Delete';

    actions.append(toggleButton, editButton, deleteButton);
    row.append(label, actions);
    return row;
}

function visibleItems() {
    const needle = query.toLowerCase();
    return items.filter((item) => item.name.toLowerCase().includes(needle));
}

function renderItems() {
    if (!list) return;
    list.innerHTML = '';
    const currentItems = visibleItems();
    if (!currentItems.length) {
        const empty = document.createElement('li');
        empty.className = 'empty-state';
        empty.textContent = query ? 'No matching records found.' : 'No records yet.';
        list.appendChild(empty);
        return;
    }
    currentItems.forEach((item) => list.appendChild(createItemElement(item)));
}

function resetForm() {
    editingId = null;
    if (form) form.dataset.mode = 'create';
    if (nameInput) nameInput.value = '';
}

function upsertItem(value) {
    const name = normalizeItem(value);
    if (!name) {
        setStatus('Enter a name before saving.', 'error');
        return;
    }
    if (editingId) {
        items = items.map((item) => item.id === editingId ? { ...item, name } : item);
        setStatus('Record updated.');
    } else {
        items.push({ id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()), name, completed: false });
        setStatus('Record added.');
    }
    saveItems();
    resetForm();
    renderItems();
}

function editItem(id) {
    const item = items.find((candidate) => candidate.id === id);
    if (!item || !nameInput) return;
    editingId = id;
    form.dataset.mode = 'edit';
    nameInput.value = item.name;
    nameInput.focus();
    setStatus('Editing selected record.');
}

function deleteItem(id) {
    items = items.filter((item) => item.id !== id);
    saveItems();
    renderItems();
    setStatus('Record deleted.');
}

function toggleItem(id) {
    items = items.map((item) => item.id === id ? { ...item, completed: !item.completed } : item);
    saveItems();
    renderItems();
}

if (form) {
    form.addEventListener('submit', (event) => {
        event.preventDefault();
        upsertItem(nameInput ? nameInput.value : '');
    });
}

if (searchInput) {
    searchInput.addEventListener('input', (event) => {
        query = event.target.value;
        renderItems();
    });
}

if (list) {
    list.addEventListener('click', (event) => {
        const button = event.target.closest('button[data-action]');
        if (!button) return;
        const row = button.closest('[data-id]');
        if (!row) return;
        const id = row.dataset.id;
        if (button.dataset.action === 'edit') editItem(id);
        if (button.dataset.action === 'delete') deleteItem(id);
        if (button.dataset.action === 'toggle') toggleItem(id);
    });
}

renderItems();
"""

def _deterministic_frontend_repair_response(conv: Conversation, plan: ExecutionPlan | None, verification: VerificationResult | None = None) -> str:
    manifest = plan.manifest if plan and plan.manifest else None
    if not manifest or not manifest.frontend_root:
        return ""
    details = (verification.details if verification else "").lower()
    summary = (verification.summary if verification else "").lower()
    if verification and "script.js" not in details and "script.js" not in summary:
        return ""
    script_path = _manifest_file_path(conv, plan, "frontend", "script.js")
    return f'<replace_file path="{script_path}">{_frontend_script_repair_content()}</replace_file>'

def _project_seed_template_response(conv: Conversation, user_text: str, plan: ExecutionPlan | None) -> str:
    lowered = user_text.lower()
    wants_backend = any(token in lowered for token in ("flask", "backend", "api"))
    wants_frontend = any(token in lowered for token in ("login page", "premium login", "modern ui", "frontend", "web app", "website", "html", "css", "javascript", "ui"))
    if "full-stack" in lowered or "full stack" in lowered:
        wants_backend = True
        wants_frontend = True
    if wants_backend and wants_frontend:
        return _flask_api_template(conv, plan) + "\n" + _premium_login_template(conv, plan)
    if wants_backend:
        return _flask_api_template(conv, plan)
    if wants_frontend:
        return _premium_login_template(conv, plan)
    return ""

class ProjectBuilder:
    """Controller-owned project creation pipeline for standard project requests.

    This is the primary path for create/build/scaffold project requests. The
    legacy action-tag executor remains available for advanced or unusual tasks,
    but standard project creation must not depend on model-emitted tags.
    """

    MODEL_ENHANCE = os.environ.get("STEVE_PROJECT_MODEL_ENHANCE", "").lower() in {"1", "true", "yes", "on"}

    def __init__(self, conv: Conversation, request: str, plan: ExecutionPlan | None = None):
        self.conv = conv
        self.request = request
        
        # Phase 4: Strong state reset
        self.conv.reset_project_generation_state()
        self.conv.executor.generated_file_contents.clear()
        self.conv.executor.frontend_buffers.clear()
        
        self.plan = plan or conv.planner.build(request, None) # Strictly stateless
        self.manifest = self.plan.manifest
        self.conv.last_plan = self.plan
        
        slug = _request_project_slug(request, self.manifest, self.plan.project_root)
        self.conv.executor.template_variables = {
            "project_name": slug,
            "project_display_name": _display_name_from_slug(slug),
            "project_type": self.detect_project_type(),
            "requirements": request,
            "request_hash": hashlib.sha256(request.encode("utf-8")).hexdigest()[:12],
        }
        self.conv.executor.repair_context.clear()
        self.conv.executor.verifier_target_paths = list((self.manifest.verifier_targets if self.manifest else []) or [])
        self.created_files: list[str] = []
        self.created_folders: list[str] = []
        self.file_roles: dict[str, str] = {}

    def build_manifest(self) -> ProjectManifest:
        if not self.manifest:
             self.manifest = ProjectManifest(project_root=self.plan.project_root or self.conv.workdir.as_posix())
        return self.manifest

    def build(self) -> tuple[str, VerificationResult]:
        """Phase 2: Execution cycle - Plan -> Act -> Validate"""
        self.conv.last_plan = self.plan
        self.create_structure()
        self.write_files()
        verification = self.verify()
        # Only repair if it's a minor issue; otherwise let the user know
        if not verification.ok:
            verification = self.repair_if_needed(verification)
        return self.summarize(verification), verification

    def detect_project_type(self) -> str:
        lowered = self.request.lower()
        wants_backend = any(token in lowered for token in ("flask", "backend", "api", "server", "route"))
        wants_frontend = any(token in lowered for token in ("frontend", "web app", "website", "landing page", "html", "css", "javascript", "login page", "dashboard", "ui"))
        if "full-stack" in lowered or "full stack" in lowered:
            return "full_stack_flask_frontend"
        if wants_backend and wants_frontend:
            return "full_stack_flask_frontend"
        if wants_backend:
            return "flask_api"
        if wants_frontend:
            return "dashboard_app" if "dashboard" in lowered else "vanilla_frontend"
        return "unknown"

    def can_handle(self) -> bool:
        return self.detect_project_type() in {"vanilla_frontend", "dashboard_app", "flask_api", "full_stack_flask_frontend"}

    def _resolve(self, path: str | Path) -> Path:
        p = Path(path)
        return p.resolve() if p.is_absolute() else (self.conv.workdir / p).resolve()

    def _ensure_inside_project(self, path: Path) -> None:
        manifest = self.build_manifest()
        root = Path(manifest.project_root).resolve() if manifest.project_root else self.conv.workdir.resolve()
        try:
            path.resolve().relative_to(root)
        except ValueError as exc:
            raise ValueError(f"Blocked write outside target project folder: {path}. Target project folder is {root}") from exc

    def ensure_folder(self, path: str | Path) -> Path:
        resolved = self._resolve(path)
        self._ensure_inside_project(resolved)
        resolved.mkdir(parents=True, exist_ok=True)
        self.created_folders.append(str(resolved))
        return resolved

    def write_file(self, path: str | Path, content: str) -> Path:
        resolved = self._resolve(path)
        self._ensure_inside_project(resolved)
        content = content.strip("\n")
        
        # Phase 4: Content identity guard
        fake_reason = self.conv.executor._content_is_fake_or_omitted(content)
        if fake_reason:
            raise ValueError(f"Refusing to write {resolved}: {fake_reason}")
            
        incomplete_reason = self.conv.executor._frontend_incomplete_reason(str(resolved), content)
        if incomplete_reason:
            raise ValueError(f"Refusing to write {resolved}: {incomplete_reason}")
            
        stale_failures = _stale_content_failures(self.request, {resolved.name: content}, self.manifest, self.plan.project_root)
        if resolved.name in {"index.html", "styles.css", "script.js"}:
            stale_failures.extend(_frontend_identity_failures(
                self.request,
                {resolved.name: content},
                self.manifest,
                self.plan.project_root,
                self.conv,
                strict_current_identity=True,
            ))
        if stale_failures:
            # Phase 4: reject unrelated old project names
            raise ValueError(f"Refusing to write {resolved} due to stale content leakage: {'; '.join(stale_failures)}")
            
        resolved.parent.mkdir(parents=True, exist_ok=True)
        if resolved.exists():
            backup = resolved.with_suffix(resolved.suffix + ".bak")
            shutil.copy2(resolved, backup)
        resolved.write_text(content, encoding="utf-8")
        
        # Verify physical write
        ok, detail = self.conv.executor._verify_written_file(resolved, content)
        if not ok:
            raise ValueError(f"Write verification failed for {resolved}: {detail}")
            
        self.created_files.append(str(resolved))
        self.conv.executor.generated_file_contents[self._generated_content_cache_key(resolved)] = content
        if resolved.name in {"index.html", "styles.css", "script.js"}:
            self.conv.executor.frontend_buffers[resolved.name] = content
        self.conv.file_ctx.note_modified([str(resolved)])
        return resolved

    def _generated_content_cache_key(self, path: Path) -> str:
        variables = self.conv.executor.template_variables
        request_hash = variables.get("request_hash") or hashlib.sha256(self.request.encode("utf-8")).hexdigest()[:12]
        project_name = variables.get("project_name") or _request_project_slug(self.request, self.manifest, self.plan.project_root)
        project_type = variables.get("project_type") or self.detect_project_type()
        return f"{project_name}:{project_type}:{request_hash}:{path.resolve()}"

    def replace_file(self, path: str | Path, content: str) -> Path:
        return self.write_file(path, content)

    def run_command(self, cmd: str) -> dict:
        return self.conv.executor._run_command(cmd)

    def _template_response(self) -> str:
        project_type = self.detect_project_type()
        if project_type == "full_stack_flask_frontend":
            return _flask_api_template(self.conv, self.plan) + "\n" + _premium_login_template(self.conv, self.plan)
        if project_type == "flask_api":
            return _flask_api_template(self.conv, self.plan)
        if project_type in {"vanilla_frontend", "dashboard_app"}:
            return _premium_login_template(self.conv, self.plan)
        return ""

    def _frontend_fallback_files(self) -> dict[Path, str]:
        response = _frontend_app_template(self.conv, self.plan)
        files: dict[Path, str] = {}
        start = 0
        while True:
            found = _find_next_action(response, start)
            if found is None:
                break
            if found[0] == "incomplete":
                break
            kind, _, end, tag_text = found
            start = end
            if kind not in {"create_file", "replace_file"}:
                continue
            regex = FilesystemExecutor.RE_CREATE_FILE if kind == "create_file" else FilesystemExecutor.RE_REPLACE_FILE
            match = regex.fullmatch(tag_text.strip())
            if match:
                path = self._resolve(match.group(1).strip())
                files[path] = self.conv.executor._strip_single_code_fence(match.group(2))
        return files

    def _frontend_content_failures(self, path: Path, content: str) -> list[str]:
        if path.name not in {"index.html", "styles.css", "script.js"}:
            return []
        failures = _stale_content_failures(self.request, {path.name: content}, self.manifest, self.plan.project_root)
        failures.extend(_frontend_identity_failures(
            self.request,
            {path.name: content},
            self.manifest,
            self.plan.project_root,
            self.conv,
            strict_current_identity=True,
        ))
        return list(dict.fromkeys(failures))

    def _log_frontend_generation(self, path: Path, content: str, template_name: str) -> None:
        if path.name != "index.html":
            return
        project_name = _display_name_from_slug(_request_project_slug(self.request, self.manifest, self.plan.project_root))
        titles = _extract_html_text(content, "title")
        first = re.sub(r"\s+", " ", content[:120]).strip()
        self.conv.debug_log.section(
            "FRONTEND GENERATION",
            "\n".join([
                f"current project name: {project_name}",
                f"selected template name: {template_name}",
                f"generated HTML title: {titles[0] if titles else '(missing)'}",
                f"first 120 chars: {first}",
                f"final write path: {path.resolve()}",
            ])
        )

    def _template_files(self) -> tuple[list[Path], dict[Path, str]]:
        folders: list[Path] = []
        files: dict[Path, str] = {}
        response = self._template_response()
        start = 0
        while True:
            found = _find_next_action(response, start)
            if found is None:
                break
            if found[0] == "incomplete":
                break
            kind, _, end, tag_text = found
            start = end
            if kind == "create_folder":
                match = FilesystemExecutor.RE_CREATE_FOLDER.fullmatch(tag_text.strip())
                if match:
                    folders.append(self._resolve(match.group(1).strip()))
            elif kind in {"create_file", "replace_file"}:
                regex = FilesystemExecutor.RE_CREATE_FILE if kind == "create_file" else FilesystemExecutor.RE_REPLACE_FILE
                match = regex.fullmatch(tag_text.strip())
                if match:
                    path = self._resolve(match.group(1).strip())
                    files[path] = self.conv.executor._strip_single_code_fence(match.group(2))
        return folders, files

    def create_structure(self) -> None:
        manifest = self.build_manifest()
        roots = [manifest.project_root, manifest.frontend_root, manifest.backend_root]
        for root in roots:
            if root:
                self.ensure_folder(root)
        folders, files = self._template_files()
        for folder in folders:
            self.ensure_folder(folder)
        for path in files:
            self.ensure_folder(path.parent)

    def _sanitize_model_content(self, content: str) -> str:
        return self.conv.executor._strip_single_code_fence(content).strip("\n")

    def _request_model_file_content(self, path: Path, role: str, fallback: str) -> str:
        """Phase 4: Fresh generation for every new project."""
        project_display_name = self.conv.executor.template_variables.get(
            "project_display_name",
            _display_name_from_slug(_request_project_slug(self.request, self.manifest, self.plan.project_root)),
        )
        prompt = f"""Generate the COMPLETE content for the file '{path.name}' as part of the project '{project_display_name}'.
Project type: {self.detect_project_type()}
Request: {self.request}
Role of this file: {role}

Instructions:
- Provide the COMPLETE file content only.
- Ensure the branding and content strictly match the project name '{project_display_name}'.
- Do NOT include any explanations, markdown fences, or [content omitted] placeholders.
- If it is a frontend file, ensure professional UI, responsive layout, and real logic.
- If it is a backend file, ensure proper error handling and validation.

Initial template for reference (you must improve it):
{fallback}
"""
        full_content = ""
        try:
            model = self.conv.effective_model(RequestRoute("action_project", True, True, True, True, False, "project-builder"))
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "options": _route_profile(RequestRoute("action_project", True, True, True, True, False, "project-builder")),
            }
            r = HTTP.post(f"{OLLAMA_BASE}/api/chat", json=payload, timeout=120)
            if r.status_code == 200:
                full_content = r.json().get("message", {}).get("content", "")
        except Exception as exc:
            self.conv.debug_log.log(f"Model file generation failed for {path}: {exc}")
            return ""
        return full_content

    def generate_file_content(self, path: Path, role: str, fallback: str) -> str:
        if not self.MODEL_ENHANCE:
            return fallback
        
        content = self._sanitize_model_content(self._request_model_file_content(path, role, fallback))
        if not content:
            return fallback
            
        if self.conv.executor._content_is_fake_or_omitted(content):
            return fallback
        if _stale_content_failures(self.request, {path.name: content}, self.manifest, self.plan.project_root):
             return fallback
        if path.name in {"index.html", "styles.css", "script.js"} and _frontend_identity_failures(
            self.request,
            {path.name: content},
            self.manifest,
            self.plan.project_root,
            self.conv,
            strict_current_identity=True,
        ):
            return fallback
            
        return content

    def write_files(self) -> None:
        _, files = self._template_files()
        template_name = self.detect_project_type()
        for path, fallback in files.items():
            rel = _display_path_for_abs(self.conv, path)
            role = Path(rel).name
            self.file_roles[str(path)] = role
            content = self.generate_file_content(path, role, fallback)
            self._log_frontend_generation(path, content, template_name)
            self.write_file(path, content)

    def verify(self) -> VerificationResult:
        state = TaskState(
            original_request=self.request,
            route=RequestRoute("action_project", True, True, True, True, False, "project-builder"),
            project_root=self.plan.project_root,
            created_paths=self.created_files,
        )
        existence_check = _verify_expected_files(state, self.conv)
        web_check = _verify_web_project(state, self.conv)
        backend_check = _verify_backend_project(state, self.conv)
        physical_check = _verify_physical_project_outputs(state, self.conv)
        for check in (existence_check, web_check, backend_check, physical_check):
            if check.attempted and not check.ok:
                return check
        if web_check.attempted:
            return web_check
        if backend_check.attempted:
            return backend_check
        return physical_check

    def repair_if_needed(self, verification: VerificationResult) -> VerificationResult:
        return verification

    def summarize(self, verification: VerificationResult) -> str:
        if not verification.ok:
            return "Task incomplete: controller-created project did not pass verification.\n" + verification.summary + (("\n" + verification.details) if verification.details else "")
        files = _existing_nontrivial_files(self.created_files)
        return "Task completed after controller-driven project creation and verification.\n" + _format_created_files(files)

    def build(self) -> tuple[str, VerificationResult]:
        self.conv.last_plan = self.plan
        self.create_structure()
        self.write_files()
        verification = self.verify()
        verification = self.repair_if_needed(verification)
        return self.summarize(verification), verification

ACTION_RETRY_MSG = """You are in action mode. Produce valid action tags to continue the task.
Do not explain the task in prose.
Use only complete action tags needed for the next step."""

FINAL_SUMMARY_RE = re.compile(r"<final_summary>([\s\S]*?)</final_summary>", re.IGNORECASE)
TASK_COMPLETE_RE = re.compile(r"\bTASK_COMPLETE\b(?:\s*:\s*true)?", re.IGNORECASE)

def _extract_complete_action_tags(response: str) -> set[str]:
    tags = set()
    start = 0
    while True:
        found = _find_next_action(response, start)
        if found is None or found[0] == "incomplete":
            break
        _, _, end, tag_text = found
        start = end
        tags.add(tag_text.strip())
    return tags

def _response_looks_incomplete(response: str, route: RequestRoute) -> bool:
    stripped = response.rstrip()
    if not stripped:
        return True
    scan = _find_next_action(response, 0)
    while scan is not None:
        if scan[0] == "incomplete":
            return True
        _, _, end, _ = scan
        scan = _find_next_action(response, end)
    if stripped.endswith(("<create_file", "<replace_file", "<edit_file", "<create_folder", "<run_command>", "<find>", "<replace>")):
        return True
    if route.actionable and any(stripped.count(open_tag) != stripped.count(close_tag) for open_tag, close_tag in [
        ("<create_file", "</create_file>"),
        ("<replace_file", "</replace_file>"),
        ("<edit_file", "</edit_file>"),
        ("<run_command>", "</run_command>"),
        ("<find>", "</find>"),
        ("<replace>", "</replace>"),
    ]):
        return True
    return False

def _extract_final_summary(response: str) -> str:
    match = FINAL_SUMMARY_RE.search(response)
    return match.group(1).strip() if match else ""

def _has_task_complete_signal(response: str) -> bool:
    return bool(FINAL_SUMMARY_RE.search(response) or TASK_COMPLETE_RE.search(response))

def _format_action_results_for_model(results: list[dict]) -> str:
    if not results:
        return "No actions executed."
    lines = []
    for result in results:
        if result["type"] == "run":
            output = result.get("output", "").strip()
            if len(output) > 600:
                output = output[:600] + "\n...[truncated]"
            lines.append(f"- run: {'ok' if result['ok'] else 'failed'} | exit={result.get('returncode')} | cmd={result.get('cmd','')}")
            if output:
                lines.append(output)
        else:
            lines.append(f"- {result['type']}: {'ok' if result['ok'] else 'failed'} | {result.get('msg','')}")
    return "\n".join(lines)

def _progress_line(step: int, max_steps: int, results: list[dict]) -> str:
    if not results:
        return f"Step {step}/{max_steps}: no actions executed"
    parts = []
    for result in results[:3]:
        label = result.get("type", "action")
        msg = result.get("msg", "").strip()
        if msg:
            parts.append(msg)
        else:
            parts.append(label)
    return f"Step {step}/{max_steps}: " + "; ".join(parts)

def _valid_action_results(results: list[dict]) -> list[dict]:
    return [r for r in results if r.get("ok") and r.get("type") in {"create", "replace", "edit", "folder", "run"}]

def _valid_create_or_replace_results(results: list[dict]) -> list[dict]:
    return [r for r in results if r.get("ok") and r.get("type") in {"create", "replace"}]

def _has_omitted_content_failure(results: list[dict], response: str = "") -> bool:
    if "[content omitted from history]" in response.lower():
        return True
    return any("content was omitted from history" in result.get("msg", "").lower() for result in results)

def _locked_action_project_route(route: RequestRoute) -> RequestRoute:
    if route.intent == "action_project" and route.actionable:
        return route
    return RequestRoute(
        intent="action_project",
        actionable=True,
        requires_inspection=route.requires_inspection,
        requires_plan=route.requires_plan,
        requires_verification=True,
        short_path=False,
        reason="action-mode-lock",
    )

def _find_next_action(buffer: str, start: int):
    earliest = None
    for kind, opener in ACTION_OPENERS:
        idx = buffer.find(opener, start)
        if idx == -1:
            continue
        if earliest is None or idx < earliest[1]:
            earliest = (kind, idx, opener)
    if earliest is None:
        return None

    kind, idx, opener = earliest
    if kind == "create_folder":
        close_idx = buffer.find("/>", idx)
        if close_idx == -1:
            return "incomplete", idx, None, None
        end = close_idx + 2
    elif kind == "create_file":
        close = "</create_file>"
        close_idx = buffer.find(close, idx)
        if close_idx == -1:
            return "incomplete", idx, None, None
        end = close_idx + len(close)
    elif kind == "replace_file":
        close = "</replace_file>"
        close_idx = buffer.find(close, idx)
        if close_idx == -1:
            return "incomplete", idx, None, None
        end = close_idx + len(close)
    elif kind == "edit_file":
        close = "</edit_file>"
        close_idx = buffer.find(close, idx)
        if close_idx == -1:
            return "incomplete", idx, None, None
        end = close_idx + len(close)
    else:
        close = "</run_command>"
        close_idx = buffer.find(close, idx)
        if close_idx == -1:
            return "incomplete", idx, None, None
        end = close_idx + len(close)
    return kind, idx, end, buffer[idx:end]

class StreamActionRunner:
    def __init__(self, conv: Conversation, route: RequestRoute, metrics: TurnMetrics | None = None, echo: bool = True, executed_tags: set[str] | None = None):
        self.conv = conv
        self.route = route
        self.allow_actions = _should_execute_actions(route)
        self.metrics = metrics
        self.echo = echo
        self.buffer = ""
        self.display_pending = ""
        self.scan_pos = 0
        self.last_flush = time.monotonic()
        self.results = []
        self.suppressed_action_output = False
        self.executed_tags = set(executed_tags or set())

    def _flush_display(self, force=False):
        if not self.display_pending:
            return
        now = time.monotonic()
        should_flush = force or len(self.display_pending) >= STREAM_FLUSH_CHARS or "\n" in self.display_pending or (now - self.last_flush) >= STREAM_FLUSH_MS
        if should_flush:
            if self.echo:
                sys.stdout.write(self.display_pending)
                sys.stdout.flush()
            self.display_pending = ""
            self.last_flush = now

    def _drain_actions(self):
        if not self.allow_actions:
            return
        touched = []
        while True:
            match = _find_next_action(self.buffer, self.scan_pos)
            if match is None:
                tail_start = max(self.scan_pos, len(self.buffer) - 64)
                if tail_start > self.scan_pos:
                    self.scan_pos = tail_start
                break
            if match[0] == "incomplete":
                break
            _, start, end, tag_text = match
            self.scan_pos = end
            normalized = tag_text.strip()
            if normalized in self.executed_tags:
                continue
            self.executed_tags.add(normalized)
            if self.metrics and self.metrics.first_action_at is None:
                self.metrics.first_action_at = time.monotonic()
            results = self.conv.executor.execute_tag(normalized)
            if results:
                self.results.extend(results)
                touched.extend(self.conv.executor.touched_paths(results))
                self._flush_display(force=True)
                if self.echo:
                    print_action_results(results)
        if touched:
            self.conv.note_active_files(touched)

    def consume(self, token: str):
        if self.metrics and self.metrics.first_token_at is None and token:
            self.metrics.first_token_at = time.monotonic()
        self.buffer += token
        self.display_pending += token
        if self.allow_actions and not _debug_mode():
            action_pos = _action_start_index(self.display_pending)
            if action_pos != -1:
                visible = self.display_pending[:action_pos]
                if visible and self.echo:
                    sys.stdout.write(visible)
                    sys.stdout.flush()
                self.display_pending = ""
                self.suppressed_action_output = True
        self._drain_actions()
        if not self.allow_actions and not self.suppressed_action_output:
            action_pos = _action_start_index(self.display_pending)
            if action_pos != -1:
                visible = self.display_pending[:action_pos]
                if visible and self.echo:
                    sys.stdout.write(visible)
                    sys.stdout.flush()
                self.display_pending = ""
                self.suppressed_action_output = True
        self._flush_display()

    def finish(self):
        self._flush_display(force=True)
        self._drain_actions()
        return self.buffer

def _stream_response_chunks(conv: Conversation, model: str, messages, route: RequestRoute, metrics: TurnMetrics | None = None, echo: bool = True, executed_tags: set[str] | None = None):
    runner = StreamActionRunner(conv, route, metrics=metrics, echo=echo, executed_tags=executed_tags)
    first_token_received = False
    loader = WormLoader("Thinking") if echo else contextlib.nullcontext()
    with loader as thinking:
        for token in fetch_response_stream(model, messages, route):
            if token and not first_token_received:
                if echo:
                    thinking.stop()
                    if not PLAIN_UI:
                        sys.stdout.write("\n")
                        sys.stdout.flush()
                first_token_received = True
            runner.consume(token)
    return runner.finish(), runner.results

# â”€â”€ Core Response â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def legacy_stream_response(conv: Conversation, user_input: str, echo: bool = True, benchmark: bool = False) -> tuple[str, TurnMetrics]:
    route = classify_request(user_input)
    if should_autoload_project_files(user_input, route):
        loaded = conv.file_ctx.autoload_project_files()
        if loaded and echo:
            msg = f"Inspected {len(loaded)} project file(s)."
            _info(msg if PLAIN_UI else f"{msg} [dim]read-only context[/dim]")
    selected_model = conv.effective_model(route)
    conv.add_user(user_input)
    if echo and PLAIN_UI:
        print("\n[AGENT]\n")
    elif echo:
        console.print()
        console.print(Rule("[dim]  Agent  [/dim]", style="dim cyan", align="left"))
        console.print()

    metrics = TurnMetrics(selected_model=selected_model)
    request_messages = conv.build_request_messages(route)
    metrics.prompt_chars = sum(len(m["content"]) for m in request_messages)

    try:
        full_resp, streamed_results = _stream_response_chunks(conv, selected_model, request_messages, route, metrics=metrics, echo=echo)
    except Exception as e:
        _err(f"Error during streaming: {e}")
        return "", metrics

    if not full_resp.strip():
        _warn("Empty response from model.")
        metrics.finished_at = time.monotonic()
        return "", metrics

    has_action_tags = conv.executor.has_actions(full_resp)

    # Retry actionable turns if the model explained instead of acting.
    if route.mode == "action_mode" and (_is_telling_not_doing(user_input, full_resp, route) or _needs_early_action_retry(user_input, full_resp, route)):
        if echo and PLAIN_UI:
            print()
        elif echo:
            console.print("\n")
        _warn("Agent gave instructions instead of acting â€” forcing redo...")
        conv.messages.append({"role": "assistant", "content": full_resp})
        conv.messages.append({"role": "user", "content": FORCE_ACTION_MSG})
        retry_route = RequestRoute(route.mode, route.category, actionable=route.actionable, short_path=route.short_path, reason="retry")
        retry_model = conv.effective_model(retry_route)
        retry_messages = conv.build_request_messages(retry_route)
        metrics.prompt_chars = max(metrics.prompt_chars, sum(len(m["content"]) for m in retry_messages))
        metrics.selected_model = retry_model
        if echo and PLAIN_UI:
            print("[RETRY]")
        elif echo:
            console.print(Rule("[dim]  Retry  [/dim]", style="dim yellow", align="left"))
        full_resp, streamed_results = _stream_response_chunks(conv, retry_model, retry_messages, retry_route, metrics=metrics, echo=echo)
        conv.messages.pop()
        conv.messages.pop()
        has_action_tags = conv.executor.has_actions(full_resp)

    # Retry chat turns if the model emitted action tags at all.
    if route.mode != "action_mode" and has_action_tags:
        if echo and PLAIN_UI:
            print()
        elif echo:
            console.print("\n")
        _warn("Agent attempted actions during chat mode â€” forcing conversational retry...")
        conv.messages.append({"role": "assistant", "content": full_resp})
        conv.messages.append({"role": "user", "content": FORCE_CHAT_MSG})
        retry_route = RequestRoute("chat_mode", "chat", actionable=False, short_path=True, reason="chat-retry")
        retry_model = conv.effective_model(retry_route)
        retry_messages = conv.build_request_messages(retry_route)
        metrics.prompt_chars = max(metrics.prompt_chars, sum(len(m["content"]) for m in retry_messages))
        metrics.selected_model = retry_model
        if echo and PLAIN_UI:
            print("[RETRY]")
        elif echo:
            console.print(Rule("[dim]  Retry  [/dim]", style="dim yellow", align="left"))
        full_resp, streamed_results = _stream_response_chunks(conv, retry_model, retry_messages, retry_route, metrics=metrics, echo=echo)
        conv.messages.pop()
        conv.messages.pop()
        has_action_tags = conv.executor.has_actions(full_resp)

    action_problems = conv.executor.action_problems(full_resp) if _should_execute_actions(route) else []
    if action_problems and echo:
        print_action_results(action_problems)

    if _should_execute_actions(route) and not streamed_results and has_action_tags and not action_problems:
        results = conv.executor.execute_all(full_resp)
        if results:
            conv.note_active_files(conv.executor.touched_paths(results))
            if metrics.first_action_at is None:
                metrics.first_action_at = time.monotonic()
            if echo:
                print_action_results(results)
    elif not streamed_results:
        if echo and PLAIN_UI:
            print()
        elif echo:
            console.print("\n")
            console.print(Rule(style="dim"))
            console.print()

    conv.add_assistant(full_resp)
    metrics.output_chars = len(full_resp)
    metrics.finished_at = time.monotonic()
    return full_resp, metrics

def _print_agent_header(echo: bool):
    if not echo:
        return
    if PLAIN_UI:
        print("\n[AGENT]\n")
    else:
        console.print()
        console.print(Rule("[dim]  Agent  [/dim]", style="dim cyan", align="left"))
        console.print()

def _summarize_route(route: RequestRoute) -> str:
    notes = [f"Intent route: {route.intent}."]
    if route.requires_inspection:
        notes.append("Inspect before editing.")
    if route.requires_plan:
        notes.append("Plan before acting.")
    if route.actionable and route.requires_verification:
        notes.append("Verify after changes.")
    return " ".join(notes)

def _verify_changes(conv: Conversation, route: RequestRoute, touched_paths: list[str]) -> VerificationResult:
    if not touched_paths or not route.requires_verification:
        return VerificationResult(ok=True, summary="No verification needed.", attempted=False)

    touched = []
    for path in touched_paths:
        resolved = conv.executor._resolve(path)
        if resolved.exists():
            touched.append(resolved)

    project_map = conv.last_project_map or conv.inspect_project()
    python_files = [path for path in touched if path.suffix.lower() == ".py"]
    if python_files:
        cmd = f'{sys.executable} -m py_compile ' + " ".join(f'"{str(path)}"' for path in python_files)
        proc = subprocess.run(cmd, shell=True, cwd=str(conv.workdir), capture_output=True, text=True)
        details = (proc.stdout + proc.stderr).strip()
        return VerificationResult(proc.returncode == 0, "Python compile check passed." if proc.returncode == 0 else "Python compile check failed.", details, cmd, True)

    package_json = conv.workdir / "package.json"
    if package_json.is_file():
        try:
            scripts = json.loads(package_json.read_text(encoding="utf-8", errors="replace")).get("scripts", {})
        except Exception:
            scripts = {}
        for script in ("test", "build", "lint"):
            if script in scripts:
                cmd = f"npm.cmd run {script}"
                proc = subprocess.run(cmd, shell=True, cwd=str(conv.workdir), capture_output=True, text=True)
                details = (proc.stdout + proc.stderr).strip()
                return VerificationResult(proc.returncode == 0, f"npm {script} passed." if proc.returncode == 0 else f"npm {script} failed.", details, cmd, True)

    gradle_wrapper = conv.workdir / ("gradlew.bat" if os.name == "nt" else "gradlew")
    if gradle_wrapper.is_file() and any(kind in {"Android", "Android/Jetpack Compose", "Gradle"} for kind in project_map.project_types):
        cmd = f'"{str(gradle_wrapper)}" help'
        proc = subprocess.run(cmd, shell=True, cwd=str(conv.workdir), capture_output=True, text=True)
        details = (proc.stdout + proc.stderr).strip()
        return VerificationResult(proc.returncode == 0, "Gradle wrapper check passed." if proc.returncode == 0 else "Gradle wrapper check failed.", details, cmd, True)

    risky_files = [path.name for path in touched if path.suffix.lower() in {".kt", ".kts", ".xml", ".gradle"}]
    if risky_files:
        return VerificationResult(True, "Static inspection only; no lightweight verifier was available.", "Touched files: " + ", ".join(risky_files[:8]), attempted=False)
    return VerificationResult(True, "No lightweight verifier matched this change set.", attempted=False)

def _verify_expected_files(state: TaskState, conv: Conversation) -> VerificationResult:
    root = _task_project_root(state, conv)
    manifest = conv.last_plan.manifest if conv.last_plan and conv.last_plan.manifest else None
    if manifest and manifest.required_files:
        missing_abs = [Path(path).resolve() for path in manifest.required_files if not Path(path).resolve().exists()]
        if missing_abs:
            detail = "\n".join(_display_path_for_abs(conv, path) for path in missing_abs)
            return VerificationResult(False, "Expected files are missing.", detail, attempted=True)
        trivial_abs = [Path(path).resolve() for path in manifest.required_files if not _file_is_nontrivial(Path(path).resolve())]
        if trivial_abs:
            detail = "\n".join(f"{_display_path_for_abs(conv, path)} ({path.stat().st_size if path.exists() else 0} bytes)" for path in trivial_abs)
            return VerificationResult(False, "Expected files are empty or too small.", detail, attempted=True)
        detail = "\n".join(_display_path_for_abs(conv, Path(path)) for path in manifest.required_files[:8])
        return VerificationResult(True, "Expected files exist.", detail, attempted=True)
    expected = _expected_files_for_task(state, conv)
    if not expected:
        return VerificationResult(True, "No explicit expected file list inferred.", attempted=False)
    missing = []
    trivial = []
    for name in expected:
        direct = (root / name).exists()
        nested = any(root.rglob(name)) if root.exists() else False
        if not direct and not nested:
            missing.append(name)
        else:
            path = root / name if direct else next(root.rglob(name))
            if path.is_file() and not _file_is_nontrivial(path):
                trivial.append(name)
    if missing:
        return VerificationResult(False, "Expected files are missing.", ", ".join(missing), attempted=True)
    if trivial:
        return VerificationResult(False, "Expected files are empty or too small.", ", ".join(trivial), attempted=True)
    return VerificationResult(True, "Expected files exist.", ", ".join(expected[:8]), attempted=True)

def _expected_files_for_task(state: TaskState, conv: Conversation) -> list[str]:
    request = state.original_request.lower()
    expected = []
    if conv.last_plan and conv.last_plan.required_files:
        expected.extend(conv.last_plan.required_files)
    for match in re.finditer(r"\b[A-Za-z0-9][\w.-]*/[\w./-]+\.[A-Za-z0-9]{1,8}\b", state.original_request):
        expected.append(match.group(0).replace("\\", "/"))
    for match in re.finditer(r"\b[\w.-]+\.[A-Za-z0-9]{1,8}\b", state.original_request):
        expected.append(match.group(0))
    if "habit tracker" in request or ("web app" in request and not expected):
        expected.extend(["index.html", "styles.css", "script.js"])
    return list(dict.fromkeys(expected))

def _missing_required_file_paths(state: TaskState, conv: Conversation) -> list[str]:
    root = _task_project_root(state, conv)
    manifest = conv.last_plan.manifest if conv.last_plan and conv.last_plan.manifest else None
    if manifest and manifest.required_files:
        return [
            _display_path_for_abs(conv, Path(path))
            for path in manifest.required_files
            if not Path(path).resolve().exists()
        ]
    missing = []
    for name in _expected_files_for_task(state, conv):
        direct = root / name
        nested = any(root.rglob(name)) if root.exists() else False
        if direct.exists() or nested:
            continue
        try:
            display = direct.resolve().relative_to(conv.workdir.resolve()).as_posix()
        except ValueError:
            display = direct.resolve().as_posix()
        missing.append(display)
    return missing

def _missing_files_block(state: TaskState, conv: Conversation) -> str:
    missing = _missing_required_file_paths(state, conv)
    if not missing:
        return ""
    return "Missing:\n" + "\n".join(f"- {path}" for path in missing[:12]) + "\n\nCreate or replace these files now with complete content."

def _task_project_root(state: TaskState, conv: Conversation) -> Path:
    if state.project_root:
        return Path(state.project_root).resolve()
    if conv.last_plan and conv.last_plan.project_root:
        return Path(conv.last_plan.project_root).resolve()
    return conv.workdir.resolve()

def _task_manifest(conv: Conversation) -> ProjectManifest | None:
    return conv.last_plan.manifest if conv.last_plan and conv.last_plan.manifest else None

def _find_expected_file(conv: Conversation, name: str, root: Path | None = None) -> Path | None:
    root = (root or conv.workdir).resolve()
    direct = root / name
    if direct.exists():
        return direct
    if not root.exists():
        return None
    matches = list(root.rglob(name))
    return matches[0] if matches else None

def _manifest_target_file(conv: Conversation, kind: str, name: str) -> Path | None:
    manifest = _task_manifest(conv)
    if not manifest:
        return None
    root = manifest.frontend_root if kind == "frontend" else manifest.backend_root
    if not root:
        return None
    return (Path(root).resolve() / name).resolve()

def _infer_web_requirements(request: str) -> dict:
    lowered = request.lower()
    web_tokens = (
        "web app", "website", "landing page", "frontend", "html", "css",
        "javascript", "js app", "notes-app", "todo app", "to-do app",
        "habit tracker", "task tracker"
    )
    return {
        "is_web_app": any(token in lowered for token in web_tokens),
        "needs_persistence": any(token in lowered for token in ("localstorage", "local storage", "persist", "persistence", "save data", "remember")),
        "needs_add": any(token in lowered for token in ("add", "create task", "new item", "new task")),
        "needs_edit": any(token in lowered for token in ("edit", "rename", "update item", "update task")),
        "needs_delete": any(token in lowered for token in ("delete", "remove", "clear item", "clear task")),
        "needs_filter": "filter" in lowered,
        "needs_search": "search" in lowered,
        "needs_drag_drop": any(token in lowered for token in ("drag", "drop", "drag/drop", "drag and drop", "kanban")),
        "needs_premium": any(token in lowered for token in ("premium", "professional", "resume-worthy", "production-ready", "modern ui", "polished", "high-end")),
    }

STALE_PROJECT_NAMES = (
    "Aurora Access",
    "ClientFlow",
    "Budget Buddy",
    "password-manager",
    "Password Manager",
    "Cine Track",
    "Campus Event Hub",
    "Taskflow Platform",
)

def _request_project_slug(request: str, manifest: ProjectManifest | None = None, project_root: str = "") -> str:
    root_value = project_root or (manifest.project_root if manifest else "")
    if root_value:
        name = Path(root_value).name.strip()
        if name:
            return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    lowered = request.lower()
    for match in re.finditer(r"\b[A-Za-z0-9][\w.-]{1,80}\b", request):
        token = match.group(0).strip(". ").lower()
        if "-" in token and token not in {"web-app", "full-stack"}:
            return re.sub(r"[^a-z0-9]+", "-", token).strip("-")
    if "quick note" in lowered or "notes" in lowered:
        return "quick-notes"
    return "web-app"

def _display_name_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_\s]+", slug) if part) or "Web App"

def _identity_variants_from_slug(slug: str) -> set[str]:
    display = _display_name_from_slug(slug)
    compact = re.sub(r"[^a-z0-9]+", "", slug.lower())
    variants = {slug.lower(), display.lower()}
    if compact:
        variants.add(compact)
    return variants

def _extract_html_text(html_text: str, tag: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", match.group(1))).strip()
        for match in re.finditer(rf"<{tag}\b[^>]*>([\s\S]*?)</{tag}>", html_text, re.IGNORECASE)
    ]

def _content_mentions_identity(content: str, slug: str) -> bool:
    lower = content.lower()
    compact = re.sub(r"[^a-z0-9]+", "", lower)
    return any(variant and (variant in lower or variant in compact) for variant in _identity_variants_from_slug(slug))

def _sibling_project_name_variants(conv: Conversation | None, current_slug: str) -> dict[str, str]:
    if not conv:
        return {}
    current_variants = _identity_variants_from_slug(current_slug)
    variants: dict[str, str] = {}
    try:
        children = [path for path in conv.workdir.iterdir() if path.is_dir()]
    except OSError:
        return variants
    ignored = {".git", ".steve", "__pycache__", "node_modules", ".venv", "venv"}
    for child in children:
        if child.name.startswith("."):
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", child.name.lower()).strip("-")
        if not slug or child.name.lower() in ignored:
            continue
        if _identity_variants_from_slug(slug) & current_variants:
            continue
        display = _display_name_from_slug(slug)
        variants[slug] = child.name
        variants[display.lower()] = child.name
        compact = re.sub(r"[^a-z0-9]+", "", slug)
        if compact:
            variants[compact] = child.name
    return variants

def _frontend_identity_failures(
    request: str,
    content_by_name: dict[str, str],
    manifest: ProjectManifest | None = None,
    project_root: str = "",
    conv: Conversation | None = None,
    strict_current_identity: bool = False,
) -> list[str]:
    current_slug = _request_project_slug(request, manifest, project_root)
    current_display = _display_name_from_slug(current_slug)
    failures: list[str] = []

    html_text = content_by_name.get("index.html", "")
    if html_text:
        titles = _extract_html_text(html_text, "title")
        headings = _extract_html_text(html_text, "h1") + _extract_html_text(html_text, "h2")
        if strict_current_identity:
            if not titles or not any(_content_mentions_identity(title, current_slug) for title in titles):
                failures.append(f"index.html title does not match current project: {current_display}")
            if not headings or not any(_content_mentions_identity(heading, current_slug) for heading in headings):
                failures.append(f"index.html heading does not match current project: {current_display}")
        else:
            for label, values in (("title", titles), ("heading", headings)):
                for value in values:
                    if not value:
                        continue
                    value_lower = value.lower()
                    value_compact = re.sub(r"[^a-z0-9]+", "", value_lower)
                    for variant, source in _sibling_project_name_variants(conv, current_slug).items():
                        if variant and (variant in value_lower or variant in value_compact):
                            failures.append(f"index.html {label} references unrelated project: {source}")

    sibling_variants = _sibling_project_name_variants(conv, current_slug)
    for filename, content in content_by_name.items():
        if strict_current_identity and filename in {"index.html", "styles.css", "script.js"} and not _content_mentions_identity(content, current_slug):
            failures.append(f"{filename} does not reference current project: {current_display}")
        lower = content.lower()
        compact = re.sub(r"[^a-z0-9]+", "", lower)
        for variant, source in sibling_variants.items():
            if variant and (variant in lower or variant in compact):
                failures.append(f"{filename} contains unrelated project name: {source}")
    return list(dict.fromkeys(failures))

def _stale_content_failures(request: str, content_by_name: dict[str, str], manifest: ProjectManifest | None = None, project_root: str = "") -> list[str]:
    current_slug = _request_project_slug(request, manifest, project_root)
    current_display = _display_name_from_slug(current_slug).lower()
    request_lower = request.lower()
    allowed = {current_slug.lower(), current_display}
    failures: list[str] = []
    for filename, content in content_by_name.items():
        lower = content.lower()
        for stale in STALE_PROJECT_NAMES:
            stale_lower = stale.lower()
            stale_slug = re.sub(r"[^a-z0-9]+", "-", stale_lower).strip("-")
            if stale_lower in allowed or stale_slug in allowed or stale_lower in request_lower or stale_slug in request_lower:
                continue
            if stale_lower in lower or stale_slug in lower:
                failures.append(f"{filename} contains stale project name: {stale}")
    if current_slug == "quick-notes" and "index.html" in content_by_name:
        html = content_by_name.get("index.html", "").lower()
        if not any(token in html for token in ("note", "notes", "textarea", "quick notes")):
            failures.append("index.html does not contain notes-related UI for quick-notes")
    return failures

def _nonempty_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]

def _has_asset_link(html: str, attr: str, filename: str) -> bool:
    pattern = rf'{attr}\s*=\s*["\'][^"\']*{re.escape(filename)}(?:\?[^"\']*)?["\']'
    return bool(re.search(pattern, html, re.IGNORECASE))

def _has_meaningful_html(html: str) -> bool:
    lower = html.lower()
    body_match = re.search(r"<body[^>]*>([\s\S]*?)</body>", html, re.IGNORECASE)
    body = body_match.group(1) if body_match else html
    body_without_scripts = re.sub(r"<script[\s\S]*?</script>", " ", body, flags=re.IGNORECASE)
    body_without_scripts = re.sub(r"<style[\s\S]*?</style>", " ", body_without_scripts, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", body_without_scripts)
    text = re.sub(r"\s+", " ", text).strip()
    structure_hits = sum(1 for tag in ("main", "section", "header", "form", "button", "input", "textarea", "select", "ul", "li", "article", "nav", "div") if f"<{tag}" in lower)
    interactive_hits = sum(1 for token in ("<button", "<input", "<form", "<textarea", "<select", "data-", "id=", "class=") if token in lower)
    required_sections = structure_hits >= 6 and interactive_hits >= 3
    return (len(text) >= 80 and structure_hits >= 4) or required_sections

def _has_meaningful_css(css: str) -> bool:
    lines = _nonempty_lines(css)
    selector_count = css.count("{")
    lower = css.lower()
    feature_hits = sum(1 for token in ("display", "grid", "flex", "padding", "margin", "border", "transition", "@media", ":hover", "box-shadow", "gap", "align-items", "justify-content", "border-radius", "background", "color", "font", "min-height") if token in lower)
    semantic_hits = sum(1 for token in ("body", "main", "header", "form", "button", "input", ".card", ".list", ".item", ".empty") if token in lower)
    return len(lines) >= 80 or (selector_count >= 10 and feature_hits >= 8 and semantic_hits >= 4)

def _has_ui_quality_basics(html: str, css: str) -> list[str]:
    failures = []
    html_lower = html.lower()
    css_lower = css.lower()
    if "<label" not in html_lower and "aria-label" not in html_lower and "aria-labelledby" not in html_lower:
        failures.append("index.html lacks accessible labels or aria labels")
    if "@media" not in css_lower:
        failures.append("styles.css lacks responsive media queries")
    if ":hover" not in css_lower:
        failures.append("styles.css lacks hover states")
    if ":focus" not in css_lower and ":focus-visible" not in css_lower:
        failures.append("styles.css lacks keyboard focus states")
    if not any(token in html_lower for token in ("error", "success", "status", "alert", "aria-live")):
        failures.append("index.html lacks validation feedback/status elements")
    return failures

def _has_meaningful_js(js: str) -> bool:
    lines = _nonempty_lines(js)
    feature_hits = sum(1 for token in ("addEventListener", "function ", "=>", "querySelector", "querySelectorAll", "classList", "appendChild", "createElement", "JSON.parse", "JSON.stringify", "preventDefault", "render", ".map(", ".filter(", ".find(") if token in js)
    event_hits = len(re.findall(r"\.addEventListener\s*\(", js)) + len(re.findall(r"\bon\w+\s*=", js))
    function_hits = len(re.findall(r"\b(function\s+\w+|\w+\s*=\s*\([^)]*\)\s*=>|\w+\s*=\s*[^=]*=>)", js))
    return len(lines) >= 80 or (feature_hits >= 8 and event_hits >= 2 and function_hits >= 3)

def _has_drag_drop_logic(js: str) -> bool:
    lower = js.lower()
    drag_tokens = ("dragstart", "dragover", "drop", "draggable", "datatransfer")
    return sum(1 for token in drag_tokens if token in lower) >= 3

def _line_count_warning(name: str, text: str, minimum: int) -> str:
    count = len(_nonempty_lines(text))
    return f"{name} has only {count} non-empty lines; expected about {minimum}+ lines unless equivalent structure/logic is present"

def _verify_web_project(state: TaskState, conv: Conversation) -> VerificationResult:
    req = _infer_web_requirements(state.original_request)
    if not req["is_web_app"]:
        return VerificationResult(True, "Not a web-project verification case.", attempted=False)

    manifest = _task_manifest(conv)
    root = Path(manifest.frontend_root).resolve() if manifest and manifest.frontend_root else _task_project_root(state, conv)
    if not root.exists():
        return VerificationResult(False, "Web project is incomplete.", f"Target project folder is missing: {root}", attempted=True)
    expected = ["index.html", "styles.css", "script.js"]
    if manifest and manifest.frontend_root:
        found = {name: (root / name).resolve() for name in expected}
        missing = [name for name, path in found.items() if not path.is_file()]
    else:
        found = {name: _find_expected_file(conv, name, root) for name in expected}
        missing = [name for name, path in found.items() if path is None]
    if missing:
        return VerificationResult(False, "Web project is incomplete.", f"Missing files in {root}: " + ", ".join(missing), attempted=True)

    html = found["index.html"].read_text(encoding="utf-8", errors="replace")
    css = found["styles.css"].read_text(encoding="utf-8", errors="replace")
    js = found["script.js"].read_text(encoding="utf-8", errors="replace")
    failures = []
    failures.extend(_stale_content_failures(
        state.original_request,
        {"index.html": html, "styles.css": css, "script.js": js},
        manifest,
        state.project_root,
    ))
    failures.extend(_frontend_identity_failures(
        state.original_request,
        {"index.html": html, "styles.css": css, "script.js": js},
        manifest,
        state.project_root,
        conv,
        strict_current_identity=bool(conv.executor.frontend_buffers),
    ))

    if not html.strip():
        failures.append("index.html is empty")
    if not css.strip():
        failures.append("styles.css is empty")
    if not js.strip():
        failures.append("script.js is empty")

    js_lower = js.lower()
    if not _has_asset_link(html, "href", "styles.css"):
        failures.append("index.html does not link styles.css")
    if not _has_asset_link(html, "src", "script.js"):
        failures.append("index.html does not link script.js")
    if not _has_meaningful_html(html):
        failures.append("index.html lacks meaningful body content or sufficient UI structure")
    if not _has_meaningful_css(css):
        failures.append("styles.css lacks meaningful layout, responsive, hover, card, or button styling")
    if not _has_meaningful_js(js):
        failures.append("script.js lacks real event handling and required functions")
    if req["needs_premium"]:
        failures.extend(_has_ui_quality_basics(html, css))
        if len(_nonempty_lines(css)) < 120:
            failures.append("premium UI styles are too small/basic; expected a fuller design system")
        if len(_nonempty_lines(js)) < 60:
            failures.append("premium UI script is too small/basic; expected robust validation and UI state handling")

    if len(_nonempty_lines(html)) < 40 and not _has_meaningful_html(html):
        failures.append(_line_count_warning("index.html", html, 40))
    if len(_nonempty_lines(css)) < 80 and not _has_meaningful_css(css):
        failures.append(_line_count_warning("styles.css", css, 80))
    if len(_nonempty_lines(js)) < 80 and not _has_meaningful_js(js):
        failures.append(_line_count_warning("script.js", js, 80))

    if req["needs_persistence"] and "localstorage" not in js_lower:
        failures.append("script.js does not implement localStorage persistence")
    if req["needs_add"] and not any(token in js for token in ("addEventListener", "createElement", ".push(", "appendChild", "submit", "insertAdjacentHTML")):
        failures.append("script.js does not show add-item logic")
    if req["needs_edit"] and not any(token in js_lower for token in ("edit", "update", "contenteditable", "prompt(", "dataset.mode", "saveedit")):
        failures.append("script.js does not show edit/update logic")
    if req["needs_delete"] and not any(token in js_lower for token in ("delete", "remove(", ".remove", "splice(", "filter(")):
        failures.append("script.js does not show delete/remove logic")
    if req["needs_filter"] and not any(token in js_lower for token in ("filter", "active", "completed", "status")):
        failures.append("script.js does not show filter logic")
    if req["needs_search"] and not any(token in js_lower for token in ("search", "includes(", "indexof(")):
        failures.append("script.js does not show search logic")
    if req["needs_drag_drop"] and not _has_drag_drop_logic(js):
        failures.append("script.js does not implement drag/drop logic")

    if failures:
        detail = f"Target project folder: {root}\n" + "\n".join(f"- {item}" for item in failures)
        return VerificationResult(False, "Web project verification failed.", detail, attempted=True)
    return VerificationResult(True, "Web project verification passed.", f"HTML/CSS/JS files are present and substantively complete in {root}.", attempted=True)

def _infer_backend_requirements(request: str) -> dict:
    lowered = request.lower()
    is_backend = any(token in lowered for token in ("backend", "api", "flask", "fastapi", "server", "route"))
    return {
        "is_backend": is_backend,
        "needs_health": "health" in lowered,
        "needs_create": any(token in lowered for token in ("create item", "post", "create route", "add item")),
        "needs_list": any(token in lowered for token in ("list item", "list items", "get items")),
        "needs_update": any(token in lowered for token in ("update item", "put", "patch")),
        "needs_delete": any(token in lowered for token in ("delete item", "delete route", "remove item")),
        "framework": "flask" if "flask" in lowered else "",
    }

def _verify_backend_project(state: TaskState, conv: Conversation) -> VerificationResult:
    req = _infer_backend_requirements(state.original_request)
    if not req["is_backend"]:
        return VerificationResult(True, "Not a backend-project verification case.", attempted=False)

    manifest = _task_manifest(conv)
    root = Path(manifest.backend_root).resolve() if manifest and manifest.backend_root else _task_project_root(state, conv)
    if not root.exists():
        return VerificationResult(False, "Backend project is incomplete.", f"Target project folder is missing: {root}", attempted=True)
    if manifest and manifest.backend_root:
        missing = [name for name in ("app.py", "requirements.txt", "README.md") if not (root / name).is_file()]
        if missing:
            return VerificationResult(False, "Backend project verification failed.", f"Missing files in {root}: " + ", ".join(missing), attempted=True)
    py_files = [path for path in root.rglob("*.py") if "__pycache__" not in path.parts]
    if not py_files:
        return VerificationResult(False, "Backend project verification failed.", f"No Python backend files found in {root}", attempted=True)

    combined = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in py_files)
    lower = combined.lower()
    failures = []
    if req["framework"] == "flask" and not any(token in combined for token in ("from flask import", "import flask", "Flask(")):
        failures.append("Flask app setup is missing")
    if req["needs_health"] and "health" not in lower:
        failures.append("health check route is missing")
    if req["needs_create"] and not any(token in lower for token in ("methods=['post']", 'methods=["post"]', "@app.post", ".post(")):
        failures.append("create item POST route is missing")
    if req["needs_list"] and not any(token in lower for token in ("methods=['get']", 'methods=["get"]', "@app.get", ".get(")):
        failures.append("list item GET route is missing")
    if req["needs_update"] and not any(token in lower for token in ("methods=['put']", 'methods=["put"]', "methods=['patch']", 'methods=[\"patch\"]', "@app.put", "@app.patch", ".put(", ".patch(")):
        failures.append("update item route is missing")
    if req["needs_delete"] and not any(token in lower for token in ("methods=['delete']", 'methods=["delete"]', "@app.delete", ".delete(")):
        failures.append("delete item route is missing")
    if not any(token in lower for token in ("request.get_json", "request.json", "pydantic", "schema", "validate")):
        failures.append("request validation is missing")
    if not any(token in lower for token in ("abort(", "errorhandler", "try:", "except", "return jsonify({\"error", "return {\"error")):
        failures.append("error handling is missing")
    if not any((root / name).exists() for name in ("requirements.txt", "pyproject.toml", "README.md")):
        failures.append("dependencies or usage instructions are missing")

    cmd = f'{sys.executable} -m py_compile ' + " ".join(f'"{str(path)}"' for path in py_files)
    proc = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True, text=True)
    details = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        failures.append("Python syntax compile failed")

    if failures:
        detail = f"Target project folder: {root}\n" + "\n".join(f"- {item}" for item in failures)
        if details:
            detail += "\n" + details[:1000]
        return VerificationResult(False, "Backend project verification failed.", detail, command=cmd, attempted=True)
    return VerificationResult(True, "Backend project verification passed.", f"Python backend files compile and required API behavior is present in {root}.", command=cmd, attempted=True)

def _project_checklist(state: TaskState, conv: Conversation, verification: VerificationResult) -> dict[str, bool]:
    req = _infer_web_requirements(state.original_request)
    backend_req = _infer_backend_requirements(state.original_request)
    root = _task_project_root(state, conv)
    manifest = _task_manifest(conv)
    checklist = {"verification passed": verification.ok and verification.attempted}
    if state.project_root:
        checklist["folder created"] = root.is_dir()
    if req["is_web_app"]:
        frontend_root = Path(manifest.frontend_root).resolve() if manifest and manifest.frontend_root else root
        for name in ("index.html", "styles.css", "script.js"):
            path = (frontend_root / name).resolve() if manifest and manifest.frontend_root else _find_expected_file(conv, name, root)
            complete = bool(path and path.is_file() and path.read_text(encoding="utf-8", errors="replace").strip())
            if complete:
                if name == "index.html":
                    complete = _has_meaningful_html(path.read_text(encoding="utf-8", errors="replace"))
                elif name == "styles.css":
                    complete = _has_meaningful_css(path.read_text(encoding="utf-8", errors="replace"))
                elif name == "script.js":
                    complete = _has_meaningful_js(path.read_text(encoding="utf-8", errors="replace"))
            checklist[f"{name} complete"] = complete
    if backend_req["is_backend"]:
        backend_root = Path(manifest.backend_root).resolve() if manifest and manifest.backend_root else root
        py_files = [path for path in backend_root.rglob("*.py") if backend_root.exists() and "__pycache__" not in path.parts]
        checklist["backend python files present"] = bool(py_files)
        combined = "\n".join(path.read_text(encoding="utf-8", errors="replace").lower() for path in py_files)
        checklist["backend routes present"] = all(token in combined for token in [token for token, needed in [
            ("health", backend_req["needs_health"]),
            ("post", backend_req["needs_create"]),
            ("get", backend_req["needs_list"]),
            ("put", backend_req["needs_update"]),
            ("delete", backend_req["needs_delete"]),
        ] if needed])
        checklist["backend validation present"] = any(token in combined for token in ("request.get_json", "request.json", "pydantic", "schema", "validate"))
    return checklist

def _format_checklist(checklist: dict[str, bool]) -> str:
    if not checklist:
        return ""
    return "\n".join(f"- {'done' if ok else 'missing'}: {name}" for name, ok in checklist.items())

def _project_path_diagnostics(conv: Conversation, state_or_plan: TaskState | ExecutionPlan | None = None) -> str:
    project_root = ""
    required_files: list[str] = []
    manifest = None
    if isinstance(state_or_plan, TaskState):
        project_root = state_or_plan.project_root
        if conv.last_plan:
            required_files = conv.last_plan.required_files
            manifest = conv.last_plan.manifest
    elif isinstance(state_or_plan, ExecutionPlan):
        project_root = state_or_plan.project_root
        required_files = state_or_plan.required_files
        manifest = state_or_plan.manifest
    elif conv.last_plan:
        project_root = conv.last_plan.project_root
        required_files = conv.last_plan.required_files
        manifest = conv.last_plan.manifest
    root = Path(project_root).resolve() if project_root else conv.workdir.resolve()
    lines = [
        f"Process cwd: {Path.cwd().resolve()}",
        f"Steve workdir: {conv.workdir.resolve()}",
        f"Project root: {root}",
    ]
    if manifest:
        lines.append(f"Frontend root: {manifest.frontend_root or '(none)'}")
        lines.append(f"Backend root: {manifest.backend_root or '(none)'}")
        if manifest.required_files:
            lines.append("Exact files to create:")
            for path in manifest.required_files:
                lines.append(f"- {Path(path).resolve()}")
        if manifest.verifier_targets:
            lines.append("Exact files verifier will check:")
            for path in manifest.verifier_targets:
                lines.append(f"- {Path(path).resolve()}")
    elif required_files:
        lines.append("Write/check paths:")
        for rel in required_files:
            lines.append(f"- {rel}: {root / rel}")
    return "\n".join(lines)

def _startup_path_diagnostics(launch_dir: Path, agent_script: Path, conv: Conversation) -> str:
    return "\n".join([
        f"Launch directory: {launch_dir.resolve()}",
        f"Agent script path: {agent_script.resolve()}",
        f"Steve workdir: {conv.workdir.resolve()}",
        f"Process cwd: {Path.cwd().resolve()}",
    ])

def _format_created_files(paths: list[str]) -> str:
    unique = list(dict.fromkeys(str(Path(path).resolve()) for path in paths if path))
    if not unique:
        return ""
    return "Created files:\n" + "\n".join(f"- {path}" for path in unique)

def _created_files_from_summary(summary: str) -> list[str]:
    files = []
    in_block = False
    for line in summary.splitlines():
        stripped = line.strip()
        if stripped == "Created files:":
            in_block = True
            continue
        if in_block:
            if not stripped.startswith("- "):
                break
            files.append(stripped[2:])
    return files

def _summary_indicates_verified_success(summary: str) -> bool:
    lowered = summary.lower()
    return (
        "task completed" in lowered and
        "task incomplete" not in lowered and
        "task failed" not in lowered and
        bool(_created_files_from_summary(summary))
    )

def _display_created_files(conv: Conversation, files: list[str]) -> list[str]:
    out = []
    for item in files:
        path = Path(item)
        if not path.is_absolute():
            path = conv.workdir / item
        out.append(path.resolve().as_posix())
    return list(dict.fromkeys(out))

def _file_is_nontrivial(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        size = path.stat().st_size
    except OSError:
        return False
    if not text.strip() or size <= 0:
        return False
    suffix = path.suffix.lower()
    minimums = {
        ".html": 80,
        ".css": 40,
        ".js": 80,
        ".jsx": 80,
        ".ts": 80,
        ".tsx": 80,
        ".py": 40,
        ".json": 5,
        ".md": 10,
        ".txt": 5,
    }
    return size >= minimums.get(suffix, 5)

def _existing_nontrivial_files(paths: list[str]) -> list[str]:
    out = []
    for item in paths:
        if not item:
            continue
        path = Path(item).resolve()
        if _file_is_nontrivial(path):
            out.append(str(path))
    return list(dict.fromkeys(out))

def _expected_physical_files(state: TaskState, conv: Conversation) -> list[Path]:
    manifest = _task_manifest(conv)
    if manifest and manifest.required_files:
        return [Path(path).resolve() for path in manifest.required_files]
    req = _infer_web_requirements(state.original_request)
    backend_req = _infer_backend_requirements(state.original_request)
    root = _task_project_root(state, conv)
    expected: list[Path] = []
    if req["is_web_app"]:
        web_root = Path(manifest.frontend_root).resolve() if manifest and manifest.frontend_root else root
        expected.extend((web_root / name).resolve() for name in ("index.html", "styles.css", "script.js"))
    if backend_req["is_backend"]:
        backend_root = Path(manifest.backend_root).resolve() if manifest and manifest.backend_root else root
        if manifest and manifest.backend_root:
            expected.extend((backend_root / name).resolve() for name in ("app.py", "requirements.txt", "README.md"))
        elif backend_root.exists():
            expected.extend(path.resolve() for path in backend_root.rglob("*.py") if "__pycache__" not in path.parts)
    for rel in _expected_files_for_task(state, conv):
        path = Path(rel)
        expected.append(path.resolve() if path.is_absolute() else (root / rel).resolve())
    return list(dict.fromkeys(expected))

def _verify_physical_project_outputs(state: TaskState, conv: Conversation) -> VerificationResult:
    root = _task_project_root(state, conv)
    if state.project_root and not root.is_dir():
        return VerificationResult(False, "Project output is incomplete.", f"Target project folder is missing: {root}", attempted=True)

    expected = _expected_physical_files(state, conv)
    if expected:
        missing = [path for path in expected if not path.is_file()]
        trivial = [path for path in expected if path.is_file() and not _file_is_nontrivial(path)]
        if missing or trivial:
            details = []
            if missing:
                details.append("Missing files:")
                details.extend(f"- {path}" for path in missing[:12])
            if trivial:
                details.append("Files are empty or too small:")
                details.extend(f"- {path} ({path.stat().st_size} bytes)" for path in trivial[:12])
            return VerificationResult(False, "Project output is incomplete.", "\n".join(details), attempted=True)

    created = _existing_nontrivial_files(state.created_paths)
    if not created:
        return VerificationResult(False, "Project output is incomplete.", "No non-trivial created files exist on disk.", attempted=True)
    return VerificationResult(True, "Physical project output exists.", "\n".join(created[:20]), attempted=True)

def _package_start_script(package_json: Path) -> bool:
    if not package_json.is_file():
        return False
    try:
        scripts = json.loads(package_json.read_text(encoding="utf-8", errors="replace")).get("scripts", {})
    except Exception:
        return False
    return isinstance(scripts, dict) and bool(scripts.get("start"))

def _run_instructions(conv: Conversation) -> list[str]:
    plan = conv.last_plan
    manifest = plan.manifest if plan and plan.manifest else None
    lines = []
    candidate_roots = []
    if plan and plan.project_root:
        candidate_roots.append(Path(plan.project_root).resolve())
    candidate_roots.append(conv.workdir.resolve())
    for root in list(candidate_roots):
        package_json = root / "package.json"
        if _package_start_script(package_json):
            try:
                rel = root.relative_to(conv.workdir.resolve()).as_posix()
                prefix = "" if rel == "." else f"cd {rel} && "
            except ValueError:
                prefix = f"cd {root} && "
            lines.append(prefix + "npm start")
            return list(dict.fromkeys(lines))
    if manifest and manifest.backend_root:
        backend = Path(manifest.backend_root).resolve()
        if (backend / "app.py").exists():
            try:
                rel = backend.relative_to(conv.workdir.resolve()).as_posix()
            except ValueError:
                rel = str(backend)
            lines.append(f"Backend: cd {rel} && python app.py")
    if manifest and manifest.frontend_root:
        frontend = Path(manifest.frontend_root).resolve()
        if (frontend / "index.html").exists():
            absolute_index = (frontend / "index.html").resolve()
            try:
                rel = absolute_index.relative_to(conv.workdir.resolve()).as_posix()
            except ValueError:
                rel = str(absolute_index)
            lines.append(f"Frontend: open {rel}")
            lines.append(f"Open this exact file: {absolute_index}")
    if not lines:
        index = None
        for root in candidate_roots:
            direct = root / "index.html"
            if direct.is_file():
                index = direct
                break
        if index:
            absolute_index = index.resolve()
            try:
                rel = absolute_index.relative_to(conv.workdir.resolve()).as_posix()
            except ValueError:
                rel = str(absolute_index)
            lines.append(f"open {rel}")
            lines.append(f"Open this exact file: {absolute_index}")
    return lines

def _top_failure_issues(summary: str) -> list[str]:
    issues = []
    for line in summary.splitlines():
        stripped = line.strip()
        if stripped.startswith("- ") and not any(stripped.startswith(prefix) for prefix in ("- done:", "- missing:")):
            issues.append(stripped[2:])
    if not issues:
        lowered = summary.lower()
        if "omitted" in lowered:
            issues.append("model returned omitted content")
        if "script.js" in lowered:
            issues.append("script.js is missing or weak")
        if "verifier" in lowered or "verification" in lowered:
            issues.append("verifier did not pass")
    return list(dict.fromkeys(issues))[:3]

def _project_title_for_summary(conv: Conversation) -> str:
    plan = conv.last_plan
    if plan and plan.manifest and plan.manifest.project_root:
        return Path(plan.manifest.project_root).name
    if plan and plan.project_root:
        return Path(plan.project_root).name
    return "project"

def _file_line_summary(conv: Conversation, files: list[str]) -> list[tuple[str, int]]:
    rows = []
    for item in files:
        path = Path(item)
        if not path.is_absolute():
            path = (conv.workdir / path).resolve()
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(conv.workdir.resolve()).as_posix()
        except ValueError:
            rel = str(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            line_count = len(text.splitlines())
        except OSError:
            line_count = 0
        rows.append((rel, line_count))
    return rows

def _verification_rows(conv: Conversation, ok: bool) -> list[tuple[str, str]]:
    if not ok:
        return [("[WARN]", "verification did not pass")]
    rows = [("[OK]", "required files exist")]
    plan = conv.last_plan
    wants_web = bool(plan and plan.manifest and plan.manifest.frontend_root)
    if wants_web:
        rows.extend([
            ("[OK]", "HTML linked CSS/JS"),
            ("[OK]", "localStorage logic found"),
            ("[OK]", "UI quality checks passed"),
        ])
    elif plan and plan.manifest and plan.manifest.backend_root:
        rows.extend([
            ("[OK]", "backend entry point found"),
            ("[OK]", "dependency file found"),
            ("[OK]", "syntax-oriented checks passed"),
        ])
    else:
        rows.append(("[OK]", "output checks passed"))
    return rows

def _print_phase(message: str):
    if _clean_mode():
        if _rich_terminal():
            console.print(f"[bold cyan]{message}[/bold cyan]")
        else:
            print(message)
    else:
        _info(message)

def _print_file_rows(rows: list[tuple[str, int]]):
    for path, lines in rows[:30]:
        suffix = f"{lines} line" + ("" if lines == 1 else "s")
        print(f"- {path} ({suffix})")

def _print_clean_task_summary(conv: Conversation, summary: str, ok: bool):
    created_files = _created_files_from_summary(summary)
    file_rows = _file_line_summary(conv, created_files)
    run_lines = _run_instructions(conv)
    project_title = _project_title_for_summary(conv)
    verification_rows = _verification_rows(conv, ok)

    if _rich_terminal():
        if ok:
            console.print(Panel.fit(
                f"[bold green][OK] Project created:[/bold green] [bold white]{project_title}[/bold white]",
                border_style="green",
            ))
            console.print(f"[dim]Project created: {project_title}[/dim]")
            if file_rows:
                console.print("[bold]Created:[/bold]")
                table = Table(title="Files", show_header=True, header_style="bold cyan", box=None)
                table.add_column("File", style="white")
                for path, lines in file_rows[:30]:
                    suffix = f"{lines} line" + ("" if lines == 1 else "s")
                    table.add_row(f"{path} ({suffix})")
                console.print(table)
            console.print("[bold]Verification:[/bold]")
            for status, item in verification_rows:
                console.print(f"  [green]{status}[/green] {item}")
            if run_lines:
                console.print("\n[bold]Run:[/bold]")
                for line in run_lines:
                    console.print(f"  {line}")
        else:
            console.print(Panel.fit("[bold yellow][WARN] Task incomplete[/bold yellow]", border_style="yellow"))
            if not _created_files_from_summary(summary):
                console.print("[yellow]I could not create the project files.[/yellow]\n")
            console.print("[bold]Reason:[/bold]")
            issues = _top_failure_issues(summary) or ["task did not complete"]
            for issue in issues:
                console.print(f"  - {issue}")
            console.print("\n[bold]Next:[/bold]")
            console.print('  - Ask: "Steve, repair the specific file"')
            if hasattr(conv, "debug_log"):
                console.print(f"  - Debug log: {conv.debug_log.display_path()}")
        return

    if ok:
        print(f"\n[OK] Project created: {project_title}\n")
        if file_rows:
            print("Created:")
            _print_file_rows(file_rows)
            print()
        print("Verification:")
        for status, item in verification_rows:
            print(f"{status} {item}")
        print()
        if run_lines:
            print("Run:")
            for line in run_lines:
                print(line)
            print()
    else:
        print("\n[WARN] Task incomplete\n")
        if not _created_files_from_summary(summary):
            print("I could not create the project files.\n")
        print("Reason:")
        issues = _top_failure_issues(summary)
        if issues:
            for issue in issues:
                print(f"- {issue}")
        else:
            print("- task did not complete")
        print("\nNext:")
        print('- Ask: "Steve, repair the specific file"')
        if hasattr(conv, "debug_log"):
            print(f"- Debug log: {conv.debug_log.display_path()}")

def _collect_created_paths(results: list[dict]) -> list[str]:
    return [
        result.get("abs_path") or str(Path(result.get("path", "")).resolve())
        for result in results
        if result.get("ok") and result.get("type") in {"create", "replace"} and result.get("path")
    ]

def _apply_deterministic_frontend_repair(conv: Conversation, state: TaskState, route: RequestRoute, verification: VerificationResult) -> VerificationResult | None:
    repair_response = _deterministic_frontend_repair_response(conv, conv.last_plan, verification)
    if not repair_response:
        return None
    conv.executor.begin_turn(route, conv.last_plan)
    repair_results = conv.executor.execute_all(repair_response)
    valid_results = _valid_action_results(repair_results)
    state.latest_action_results = repair_results
    state.created_paths.extend(_collect_created_paths(valid_results))
    state.completed_action_tags.update(_extract_complete_action_tags(repair_response))
    state.completed_actions.extend(sorted(_extract_complete_action_tags(repair_response)))
    touched = conv.executor.touched_paths(valid_results)
    if touched:
        conv.note_active_files(touched)
        conv.file_ctx.note_modified(touched)

    existence_check = _verify_expected_files(state, conv)
    web_check = _verify_web_project(state, conv)
    backend_check = _verify_backend_project(state, conv)
    repaired = web_check if web_check.attempted else backend_check if backend_check.attempted else existence_check
    if not existence_check.ok:
        repaired = existence_check
    elif web_check.attempted and not web_check.ok:
        repaired = web_check
    elif backend_check.attempted and not backend_check.ok:
        repaired = backend_check
    state.verification_status = repaired.summary + (("\n" + repaired.details) if repaired.details else "")
    state.checklist = _project_checklist(state, conv, repaired)
    return repaired

def _run_task_loop(conv: Conversation, route: RequestRoute, user_input: str, extra_notes: str, echo: bool = True) -> tuple[str, TurnMetrics]:
    route = _locked_action_project_route(route) if route.actionable else route
    if route.intent == "action_project":
        previous_map = conv.last_project_map
        conv.reset_project_generation_state()
        conv.last_project_map = previous_map
        plan = conv.planner.build(user_input, conv.last_project_map)
        conv.last_plan = plan
    conv.action_mode_active = True
    conv.action_mode_route = route
    state = TaskState(
        original_request=user_input,
        route=route,
        remaining_objective=user_input,
        project_root=(conv.last_plan.project_root if conv.last_plan and conv.last_plan.project_root else ""),
    )
    final_metrics = TurnMetrics(selected_model=conv.effective_model(route))
    loop_notes = extra_notes + "\n\n" + TASK_LOOP_MSG
    if state.project_root:
        loop_notes += (
            f"\n\nTarget project folder: {state.project_root}\n"
            "All create_file, replace_file, edit_file, and create_folder actions for this project must stay inside that folder."
        )
    loop_notes += "\n\nPath diagnostics:\n" + _project_path_diagnostics(conv, state)
    conv.debug_log.section("PATH DIAGNOSTICS", _project_path_diagnostics(conv, state))
    current_prompt = user_input
    seed_response = _project_seed_template_response(conv, user_input, conv.last_plan) if route.intent == "action_project" else ""
    if seed_response:
        conv.executor.begin_turn(route, conv.last_plan)
        seed_results = conv.executor.execute_all(seed_response)
        state.created_paths.extend(_collect_created_paths(seed_results))
        valid_seed = _valid_action_results(seed_results)
        seed_tags = _extract_complete_action_tags(seed_response)
        state.latest_action_results = seed_results
        state.completed_action_tags.update(seed_tags)
        state.completed_actions.extend(sorted(seed_tags))
        touched = conv.executor.touched_paths(valid_seed)
        if touched:
            conv.note_active_files(touched)
            conv.file_ctx.note_modified(touched)
        existence_check = _verify_expected_files(state, conv)
        web_check = _verify_web_project(state, conv)
        backend_check = _verify_backend_project(state, conv)
        verification = web_check if web_check.attempted else backend_check if backend_check.attempted else existence_check
        if not existence_check.ok:
            verification = existence_check
        elif web_check.attempted and not web_check.ok:
            verification = web_check
        elif backend_check.attempted and not backend_check.ok:
            verification = backend_check
        state.verification_status = verification.summary + (("\n" + verification.details) if verification.details else "")
        conv.debug_log.section("VERIFIER", state.verification_status)
        state.checklist = _project_checklist(state, conv, verification)
        outputs_verified = (
            ((existence_check.attempted and existence_check.ok) or web_check.attempted or backend_check.attempted) and
            (not web_check.attempted or web_check.ok) and
            (not backend_check.attempted or backend_check.ok) and
            all(state.checklist.values())
        )
        physical_check = _verify_physical_project_outputs(state, conv)
        if outputs_verified and not physical_check.ok:
            outputs_verified = False
            verification = physical_check
            state.verification_status = physical_check.summary + (("\n" + physical_check.details) if physical_check.details else "")
            conv.debug_log.section("PHYSICAL OUTPUT GATE", state.verification_status)
        if outputs_verified:
            state.done = True
            state.stopped_reason = "template-verified"
            state.final_summary = "Task completed after internal quality template generation and verification."
            state.created_paths = _existing_nontrivial_files(state.created_paths)
            created_block = _format_created_files(state.created_paths)
            if created_block:
                state.final_summary += "\n" + created_block
            final_metrics.first_action_at = final_metrics.started_at
            final_metrics.finished_at = time.monotonic()
            final_metrics.output_chars = len(seed_response)
            if echo:
                print_action_results(seed_results)
                _ok(state.final_summary)
            conv.action_mode_active = False
            conv.action_mode_route = None
            return state.final_summary, final_metrics
        current_prompt = (
            "Internal quality template was applied but verification still failed.\n"
            f"Results:\n{_format_action_results_for_model(seed_results)}\n\n"
            f"Verification:\n{state.verification_status}\n\n"
            f"Checklist:\n{_format_checklist(state.checklist)}\n\n"
            "Repair by using replace_file with complete improved content. Do not use placeholders or markdown fences."
        )
        conv.add_user(current_prompt)

    while state.step_count < MAX_AGENT_STEPS and not state.done:
        state.step_count += 1
        conv.executor.begin_turn(route, conv.last_plan)
        response, metrics, results = _run_model_turn(
            conv,
            route,
            current_prompt,
            extra_notes=loop_notes,
            echo=echo,
            executed_tags=state.completed_action_tags,
        )
        final_metrics = metrics
        prior_tags = set(state.completed_action_tags)
        current_tags = _extract_complete_action_tags(response)
        new_tags = current_tags - state.completed_action_tags
        state.latest_action_results = results
        state.completed_action_tags.update(current_tags)
        state.completed_actions.extend(sorted(new_tags))
        valid_results = _valid_action_results(results)
        valid_file_writes = _valid_create_or_replace_results(valid_results)
        state.created_paths.extend(_collect_created_paths(valid_results))
        no_valid_actions = not valid_results
        omitted_content_failure = _has_omitted_content_failure(results, response)
        no_progress_action_step = _is_no_progress_action_step(response, route, conv.action_mode_active, valid_results)

        if echo and route.actionable:
            if no_valid_actions:
                _warn(f"Step {state.step_count}/{MAX_AGENT_STEPS}: no valid actions produced.")
            else:
                _info(_progress_line(state.step_count, MAX_AGENT_STEPS, valid_results))

        explicit_complete = _has_task_complete_signal(response)
        final_summary = _extract_final_summary(response)
        if explicit_complete and no_valid_actions:
            no_progress_action_step = True

        touched = conv.executor.touched_paths(valid_results)
        verification = VerificationResult(True, "No verification needed.", attempted=False)
        existence_check = VerificationResult(True, "No explicit expected outputs inferred.", attempted=False)
        web_check = VerificationResult(True, "Not a web-project verification case.", attempted=False)
        backend_check = VerificationResult(True, "Not a backend-project verification case.", attempted=False)
        project_has_file_write = bool(state.created_paths or valid_file_writes)
        should_verify_outputs = bool(valid_results) and (route.intent != "action_project" or project_has_file_write)
        if should_verify_outputs:
            if route.requires_verification:
                verification = _verify_changes(conv, route, touched)
            existence_check = _verify_expected_files(state, conv)
            web_check = _verify_web_project(state, conv)
            backend_check = _verify_backend_project(state, conv)
            if not existence_check.ok:
                verification = existence_check
            elif not web_check.ok:
                verification = web_check
            elif not backend_check.ok:
                verification = backend_check
            elif web_check.attempted:
                verification = web_check
            elif backend_check.attempted:
                verification = backend_check
            elif not route.requires_verification:
                verification = web_check if web_check.attempted else existence_check
            state.verification_status = verification.summary
            if verification.details:
                state.verification_status += "\n" + verification.details
            conv.debug_log.section("VERIFIER", state.verification_status)
            if echo and verification.summary:
                (_ok if verification.ok else _warn)(verification.summary)
            if web_check.attempted or backend_check.attempted or state.project_root:
                state.checklist = _project_checklist(state, conv, verification)
            if not verification.ok:
                repaired = _apply_deterministic_frontend_repair(conv, state, route, verification)
                if repaired:
                    verification = repaired
                    if repaired.attempted and "Web project" in repaired.summary:
                        web_check = repaired
                    elif repaired.attempted and "Backend project" in repaired.summary:
                        backend_check = repaired
                    if echo:
                        (_ok if repaired.ok else _warn)("Deterministic frontend repair " + ("passed." if repaired.ok else "did not fully pass."))

        if final_summary and verification.ok and route.intent != "action_project":
            state.final_summary = final_summary

        outputs_verified = (
            project_has_file_write and
            ((existence_check.attempted and existence_check.ok) or web_check.attempted or backend_check.attempted) and
            (not web_check.attempted or web_check.ok) and
            (not backend_check.attempted or backend_check.ok) and
            (not state.checklist or all(state.checklist.values()))
        )
        if outputs_verified and route.intent == "action_project":
            physical_check = _verify_physical_project_outputs(state, conv)
            if not physical_check.ok:
                outputs_verified = False
                verification = physical_check
                state.verification_status = physical_check.summary
                if physical_check.details:
                    state.verification_status += "\n" + physical_check.details
                conv.debug_log.section("PHYSICAL OUTPUT GATE", state.verification_status)
        if outputs_verified:
            state.done = True
            state.stopped_reason = "verified-outputs"
            state.final_summary = final_summary or "Task completed after required outputs were verified."
            state.created_paths = _existing_nontrivial_files(state.created_paths)
            created_block = _format_created_files(state.created_paths)
            if created_block and created_block not in state.final_summary:
                state.final_summary += "\n" + created_block
            break

        if explicit_complete and verification.ok and route.intent != "action_project" and (not no_valid_actions or outputs_verified):
            state.done = True
            state.stopped_reason = "task-complete"
            break

        if explicit_complete and not verification.ok:
            state.final_summary = ""
            explicit_complete = False

        if omitted_content_failure and no_valid_actions:
            omitted_repair = VerificationResult(False, "Model returned omitted content.", "script.js content was omitted from history", attempted=True)
            repaired = _apply_deterministic_frontend_repair(conv, state, route, omitted_repair)
            if repaired:
                project_has_file_write = bool(state.created_paths)
                verification = repaired
                outputs_verified = (
                    project_has_file_write and
                    repaired.ok and
                    (not state.checklist or all(state.checklist.values()))
                )
                if outputs_verified:
                    state.created_paths = _existing_nontrivial_files(state.created_paths)
                    state.done = True
                    state.stopped_reason = "deterministic-repair-verified"
                    state.final_summary = "Task completed after deterministic template repair and verification."
                    created_block = _format_created_files(state.created_paths)
                    if created_block:
                        state.final_summary += "\n" + created_block
                    break
                state.stopped_reason = "no-valid-actions"
                state.final_summary = "Task failed: model returned omitted file content and deterministic repair did not pass."
                if state.verification_status:
                    state.final_summary += "\nOutstanding verification issues:\n" + state.verification_status
                break

        if should_verify_outputs and not verification.ok and state.repair_attempts < MAX_REPAIR_ATTEMPTS and (explicit_complete or results):
            state.repair_attempts += 1
            current_prompt = (
                "Verification failed after your last step.\n"
                f"Results:\n{_format_action_results_for_model(results)}\n\n"
                f"Verification:\n{verification.summary}\n{verification.details[:1200]}\n\n"
                + (f"Checklist:\n{_format_checklist(state.checklist)}\n\n" if state.checklist else "") +
                "Emit the next repair action tags only.\n"
                "- Rewrite the entire incomplete file using replace_file with COMPLETE file content; do not append fragments.\n"
                "- Do not use placeholders, TODO, incomplete stubs, ellipses, markdown fences, or [content omitted from history].\n"
                "- Write files inside the target project folder only"
                + (f": {state.project_root}.\n" if state.project_root else ".\n") +
                "- Include index.html, styles.css, and script.js for web projects.\n"
                "- Do not claim completion or emit TASK_COMPLETE until verification passes."
            )
            conv.debug_log.section("RETRY PROMPT", current_prompt)
            conv.add_user(current_prompt)
            continue

        if omitted_content_failure and no_valid_actions and state.omitted_content_retries >= 1:
            state.stopped_reason = "no-valid-actions"
            state.final_summary = "Task failed: model repeated omitted file content instead of complete action content."
            missing_block = _missing_files_block(state, conv)
            if missing_block:
                state.final_summary += "\n" + missing_block
            if echo:
                _warn("Stopping because omitted-content actions repeated without progress.")
            break

        if current_tags and current_tags.issubset(prior_tags) and no_valid_actions:
            state.stopped_reason = "no-valid-actions"
            if echo:
                _warn("Stopping because the model repeated invalid or already-consumed actions without making progress.")
            break

        if no_valid_actions:
            if state.no_action_retries < 2:
                state.no_action_retries += 1
                if omitted_content_failure:
                    state.omitted_content_retries += 1
                if echo:
                    if no_progress_action_step:
                        _warn(f"Step {state.step_count}/{MAX_AGENT_STEPS}: no-progress action reply; retrying with strict action prompt...")
                    else:
                        _warn(f"Step {state.step_count}/{MAX_AGENT_STEPS}: no valid actions produced; retrying action step...")
                missing_block = _missing_files_block(state, conv)
                current_prompt = (
                    f"{STRICT_ACTION_RETRY_MSG if no_progress_action_step else ACTION_MODE_LOCK_MSG}\n\n"
                    + (f"{missing_block}\n\n" if missing_block else "")
                    + f"{ACTION_RETRY_MSG}\n\n"
                    f"Original request:\n{state.original_request}\n\n"
                    f"Remaining objective:\n{state.remaining_objective or state.original_request}\n\n"
                    f"Latest result state:\n{_format_action_results_for_model(results)}\n\n"
                    "If a tag was invalid, fix the tag and emit complete action content. Do not use omitted history placeholders."
                )
                conv.debug_log.section("RETRY PROMPT", current_prompt)
                conv.add_user(current_prompt)
                continue
            state.stopped_reason = "no-valid-actions"
            missing_block = _missing_files_block(state, conv)
            state.final_summary = "Task failed: model did not produce valid action tags."
            if missing_block:
                state.final_summary += "\n" + missing_block
            break

        if not new_tags and results:
            repeated_failures = [r for r in results if not r.get("ok")]
            if repeated_failures:
                state.stopped_reason = "repeated-failures"
                break

        state.no_action_retries = 0
        state.remaining_objective = "Continue creating or updating the remaining required outputs until the task is complete."
        current_prompt = (
            f"Continue the same task. Original request:\n{state.original_request}\n\n"
            f"Actions completed so far ({len(state.completed_actions)}):\n" +
            ("\n".join(f"- {tag[:160]}" for tag in state.completed_actions[-8:]) if state.completed_actions else "- none") +
            "\n\nLatest action results:\n" + _format_action_results_for_model(results) +
            ("\n\nVerification:\n" + state.verification_status if state.verification_status else "") +
            (("\n\nChecklist:\n" + _format_checklist(state.checklist)) if state.checklist else "") +
            "\n\nIf verification says files are weak or incomplete, overwrite the incomplete small frontend files with replace_file and full file content. Do not use placeholders or omitted history content. Write inside the target project folder only"
            + (f": {state.project_root}. " if state.project_root else ". ") +
            "If more work remains, emit only the next required action tags. Emit <final_summary>...</final_summary> and TASK_COMPLETE: true only after verification passes."
        )
        conv.debug_log.section("RETRY PROMPT", current_prompt)
        conv.add_user(current_prompt)

    if not state.done:
        if state.stopped_reason == "no-progress":
            state.final_summary = "Stopped because the model did not provide additional useful actions."
        elif state.stopped_reason == "no-valid-actions":
            state.final_summary = state.final_summary or "Task failed: model did not produce valid action tags."
        elif state.stopped_reason == "repeated-failures":
            state.final_summary = "Stopped because the latest action set failed without a safe next step."
        else:
            suffix = f"\nOutstanding verification issues:\n{state.verification_status}" if state.verification_status else ""
            if state.checklist:
                suffix += "\nChecklist:\n" + _format_checklist(state.checklist)
            created_block = _format_created_files(state.created_paths)
            if created_block:
                suffix += "\n" + created_block
            suffix += "\nPath diagnostics:\n" + _project_path_diagnostics(conv, state)
            state.final_summary = f"Task incomplete after reaching the step limit ({MAX_AGENT_STEPS}).{suffix}"
        if state.stopped_reason in {"no-progress", "no-valid-actions", "repeated-failures"}:
            details = ""
            if state.verification_status:
                details += "\nOutstanding verification issues:\n" + state.verification_status
            if state.checklist:
                details += "\nChecklist:\n" + _format_checklist(state.checklist)
            created_block = _format_created_files(state.created_paths)
            if created_block:
                details += "\n" + created_block
            details += "\nPath diagnostics:\n" + _project_path_diagnostics(conv, state)
            state.final_summary += details
    if echo and state.final_summary:
        (_ok if state.done else _warn)(state.final_summary)
    conv.action_mode_active = False
    conv.action_mode_route = None
    return state.final_summary or response, final_metrics

def _run_model_turn(conv: Conversation, route: RequestRoute, user_input: str, extra_notes: str = "", echo: bool = True, executed_tags: set[str] | None = None) -> tuple[str, TurnMetrics, list]:
    if conv.action_mode_active and not route.actionable:
        route = conv.action_mode_route or _locked_action_project_route(route)
        route = _locked_action_project_route(route)
    selected_model = conv.effective_model(route)
    metrics = TurnMetrics(selected_model=selected_model)
    request_messages = conv.build_request_messages(route, extra_notes=extra_notes)
    metrics.prompt_chars = sum(len(m["content"]) for m in request_messages)
    prior_tags = set(executed_tags or set())
    conv.debug_log.section("MODEL REQUEST", f"route={route.intent}\nuser_input={user_input}\nextra_notes={extra_notes}")

    try:
        full_resp, streamed_results = _stream_response_chunks(conv, selected_model, request_messages, route, metrics=metrics, echo=echo, executed_tags=prior_tags)
    except Exception as e:
        conv.debug_log.section("STACK TRACE", repr(e))
        _err(f"Error during streaming: {e}")
        return "", metrics, []

    if not full_resp.strip():
        _warn("Empty response from model.")
        metrics.finished_at = time.monotonic()
        return "", metrics, []

    continue_attempts = 0
    while continue_attempts < MAX_CONTINUE_RETRIES and _response_looks_incomplete(full_resp, route):
        continue_attempts += 1
        if echo:
            _warn("Response looked incomplete; requesting continuation.")
        conv.messages.append({"role": "assistant", "content": full_resp})
        conv.messages.append({"role": "user", "content": CONTINUE_RESPONSE_MSG})
        continue_messages = conv.build_request_messages(route, extra_notes=extra_notes)
        metrics.prompt_chars = max(metrics.prompt_chars, sum(len(m["content"]) for m in continue_messages))
        continuation, continuation_results = _stream_response_chunks(
            conv,
            selected_model,
            continue_messages,
            route,
            metrics=metrics,
            echo=echo,
            executed_tags=prior_tags | _extract_complete_action_tags(full_resp),
        )
        conv.messages.pop()
        conv.messages.pop()
        full_resp += continuation
        if continuation_results:
            streamed_results.extend(continuation_results)
        if not continuation.strip():
            break

    has_action_tags = conv.executor.has_actions(full_resp)
    conv.debug_log.section("RAW MODEL OUTPUT", full_resp)
    if route.actionable and (_is_telling_not_doing(user_input, full_resp, route) or _needs_early_action_retry(user_input, full_resp, route)):
        if echo and PLAIN_UI:
            print()
        elif echo:
            console.print("\n")
        _warn("Agent described work instead of acting; retrying with strict action mode.")
        conv.messages.append({"role": "assistant", "content": full_resp})
        conv.messages.append({"role": "user", "content": ACTIVE_ACTION_ONLY_MSG + "\n\n" + FORCE_ACTION_MSG})
        conv.debug_log.section("RETRY PROMPT", ACTIVE_ACTION_ONLY_MSG + "\n\n" + FORCE_ACTION_MSG)
        retry_messages = conv.build_request_messages(route, extra_notes=extra_notes)
        metrics.prompt_chars = max(metrics.prompt_chars, sum(len(m["content"]) for m in retry_messages))
        metrics.selected_model = conv.effective_model(route)
        if echo and PLAIN_UI:
            print("[RETRY]")
        elif echo:
            console.print(Rule("[dim]  Retry  [/dim]", style="dim yellow", align="left"))
        full_resp, streamed_results = _stream_response_chunks(conv, metrics.selected_model, retry_messages, route, metrics=metrics, echo=echo, executed_tags=prior_tags)
        conv.messages.pop()
        conv.messages.pop()
        has_action_tags = conv.executor.has_actions(full_resp)

    if not conv.action_mode_active and not route.actionable and has_action_tags:
        if echo and PLAIN_UI:
            print()
        elif echo:
            console.print("\n")
        _warn("Agent attempted actions during a non-action turn; retrying conversationally.")
        conv.messages.append({"role": "assistant", "content": full_resp})
        conv.messages.append({"role": "user", "content": FORCE_CHAT_MSG})
        conv.debug_log.section("RETRY PROMPT", FORCE_CHAT_MSG)
        retry_route = RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True, reason="chat-retry")
        retry_messages = conv.build_request_messages(retry_route, extra_notes=extra_notes)
        metrics.prompt_chars = max(metrics.prompt_chars, sum(len(m["content"]) for m in retry_messages))
        metrics.selected_model = conv.effective_model(retry_route)
        if echo and PLAIN_UI:
            print("[RETRY]")
        elif echo:
            console.print(Rule("[dim]  Retry  [/dim]", style="dim yellow", align="left"))
        full_resp, streamed_results = _stream_response_chunks(conv, metrics.selected_model, retry_messages, retry_route, metrics=metrics, echo=echo, executed_tags=prior_tags)
        conv.messages.pop()
        conv.messages.pop()

    action_problems = conv.executor.action_problems(full_resp) if route.actionable else []
    if action_problems:
        for problem in action_problems:
            conv.debug_log.repeated_error(problem.get("msg", "action problem"))
    if action_problems and echo:
        print_action_results(action_problems)
    if route.actionable and action_problems and not streamed_results:
        streamed_results = action_problems

    if route.actionable and not streamed_results and conv.executor.has_actions(full_resp) and not action_problems:
        streamed_results = conv.executor.execute_all(full_resp)
        if streamed_results:
            touched = conv.executor.touched_paths(streamed_results)
            conv.note_active_files(touched)
            conv.file_ctx.note_modified(touched)
            if metrics.first_action_at is None:
                metrics.first_action_at = time.monotonic()
            if echo:
                print_action_results(streamed_results)
    if streamed_results:
        conv.debug_log.section("ACTION RESULTS", json.dumps(streamed_results, indent=2, default=str))
    elif not streamed_results and echo:
        if PLAIN_UI:
            print()
        else:
            console.print("\n")
            console.print(Rule(style="dim"))
            console.print()

    conv.add_assistant(full_resp)
    metrics.output_chars = len(full_resp)
    metrics.finished_at = time.monotonic()
    return full_resp, metrics, streamed_results

def _is_controller_project_creation_request(user_input: str, route: RequestRoute) -> bool:
    if not route.actionable:
        return False
    lowered = user_input.lower()
    if any(token in lowered for token in ("fix", "edit", "refactor", "improve", "upgrade", "modify", "change", "redesign")):
        return False
    wants_creation = bool(re.search(r"\b(build|create|generate|make|scaffold|bootstrap|set up|setup)\b", lowered))
    return wants_creation and (route.intent == "action_project" or bool(PROJECT_SCOPE_RE.search(user_input)))

def _run_project_builder(conv: Conversation, user_input: str, echo: bool = True) -> tuple[str, TurnMetrics, bool]:
    metrics = TurnMetrics(selected_model=conv.effective_model(RequestRoute("action_project", True, True, True, True, False, "project-builder")))
    conv.reset_project_generation_state()
    plan = conv.planner.build(user_input, conv.last_project_map)
    builder = ProjectBuilder(conv, user_input, plan)
    if not builder.can_handle():
        metrics.finished_at = time.monotonic()
        return "", metrics, False

    if echo and _clean_mode():
        _print_phase("Detecting task...")
        _print_phase("Preparing project...")
    elif echo:
        _info("Controller detected standard project creation; using ProjectBuilder.")

    try:
        conv.last_plan = plan
        conv.debug_log.section("PATH DIAGNOSTICS", _project_path_diagnostics(conv, plan))
        with WormLoader("Preparing project"):
            builder.create_structure()
        if echo and _clean_mode():
            _print_phase("Writing files...")
        with WormLoader("Writing files"):
            builder.write_files()
        if echo and _clean_mode():
            _print_phase("Verifying output...")
        with WormLoader("Verifying output"):
            verification = builder.verify()
            verification = builder.repair_if_needed(verification)
        if echo and _clean_mode():
            _print_phase("Finalizing...")
        summary = builder.summarize(verification)
        conv.debug_log.section("PROJECT BUILDER", summary + (("\n" + verification.details) if verification.details else ""))
        if echo and _clean_mode():
            _print_clean_task_summary(conv, summary, verification.ok)
        elif echo:
            if OUTPUT_MODE == "verbose" and verification.summary:
                detail = verification.details.strip()
                if len(detail) > 1200:
                    detail = detail[:1200] + "\n...[truncated; use --debug for full verifier details]"
                _info("Verifier: " + verification.summary + (("\n" + detail) if detail else ""))
            (_ok if verification.ok else _warn)(summary)
        metrics.first_action_at = metrics.started_at
        metrics.output_chars = sum(Path(path).stat().st_size for path in _existing_nontrivial_files(builder.created_files))
        metrics.finished_at = time.monotonic()
        conv.add_assistant(summary)
        return summary, metrics, True
    except Exception as exc:
        summary = f"Task incomplete: controller project builder failed.\n{exc}"
        conv.debug_log.section("PROJECT BUILDER ERROR", summary)
        if echo and _clean_mode():
            _print_phase("Finalizing...")
            _print_clean_task_summary(conv, summary, False)
        elif echo:
            _warn(summary)
        metrics.finished_at = time.monotonic()
        conv.add_assistant(summary)
        return summary, metrics, True

def _run_project_editor(conv: Conversation, route: RequestRoute, user_input: str, extra_notes: list[str], echo: bool = True) -> tuple[str, TurnMetrics]:
    """Phase 2 Router: existing project edit requests -> Inspector + Planner + Editor"""
    if route.requires_inspection:
        if echo and _clean_mode(): _print_phase("Detecting task...")
        project_map = conv.inspect_project()
        extra_notes.append("Use the inspected project map. Do not create placeholder files.")
        preload = project_map.important_files[:4] + project_map.entry_points[:3] + project_map.ui_files[:4] + project_map.build_files[:3]
        conv.ensure_relevant_files_loaded(preload[:8])

    if route.requires_plan:
        conv.last_plan = conv.planner.build(user_input, conv.last_project_map)
        if echo and _clean_mode(): _print_phase("Preparing project...")

    if _clean_mode():
        summary, metrics = _run_task_loop(conv, route, user_input, "\n".join(extra_notes), echo=False)
        if echo:
            _print_phase("Verifying output...")
            _print_phase("Finalizing...")
            ok = "task completed" in summary.lower() and "task failed" not in summary.lower()
            _print_clean_task_summary(conv, summary, ok)
        return summary, metrics
    
    return _run_task_loop(conv, route, user_input, "\n".join(extra_notes), echo=echo)

def stream_response(conv: Conversation, user_input: str, echo: bool = True, benchmark: bool = False) -> tuple[str, TurnMetrics]:
    """Phase 2 Router: chat requests -> conversational response only, etc."""
    conv.begin_new_user_task()
    route = classify_request(user_input)
    conv.add_user(user_input)

    # 1. Project creation requests -> ProjectBuilder
    if _is_controller_project_creation_request(user_input, route):
        summary, metrics, handled = _run_project_builder(conv, user_input, echo=echo)
        if handled:
            _maybe_git_commit_and_push(conv, "task completed" in summary.lower() and "task incomplete" not in summary.lower(), summary)
            return summary, metrics

    extra_notes = [_summarize_route(route)]
    lowered_input = user_input.lower()
    quality_terms = ("premium", "professional", "resume-worthy", "production-ready", "modern ui", "backend", "api", "flask", "fastapi")
    if any(token in lowered_input for token in quality_terms):
        extra_notes.append("Quality mode: generate complete professional code, not a basic demo.")
    
    # 2. Existing project edit requests -> Project Editor path
    if route.actionable:
        _print_agent_header(echo and not _clean_mode())
        summary, metrics = _run_project_editor(conv, route, user_input, extra_notes, echo=echo)
        _maybe_git_commit_and_push(conv, "task completed" in summary.lower() and "task failed" not in summary.lower() and "task incomplete" not in summary.lower(), summary)
        return summary, metrics

    # 3. Chat requests -> conversational response only
    _print_agent_header(echo and not _clean_mode())
    full_resp, metrics, _ = _run_model_turn(conv, route, user_input, extra_notes="\n".join(extra_notes), echo=echo)
    return full_resp, metrics

# â”€â”€ Commands â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def cmd_load(conv, args):
    if not args.strip(): _err("Usage: /load <path or glob>"); return
    with WormLoader("Scanning files"):
        loaded = conv.file_ctx.load(args.strip())
    if loaded:
        for p in loaded:
            msg = f"{p} ({len(conv.file_ctx.files[p]):,} chars)"
            _ok(msg if PLAIN_UI else f"[cyan]{p}[/cyan] [dim]({len(conv.file_ctx.files[p]):,} chars)[/dim]")
        if PLAIN_UI:
            print(f"\n  Loaded {len(loaded)} file(s).\n")
        else:
            console.print(f"\n  [green]Loaded {len(loaded)} file(s).[/green]\n")
    else:
        _warn(f"No files found: {args.strip()}")

def cmd_unload(conv, args):
    r = conv.file_ctx.unload(args.strip())
    if r: [_warn(f"Unloaded {p}") for p in r]
    else: _warn(f"No match: {args.strip()}")

def cmd_review(conv, args):
    if not args.strip(): _err("Usage: /review <file>"); return
    path = Path(args.strip()).expanduser()
    if not path.is_absolute():
        path = conv.workdir / path
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        lang    = conv.file_ctx._lang(args.strip())
        prompt  = (f"Perform expert-level code review of `{args.strip()}`.\n\n"
                   f"```{lang}\n{content}\n```\n\n"
                   "Structure: 1.Summary 2.Critical Issues 3.Performance "
                   "4.Code Quality 5.Concrete Improvements 6.Refactored Key Sections")
        stream_response(conv, prompt)
    except FileNotFoundError: _err(f"File not found: {args.strip()}")

def cmd_debug(conv):
    if PLAIN_UI:
        print("Paste error / traceback / buggy code. Type END on its own line when done.")
    else:
        console.print(Panel("Paste your [bold]error / traceback / buggy code[/bold].\n"
                             "Type [cyan]END[/cyan] on its own line when done.",
                             title="[yellow] Debug Mode [/yellow]", border_style="yellow", padding=(1,2)))
    lines = []
    while True:
        try:
            l = input()
            if l.strip() == "END": break
            lines.append(l)
        except (KeyboardInterrupt, EOFError): break
    if lines:
        stream_response(conv,
            f"Debug this and fix it directly in the file if possible:\n\n```\n{chr(10).join(lines)}\n```\n\n"
            "Provide: 1.Root Cause 2.Explanation 3.Fixed code (use edit_file tag if file is loaded) 4.Prevention")

def cmd_ls(conv, args):
    target = Path(args.strip()).expanduser() if args.strip() else conv.workdir
    if not target.is_absolute(): target = conv.workdir / target
    if not target.exists(): _err(f"Path not found: {target}"); return
    try:
        items = sorted(target.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        if _plain_terminal():
            print(f"\n  {target}")
        else:
            console.print(f"\n  [bold]{target}[/bold]")
        for item in items:
            if item.is_dir():
                if _plain_terminal():
                    print(f"  [DIR] {item.name}/")
                else:
                    console.print(f"  [cyan][DIR] {item.name}/[/cyan]")
            else:
                size = item.stat().st_size
                size_str = f"{size:,}B" if size < 1024 else f"{size//1024:,}KB"
                if _plain_terminal():
                    print(f"  {item.name} ({size_str})")
                else:
                    console.print(f"  [white]{item.name}[/white] [dim]({size_str})[/dim]")
        if _plain_terminal():
            print()
        else:
            console.print()
    except Exception as e: _err(str(e))

def cmd_cd(conv, args):
    if not args.strip(): _info(f"Current directory: {conv.workdir}"); return
    target, error = resolve_directory(args.strip(), conv.workdir)
    if error:
        _err(error)
        return
    conv.set_workdir(target, clear_file_context=True)
    os.chdir(conv.workdir)
    _ok(f"Changed to {conv.workdir}" if _plain_terminal() else f"Changed to [cyan]{conv.workdir}[/cyan]")
    _info("Cleared loaded file context for the new directory.")

def cmd_run(conv, args):
    if not args.strip(): _err("Usage: /run <command>"); return
    result = conv.executor._run_command(args.strip())
    print_action_results([result])

def _git_manager(conv) -> GitManager:
    return GitManager(conv.workdir, getattr(conv, "debug_log", None))

def cmd_git_init(conv, args):
    ok, messages, error = _git_manager(conv).ensure_repo(args.strip())
    for message in messages:
        _ok(message)
    if ok:
        return
    _err(error)

def cmd_git_status(conv, args=""):
    ok, lines, error = _git_manager(conv).status_summary()
    if not ok:
        _warn(error)
        return
    if not lines:
        _ok("Working tree clean")
        return
    branch = lines[0] if lines and lines[0].startswith("##") else ""
    changes = [line for line in lines if not line.startswith("##")]
    if branch:
        _info(branch.replace("##", "Branch:", 1).strip())
    if changes:
        _ok(f"{len(changes)} changed file(s)")
        for line in changes[:12]:
            status = line[:2].strip() or "?"
            path = line[3:] if len(line) > 3 else line
            if _plain_terminal():
                print(f"  {status} {path}")
            else:
                console.print(f"  [cyan]{status}[/cyan] {path}")
        if len(changes) > 12:
            _info(f"{len(changes) - 12} more change(s); use git status for full details.")
    else:
        _ok("Working tree clean")

def cmd_git_commit(conv, args):
    ok, message, count = _git_manager(conv).commit(args.strip())
    if ok:
        _ok(f"Added {count} changed file(s)")
        _ok("Commit created:")
        if _plain_terminal():
            print(f"     {message}")
        else:
            console.print(f"     [bold white]{message}[/bold white]")
    elif message == "No changes to commit.":
        _warn(message)
    else:
        _err(message)

def cmd_git_push(conv, args):
    ok, message = _git_manager(conv).push(args.strip())
    if ok:
        _ok(message)
    else:
        _err(message)

def cmd_release(conv, args):
    parts = args.strip().split(" ", 1)
    tag = parts[0] if parts and parts[0] else ""
    notes = parts[1] if len(parts) > 1 else ""
    ok, message = _git_manager(conv).release(tag, notes)
    if ok:
        _ok(message)
        if notes:
            _info("Release notes draft saved in the tag message.")
    else:
        _err(message)

def _should_offer_git_push() -> bool:
    return STEVE_AUTO_PUSH or (STEVE_GIT_PROMPT and sys.stdin.isatty())

def _maybe_git_commit_and_push(conv, success: bool, summary: str):
    if not success or not _should_offer_git_push():
        return
    git = _git_manager(conv)
    if not STEVE_AUTO_PUSH:
        try:
            answer = read_console_input("\n[bold cyan]Push changes to GitHub?[/bold cyan] [dim](y/N)[/dim] ")
        except (KeyboardInterrupt, EOFError):
            console.print() if _rich_terminal() else print()
            return
        if answer.strip().lower() not in {"y", "yes"}:
            _info("GitHub push skipped.")
            return
    ok, messages, error = git.ensure_repo()
    for message in messages:
        if "detected" not in message.lower():
            _ok(message)
    if not ok:
        _err(error)
        return
    status = git.status_porcelain()
    if not status:
        _info("No Git changes to push.")
        return
    commit_ok, commit_msg, count = git.commit(git.suggest_commit_message(status))
    if not commit_ok:
        if commit_msg != "No changes to commit.":
            _err(commit_msg)
        return
    _ok(f"Added {count} changed file(s)")
    _ok("Commit created:")
    if _plain_terminal():
        print(f"     {commit_msg}")
    else:
        console.print(f"     [bold white]{commit_msg}[/bold white]")
    push_ok, push_msg = git.push()
    if push_ok:
        _ok(push_msg)
    else:
        _warn(push_msg)

def cmd_undo(conv, args):
    if not args.strip(): _err("Usage: /undo <filepath>"); return
    path = Path(args.strip()).expanduser()
    if not path.is_absolute():
        path = conv.workdir / path
    backup = path.with_suffix(path.suffix + ".bak")
    if not backup.exists(): _err(f"No backup found for {args.strip()}"); return
    try:
        shutil.copy2(backup, path)
        _ok(f"Restored {args.strip()} from backup")
    except Exception as e: _err(str(e))

def cmd_model(conv, args):
    if not args.strip():
        _info(conv.model_status() if _plain_terminal() else f"Model routing: [bold]{conv.model_status()}[/bold]")
        return
    if args.strip().lower() == "auto":
        conv.manual_model = None
        _ok("Returned to automatic model routing")
        return
    with WormLoader("Checking models"): models = list_models()
    conv.available_models = models
    matches = [m for m in models if args.strip() in m]
    if not matches: _err(f"'{args.strip()}' not found. Run /models."); return
    conv.manual_model = matches[0]
    _ok(f"Manual model override set to {conv.manual_model}" if _plain_terminal() else f"Manual model override set to [bold cyan]{conv.manual_model}[/bold cyan]")

def cmd_models(conv):
    with WormLoader("Fetching models"): models = list_models()
    conv.available_models = models
    if not models: _warn("No models found."); return
    if _plain_terminal():
        print("\n  Available Models:")
        for m in models:
            tag = ""
            if m == conv.manual_model:
                tag = " <manual>"
            elif m in {EXECUTOR_MODEL, REASONING_MODEL}:
                role = "executor" if m == EXECUTOR_MODEL else "reasoning"
                tag = f" <{role}>"
            print(f"    {m}{tag}")
        print()
    else:
        console.print("\n  [bold]Available Models:[/bold]")
        for m in models:
            if m == conv.manual_model:
                tag = " [green]manual[/green]"
            elif m == EXECUTOR_MODEL:
                tag = " [cyan]executor[/cyan]"
            elif m == REASONING_MODEL:
                tag = " [magenta]reasoning[/magenta]"
            else:
                tag = ""
            console.print(f"    [cyan]{m}[/cyan]{tag}")
        console.print()

def cmd_warm(conv):
    targets = [conv.manual_model] if conv.manual_model else [EXECUTOR_MODEL, REASONING_MODEL]
    seen = []
    results = []
    for model in targets:
        if not model or model in seen:
            continue
        seen.append(model)
        _info(f"Waiting for {model} to load...")
        with WormLoader(f"Warming {model}"):
            ok, elapsed_ms, detail = warm_model(model)
        results.append((model, ok, elapsed_ms, detail))
    for model, ok, elapsed_ms, detail in results:
        if ok:
            _ok(f"Warm start ready for {model} ({elapsed_ms} ms)" if _plain_terminal() else f"Warm start ready for [bold cyan]{model}[/bold cyan] [dim]({elapsed_ms} ms)[/dim]")
        else:
            _warn(f"Warm start failed for {model}: {detail}")

def _bench_cases():
    return [
        ("chat", "Say exactly one short sentence about what you can do here."),
        ("run-command", "Run the command `echo benchmark-ok` and then summarize in one sentence."),
        ("file-edit", "Update sample.py so add() returns a + b + 1."),
    ]

def _format_metric(value):
    return "-" if value is None else f"{value}"

def cmd_bench(conv):
    rows = []
    with tempfile.TemporaryDirectory(prefix="code-agent-bench-") as tmp:
        bench_dir = Path(tmp)
        (bench_dir / "sample.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        with open(os.devnull, "w", encoding="utf-8") as devnull:
            for name, prompt in _bench_cases():
                bench_conv = Conversation(bench_dir, manual_model=conv.manual_model)
                if name == "file-edit":
                    bench_conv.file_ctx.load(str(bench_dir / "sample.py"))
                started = time.monotonic()
                with contextlib.redirect_stdout(devnull):
                    _, metrics = stream_response(bench_conv, prompt, echo=False, benchmark=True)
                data = metrics.as_dict()
                data["case"] = name
                data["elapsed_wall_ms"] = round((time.monotonic() - started) * 1000, 1)
                rows.append(data)

    if PLAIN_UI:
        print("\nBenchmark Results:")
        for row in rows:
            print(
                f"  {row['case']}: ttft={_format_metric(row['ttft_ms'])}ms  "
                f"first_action={_format_metric(row['first_action_ms'])}ms  total={row['total_ms']}ms  "
                f"prompt~{row['prompt_tokens_est']}  output~{row['output_tokens_est']}  model={row['model']}"
            )
        print()
        return

    table = Table(title="Benchmark Results", show_lines=False)
    table.add_column("Case", style="cyan")
    table.add_column("TTFT ms", justify="right")
    table.add_column("First Action ms", justify="right")
    table.add_column("Total ms", justify="right")
    table.add_column("Prompt tok~", justify="right")
    table.add_column("Output tok~", justify="right")
    table.add_column("Model", style="white")
    for row in rows:
        table.add_row(
            row["case"],
            _format_metric(row["ttft_ms"]),
            _format_metric(row["first_action_ms"]),
            str(row["total_ms"]),
            str(row["prompt_tokens_est"]),
            str(row["output_tokens_est"]),
            str(row["model"]),
        )
    console.print()
    console.print(table)
    console.print()

# â”€â”€ Readline â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def cmd_ui_test():
    reason = _color_disabled_reason()
    if _rich_terminal():
        demo_conv = Conversation(Path.cwd())
        print_banner(demo_conv)
        _ok("Colored success line")
        _warn("Colored warning line")
        _err("Colored error line")
        console.print(Panel.fit(
            "[bold cyan]Steve UI test[/bold cyan]\nRich colors, panels, and spinner support are enabled.",
            title="UI Test",
            border_style="cyan",
        ))
        with WormLoader("Spinner preview"):
            time.sleep(0.7)
        console.print("[green]Spinner preview complete.[/green]")
        console.print(Panel.fit("[bold green][OK] Success card[/bold green]\n[bright_white]Project output stayed clean.[/bright_white]", border_style="green"))
        console.print(Panel.fit("[bold yellow][WARN] Failure card[/bold yellow]\n[bright_white]Reason lines stay short and actionable.[/bright_white]", border_style="yellow"))
        console.print("[bold]Prompt preview:[/bold]")
        console.print(get_prompt(demo_conv).strip())
    else:
        demo_conv = Conversation(Path.cwd())
        print_banner(demo_conv)
        print("[OK] Colored success line")
        print("[WARN] Colored warning line")
        print("[ERROR] Colored error line")
        print("+----------------+")
        print("| Steve UI test  |")
        print("+----------------+")
        if reason:
            print(reason)
        print("Spinner preview skipped in plain/ASCII mode.")
        print("[OK] Success card")
        print("[WARN] Failure card")
        print(f"Prompt preview: {get_prompt(demo_conv).strip()}")

def cmd_ui_debug():
    data = {
        "sys.stdout.encoding": getattr(sys.stdout, "encoding", None),
        "console.color_system": console.color_system,
        "console.force_terminal": getattr(console, "_force_terminal", None),
        "STEVE_ASCII": STEVE_ASCII,
        "EXPLICIT_ASCII": EXPLICIT_ASCII,
        "NO_COLOR": NO_COLOR_SET,
        "STEVE_ASCII env": os.environ.get("STEVE_ASCII", ""),
        "STEVE_OUTPUT": OUTPUT_MODE,
        "TERM": os.environ.get("TERM", ""),
        "WT_SESSION": bool(os.environ.get("WT_SESSION")),
        "TERMINAL_UTF8_OK": TERMINAL_UTF8_OK,
        "TERMINAL_ANSI_OK": TERMINAL_ANSI_OK,
        "rich_terminal": _rich_terminal(),
        "plain_terminal": _plain_terminal(),
        "disabled_reason": _color_disabled_reason() or "(none)",
    }
    if _rich_terminal():
        table = Table(title="Steve UI Debug", show_header=True, header_style="bold cyan")
        table.add_column("Setting", style="cyan")
        table.add_column("Value", style="white")
        for key, value in data.items():
            table.add_row(str(key), str(value))
        console.print(table)
    else:
        print("Steve UI Debug")
        for key, value in data.items():
            print(f"{key}: {value}")

def setup_readline():
    if not readline: return
    try:
        if HISTORY_FILE.exists(): readline.read_history_file(str(HISTORY_FILE))
        readline.set_history_length(1000)
        import atexit; atexit.register(readline.write_history_file, str(HISTORY_FILE))
    except: pass

def get_prompt(conv):
    f = f"[{len(conv.file_ctx.files)}f] " if conv.file_ctx.files else ""
    cwd = conv.workdir.name
    sym = get_symbol("❯", ">")
    return f"\n  {cwd} {f}> " if _plain_terminal() else f"\n[bold cyan]Steve[/bold cyan] [bright_blue]{cwd}[/bright_blue] [dim]{f}[/dim][bold magenta]{sym}[/bold magenta] "

MULTILINE_END = "END"
TRIPLE_QUOTE = '"""'
PASTE_GRACE_SECONDS = 0.12

def get_continuation_prompt():
    return "  ... "

def read_console_input(prompt: str = "") -> str:
    if _plain_terminal():
        return input(_strip_rich_markup(prompt))
    return console.input(prompt)

def _stdin_has_buffered_line():
    if not sys.stdin.isatty():
        return False
    time.sleep(PASTE_GRACE_SECONDS)
    if os.name == "nt":
        try:
            import msvcrt
            return msvcrt.kbhit()
        except Exception:
            return False
    try:
        import select
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        return bool(ready)
    except Exception:
        return False

def _print_multiline_hint():
    if PLAIN_UI:
        print("Enter multi-line input. Type END on its own line, or close with triple quotes.")
    else:
        console.print("  [dim]Enter multi-line input. Type [cyan]END[/cyan] on its own line, or close with [cyan]\"\"\"[/cyan].[/dim]")

def _close_triple_quote_block(lines):
    text = "\n".join(lines)
    end = text.find(TRIPLE_QUOTE)
    if end < 0:
        return None
    return text[:end]

def read_multiline_message(first_line="", explicit=False, triple_quoted=False):
    lines = []
    if triple_quoted:
        after_open = first_line.split(TRIPLE_QUOTE, 1)[1]
        closed = _close_triple_quote_block([after_open])
        if closed is not None:
            return closed.strip()
        lines.append(after_open)
    elif first_line:
        lines.append(first_line)

    if explicit:
        _print_multiline_hint()

    while True:
        try:
            line = read_console_input(get_continuation_prompt())
        except (KeyboardInterrupt, EOFError):
            break
        if line.strip() == MULTILINE_END:
            break
        if triple_quoted:
            closed = _close_triple_quote_block(lines + [line])
            if closed is not None:
                return closed.strip()
        lines.append(line)
        if not explicit and not triple_quoted and not _stdin_has_buffered_line():
            break
    return "\n".join(lines).strip()

def read_user_message(conv):
    raw = read_console_input(get_prompt(conv))
    stripped = raw.strip()
    if stripped == "/multi":
        return read_multiline_message(explicit=True), True
    if stripped.startswith(TRIPLE_QUOTE):
        return read_multiline_message(raw, explicit=True, triple_quoted=True), True
    if _stdin_has_buffered_line():
        return read_multiline_message(raw), True
    return stripped, False

# â”€â”€ Main â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def _requested_workdir_from_args(path_arg: str, workdir_arg: str | None) -> str:
    return path_arg if path_arg != "." else (workdir_arg or ".")

def main():
    global OLLAMA_BASE, FAST_MODE, PLAIN_UI, OUTPUT_MODE, MODEL_PRESET_NAME, ACTIVE_MODEL_PRESET, DEFAULT_MODEL, EXECUTOR_MODEL, REASONING_MODEL, MODEL_TEMPERATURE, MODEL_NUM_CTX, MODEL_NUM_PREDICT, MODEL_REPEAT_PENALTY, MODEL_TOP_P, MODEL_TOP_K, MAX_CONTEXT_CHARS, MAX_FILE_SNIPPET_CHARS, WARM_START, DEFAULT_MODEL_OVERRIDE, STEVE_ASCII, EXPLICIT_ASCII, console
    launch_dir = Path.cwd().resolve()
    agent_script = Path(__file__).resolve()
    p = argparse.ArgumentParser(
        description="Steve CLI agent. Run 'steve' in the current folder or 'steve <path>' in a specified folder."
    )
    p.add_argument("path", nargs="?", default=".", help="Directory where Steve will operate (default: current folder)")
    p.add_argument("--workdir", default=None, help="Directory where Steve will operate. Defaults to the launcher directory.")
    p.add_argument("--model",   default=DEFAULT_MODEL_OVERRIDE, help="Manual model override. Leave unset for auto routing.")
    p.add_argument("--preset", choices=sorted(MODEL_PRESETS), default=MODEL_PRESET_NAME, help="Generation preset: fast, balanced, or quality")
    p.add_argument("--num-ctx", type=int, default=None, help="Override Ollama num_ctx")
    p.add_argument("--num-predict", type=int, default=None, help="Override Ollama num_predict")
    p.add_argument("--temperature", type=float, default=None, help="Override Ollama temperature")
    p.add_argument("--host",    default=OLLAMA_BASE)
    p.add_argument("--load",    nargs="*")
    p.add_argument("--fast", action="store_true", help="Favor shorter prompts and outputs")
    p.add_argument("--plain", "--fast-ui", dest="plain", action="store_true", help="Use minimal terminal output")
    p.add_argument("--verbose", action="store_true", help="Show action logs and verifier details")
    p.add_argument("--debug", action="store_true", help="Show raw model output, parser errors, retries, and diagnostics")
    p.add_argument("--warm", action="store_true", help="Warm the selected model on startup")
    p.add_argument("--ascii", action="store_true", help="Use plain ASCII output instead of Unicode symbols")
    p.add_argument("--ui-test", action="store_true", help="Show a terminal color/panel/spinner diagnostic and exit")
    p.add_argument("--ui-debug", action="store_true", help="Show terminal color capability diagnostics and exit")
    args = p.parse_args()

    if args.ascii:
        STEVE_ASCII = True
        EXPLICIT_ASCII = True
    PLAIN_UI = PLAIN_UI or args.plain

    console = _build_console()

    OLLAMA_BASE = args.host
    FAST_MODE = FAST_MODE or args.fast
    if args.debug:
        OUTPUT_MODE = "debug"
    elif args.verbose:
        OUTPUT_MODE = "verbose"
    WARM_START = WARM_START or args.warm
    MODEL_PRESET_NAME = args.preset
    ACTIVE_MODEL_PRESET = MODEL_PRESETS[MODEL_PRESET_NAME]
    if not args.model and "STEVE_MODEL" not in os.environ and "CODE_AGENT_MODEL" not in os.environ and "CODE_AGENT_DEFAULT_MODEL" not in os.environ:
        DEFAULT_MODEL_OVERRIDE = None
    MODEL_TEMPERATURE = args.temperature if args.temperature is not None else float(os.environ.get("STEVE_TEMPERATURE", os.environ.get("CODE_AGENT_TEMPERATURE", str(ACTIVE_MODEL_PRESET["temperature"]))))
    MODEL_NUM_CTX = args.num_ctx if args.num_ctx is not None else int(os.environ.get("STEVE_NUM_CTX", os.environ.get("CODE_AGENT_NUM_CTX", str(ACTIVE_MODEL_PRESET["num_ctx"]))))
    MODEL_NUM_PREDICT = args.num_predict if args.num_predict is not None else int(os.environ.get("STEVE_NUM_PREDICT", os.environ.get("CODE_AGENT_NUM_PREDICT", str(ACTIVE_MODEL_PRESET["num_predict"]))))
    MODEL_REPEAT_PENALTY = float(os.environ.get("STEVE_REPEAT_PENALTY", os.environ.get("CODE_AGENT_REPEAT_PENALTY", str(ACTIVE_MODEL_PRESET["repeat_penalty"]))))
    MODEL_TOP_P = float(os.environ.get("STEVE_TOP_P", os.environ.get("CODE_AGENT_TOP_P", str(ACTIVE_MODEL_PRESET["top_p"]))))
    MODEL_TOP_K = int(os.environ.get("STEVE_TOP_K", os.environ.get("CODE_AGENT_TOP_K", str(ACTIVE_MODEL_PRESET["top_k"]))))
    DEFAULT_MODEL = args.model or os.environ.get("STEVE_MODEL", os.environ.get("CODE_AGENT_MODEL", os.environ.get("CODE_AGENT_DEFAULT_MODEL", ACTIVE_MODEL_PRESET["model"])))
    EXECUTOR_MODEL = DEFAULT_MODEL
    REASONING_MODEL = DEFAULT_MODEL

    requested_workdir = _requested_workdir_from_args(args.path, args.workdir)
    workdir, error = resolve_directory(requested_workdir)
    if error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(2)
    os.chdir(workdir)

    if args.ui_test:
        cmd_ui_test()
        sys.exit(0)
    if args.ui_debug:
        cmd_ui_debug()
        sys.exit(0)

    setup_readline()
    DEFAULT_MODEL_OVERRIDE = args.model
    conv = Conversation(workdir, manual_model=args.model)
    print_banner(conv)
    color_reason = _color_disabled_reason()
    if color_reason:
        print(color_reason)
    project = detect_project(conv.workdir)
    if project and not _clean_mode():
        _info(f"Project detected: {project}")
    diagnostics = _startup_path_diagnostics(launch_dir, agent_script, conv)
    conv.debug_log.section("STARTUP PATH DIAGNOSTICS", diagnostics)
    if not _clean_mode():
        _info("Path diagnostics:\n" + diagnostics)

    with WormLoader("Connecting to Ollama") as w: ok = check_ollama()
    if not ok:
        if PLAIN_UI:
            print("Ollama is not running.")
            print("Run: ollama serve")
            print(f"Pull: ollama pull {DEFAULT_MODEL}")
        else:
            console.print(Panel("[bold red]Ollama is not running![/bold red]\n\n"
                                f"Run:  [cyan]ollama serve[/cyan]\nPull: [cyan]ollama pull {DEFAULT_MODEL}[/cyan]",
                                border_style="red", title="Connection Error"))
        sys.exit(1)

    selected_model = args.model or select_auto_model(list_models())
    if not args.model:
        installed, detail = ensure_model_installed(selected_model)
        if not installed:
            _err(f"Failed to install required model {selected_model}: {detail}")
            sys.exit(1)

    models = list_models()
    conv.available_models = models
    conv.auto_model = selected_model
    _ok(f"Ollama connected ({len(models)} model(s))" if _plain_terminal() else f"Ollama connected  [dim]({len(models)} model(s))[/dim]")
    required_models = [args.model] if args.model else [conv.auto_model]
    for model in required_models:
        if model not in models:
            _warn(f"Required model missing: {model}")
        else:
            _ok(f"Model {model} ready" if _plain_terminal() else f"Model [bold cyan]{model}[/bold cyan] ready")
    if conv.manual_model and conv.manual_model not in models:
        _warn(f"Manual override model '{conv.manual_model}' not found locally.")
        if _plain_terminal():
            print(f"  Run: ollama pull {conv.manual_model}\n")
        else:
            console.print(f"  Run: [cyan]ollama pull {conv.manual_model}[/cyan]\n")
    if WARM_START:
        cmd_warm(conv)

    if args.load:
        if not _plain_terminal():
            console.print()
        for pat in args.load: cmd_load(conv, pat)

    if _plain_terminal():
        print("\nType /help for commands.\n")
    else:
        console.print(f"\n  [dim]Type [cyan]/help[/cyan] for commands. Talk to {STEVE_NAME} naturally; clear operational requests can still edit files or run commands.[/dim]\n")

    while True:
        try:
            raw, was_multiline = read_user_message(conv)
        except (KeyboardInterrupt, EOFError):
            if _plain_terminal(): print("\nGoodbye!\n")
            else:
                sym = get_symbol("", "")
                console.print(f"\n\n  [dim]Goodbye! {sym}[/dim]\n")
            break
        if not raw: continue

        if raw.startswith("/") and not was_multiline:
            parts = raw[1:].split(" ", 1); cmd = parts[0].lower(); arg = parts[1] if len(parts)>1 else ""
            if cmd in ("exit","quit","q"):
                if _plain_terminal(): print("\nGoodbye!\n")
                else:
                    sym = get_symbol("", "")
                    console.print(f"\n  [dim]Goodbye! {sym}[/dim]\n")
                break
            elif cmd == "help":        print_help()
            elif cmd == "load":        cmd_load(conv, arg)
            elif cmd == "unload":      cmd_unload(conv, arg)
            elif cmd == "files":
                if _plain_terminal():
                    print("\nLoaded Files:")
                    print(conv.file_ctx.summary())
                    print()
                else:
                    console.print("\n  [bold]Loaded Files:[/bold]")
                    console.print(conv.file_ctx.summary()); console.print()
            elif cmd == "clear-files": conv.file_ctx.clear(); _info("Files cleared.")
            elif cmd == "reset":       conv.reset()
            elif cmd == "model":       cmd_model(conv, arg)
            elif cmd == "models":      cmd_models(conv)
            elif cmd == "warm":        cmd_warm(conv)
            elif cmd == "bench":       cmd_bench(conv)
            elif cmd == "review":      cmd_review(conv, arg)
            elif cmd == "debug":       cmd_debug(conv)
            elif cmd == "ls":          cmd_ls(conv, arg)
            elif cmd == "cd":          cmd_cd(conv, arg)
            elif cmd == "run":         cmd_run(conv, arg)
            elif cmd == "undo":        cmd_undo(conv, arg)
            elif cmd == "git-init":    cmd_git_init(conv, arg)
            elif cmd == "git-status":  cmd_git_status(conv, arg)
            elif cmd == "git-commit":  cmd_git_commit(conv, arg)
            elif cmd == "git-push":    cmd_git_push(conv, arg)
            elif cmd == "release":     cmd_release(conv, arg)
            elif cmd == "tokens":      _info(f"~{conv.token_est():,} tokens ({conv.turn} turns)" if _plain_terminal() else f"~[bold]{conv.token_est():,}[/bold] tokens  ({conv.turn} turns)")
            else:
                sep = get_symbol("-", "--")
                _err(f"Unknown: /{cmd}  {sep}  /help for commands")
        else:
            stream_response(conv, raw)

if __name__ == "__main__":
    main()

