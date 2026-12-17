import os
import subprocess
from types import SimpleNamespace as Obj

import pytest

from assistant.actions import ActionError, Actions
from assistant.brain import MAX_STEPS, Brain
from assistant.config import allowed_apps, allowed_folders


@pytest.fixture
def opened():
    return []


@pytest.fixture
def actions(tmp_path, opened):
    folders = {name: tmp_path / name for name in ("desktop", "documents", "downloads")}
    for folder in folders.values():
        folder.mkdir()
    return Actions(folders, {"notepad": "notepad.exe"}, start_program=opened.append)


# --- create_folder ---------------------------------------------------------


def test_creates_folder_and_nested_folder(actions, tmp_path):
    actions.run("create_folder", {"name": "Invoices/December 2026", "location": "desktop"})
    assert (tmp_path / "desktop" / "Invoices" / "December 2026").is_dir()


def test_existing_folder_is_reported(actions):
    inputs = {"name": "Invoices", "location": "desktop"}
    actions.run("create_folder", inputs)
    assert "already exists" in actions.run("create_folder", inputs)


@pytest.mark.parametrize(
    "name",
    ["", "  ", "..", "../outside", "a/../../b", "..\\outside", "/etc", "C:\\Windows", "what?", "CON", "nul.txt"],
)
def test_unsafe_folder_names_are_refused(actions, tmp_path, name):
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ActionError):
        actions.run("create_folder", {"name": name, "location": "desktop"})
    assert sorted(tmp_path.rglob("*")) == before


def test_unknown_location_is_refused(actions):
    with pytest.raises(ActionError):
        actions.run("create_folder", {"name": "x", "location": "system32"})


# --- open_app --------------------------------------------------------------


def test_opens_listed_app(actions, opened):
    actions.run("open_app", {"app": "Notepad"})
    assert opened == ["notepad.exe"]


def test_unlisted_app_is_refused(actions, opened):
    with pytest.raises(ActionError):
        actions.run("open_app", {"app": "powershell"})
    assert opened == []


# --- find_file -------------------------------------------------------------


def test_finds_files_newest_first(actions, tmp_path):
    old, new = tmp_path / "documents" / "Salary Nov old.xlsx", tmp_path / "downloads" / "salary-nov.pdf"
    for age, path in ((1000, old), (2000, new)):
        path.write_text("x")
        os.utime(path, (age, age))
    (tmp_path / "documents" / "holiday.txt").write_text("x")

    lines = actions.run("find_file", {"words": "salary nov"}).splitlines()
    assert lines == ["Found 2, showing 2:", str(new), str(old)]


def test_location_limits_the_search(actions, tmp_path):
    (tmp_path / "documents" / "report.txt").write_text("x")
    assert "No files" in actions.run("find_file", {"words": "report", "location": "desktop"})


# --- move_file -------------------------------------------------------------


@pytest.fixture
def salary(tmp_path, actions):
    file = tmp_path / "downloads" / "salary.pdf"
    file.write_text("salary")
    return file


@pytest.fixture
def questions(actions):
    """Say yes to every question, and keep the questions."""
    asked = []
    actions.confirm = lambda question: asked.append(question) or True
    return asked


def test_moves_file_after_confirmation(actions, tmp_path, salary, questions):
    (tmp_path / "documents" / "Pay").mkdir()
    target = tmp_path / "documents" / "Pay" / "salary.pdf"
    actions.run("move_file", {"path": str(salary), "location": "documents", "folder": "Pay"})
    assert questions == [f"Move {salary}\nto {target}"]
    assert target.read_text() == "salary"
    assert not salary.exists()


def test_cancelled_move_changes_nothing(actions, tmp_path, salary):
    actions.confirm = lambda question: False
    result = actions.run("move_file", {"path": str(salary), "location": "documents"})
    assert "cancelled" in result
    assert salary.exists()
    assert list((tmp_path / "documents").iterdir()) == []


def test_nothing_moves_when_no_confirmation_is_connected(actions, salary):
    actions.run("move_file", {"path": str(salary), "location": "documents"})
    assert salary.exists()


def test_move_never_overwrites(actions, tmp_path, salary, questions):
    existing = tmp_path / "documents" / "salary.pdf"
    existing.write_text("keep me")
    with pytest.raises(ActionError):
        actions.run("move_file", {"path": str(salary), "location": "documents"})
    assert existing.read_text() == "keep me"
    assert salary.exists()
    assert questions == []


def test_move_does_not_overwrite_a_file_that_appears_while_asking(actions, tmp_path, salary):
    appeared = tmp_path / "documents" / "salary.pdf"
    actions.confirm = lambda question: bool(appeared.write_text("keep me"))
    with pytest.raises(ActionError):
        actions.run("move_file", {"path": str(salary), "location": "documents"})
    assert appeared.read_text() == "keep me"
    assert salary.exists()


@pytest.mark.parametrize(
    "path",
    [
        "{root}/secret.txt",
        "{root}/downloads/../secret.txt",
        "{root}/downloads/salary.pdf:hidden",
        "{root}/downloads/missing.pdf",
        "{root}/downloads/Old",
        "{root}/downloads",
        "salary.pdf",
        "//server/share/file.txt",
        "",
    ],
)
def test_unsafe_move_sources_are_refused(actions, tmp_path, salary, questions, path):
    (tmp_path / "secret.txt").write_text("x")
    (tmp_path / "downloads" / "Old").mkdir()
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ActionError):
        actions.run("move_file", {"path": path.format(root=tmp_path), "location": "documents"})
    assert sorted(tmp_path.rglob("*")) == before
    assert questions == []


@pytest.mark.parametrize(
    "target",
    [
        {"location": "system32"},
        {"location": "documents", "folder": "../outside"},
        {"location": "documents", "folder": "C:\\Windows"},
        {"location": "documents", "folder": "Missing"},
    ],
)
def test_unsafe_move_targets_are_refused(actions, salary, questions, target):
    with pytest.raises(ActionError):
        actions.run("move_file", {"path": str(salary), **target})
    assert salary.exists()
    assert questions == []


def test_move_through_a_link_that_leads_out_is_refused(actions, tmp_path, questions):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x")
    link = tmp_path / "downloads" / "link"
    # A junction is a Windows folder link that needs no admin rights.
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    with pytest.raises(ActionError):
        actions.run("move_file", {"path": str(link / "secret.txt"), "location": "documents"})
    assert (outside / "secret.txt").exists()
    assert questions == []


# --- run -------------------------------------------------------------------


def test_unknown_action_and_wrong_inputs_are_refused(actions):
    with pytest.raises(ActionError):
        actions.run("delete_everything", {})
    with pytest.raises(ActionError):
        actions.run("open_app", {"wrong": "x"})


# --- brain (with a fake Claude, so no key or cost) -------------------------


class FakeClaude:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.messages = self

    def create(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def says(text):
    return Obj(stop_reason="end_turn", content=[Obj(type="text", text=text)])


def uses(*calls):
    blocks = [Obj(type="tool_use", id=f"t{i}", name=n, input=x) for i, (n, x) in enumerate(calls)]
    return Obj(stop_reason="tool_use", content=blocks)


def test_one_request_can_run_several_actions(actions, tmp_path, opened):
    claude = FakeClaude(
        uses(("create_folder", {"name": "Work", "location": "desktop"}), ("open_app", {"app": "notepad"})),
        says("Both done."),
    )
    assert Brain(claude, actions, "m").ask("make a Work folder and open notepad") == "Both done."
    assert (tmp_path / "desktop" / "Work").is_dir()
    assert opened == ["notepad.exe"]
    results = claude.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t0", "t1"]


def test_refused_action_is_reported_back_to_claude(actions):
    claude = FakeClaude(uses(("open_app", {"app": "powershell"})), says("I can't open that."))
    Brain(claude, actions, "m").ask("open powershell")
    assert claude.requests[1]["messages"][-1]["content"][0]["is_error"] is True


def test_stops_after_too_many_steps(actions):
    claude = FakeClaude(*[uses(("find_file", {"words": "x"}))] * MAX_STEPS)
    assert "too many steps" in Brain(claude, actions, "m").ask("loop")


def test_failed_request_is_not_remembered(actions):
    claude = FakeClaude(RuntimeError("network"), says("Hello."))
    brain = Brain(claude, actions, "m")
    with pytest.raises(RuntimeError):
        brain.ask("first")
    brain.ask("second")
    assert claude.requests[1]["messages"] == [{"role": "user", "content": "second"}]


# --- config ----------------------------------------------------------------


def test_real_settings_load():
    assert "notepad" in allowed_apps()
    assert set(allowed_folders()) == {"desktop", "documents", "downloads"}
