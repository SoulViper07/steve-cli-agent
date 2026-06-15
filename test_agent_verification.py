import shutil
import contextlib
import io
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import agent
from agent import (
    Conversation,
    ExecutionPlan,
    FileContext,
    FilesystemExecutor,
    TaskState,
    TurnMetrics,
    RequestRoute,
    _run_task_loop,
    _verify_backend_project,
    _verify_web_project,
)


ROUTE = RequestRoute(
    intent="action_project",
    actionable=True,
    requires_inspection=True,
    requires_plan=True,
    requires_verification=True,
    short_path=False,
    reason="test",
)


def write_project(root: Path, html: str, css: str | None, js: str | None) -> None:
    (root / "index.html").write_text(html, encoding="utf-8")
    if css is not None:
        (root / "styles.css").write_text(css, encoding="utf-8")
    if js is not None:
        (root / "script.js").write_text(js, encoding="utf-8")


def state(request: str) -> TaskState:
    return TaskState(original_request=request, route=ROUTE)


def complete_html(include_script: bool = True) -> str:
    script = '    <script src="script.js"></script>' if include_script else ""
    return "\n".join([
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '    <meta charset="UTF-8">',
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">',
        "    <title>Task Studio</title>",
        '    <link rel="stylesheet" href="styles.css">',
        "</head>",
        "<body>",
        "    <header class=\"app-header\">",
        "        <h1>Task Studio</h1>",
        "        <p>Plan, search, filter, and maintain saved tasks.</p>",
        "    </header>",
        "    <main>",
        "        <section class=\"composer card\">",
        "            <form id=\"task-form\">",
        "                <input id=\"task-title\" placeholder=\"Task title\">",
        "                <textarea id=\"task-notes\" placeholder=\"Notes\"></textarea>",
        "                <button id=\"save-task\" type=\"submit\">Add task</button>",
        "            </form>",
        "        </section>",
        "        <section class=\"toolbar\">",
        "            <input id=\"search-input\" placeholder=\"Search tasks\">",
        "            <button data-filter=\"all\">All</button>",
        "            <button data-filter=\"active\">Active</button>",
        "            <button data-filter=\"completed\">Completed</button>",
        "        </section>",
        "        <section class=\"task-board\">",
        "            <ul id=\"task-list\" class=\"task-list\"></ul>",
        "            <p id=\"empty-state\" class=\"empty\">No tasks yet.</p>",
        "        </section>",
        "    </main>",
        script,
        "</body>",
        "</html>",
    ])


def complete_css() -> str:
    rules = [
        "body { margin: 0; font-family: Arial, sans-serif; background: #f7f8fb; color: #20232a; }",
        ".app-header { padding: 24px; background: #243447; color: white; }",
        "main { width: min(960px, calc(100% - 32px)); margin: 24px auto; display: grid; gap: 18px; }",
        ".card { background: white; border: 1px solid #d8dce5; border-radius: 8px; box-shadow: 0 8px 18px rgba(0,0,0,.08); }",
        ".composer { padding: 18px; }",
        "form { display: grid; gap: 12px; }",
        "input, textarea { width: 100%; box-sizing: border-box; padding: 12px; border: 1px solid #b8bfcc; border-radius: 6px; font: inherit; }",
        "button { border: 0; border-radius: 6px; padding: 10px 14px; background: #1967d2; color: white; cursor: pointer; transition: background .2s ease, transform .2s ease; }",
        "button:hover { background: #174ea6; transform: translateY(-1px); }",
        ".toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }",
        ".toolbar input { flex: 1 1 220px; }",
        ".task-board { display: grid; gap: 12px; }",
        ".task-list { list-style: none; padding: 0; margin: 0; display: grid; gap: 10px; }",
        ".task-item { display: grid; grid-template-columns: 1fr auto; gap: 12px; padding: 14px; background: white; border: 1px solid #d8dce5; border-radius: 8px; }",
        ".task-actions { display: flex; gap: 8px; }",
        ".empty { padding: 18px; text-align: center; color: #657085; }",
        "@media (max-width: 640px) { main { width: min(100% - 20px, 960px); } .task-item { grid-template-columns: 1fr; } }",
    ]
    return "\n".join(rules + [f".utility-{i} {{ margin: {i % 6}px; padding: {i % 5}px; }}" for i in range(70)])


def complete_js(include_storage: bool = True) -> str:
    storage_load = "JSON.parse(localStorage.getItem('tasks') || '[]')" if include_storage else "[]"
    storage_save = "localStorage.setItem('tasks', JSON.stringify(tasks));" if include_storage else "void tasks;"
    base = [
        "const form = document.querySelector('#task-form');",
        "const titleInput = document.querySelector('#task-title');",
        "const notesInput = document.querySelector('#task-notes');",
        "const searchInput = document.querySelector('#search-input');",
        "const list = document.querySelector('#task-list');",
        "const empty = document.querySelector('#empty-state');",
        f"let tasks = {storage_load};",
        "let currentFilter = 'all';",
        "let editingId = null;",
        "function saveTasks() {",
        f"    {storage_save}",
        "}",
        "function visibleTasks() {",
        "    const term = searchInput.value.trim().toLowerCase();",
        "    return tasks.filter(task => {",
        "        const statusMatch = currentFilter === 'all' || (currentFilter === 'completed') === task.completed;",
        "        const searchMatch = task.title.toLowerCase().includes(term) || task.notes.toLowerCase().includes(term);",
        "        return statusMatch && searchMatch;",
        "    });",
        "}",
        "function renderTasks() {",
        "    list.innerHTML = '';",
        "    const items = visibleTasks();",
        "    empty.hidden = items.length > 0;",
        "    items.forEach(task => {",
        "        const li = document.createElement('li');",
        "        li.className = 'task-item';",
        "        li.dataset.id = task.id;",
        "        li.innerHTML = `<div><strong>${task.title}</strong><p>${task.notes}</p></div><div class=\"task-actions\"><button data-action=\"edit\">Edit</button><button data-action=\"delete\">Delete</button></div>`;",
        "        list.appendChild(li);",
        "    });",
        "}",
        "function addTask(title, notes) {",
        "    tasks.push({ id: crypto.randomUUID(), title, notes, completed: false });",
        "    saveTasks();",
        "    renderTasks();",
        "}",
        "function updateTask(id, title, notes) {",
        "    tasks = tasks.map(task => task.id === id ? { ...task, title, notes } : task);",
        "    saveTasks();",
        "    renderTasks();",
        "}",
        "function deleteTask(id) {",
        "    tasks = tasks.filter(task => task.id !== id);",
        "    saveTasks();",
        "    renderTasks();",
        "}",
        "form.addEventListener('submit', event => {",
        "    event.preventDefault();",
        "    if (editingId) { updateTask(editingId, titleInput.value, notesInput.value); editingId = null; }",
        "    else { addTask(titleInput.value, notesInput.value); }",
        "    form.reset();",
        "});",
        "list.addEventListener('click', event => {",
        "    const button = event.target.closest('button');",
        "    if (!button) return;",
        "    const id = event.target.closest('.task-item').dataset.id;",
        "    const task = tasks.find(item => item.id === id);",
        "    if (button.dataset.action === 'delete') deleteTask(id);",
        "    if (button.dataset.action === 'edit' && task) { editingId = id; titleInput.value = task.title; notesInput.value = task.notes; }",
        "});",
        "document.querySelectorAll('[data-filter]').forEach(button => {",
        "    button.addEventListener('click', () => { currentFilter = button.dataset.filter; renderTasks(); });",
        "});",
        "searchInput.addEventListener('input', renderTasks);",
        "renderTasks();",
    ]
    return "\n".join(base + [f"function helper{i}() {{ return tasks.length + {i}; }}" for i in range(25)])


def kanban_js() -> str:
    return complete_js() + "\n" + "\n".join([
        "let draggedCardId = null;",
        "document.querySelectorAll('.task-item').forEach(card => {",
        "    card.draggable = true;",
        "    card.addEventListener('dragstart', event => {",
        "        draggedCardId = card.dataset.id;",
        "        event.dataTransfer.setData('text/plain', draggedCardId);",
        "    });",
        "});",
        "document.querySelectorAll('.kanban-column').forEach(column => {",
        "    column.addEventListener('dragover', event => event.preventDefault());",
        "    column.addEventListener('drop', event => {",
        "        event.preventDefault();",
        "        const id = event.dataTransfer.getData('text/plain') || draggedCardId;",
        "        tasks = tasks.map(task => task.id === id ? { ...task, status: column.dataset.status } : task);",
        "        saveTasks();",
        "        renderTasks();",
        "    });",
        "});",
    ])


class WebProjectVerificationTests(unittest.TestCase):
    def verify(self, request: str, html: str, css: str | None, js: str | None):
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"case_{uuid.uuid4().hex}"
        root.mkdir()
        try:
            write_project(root, html, css, js)
            return _verify_web_project(state(request), Conversation(root))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_css_one_line_fails(self):
        result = self.verify("Create a complete task tracker web app", complete_html(), "body{}", complete_js())
        self.assertFalse(result.ok)
        self.assertIn("styles.css", result.details)

    def test_missing_script_link_fails(self):
        result = self.verify("Create a complete task tracker web app", complete_html(include_script=False), complete_css(), complete_js())
        self.assertFalse(result.ok)
        self.assertIn("does not link script.js", result.details)

    def test_missing_localstorage_when_requested_fails(self):
        result = self.verify("Create a complete task tracker web app with persistence", complete_html(), complete_css(), complete_js(include_storage=False))
        self.assertFalse(result.ok)
        self.assertIn("localStorage", result.details)

    def test_complete_project_passes(self):
        result = self.verify("Create a complete task tracker web app with add, edit, delete, filter, search, and persistence", complete_html(), complete_css(), complete_js())
        self.assertTrue(result.ok, result.details)

    def test_kanban_project_verifies_inside_project_folder(self):
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"case_{uuid.uuid4().hex}"
        project = root / "kanban-board"
        project.mkdir(parents=True)
        try:
            write_project(project, complete_html(), complete_css(), kanban_js())
            conv = Conversation(root)
            conv.last_plan = ExecutionPlan(
                request="Create kanban-board/ as a kanban web app with persistence and drag and drop",
                relevant_files=[],
                change_summary=[],
                risks=[],
                verify_steps=[],
                project_root=project.as_posix(),
            )
            result = _verify_web_project(state("Create kanban-board/ as a kanban web app with persistence and drag and drop"), conv)
            self.assertTrue(result.ok, result.details)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class ActionParserAndLoopTests(unittest.TestCase):
    def make_workspace(self) -> Path:
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"case_{uuid.uuid4().hex}"
        root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return root

    def test_bad_tag_with_empty_path_is_rejected(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        result = executor.execute_tag('<replace_file path="">content</replace_file>')[0]
        self.assertFalse(result["ok"])
        self.assertEqual(result["type"], "invalid")
        self.assertIn("empty path", result["msg"])

    def test_replace_file_omitted_history_content_is_rejected(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        result = executor.execute_tag('<replace_file path="index.html">[content omitted from history]</replace_file>')[0]
        self.assertFalse(result["ok"])
        self.assertFalse((root / "index.html").exists())
        self.assertIn("omitted", result["msg"])

    def test_task_complete_is_ignored_when_verifier_fails(self):
        root = self.make_workspace()
        conv = Conversation(root)

        def fake_turn(*args, **kwargs):
            return "<final_summary>Done</final_summary>\nTASK_COMPLETE: true", TurnMetrics(), []

        with patch("agent.MAX_AGENT_STEPS", 1), patch("agent._project_seed_template_response", return_value=""), patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task incomplete", summary)
        self.assertNotIn("Task completed", summary)

    def test_kanban_project_rejects_parent_writes_and_allows_project_writes(self):
        root = self.make_workspace()
        project = root / "kanban-board"
        plan = ExecutionPlan(
            request="Create kanban-board/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        executor = FilesystemExecutor(root, FileContext(root))
        executor.begin_turn(ROUTE, plan)

        made_folder = executor.execute_tag('<create_folder path="kanban-board" />')[0]
        self.assertTrue(made_folder["ok"], made_folder["msg"])

        wrong = executor.execute_tag(f'<replace_file path="index.html">{complete_html()}</replace_file>')[0]
        self.assertFalse(wrong["ok"])
        self.assertFalse((root / "index.html").exists())
        self.assertIn("outside target project folder", wrong["msg"])

        right = executor.execute_tag(f'<replace_file path="kanban-board/index.html">{complete_html()}</replace_file>')[0]
        self.assertTrue(right["ok"], right["msg"])
        self.assertTrue((project / "index.html").exists())

    def test_partial_html_file_is_rejected(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        result = executor.execute_tag('<replace_file path="index.html"><!doctype html><html><body><main></replace_file>')[0]
        self.assertFalse(result["ok"])
        self.assertFalse((root / "index.html").exists())
        self.assertIn("</html>", result["msg"])

    def test_css_ending_mid_rule_is_rejected(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        result = executor.execute_tag('<replace_file path="styles.css">body { display: flex;</replace_file>')[0]
        self.assertFalse(result["ok"])
        self.assertFalse((root / "styles.css").exists())
        self.assertIn("CSS", result["msg"])

    def test_js_ending_mid_function_is_rejected(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        result = executor.execute_tag('<replace_file path="script.js">function boot() { const app = document.querySelector("#app");</replace_file>')[0]
        self.assertFalse(result["ok"])
        self.assertFalse((root / "script.js").exists())
        self.assertIn("JavaScript", result["msg"])

    def test_project_generation_continues_until_three_files_verify(self):
        root = self.make_workspace()
        project = root / "kanban-board"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create kanban-board/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        responses = [
            '<create_folder path="kanban-board" />'
            f'<replace_file path="kanban-board/index.html">{complete_html()}</replace_file>',
            f'<replace_file path="kanban-board/styles.css">{complete_css()}</replace_file>',
            f'<replace_file path="kanban-board/script.js">{kanban_js()}</replace_file>',
        ]
        calls = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            idx = len(calls)
            calls.append(current_prompt)
            response = responses[idx] if idx < len(responses) else "<final_summary>Done</final_summary>"
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create kanban-board/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task completed", summary)
        self.assertGreaterEqual(len(calls), 3)
        self.assertTrue((project / "index.html").exists())
        self.assertTrue((project / "styles.css").exists())
        self.assertTrue((project / "script.js").exists())

    def test_action_mode_lock_forces_project_route_until_complete(self):
        root = self.make_workspace()
        project = root / "locked-app"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create locked-app/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        simple_route = RequestRoute(
            intent="action_simple",
            actionable=True,
            requires_inspection=False,
            requires_plan=False,
            requires_verification=True,
            short_path=True,
            reason="test-simple",
        )
        responses = [
            '<create_folder path="locked-app" />'
            f'<replace_file path="locked-app/index.html">{complete_html()}</replace_file>',
            f'<replace_file path="locked-app/styles.css">{complete_css()}</replace_file>',
            f'<replace_file path="locked-app/script.js">{complete_js()}</replace_file>',
        ]
        seen_routes = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            seen_routes.append(route_arg.intent)
            response = responses[len(seen_routes) - 1]
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                simple_route,
                "Create locked-app/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task completed", summary)
        self.assertTrue(seen_routes)
        self.assertEqual(set(seen_routes), {"action_project"})
        self.assertFalse(conv.action_mode_active)

    def test_project_explanation_output_retries_with_action_mode_prompt(self):
        root = self.make_workspace()
        project = root / "retry-app"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create retry-app/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        prompts = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            if len(prompts) == 1:
                return "I will create the files now.", TurnMetrics(), []
            response = (
                '<create_folder path="retry-app" />'
                f'<replace_file path="retry-app/index.html">{complete_html()}</replace_file>'
                f'<replace_file path="retry-app/styles.css">{complete_css()}</replace_file>'
                f'<replace_file path="retry-app/script.js">{complete_js()}</replace_file>'
            )
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create retry-app/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task completed", summary)
        self.assertGreaterEqual(len(prompts), 2)
        self.assertIn("ACTION MODE ACTIVE. Output valid create_folder/create_file/replace_file tags only. No explanation.", prompts[1])
        self.assertTrue((project / "index.html").exists())

    def test_apology_without_actions_retries_with_strict_action_prompt(self):
        root = self.make_workspace()
        project = root / "weather-mood-dashboard"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create weather-mood-dashboard/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
            required_files=["index.html", "styles.css", "script.js"],
        )
        prompts = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            if len(prompts) == 1:
                return "I apologize for the confusion earlier. I will proceed with creating the files.", TurnMetrics(), []
            response = (
                '<create_folder path="weather-mood-dashboard" />'
                f'<replace_file path="weather-mood-dashboard/index.html">{complete_html()}</replace_file>'
                f'<replace_file path="weather-mood-dashboard/styles.css">{complete_css()}</replace_file>'
                f'<replace_file path="weather-mood-dashboard/script.js">{complete_js()}</replace_file>'
            )
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create weather-mood-dashboard/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task completed", summary)
        self.assertIn("ACTION MODE ACTIVE. Output valid create_folder/create_file/replace_file tags only. No explanation.", prompts[1])
        self.assertIn("Missing:\n- weather-mood-dashboard/index.html", prompts[1])
        self.assertIn("Create or replace these files now with complete content.", prompts[1])

    def test_repeated_apology_no_action_fails_safely(self):
        root = self.make_workspace()
        conv = Conversation(root)
        calls = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            calls.append(current_prompt)
            return "I apologize. Let me proceed with creating the files.", TurnMetrics(), []

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create apology-app/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertEqual(summary.splitlines()[0], "Task failed: model did not produce valid action tags.")
        self.assertEqual(len(calls), 3)
        self.assertFalse(conv.action_mode_active)

    def test_empty_folder_create_web_app_creates_files(self):
        root = self.make_workspace()
        project = root / "empty-start"
        conv = Conversation(root)
        calls = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            calls.append(current_prompt)
            response = (
                '<create_folder path="empty-start" />'
                f'<replace_file path="empty-start/index.html">{complete_html()}</replace_file>'
                f'<replace_file path="empty-start/styles.css">{complete_css()}</replace_file>'
                f'<replace_file path="empty-start/script.js">{complete_js()}</replace_file>'
            )
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = agent.stream_response(
                conv,
                "Create empty-start/ as a complete web app with index.html, styles.css, and script.js",
                echo=False,
        )

        self.assertIn("Task completed", summary)
        self.assertEqual(len(calls), 0)
        self.assertTrue((project / "index.html").exists())
        self.assertTrue((project / "styles.css").exists())
        self.assertTrue((project / "script.js").exists())

    def test_project_summary_without_actions_cannot_fake_completion(self):
        root = self.make_workspace()
        project = root / "fake-complete"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create fake-complete/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            return "<final_summary>Task complete</final_summary>\nTASK_COMPLETE: true", TurnMetrics(), []

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn), \
             patch("agent._verify_web_project", side_effect=AssertionError("verifier should not run without executed actions")):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create fake-complete/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task failed: model did not produce valid action tags.", summary)
        self.assertFalse((project / "index.html").exists())
        self.assertFalse(conv.action_mode_active)

    def test_full_stack_project_rejects_conversation_then_creates_required_files(self):
        root = self.make_workspace()
        project = root / "clientflow-crm"
        conv = Conversation(root)
        prompts = []

        backend_app = """from flask import Flask, jsonify, request

app = Flask(__name__)

@app.get("/health")
def health():
    return jsonify({"ok": True})

@app.post("/customers")
def create_customer():
    payload = request.get_json(silent=True) or {}
    if not payload.get("name"):
        return jsonify({"error": "name is required"}), 400
    try:
        return jsonify({"id": 1, "name": payload["name"]}), 201
    except Exception:
        return jsonify({"error": "could not create customer"}), 500
"""

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            if len(prompts) == 1:
                return "I inspected the directory. I'll proceed with creating the project files. Let me know if you want changes.", TurnMetrics(), []
            response = (
                '<create_folder path="clientflow-crm" />'
                '<create_folder path="clientflow-crm/backend" />'
                '<create_folder path="clientflow-crm/frontend" />'
                f'<replace_file path="clientflow-crm/backend/app.py">{backend_app}</replace_file>'
                '<replace_file path="clientflow-crm/backend/requirements.txt">Flask>=3.0\n</replace_file>'
                '<replace_file path="clientflow-crm/backend/README.md"># ClientFlow CRM\n\nRun backend with python app.py and open ../frontend/index.html.\n</replace_file>'
                f'<replace_file path="clientflow-crm/frontend/index.html">{complete_html()}</replace_file>'
                f'<replace_file path="clientflow-crm/frontend/styles.css">{complete_css()}</replace_file>'
                f'<replace_file path="clientflow-crm/frontend/script.js">{complete_js()}</replace_file>'
            )
            results = conv_arg.executor.execute_all(response)
            return response, TurnMetrics(), results

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = agent.stream_response(
                conv,
                "Create full-stack project clientflow-crm with backend/app.py and frontend/index.html",
                echo=False,
            )

        self.assertIn("Task completed", summary)
        self.assertEqual(len(prompts), 0)
        self.assertTrue((project / "backend" / "app.py").exists())
        self.assertTrue((project / "backend" / "requirements.txt").exists())
        self.assertTrue((project / "backend" / "README.md").exists())
        self.assertTrue((project / "frontend" / "index.html").exists())
        self.assertFalse((project / "requirements.txt").exists())
        self.assertFalse((project / "README.md").exists())

    def test_fake_task_complete_retries_strict_and_reports_missing_files(self):
        root = self.make_workspace()
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create password-manager/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=(root / "password-manager").as_posix(),
            required_files=["index.html", "styles.css", "script.js"],
        )
        prompts = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            return (
                "TASK_COMPLETE\n\nSummary:\n- Created password-manager folder.\n"
                "- Created index.html, styles.css, and script.js."
            ), TurnMetrics(), []

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create password-manager/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertEqual(len(prompts), 3)
        self.assertIn("ACTION MODE ACTIVE. Output valid create_folder/create_file/replace_file tags only. No explanation.", prompts[1])
        self.assertIn("password-manager/index.html", summary)
        self.assertIn("Task failed: model did not produce valid action tags.", summary)

    def test_project_folder_missing_is_incomplete_even_with_summary(self):
        root = self.make_workspace()
        project = root / "missing-project"
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create missing-project/ web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
            required_files=["index.html", "styles.css", "script.js"],
        )

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            return "<final_summary>Task completed</final_summary>\nTASK_COMPLETE: true", TurnMetrics(), []

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(
                conv,
                ROUTE,
                "Create missing-project/ as a complete web app with index.html, styles.css, and script.js",
                "",
                echo=False,
            )

        self.assertIn("Task failed: model did not produce valid action tags.", summary)
        self.assertFalse(project.exists())

    def test_clean_summary_without_created_files_says_could_not_create(self):
        root = self.make_workspace()
        conv = Conversation(root)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            agent._print_clean_task_summary(conv, "Task failed: model did not produce valid action tags.", ok=False)
        self.assertIn("I could not create the project files.", buf.getvalue())

    def test_npm_start_blocked_without_package_start_script(self):
        root = self.make_workspace()
        project = root / "vanilla-app"
        project.mkdir()
        (project / "index.html").write_text("<!doctype html><html><body>hello</body></html>", encoding="utf-8")
        (project / "package.json").write_text('{"scripts":{"test":"echo ok"}}', encoding="utf-8")
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create vanilla-app web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        run_lines = agent._run_instructions(conv)
        self.assertNotIn("npm start", "\n".join(run_lines))
        self.assertIn("open vanilla-app/index.html", "\n".join(run_lines))

    def test_npm_start_allowed_with_package_start_script(self):
        root = self.make_workspace()
        project = root / "node-app"
        project.mkdir()
        (project / "package.json").write_text('{"scripts":{"start":"vite"}}', encoding="utf-8")
        conv = Conversation(root)
        conv.last_plan = ExecutionPlan(
            request="Create node-app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
        )
        self.assertEqual(agent._run_instructions(conv), ["cd node-app && npm start"])

    def test_partial_action_output_requests_internal_continuation(self):
        root = self.make_workspace()
        conv = Conversation(root)
        route = RequestRoute(
            "action_simple",
            actionable=True,
            requires_inspection=False,
            requires_plan=False,
            requires_verification=True,
            short_path=True,
        )
        first = '<replace_file path="script.js">const app = document.querySelector("#app");\nfunction boot() {'
        second = '\n    app?.classList.add("ready");\n}\nboot();\n</replace_file>'

        with patch("agent._stream_response_chunks", side_effect=[(first, []), (second, [])]):
            _, _, results = agent._run_model_turn(conv, route, "fix script.js bug", echo=False)

        self.assertTrue(any(result.get("ok") for result in results), results)
        self.assertTrue((root / "script.js").exists())

    def test_project_builder_creates_study_planner_without_action_tags(self):
        root = self.make_workspace()
        conv = Conversation(root)
        project = root / "study-planner"

        with patch("agent._run_model_turn", side_effect=AssertionError("project creation should not depend on action tags")):
            summary, _ = agent.stream_response(conv, "build a study planner web app", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((project / "index.html").is_file())
        self.assertTrue((project / "styles.css").is_file())
        self.assertTrue((project / "script.js").is_file())

    def test_project_builder_creates_budget_buddy_in_current_workdir(self):
        root = self.make_workspace()
        conv = Conversation(root)
        project = root / "budget-buddy"

        with patch("agent._run_model_turn", side_effect=AssertionError("project creation should be controller-owned")):
            summary, _ = agent.stream_response(conv, "build a budget buddy web app", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((project / "index.html").is_file())
        self.assertTrue((project / "styles.css").is_file())
        self.assertTrue((project / "script.js").is_file())
        self.assertIn(project.resolve().as_posix(), Path(conv.last_plan.project_root).resolve().as_posix())

    def test_project_builder_generates_back_to_back_projects_without_stale_content(self):
        root = self.make_workspace()
        conv = Conversation(root)

        with patch("agent._run_model_turn", side_effect=AssertionError("project creation should be controller-owned")):
            aurora_summary, _ = agent.stream_response(conv, "create aurora-access/ as a web app", echo=False)
            notes_summary, _ = agent.stream_response(conv, "create quick-notes/ as a web app", echo=False)

        aurora_html = (root / "aurora-access" / "index.html").read_text(encoding="utf-8")
        notes_html = (root / "quick-notes" / "index.html").read_text(encoding="utf-8")
        self.assertIn("controller-driven project creation", aurora_summary)
        self.assertIn("controller-driven project creation", notes_summary)
        self.assertIn("Aurora Access", aurora_html)
        self.assertIn("access request", aurora_html.lower())
        self.assertIn("Quick Notes", notes_html)
        self.assertIn("notes", notes_html.lower())
        self.assertNotIn("Aurora Access", notes_html)
        self.assertNotIn("ClientFlow", notes_html)
        self.assertNotIn("Budget Buddy", notes_html)

    def test_project_builder_isolates_taskflow_then_second_frontend(self):
        root = self.make_workspace()
        conv = Conversation(root)

        agent.stream_response(conv, "create taskflow-platform/ as a web app", echo=False)
        agent.stream_response(conv, "create launch-notes/ as a web app", echo=False)

        first = root / "taskflow-platform"
        second = root / "launch-notes"
        first_combined = "\n".join((first / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
        second_combined = "\n".join((second / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
        self.assertIn("Taskflow Platform", first_combined)
        self.assertIn("Launch Notes", second_combined)
        self.assertNotIn("Taskflow Platform", second_combined)
        self.assertNotIn("taskflowplatform", second_combined.lower())

    def test_project_builder_prevents_three_project_frontend_leakage(self):
        root = self.make_workspace()
        conv = Conversation(root)

        agent.stream_response(conv, "create cine-track/ as a web app", echo=False)
        agent.stream_response(conv, "create campus-event-hub/ as a web app", echo=False)
        agent.stream_response(conv, "create taskflow-platform/ as a web app", echo=False)

        cine = "\n".join((root / "cine-track" / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
        campus = "\n".join((root / "campus-event-hub" / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
        taskflow = "\n".join((root / "taskflow-platform" / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))

        self.assertIn("<title>Cine Track</title>", (root / "cine-track" / "index.html").read_text(encoding="utf-8"))
        self.assertIn("<title>Campus Event Hub</title>", (root / "campus-event-hub" / "index.html").read_text(encoding="utf-8"))
        self.assertIn("<title>Taskflow Platform</title>", (root / "taskflow-platform" / "index.html").read_text(encoding="utf-8"))
        self.assertIn("Cine Track", cine)
        self.assertIn("Campus Event Hub", campus)
        self.assertIn("Taskflow Platform", taskflow)
        self.assertNotIn("Cine Track", campus)
        self.assertNotIn("Cine Track", taskflow)
        self.assertNotIn("Campus Event Hub", taskflow)

    def test_requested_stale_content_sequence_travel_cine_focus(self):
        root = self.make_workspace()
        conv = Conversation(root)

        agent.stream_response(conv, "create travel-journal/ as a web app", echo=False)
        agent.stream_response(conv, "create cine-track/ as a web app", echo=False)
        agent.stream_response(conv, "create focus-flow/ as a web app", echo=False)

        projects = {
            "travel-journal": "Travel Journal",
            "cine-track": "Cine Track",
            "focus-flow": "Focus Flow",
        }
        combined = {}
        for slug, display in projects.items():
            project = root / slug
            html = (project / "index.html").read_text(encoding="utf-8")
            combined[slug] = "\n".join((project / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
            self.assertIn(f"<title>{display}</title>", html)
            self.assertIn(display, combined[slug])

        self.assertNotIn("Travel Journal", combined["cine-track"])
        self.assertNotIn("Travel Journal", combined["focus-flow"])
        self.assertNotIn("Cine Track", combined["focus-flow"])

    def test_called_project_name_overrides_generic_app_noun(self):
        root = self.make_workspace()
        conv = Conversation(root)

        summary, _ = agent.stream_response(conv, "create a notes app called quick-notes", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((root / "quick-notes" / "index.html").is_file())
        self.assertFalse((root / "notes").exists())
        html = (root / "quick-notes" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<title>Quick Notes</title>", html)

    def test_project_builder_regenerates_stale_model_enhanced_frontend(self):
        root = self.make_workspace()
        conv = Conversation(root)
        stale_html = complete_html().replace("Task Studio", "Cine Track")

        def stale_model_content(self, path, role, fallback):
            if path.name == "index.html":
                return stale_html
            if path.name == "styles.css":
                return "/* Project: Cine Track */\n" + fallback
            if path.name == "script.js":
                return "const projectName = 'Cine Track';\n" + fallback
            return fallback

        with patch.object(agent.ProjectBuilder, "MODEL_ENHANCE", True), \
             patch.object(agent.ProjectBuilder, "_request_model_file_content", stale_model_content):
            summary, verification = agent.stream_response(conv, "create campus-event-hub/ as a web app", echo=False)

        combined = "\n".join((root / "campus-event-hub" / name).read_text(encoding="utf-8") for name in ("index.html", "styles.css", "script.js"))
        self.assertTrue(verification.finished_at is not None)
        self.assertIn("controller-driven project creation", summary)
        self.assertIn("Campus Event Hub", combined)
        self.assertNotIn("Cine Track", combined)

    def test_frontend_generation_debug_log_records_identity_and_path(self):
        root = self.make_workspace()
        conv = Conversation(root)

        agent.stream_response(conv, "create campus-event-hub/ as a web app", echo=False)

        log = (root / ".steve" / "logs" / "latest.log").read_text(encoding="utf-8")
        self.assertIn("=== FRONTEND GENERATION ===", log)
        self.assertIn("current project name: Campus Event Hub", log)
        self.assertIn("selected template name: vanilla_frontend", log)
        self.assertIn("generated HTML title: Campus Event Hub", log)
        self.assertIn(str((root / "campus-event-hub" / "index.html").resolve()), log)

    def test_project_builder_overwrite_same_project_replaces_wrong_frontend_identity(self):
        root = self.make_workspace()
        project = root / "taskflow-platform"
        project.mkdir()
        (project / "index.html").write_text("<!doctype html><html><head><title>Old CRM</title></head><body><h1>Old CRM</h1></body></html>", encoding="utf-8")
        (project / "styles.css").write_text("/* Project: Old CRM */\nbody { color: red; }", encoding="utf-8")
        (project / "script.js").write_text("const projectName = 'Old CRM';", encoding="utf-8")
        conv = Conversation(root)

        summary, _ = agent.stream_response(conv, "create taskflow-platform/ as a web app", echo=False)

        html = (project / "index.html").read_text(encoding="utf-8")
        css = (project / "styles.css").read_text(encoding="utf-8")
        js = (project / "script.js").read_text(encoding="utf-8")
        self.assertIn("controller-driven project creation", summary)
        self.assertIn("<title>Taskflow Platform</title>", html)
        self.assertIn("<h1>Taskflow Platform</h1>", html)
        self.assertIn("Project: Taskflow Platform", css)
        self.assertIn("Taskflow Platform", js)
        self.assertNotIn("Old CRM", html + css + js)

    def test_run_instructions_include_exact_current_index_path(self):
        root = self.make_workspace()
        conv = Conversation(root)

        agent.stream_response(conv, "create taskflow-platform/ as a web app", echo=False)
        lines = agent._run_instructions(conv)

        exact = (root / "taskflow-platform" / "index.html").resolve()
        self.assertIn(f"Open this exact file: {exact}", lines)
        self.assertTrue(exact.is_file())

    def test_verifier_rejects_sibling_project_content_in_current_frontend(self):
        root = self.make_workspace()
        first = root / "taskflow-platform"
        second = root / "launch-notes"
        first.mkdir()
        second.mkdir()
        write_project(first, complete_html().replace("Task Studio", "Taskflow Platform"), complete_css(), complete_js())
        write_project(second, complete_html().replace("Task Studio", "Taskflow Platform"), complete_css(), complete_js())
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("create launch-notes/ as a web app")

        result = _verify_web_project(TaskState(conv.last_plan.request, ROUTE, project_root=conv.last_plan.project_root), conv)

        self.assertFalse(result.ok)
        self.assertIn("unrelated project", result.details)

    def test_project_builder_overwrites_existing_stale_folder_content(self):
        root = self.make_workspace()
        project = root / "quick-notes"
        project.mkdir()
        (project / "index.html").write_text("<!doctype html><html><body><h1>Aurora Access</h1></body></html>", encoding="utf-8")
        (project / "styles.css").write_text("body { color: red; }", encoding="utf-8")
        (project / "script.js").write_text("const app = 'Aurora Access';", encoding="utf-8")
        conv = Conversation(root)

        summary, _ = agent.stream_response(conv, "create quick-notes/ as a web app", echo=False)

        html = (project / "index.html").read_text(encoding="utf-8")
        js = (project / "script.js").read_text(encoding="utf-8")
        self.assertIn("controller-driven project creation", summary)
        self.assertIn("Quick Notes", html)
        self.assertIn("notes", html.lower())
        self.assertNotIn("Aurora Access", html)
        self.assertNotIn("Aurora Access", js)
        self.assertTrue((project / "index.html.bak").is_file())

    def test_quick_notes_verifier_rejects_stale_project_names(self):
        root = self.make_workspace()
        project = root / "quick-notes"
        project.mkdir()
        write_project(
            project,
            complete_html().replace("</body>", "<p>Aurora Access</p></body>"),
            complete_css(),
            complete_js(),
        )
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("create quick-notes/ as a web app")

        result = _verify_web_project(TaskState(conv.last_plan.request, ROUTE, project_root=conv.last_plan.project_root), conv)

        self.assertFalse(result.ok)
        self.assertIn("stale project name", result.details)

    def test_project_builder_empty_directory_project_creation_works(self):
        root = self.make_workspace()
        project = root / "empty-budget"
        project.mkdir()
        conv = Conversation(root)

        summary, _ = agent.stream_response(conv, "build empty-budget/ as a web app with index.html, styles.css, and script.js", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((project / "index.html").is_file())
        self.assertTrue((project / "styles.css").is_file())
        self.assertTrue((project / "script.js").is_file())

    def test_project_builder_creates_flask_api_directly(self):
        root = self.make_workspace()
        conv = Conversation(root)
        project = root / "flask-api"

        with patch("agent._run_model_turn", side_effect=AssertionError("Flask API builder should not use model action tags")):
            summary, _ = agent.stream_response(conv, "build a Flask API", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((project / "app.py").is_file())
        self.assertTrue((project / "requirements.txt").is_file())
        self.assertTrue((project / "README.md").is_file())

    def test_chat_request_does_not_create_project_files(self):
        root = self.make_workspace()
        conv = Conversation(root)
        with patch("agent._run_model_turn", return_value=("I can help with code.", TurnMetrics(), [])):
            agent.stream_response(conv, "what can you do", echo=False)
        self.assertFalse((root / "web-app").exists())
        self.assertFalse((root / "flask-api").exists())

    def test_project_builder_strips_model_markdown_fences_for_one_file_content(self):
        root = self.make_workspace()
        conv = Conversation(root)
        plan = conv.planner.build("build a study planner web app")
        builder = agent.ProjectBuilder(conv, "build a study planner web app", plan)

        def fenced(self, path, role, fallback):
            return f"```{path.suffix.lstrip('.')}\n{fallback}\n```"

        with patch.object(agent.ProjectBuilder, "MODEL_ENHANCE", True), \
             patch.object(agent.ProjectBuilder, "_request_model_file_content", fenced):
            summary, verification = builder.build()

        self.assertTrue(verification.ok, summary)
        self.assertNotIn("```", (root / "study-planner" / "index.html").read_text(encoding="utf-8"))

    def test_project_builder_falls_back_when_model_file_content_is_partial(self):
        root = self.make_workspace()
        conv = Conversation(root)
        plan = conv.planner.build("build a study planner web app")
        builder = agent.ProjectBuilder(conv, "build a study planner web app", plan)

        with patch.object(agent.ProjectBuilder, "MODEL_ENHANCE", True), \
             patch.object(agent.ProjectBuilder, "_request_model_file_content", return_value="const broken = {"):
            summary, verification = builder.build()

        self.assertTrue(verification.ok, summary)
        self.assertIn("</html>", (root / "study-planner" / "index.html").read_text(encoding="utf-8").lower())

    def test_project_builder_verifier_checks_actual_manifest_paths(self):
        root = self.make_workspace()
        conv = Conversation(root)
        plan = conv.planner.build("build a study planner web app")
        builder = agent.ProjectBuilder(conv, "build a study planner web app", plan)
        builder.create_structure()

        result = builder.verify()

        self.assertFalse(result.ok)
        self.assertIn("study-planner", result.details)

    def test_project_builder_written_paths_match_manifest_verifier_targets(self):
        root = self.make_workspace()
        conv = Conversation(root)
        summary, _ = agent.stream_response(conv, "build a budget buddy web app", echo=False)
        manifest = conv.last_plan.manifest
        written = set(agent._existing_nontrivial_files(agent._created_files_from_summary(summary)))
        expected = {str(Path(path).resolve()) for path in manifest.required_files}
        self.assertTrue(expected.issubset(written))

    def test_fake_model_summary_cannot_complete_controller_project(self):
        root = self.make_workspace()
        conv = Conversation(root)
        with patch("agent._run_model_turn", return_value=("<final_summary>Task complete</final_summary>\nTASK_COMPLETE: true", TurnMetrics(), [])):
            summary, _ = agent.stream_response(conv, "build a study planner web app", echo=False)

        self.assertIn("controller-driven project creation", summary)
        self.assertTrue((root / "study-planner" / "index.html").exists())

    def test_active_action_mode_does_not_use_chat_fallback_for_action_tags(self):
        root = self.make_workspace()
        conv = Conversation(root)
        conv.action_mode_active = True
        conv.action_mode_route = ROUTE
        response = '<create_file path="note.txt">hello</create_file>'

        with patch("agent._stream_response_chunks", return_value=(response, [])), \
             patch("agent._warn") as warn:
            _, _, results = agent._run_model_turn(
                conv,
                RequestRoute("chat", actionable=False, requires_inspection=False, requires_plan=False, requires_verification=False, short_path=True),
                "continue",
                echo=False,
            )

        self.assertTrue(results, results)
        self.assertTrue((root / "note.txt").exists())
        self.assertFalse(any("non-action turn" in str(call.args[0]) for call in warn.call_args_list))

    def test_project_root_folder_with_relative_files_uses_same_verify_root(self):
        root = self.make_workspace()
        project = root / "recipe-finder"
        plan = ExecutionPlan(
            request="Create recipe-finder/ as a premium web app",
            relevant_files=[],
            change_summary=[],
            risks=[],
            verify_steps=[],
            project_root=project.as_posix(),
            required_files=["index.html", "styles.css", "script.js"],
        )
        conv = Conversation(root)
        conv.last_plan = plan
        conv.executor.begin_turn(ROUTE, plan)

        results = []
        results.extend(conv.executor.execute_tag('<create_folder path="recipe-finder" />'))
        results.extend(conv.executor.execute_tag(f'<replace_file path="recipe-finder/index.html">{complete_html()}</replace_file>'))
        results.extend(conv.executor.execute_tag(f'<replace_file path="recipe-finder/styles.css">{complete_css()}</replace_file>'))
        results.extend(conv.executor.execute_tag(f'<replace_file path="recipe-finder/script.js">{complete_js()}</replace_file>'))

        self.assertTrue(all(result["ok"] for result in results), results)
        self.assertTrue((project / "index.html").exists())
        state_for_verify = TaskState("Create recipe-finder/ as a complete web app with index.html, styles.css, and script.js", ROUTE, project_root=project.as_posix())
        verify = _verify_web_project(state_for_verify, conv)
        self.assertTrue(verify.ok, verify.details)
        written = {Path(result["abs_path"]).resolve() for result in results if result.get("abs_path") and result["type"] in {"create", "replace"}}
        expected = {(project / "index.html").resolve(), (project / "styles.css").resolve(), (project / "script.js").resolve()}
        self.assertEqual(written, expected)

    def test_workspace_with_spaces_writes_and_verifies_exact_project_directory(self):
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"Steve works {uuid.uuid4().hex[:8]}"
        root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        conv = Conversation(root)
        plan = conv.planner.build("Create recipe-finder/ as a complete web app with index.html, styles.css, and script.js")
        conv.last_plan = plan
        project = root / "recipe-finder"
        self.assertEqual(Path(plan.project_root), project.resolve())
        conv.executor.begin_turn(ROUTE, plan)
        conv.executor.execute_tag('<create_folder path="recipe-finder" />')
        html_result = conv.executor.execute_tag(f'<replace_file path="recipe-finder/index.html">{complete_html()}</replace_file>')[0]
        css_result = conv.executor.execute_tag(f'<replace_file path="recipe-finder/styles.css">{complete_css()}</replace_file>')[0]
        js_result = conv.executor.execute_tag(f'<replace_file path="recipe-finder/script.js">{complete_js()}</replace_file>')[0]
        self.assertTrue(html_result["ok"], html_result["msg"])
        self.assertIn(str(project.resolve()), html_result["abs_path"])
        state_for_verify = TaskState(plan.request, ROUTE, project_root=plan.project_root)
        verify = _verify_web_project(state_for_verify, conv)
        self.assertTrue(verify.ok, verify.details)
        self.assertEqual(Path(html_result["abs_path"]).parent.resolve(), project.resolve())
        self.assertEqual(Path(css_result["abs_path"]).parent.resolve(), project.resolve())
        self.assertEqual(Path(js_result["abs_path"]).parent.resolve(), project.resolve())

    def test_duplicate_replace_same_content_does_not_create_backup_loop(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        tag = f'<replace_file path="index.html">{complete_html()}</replace_file>'
        first = executor.execute_tag(tag)[0]
        second = executor.execute_tag(tag)[0]
        self.assertTrue(first["ok"], first["msg"])
        self.assertTrue(second["ok"], second["msg"])
        self.assertIn("Already up to date", second["msg"])
        self.assertFalse((root / "index.html.bak").exists())

    def test_manifest_full_stack_templates_use_backend_and_frontend_roots(self):
        root = self.make_workspace()
        conv = Conversation(root)

        summary, _ = agent.stream_response(
            conv,
            "Create full-stack project clientflow-crm with backend/app.py and frontend/index.html",
            echo=False,
        )

        project = root / "clientflow-crm"
        self.assertIn("Task completed", summary)
        self.assertTrue((project / "backend" / "app.py").is_file())
        self.assertTrue((project / "backend" / "requirements.txt").is_file())
        self.assertTrue((project / "backend" / "README.md").is_file())
        self.assertTrue((project / "frontend" / "index.html").is_file())
        self.assertTrue((project / "frontend" / "styles.css").is_file())
        self.assertTrue((project / "frontend" / "script.js").is_file())
        self.assertFalse((project / "app.py").exists())
        self.assertFalse((project / "index.html").exists())

    def test_manifest_frontend_only_at_project_root(self):
        root = self.make_workspace()
        conv = Conversation(root)
        plan = conv.planner.build("Create a premium frontend web app with index.html, styles.css, and script.js")

        self.assertEqual(Path(plan.manifest.frontend_root).resolve(), root.resolve())
        self.assertEqual(plan.manifest.backend_root, "")
        conv.last_plan = plan
        conv.executor.begin_turn(ROUTE, plan)
        conv.executor.execute_all(agent._project_seed_template_response(conv, plan.request, plan))

        self.assertTrue((root / "index.html").is_file())
        self.assertTrue((root / "styles.css").is_file())
        self.assertTrue((root / "script.js").is_file())
        self.assertTrue(_verify_web_project(TaskState(plan.request, ROUTE, project_root=plan.project_root), conv).ok)

    def test_manifest_backend_only_uses_backend_folder_when_requested(self):
        root = self.make_workspace()
        conv = Conversation(root)
        plan = conv.planner.build("Create Flask backend API project crm-api with backend/app.py")

        self.assertEqual(Path(plan.manifest.backend_root).resolve(), (root / "crm-api" / "backend").resolve())
        self.assertEqual(plan.manifest.frontend_root, "")
        conv.last_plan = plan
        conv.executor.begin_turn(ROUTE, plan)
        conv.executor.execute_all(agent._project_seed_template_response(conv, plan.request, plan))

        self.assertTrue((root / "crm-api" / "backend" / "app.py").is_file())
        self.assertTrue((root / "crm-api" / "backend" / "requirements.txt").is_file())
        self.assertTrue((root / "crm-api" / "backend" / "README.md").is_file())
        self.assertFalse((root / "crm-api" / "app.py").exists())
        self.assertTrue(_verify_backend_project(TaskState(plan.request, ROUTE, project_root=plan.project_root), conv).ok)

    def test_omitted_content_action_uses_template_fallback_without_loop(self):
        root = self.make_workspace()
        conv = Conversation(root)
        project = root / "omitted-app"
        project.mkdir()
        write_project(project, complete_html(), complete_css(), "const x = 1;\nfunction render() {}\n")
        conv.last_plan = conv.planner.build("Create omitted-app/ as a complete web app with edit and search using index.html, styles.css, and script.js")
        prompts = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            response = '<replace_file path="omitted-app/index.html">[content omitted from history]</replace_file>'
            return response, TurnMetrics(), conv_arg.executor.execute_all(response)

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(conv, ROUTE, conv.last_plan.request, "", echo=False)

        self.assertEqual(len(prompts), 1)
        self.assertIn("deterministic template repair", summary)
        self.assertIn("editItem", (project / "script.js").read_text(encoding="utf-8"))

    def test_verifier_uses_manifest_frontend_exact_paths(self):
        root = self.make_workspace()
        project = root / "clientflow-crm"
        frontend = project / "frontend"
        project.mkdir()
        write_project(project, complete_html(), complete_css(), complete_js())
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("Create full-stack project clientflow-crm with backend/app.py and frontend/index.html")

        result = _verify_web_project(TaskState(conv.last_plan.request, ROUTE, project_root=conv.last_plan.project_root), conv)

        self.assertFalse(result.ok)
        self.assertIn(str(frontend.resolve()), result.details)

    def test_manifest_required_paths_have_no_duplicate_root_mismatch(self):
        root = self.make_workspace()
        plan = Conversation(root).planner.build("Create full-stack project clientflow-crm with backend/app.py and frontend/index.html")
        required = {Path(path).resolve() for path in plan.manifest.required_files}
        project = root / "clientflow-crm"

        self.assertIn((project / "backend" / "app.py").resolve(), required)
        self.assertIn((project / "frontend" / "index.html").resolve(), required)
        self.assertNotIn((project / "app.py").resolve(), required)
        self.assertNotIn((project / "index.html").resolve(), required)

    def test_manifest_based_execution_does_not_create_manifest_folder(self):
        root = self.make_workspace()
        plan = Conversation(root).planner.build(
            "Use manifest-based execution to create project mini-crm with backend/app.py and frontend/index.html"
        )

        self.assertEqual(Path(plan.project_root).resolve(), (root / "mini-crm").resolve())
        self.assertNotEqual(Path(plan.project_root).name, "manifest")
        self.assertEqual(Path(plan.manifest.backend_root).resolve(), (root / "mini-crm" / "backend").resolve())
        self.assertEqual(Path(plan.manifest.frontend_root).resolve(), (root / "mini-crm" / "frontend").resolve())

    def test_outline_structure_sets_backend_and_frontend_roots(self):
        root = self.make_workspace()
        request = """Create project mini-crm with this structure:
mini-crm/
backend/
  app.py
frontend/
  index.html
"""
        plan = Conversation(root).planner.build(request)

        self.assertEqual(Path(plan.project_root).resolve(), (root / "mini-crm").resolve())
        self.assertEqual(Path(plan.manifest.backend_root).resolve(), (root / "mini-crm" / "backend").resolve())
        self.assertEqual(Path(plan.manifest.frontend_root).resolve(), (root / "mini-crm" / "frontend").resolve())

    def test_script_repair_needed_uses_deterministic_template(self):
        root = self.make_workspace()
        project = root / "repair-app"
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("Create repair-app/ as a complete web app with add, edit, delete, and search")
        prompts = []

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            prompts.append(current_prompt)
            response = (
                '<create_folder path="repair-app" />'
                f'<replace_file path="repair-app/index.html">{complete_html()}</replace_file>'
                f'<replace_file path="repair-app/styles.css">{complete_css()}</replace_file>'
                '<replace_file path="repair-app/script.js">const tasks = [];\nfunction render() {}\n</replace_file>'
            )
            return response, TurnMetrics(), conv_arg.executor.execute_all(response)

        with patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn):
            summary, _ = _run_task_loop(conv, ROUTE, conv.last_plan.request, "", echo=False)

        self.assertEqual(len(prompts), 1)
        self.assertIn("Task completed", summary)
        repaired = (project / "script.js").read_text(encoding="utf-8")
        self.assertIn("editItem", repaired)
        self.assertIn("searchInput", repaired)

    def test_markdown_fenced_complete_js_is_stripped_and_written(self):
        root = self.make_workspace()
        executor = FilesystemExecutor(root, FileContext(root))
        js = """```javascript
const app = document.querySelector('#app');
function render() {
    app.textContent = 'Ready';
}
document.addEventListener('DOMContentLoaded', render);
```"""

        result = executor.execute_tag(f'<replace_file path="script.js">{js}</replace_file>')[0]

        self.assertTrue(result["ok"], result["msg"])
        written = (root / "script.js").read_text(encoding="utf-8")
        self.assertNotIn("```", written)
        self.assertIn("DOMContentLoaded", written)

    def test_clean_success_output_is_concise_and_logs_details(self):
        root = self.make_workspace()
        conv = Conversation(root)
        out = io.StringIO()

        with patch.object(agent, "OUTPUT_MODE", "clean"), contextlib.redirect_stdout(out):
            summary, _ = agent.stream_response(
                conv,
                "Create full-stack project mini-crm with backend/app.py and frontend/index.html",
                echo=True,
            )

        text = out.getvalue()
        self.assertIn("Project created: mini-crm", text)
        self.assertIn("Created:", text)
        self.assertIn("mini-crm/backend/app.py", text)
        self.assertIn("(18 lines)", text)
        self.assertIn("Verification:", text)
        self.assertIn("Run:", text)
        self.assertNotIn("Actions Executed", text)
        self.assertNotIn("<replace_file", text)
        self.assertIn("Task completed", summary)
        log_text = (root / ".steve" / "logs" / "latest.log").read_text(encoding="utf-8")
        self.assertIn("PATH DIAGNOSTICS", log_text)

    def test_clean_failed_output_summarizes_without_raw_blocks(self):
        root = self.make_workspace()
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("Create fail-app/ as a complete web app with index.html, styles.css, and script.js")

        def fake_turn(conv_arg, route_arg, current_prompt, *args, **kwargs):
            response = "I will proceed with the files now."
            return response, TurnMetrics(), []

        out = io.StringIO()
        with patch.object(agent, "OUTPUT_MODE", "clean"), \
             patch("agent._project_seed_template_response", return_value=""), \
             patch("agent._run_model_turn", side_effect=fake_turn), \
             contextlib.redirect_stdout(out):
            summary, _ = _run_task_loop(conv, ROUTE, conv.last_plan.request, "", echo=False)
            agent._print_clean_task_summary(conv, summary, False)

        text = out.getvalue()
        self.assertIn("Task incomplete", text)
        self.assertIn("Next:", text)
        self.assertIn("Debug log: .steve/logs/latest.log", text)
        self.assertNotIn("ACTION MODE ACTIVE", text)
        self.assertNotIn("Path diagnostics:", text)

    def test_clean_project_creation_output_hides_internal_mechanics(self):
        root = self.make_workspace()
        conv = Conversation(root)
        out = io.StringIO()

        with patch.object(agent, "OUTPUT_MODE", "clean"), contextlib.redirect_stdout(out):
            agent.stream_response(conv, "create quick-notes/ as a web app", echo=True)

        text = out.getvalue()
        self.assertIn("Detecting task...", text)
        self.assertIn("Preparing project...", text)
        self.assertIn("Writing files...", text)
        self.assertIn("Verifying output...", text)
        self.assertIn("Finalizing...", text)
        self.assertIn("Project created: quick-notes", text)
        self.assertIn("Created:", text)
        self.assertIn("quick-notes/index.html (52 lines)", text)
        self.assertNotIn("<replace_file", text)
        self.assertNotIn("<!DOCTYPE html>", text)
        self.assertNotIn("const projectName", text)
        self.assertNotIn("Actions Executed", text)
        self.assertNotIn("PATH DIAGNOSTICS", text)
        self.assertNotIn("FRONTEND GENERATION", text)

    def test_verbose_project_creation_shows_verifier_without_code_dump(self):
        root = self.make_workspace()
        conv = Conversation(root)
        out = io.StringIO()

        with patch.object(agent, "OUTPUT_MODE", "verbose"), contextlib.redirect_stdout(out):
            agent.stream_response(conv, "create quick-notes/ as a web app", echo=True)

        text = out.getvalue()
        self.assertIn("Verifier:", text)
        self.assertIn("controller-driven project creation", text)
        self.assertNotIn("<!DOCTYPE html>", text)
        self.assertNotIn("<replace_file", text)

    def test_loading_animation_starts_and_stops_cleanly_when_rich_supported(self):
        out = io.StringIO()
        out.isatty = lambda: True
        with patch.object(agent, "STEVE_ASCII", False), \
             patch.object(agent, "PLAIN_UI", False), \
             patch.object(agent, "TERMINAL_UTF8_OK", True), \
             patch.object(agent, "TERMINAL_ANSI_OK", True), \
             contextlib.redirect_stdout(out):
            loader = agent.WormLoader("Testing")
            loader.start()
            self.assertTrue(loader._started)
            loader.stop()
            self.assertTrue(loader._stop.is_set())

    def test_debug_action_stream_shows_raw_internal_details(self):
        root = self.make_workspace()
        conv = Conversation(root)
        route = RequestRoute("action_simple", True, False, False, True, True, "test")
        raw = '<replace_file path="debug.txt">debug content</replace_file>'
        out = io.StringIO()

        with patch.object(agent, "OUTPUT_MODE", "debug"), \
             patch("agent.fetch_response_stream", return_value=iter([raw])), \
             contextlib.redirect_stdout(out):
            response, _, results = agent._run_model_turn(conv, route, "create debug.txt", echo=True)

        text = out.getvalue()
        self.assertIn(raw, text)
        self.assertTrue("Actions Executed" in text or "[ACTIONS]" in text)
        self.assertEqual(response, raw)
        self.assertTrue(any(result.get("ok") for result in results))

    def test_normal_chat_does_not_create_files(self):
        root = self.make_workspace()
        conv = Conversation(root)

        with patch("agent._run_model_turn", return_value=("I can help with files, commands, and code review.", TurnMetrics(), [])):
            response, _ = agent.stream_response(conv, "what can you do?", echo=False)

        self.assertIn("help", response.lower())
        visible_paths = [path for path in root.iterdir() if path.name != ".steve"]
        self.assertEqual(visible_paths, [])

    def test_ascii_banner_has_no_garbled_unicode(self):
        root = self.make_workspace()
        conv = Conversation(root)
        out = io.StringIO()

        with patch.object(agent, "STEVE_ASCII", True), contextlib.redirect_stdout(out):
            agent.print_banner(conv)

        text = out.getvalue()
        self.assertIn("Steve CLI Agent v", text)
        self.assertIn("Model:", text)
        self.assertIn("Workdir:", text)
        for bad in ("â", "ð", "█", "✓", "✗", "•"):
            self.assertNotIn(bad, text)

    def test_ascii_status_helpers_are_plain(self):
        out = io.StringIO()

        with patch.object(agent, "STEVE_ASCII", True), contextlib.redirect_stdout(out):
            agent._info("checking")
            agent._ok("done")
            agent._warn("careful")
            agent._err("failed")

        self.assertEqual(
            out.getvalue().splitlines(),
            ["[INFO] checking", "[OK] done", "[WARN] careful", "[ERROR] failed"],
        )

    def test_windows_launchers_set_utf8_and_preserve_cwd(self):
        root = Path(__file__).resolve().parent
        for name in ("steve.bat", "steve.cmd"):
            text = (root / name).read_text(encoding="utf-8")
            self.assertIn('set "PYTHONUTF8=1"', text)
            self.assertIn("chcp 65001 >nul", text)
            self.assertIn('set "STEVE_LAUNCH_DIR=%CD%"', text)
            self.assertIn('--workdir "%STEVE_LAUNCH_DIR%" %*', text)

    def test_rich_terminal_available_when_not_ascii_and_ansi_supported(self):
        with patch.object(agent, "STEVE_ASCII", False), \
             patch.object(agent, "PLAIN_UI", False), \
             patch.object(agent, "TERMINAL_ANSI_OK", True), \
             patch.object(agent, "NO_COLOR_SET", False):
            self.assertTrue(agent._rich_terminal())
            self.assertEqual(agent._color_disabled_reason(), "")

    def test_color_disabled_reason_for_ascii_and_no_color(self):
        with patch.object(agent, "STEVE_ASCII", True), \
             patch.object(agent, "EXPLICIT_ASCII", True):
            self.assertIn("STEVE_ASCII=1", agent._color_disabled_reason())

        with patch.object(agent, "STEVE_ASCII", False), \
             patch.object(agent, "NO_COLOR_SET", True), \
             patch.object(agent, "TERMINAL_ANSI_OK", True):
            self.assertIn("NO_COLOR", agent._color_disabled_reason())

    def test_prompt_input_uses_rich_console_in_color_mode(self):
        root = self.make_workspace()
        conv = Conversation(root)

        with patch.object(agent, "STEVE_ASCII", False), \
             patch.object(agent, "PLAIN_UI", False), \
             patch.object(agent, "TERMINAL_ANSI_OK", True), \
             patch.object(agent, "NO_COLOR_SET", False), \
             patch.object(agent.console, "input", return_value="hello") as console_input, \
             patch("agent._stdin_has_buffered_line", return_value=False):
            raw, multiline = agent.read_user_message(conv)

        self.assertEqual(raw, "hello")
        self.assertFalse(multiline)
        prompt = console_input.call_args.args[0]
        self.assertIn("[bold cyan]Steve[/bold cyan]", prompt)

    def test_prompt_input_strips_rich_markup_in_plain_mode(self):
        root = self.make_workspace()
        conv = Conversation(root)

        with patch.object(agent, "STEVE_ASCII", True), \
             patch.object(agent, "EXPLICIT_ASCII", True), \
             patch("builtins.input", return_value="hello") as plain_input, \
             patch("agent._stdin_has_buffered_line", return_value=False):
            raw, multiline = agent.read_user_message(conv)

        self.assertEqual(raw, "hello")
        self.assertFalse(multiline)
        prompt = plain_input.call_args.args[0]
        self.assertNotIn("[bold cyan]", prompt)
        self.assertNotIn("[/bold cyan]", prompt)

    def test_plain_status_helpers_strip_rich_markup(self):
        out = io.StringIO()

        with patch.object(agent, "STEVE_ASCII", True), contextlib.redirect_stdout(out):
            agent._ok("Ready for [bold cyan]Steve[/bold cyan]")

        self.assertEqual(out.getvalue().strip(), "[OK] Ready for Steve")

    def test_ui_test_rich_mode_renders_styles_without_raw_markup(self):
        out = io.StringIO()
        out.isatty = lambda: False
        test_console = agent.Console(file=out, force_terminal=True, color_system="truecolor", highlight=False, width=100)

        with patch.object(agent, "console", test_console), \
             patch.object(agent, "STEVE_ASCII", False), \
             patch.object(agent, "PLAIN_UI", False), \
             patch.object(agent, "TERMINAL_UTF8_OK", True), \
             patch.object(agent, "TERMINAL_ANSI_OK", True), \
             patch.object(agent, "NO_COLOR_SET", False), \
             contextlib.redirect_stdout(out):
            agent.cmd_ui_test()

        text = out.getvalue()
        self.assertIn("\x1b[", text)
        self.assertNotIn("[bold cyan]Steve", text)
        self.assertNotIn("[/bold cyan]", text)

    def test_ui_test_plain_mode_prints_diagnostic(self):
        out = io.StringIO()

        with patch.object(agent, "STEVE_ASCII", True), \
             patch.object(agent, "EXPLICIT_ASCII", True), \
             contextlib.redirect_stdout(out):
            agent.cmd_ui_test()

        text = out.getvalue()
        self.assertIn("[OK] Colored success line", text)
        self.assertIn("[WARN] Colored warning line", text)
        self.assertIn("[ERROR] Colored error line", text)
        self.assertIn("Steve UI test", text)
        self.assertIn("Color disabled because", text)

    def test_debug_mode_shows_action_results(self):
        root = self.make_workspace()
        conv = Conversation(root)
        out = io.StringIO()

        with patch.object(agent, "OUTPUT_MODE", "debug"), contextlib.redirect_stdout(out):
            agent.stream_response(conv, "Create premium frontend web app with index.html, styles.css, and script.js", echo=True)

        text = out.getvalue()
        self.assertIn("Controller detected standard project creation", text)
        self.assertIn("controller-driven project creation", text)
        self.assertNotIn("<replace_file", text)
        self.assertNotIn("Detailed log saved to:", text)

    def test_repeated_omitted_content_errors_are_deduplicated_in_log(self):
        root = self.make_workspace()
        conv = Conversation(root)
        conv.last_plan = conv.planner.build("Create omitted-log/ as a web app with index.html, styles.css, and script.js")
        message = "Blocked replace_file for omitted-log/script.js: content was omitted from history; provide complete full file content"

        for _ in range(4):
            conv.debug_log.repeated_error(message)

        log_text = (root / ".steve" / "logs" / "latest.log").read_text(encoding="utf-8")
        self.assertIn("ERROR repeated 4x", log_text)

    def test_latest_log_contains_raw_model_details(self):
        root = self.make_workspace()
        conv = Conversation(root)
        raw = '<replace_file path="raw-app/script.js">[content omitted from history]</replace_file>'

        with patch("agent._stream_response_chunks", return_value=(raw, [])):
            agent._run_model_turn(conv, ROUTE, "repair script", echo=False)

        log_text = (root / ".steve" / "logs" / "latest.log").read_text(encoding="utf-8")
        self.assertIn("RAW MODEL OUTPUT", log_text)
        self.assertIn("[content omitted from history]", log_text)
        self.assertIn("ACTION RESULTS", log_text)


class ModelConfigTests(unittest.TestCase):
    def test_help_chat_prompt_stays_chat_mode(self):
        route = agent.classify_request("what can you do")
        self.assertEqual(route.intent, "chat")
        self.assertFalse(route.actionable)

    def test_create_portfolio_website_routes_to_action_mode(self):
        route = agent.classify_request("create a portfolio website")
        self.assertEqual(route.intent, "action_project")
        self.assertTrue(route.actionable)

    def test_build_flask_api_routes_to_action_mode(self):
        route = agent.classify_request("build a Flask API")
        self.assertEqual(route.intent, "action_project")
        self.assertTrue(route.actionable)

    def test_explain_react_hooks_stays_conversational(self):
        route = agent.classify_request("explain React hooks")
        self.assertFalse(route.actionable)

    def test_fix_script_routes_to_action_mode(self):
        route = agent.classify_request("fix script.js bug")
        self.assertEqual(route.intent, "action_simple")
        self.assertTrue(route.actionable)

    def test_improve_project_ui_routes_to_inspect_then_action(self):
        route = agent.classify_request("improve UI of this project")
        self.assertEqual(route.intent, "action_project")
        self.assertTrue(route.actionable)
        self.assertTrue(route.requires_inspection)

    def test_launcher_workdir_defaults_to_passed_launch_directory(self):
        self.assertEqual(agent._requested_workdir_from_args(".", "D:\\Steve works"), "D:\\Steve works")

    def test_explicit_positional_path_overrides_launcher_workdir(self):
        self.assertEqual(
            agent._requested_workdir_from_args("C:\\some\\project", "D:\\Steve works"),
            "C:\\some\\project",
        )

    def test_default_model_is_14b(self):
        self.assertEqual(agent.PREFERRED_MODEL, "qwen2.5-coder:14b")
        self.assertEqual(agent.DEFAULT_MODEL, "qwen2.5-coder:14b")
        self.assertTrue(agent.STEVE_FORCE_MODEL)
        self.assertGreaterEqual(agent.STEVE_WARM_TIMEOUT_MS, 60000)

    def test_quality_options_match_requested_values(self):
        profile = agent._route_profile(ROUTE)
        self.assertEqual(profile["temperature"], 0.15)
        self.assertEqual(profile["num_ctx"], 8192)
        self.assertEqual(profile["num_predict"], 1600)
        self.assertEqual(profile["repeat_penalty"], 1.08)
        self.assertEqual(profile["top_p"], 0.9)
        self.assertEqual(profile["top_k"], 40)

    def test_no_7b_fallback_when_14b_unavailable(self):
        selected = agent.select_auto_model(["qwen2.5-coder:7b"])
        self.assertEqual(selected, "qwen2.5-coder:14b")

    def test_fast_preset_still_uses_14b_model(self):
        self.assertEqual(agent.MODEL_PRESETS["fast"]["model"], "qwen2.5-coder:14b")

    def test_warm_model_uses_configured_timeout(self):
        seen = {}

        class Response:
            status_code = 200

        def fake_post(url, json, timeout):
            seen["timeout"] = timeout
            return Response()

        with patch.object(agent.HTTP, "post", side_effect=fake_post):
            ok, _, _ = agent.warm_model("qwen2.5-coder:14b", timeout_ms=65000)

        self.assertTrue(ok)
        self.assertEqual(seen["timeout"], 65)

    def test_no_fallback_log_message_exists(self):
        self.assertNotIn("Falling back to", Path("agent.py").read_text(encoding="utf-8"))


class GitIntegrationTests(unittest.TestCase):
    def make_workspace(self) -> Path:
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"case_{uuid.uuid4().hex}"
        root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return root

    def proc(self, args, returncode=0, stdout="", stderr=""):
        return agent.subprocess.CompletedProcess(args, returncode, stdout, stderr)

    def test_fresh_repo_initialization_creates_gitignore_and_readme(self):
        root = self.make_workspace()
        conv = Conversation(root)
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 128, "", "not a git repository")
            if command[1:] == ["init"]:
                return self.proc(command, 0, "Initialized empty Git repository")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, messages, error = agent.GitManager(root, conv.debug_log).ensure_repo()

        self.assertTrue(ok, error)
        self.assertIn("Git repository initialized", messages)
        self.assertTrue((root / ".gitignore").is_file())
        self.assertIn("__pycache__/", (root / ".gitignore").read_text(encoding="utf-8"))
        self.assertTrue((root / "README.md").is_file())
        self.assertIn("Steve is", (root / "README.md").read_text(encoding="utf-8"))
        self.assertIn(["git", "init"], calls)

    def test_git_commit_stages_and_creates_structured_message(self):
        root = self.make_workspace()
        git = agent.GitManager(root, agent.SteveDebugLog(root))
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:] == ["symbolic-ref", "--quiet", "HEAD"]:
                return self.proc(command, 0)
            if command[1:] == ["status", "--porcelain"]:
                return self.proc(command, 0, " M agent.py\n?? README.md\n")
            if command[1:] == ["add", "."]:
                return self.proc(command, 0)
            if command[1:3] == ["commit", "-m"]:
                return self.proc(command, 0, "[main abc] fix")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message, count = git.commit("resolve stale template contamination")

        self.assertTrue(ok, message)
        self.assertEqual(count, 2)
        self.assertEqual(message, "chore: resolve stale template contamination")
        self.assertIn(["git", "add", "."], calls)
        self.assertIn(["git", "commit", "-m", message], calls)

    def test_git_commit_skips_when_no_changes(self):
        root = self.make_workspace()
        git = agent.GitManager(root, agent.SteveDebugLog(root))
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:] == ["symbolic-ref", "--quiet", "HEAD"]:
                return self.proc(command, 0)
            if command[1:] == ["status", "--porcelain"]:
                return self.proc(command, 0, "")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message, count = git.commit("fix: no duplicate")

        self.assertFalse(ok)
        self.assertEqual(message, "No changes to commit.")
        self.assertEqual(count, 0)
        self.assertNotIn(["git", "commit", "-m", "fix: no duplicate"], calls)

    def test_git_push_reports_missing_remote_cleanly(self):
        root = self.make_workspace()
        git = agent.GitManager(root, agent.SteveDebugLog(root))

        def fake_run(command, **kwargs):
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:] == ["symbolic-ref", "--quiet", "HEAD"]:
                return self.proc(command, 0)
            if command[1:] == ["remote", "get-url", "origin"]:
                return self.proc(command, 2, "", "No such remote 'origin'")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message = git.push()

        self.assertFalse(ok)
        self.assertIn("Missing origin remote", message)

    def test_git_push_adds_remote_when_url_is_supplied(self):
        root = self.make_workspace()
        git = agent.GitManager(root, agent.SteveDebugLog(root))
        calls = []
        remote_checks = 0

        def fake_run(command, **kwargs):
            nonlocal remote_checks
            calls.append(command)
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:] == ["symbolic-ref", "--quiet", "HEAD"]:
                return self.proc(command, 0)
            if command[1:] == ["remote", "get-url", "origin"]:
                remote_checks += 1
                if remote_checks == 1:
                    return self.proc(command, 2, "", "No such remote")
                return self.proc(command, 0, "https://github.com/example/steve.git\n")
            if command[1:4] == ["remote", "add", "origin"]:
                return self.proc(command, 0)
            if command[1:] == ["branch", "--show-current"]:
                return self.proc(command, 0, "main\n")
            if command[1:] == ["push", "origin", "main"]:
                return self.proc(command, 0, "pushed")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message = git.push("https://github.com/example/steve.git")

        self.assertTrue(ok, message)
        self.assertIn(["git", "remote", "add", "origin", "https://github.com/example/steve.git"], calls)
        self.assertIn(["git", "push", "origin", "main"], calls)

    def test_git_auth_failure_is_clean_and_token_redacted_in_log(self):
        root = self.make_workspace()
        log = agent.SteveDebugLog(root)
        git = agent.GitManager(root, log)
        secret_url = "https://user:ghp_secret123@github.com/example/steve.git"

        def fake_run(command, **kwargs):
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:] == ["symbolic-ref", "--quiet", "HEAD"]:
                return self.proc(command, 0)
            if command[1:] == ["remote", "get-url", "origin"]:
                return self.proc(command, 0, secret_url)
            if command[1:] == ["branch", "--show-current"]:
                return self.proc(command, 0, "main\n")
            if command[1:] == ["push", "origin", "main"]:
                return self.proc(command, 128, "", f"authentication failed for {secret_url}")
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message = git.push()

        self.assertFalse(ok)
        self.assertIn("authentication failed", message.lower())
        self.assertNotIn("ghp_secret123", message)
        log_text = (root / ".steve" / "logs" / "latest.log").read_text(encoding="utf-8")
        self.assertNotIn("ghp_secret123", log_text)
        self.assertIn("[REDACTED]", log_text)

    def test_release_creates_and_pushes_tag(self):
        root = self.make_workspace()
        git = agent.GitManager(root, agent.SteveDebugLog(root))
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[1:3] == ["rev-parse", "--is-inside-work-tree"]:
                return self.proc(command, 0, "true\n")
            if command[1:3] == ["tag", "-a"]:
                return self.proc(command, 0)
            if command[1:] == ["push", "origin", "v1.0.0"]:
                return self.proc(command, 0)
            return self.proc(command)

        with patch("agent.subprocess.run", side_effect=fake_run):
            ok, message = git.release("v1.0.0", "Initial release")

        self.assertTrue(ok, message)
        self.assertIn(["git", "tag", "-a", "v1.0.0", "-m", "Initial release"], calls)
        self.assertIn(["git", "push", "origin", "v1.0.0"], calls)


class QualityModeVerificationTests(unittest.TestCase):
    def make_workspace(self) -> Path:
        base = Path.cwd() / "agent_verify_workspace"
        base.mkdir(exist_ok=True)
        root = base / f"case_{uuid.uuid4().hex}"
        root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return root

    def test_backend_create_routes_as_action_project(self):
        route = agent.classify_request("Create a small Flask backend API with routes for health check and CRUD items.")
        self.assertEqual(route.intent, "action_project")
        self.assertTrue(route.actionable)

    def test_premium_ui_rejects_basic_demo_css(self):
        root = self.make_workspace()
        write_project(root, complete_html(), "body { color: white; }\nbutton:hover { color: blue; }", complete_js())
        result = _verify_web_project(state("Create a premium modern UI login page web app"), Conversation(root))
        self.assertFalse(result.ok)
        self.assertIn("premium UI", result.details)

    def test_backend_verifier_accepts_clean_flask_api(self):
        root = self.make_workspace()
        (root / "requirements.txt").write_text("Flask>=3.0\n", encoding="utf-8")
        (root / "app.py").write_text(
            "\n".join([
                "from flask import Flask, jsonify, request",
                "",
                "app = Flask(__name__)",
                "items = {}",
                "next_id = 1",
                "",
                "def validate(payload):",
                "    if not isinstance(payload, dict) or not payload.get('name'):",
                "        return 'name is required'",
                "    return ''",
                "",
                "@app.errorhandler(404)",
                "def not_found(error):",
                "    return jsonify({'error': 'not found'}), 404",
                "",
                "@app.get('/health')",
                "def health():",
                "    return jsonify({'status': 'ok'})",
                "",
                "@app.get('/items')",
                "def list_items():",
                "    return jsonify({'items': list(items.values())})",
                "",
                "@app.post('/items')",
                "def create_item():",
                "    global next_id",
                "    payload = request.get_json(silent=True) or {}",
                "    error = validate(payload)",
                "    if error:",
                "        return jsonify({'error': error}), 400",
                "    item = {'id': next_id, 'name': payload['name']}",
                "    items[next_id] = item",
                "    next_id += 1",
                "    return jsonify(item), 201",
                "",
                "@app.put('/items/<int:item_id>')",
                "def update_item(item_id):",
                "    if item_id not in items:",
                "        return jsonify({'error': 'not found'}), 404",
                "    payload = request.get_json(silent=True) or {}",
                "    error = validate(payload)",
                "    if error:",
                "        return jsonify({'error': error}), 400",
                "    items[item_id]['name'] = payload['name']",
                "    return jsonify(items[item_id])",
                "",
                "@app.delete('/items/<int:item_id>')",
                "def delete_item(item_id):",
                "    if item_id not in items:",
                "        return jsonify({'error': 'not found'}), 404",
                "    return jsonify(items.pop(item_id))",
            ]),
            encoding="utf-8",
        )
        result = _verify_backend_project(
            state("Create a small Flask backend API with routes for health check, create item, list items, update item, delete item."),
            Conversation(root),
        )
        self.assertTrue(result.ok, result.details)


if __name__ == "__main__":
    unittest.main()
