from pathlib import Path
from zipfile import ZipFile

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from agent.application import generate_project
from agent.output import create_project, create_zip, verify_project
from agent.state import CoderState, File, ImplementationTask, Plan, TaskPlan
from agent.tools import ProjectPathError
from main import EXAMPLE_PROMPT, build_demo


class CalculatorModel(FakeMessagesListChatModel):
    plan: Plan
    task_plan: TaskPlan
    received_prompts: list[str] = []

    def with_structured_output(self, schema, **kwargs):
        def respond(prompt):
            self.received_prompts.append(prompt)
            return self.plan if schema is Plan else self.task_plan

        return RunnableLambda(respond)

    def bind_tools(self, tools, **kwargs):
        return self


def calculator_model(*, skip_write=False, missing_file=False, empty_file=False):
    paths = ["index.html", "style.css"]
    example = Path(__file__).resolve().parents[1] / "agent" / "generated_project"
    contents = [(example / path).read_text(encoding="utf-8") for path in paths]
    if empty_file:
        contents[1] = ""
    plan = Plan(
        name="Calculator", description="Example calculator", techstack="HTML/CSS", features=["Add"],
        files=[File(path=path, purpose="Application file") for path in paths],
    )
    if missing_file:
        plan.files.append(File(path="script.js", purpose="Calculator logic"))
    tasks = TaskPlan(implementation_steps=[
        ImplementationTask(filepath=path, task_description=f"Create {path}") for path in paths
    ])
    messages = []
    for index, (path, content) in enumerate(zip(paths, contents)):
        if not skip_write:
            messages.append(AIMessage(content="", tool_calls=[{
                "name": "write_files", "args": {"path": path, "content": content}, "id": f"write-{index}"
            }]))
        messages.append(AIMessage(content="Step complete"))
    return CalculatorModel(responses=messages, plan=plan, task_plan=tasks)


@pytest.fixture
def files(tmp_path):
    return create_project(tmp_path)


def test_write_read_and_list(files):
    assert files.read_file("nested/index.html") == ""
    assert files.write_files("nested/index.html", "Hello") == "WROTE: nested/index.html"
    assert files.read_file("nested/index.html") == "Hello"
    assert files.list_files() == "nested/index.html"
    assert files.list_files("nested") == "nested/index.html"
    assert {item.name for item in files.agent_tools()} == {
        "read_file", "write_files", "list_files", "get_current_directory"
    }


@pytest.mark.parametrize("path", ["../secret.txt", "nested/../../secret.txt", "..\\secret.txt", "/secret.txt", "C:\\secret.txt", "C:secret.txt", "file.txt:stream", "CON", ".. /secret.txt"])
def test_reject_unsafe_paths(files, path):
    with pytest.raises(ProjectPathError):
        files.write_files(path, "outside")
    with pytest.raises(ProjectPathError):
        files.read_file(path)
    with pytest.raises(ProjectPathError):
        files.list_files(path)


def test_absolute_path_escape(files, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(ProjectPathError):
        files.read_file(str(outside))


def test_symlink_escape(files, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    link = files.root / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Creating symbolic links is unavailable on this system")
    with pytest.raises(ProjectPathError):
        files.read_file("link.txt")
    with pytest.raises(ProjectPathError):
        files.write_files("link.txt", "override")
    with pytest.raises(ProjectPathError):
        files.list_files()
    assert outside.read_text(encoding="utf-8") == "secret"


def test_state_validation():
    with pytest.raises(ValidationError):
        Plan.model_validate({"name": "Incomplete"})
    with pytest.raises(ValidationError):
        TaskPlan(implementation_steps=[])
    with pytest.raises(ValidationError):
        CoderState(task_plan=calculator_model().task_plan, current_step_index=-1)


def test_output_isolation_and_zip(tmp_path):
    first, second = create_project(tmp_path), create_project(tmp_path)
    first.write_files("nested/first.txt", "first")
    second.write_files("second.txt", "second")
    assert first.root != second.root
    assert first.file_paths() == ["nested/first.txt"]
    assert second.file_paths() == ["second.txt"]
    with ZipFile(create_zip(first)) as archive:
        assert archive.namelist() == ["nested/first.txt"]
        assert archive.read("nested/first.txt") == b"first"


def test_mocked_calculator_workflow(tmp_path):
    llm = calculator_model()
    events = list(generate_project(EXAMPLE_PROMPT, output_root=tmp_path, llm=llm))
    assert EXAMPLE_PROMPT in llm.received_prompts[0]
    assert [event[0] for event in events] == [
        "Generation started. Waiting for Planner.",
        "Planner completed. Waiting for Architect.",
        "Architect completed. Waiting for Coder.",
        "Coder completed step 1 of 2.",
        "Coder completed step 2 of 2.",
        "Generation complete. All expected files passed verification.",
    ]
    progress, planner, architect, coder, generated, zip_path = events[-1]
    assert "Calculator" in planner and "Create index.html" in architect
    assert "2/2 completed: style.css" in coder
    assert generated == "index.html\nstyle.css"
    with ZipFile(zip_path) as archive:
        assert archive.namelist() == ["index.html", "style.css"]
        assert b"Calculator" in archive.read("index.html")
        assert b"background-color" in archive.read("style.css")


@pytest.mark.parametrize("options, expected", [
    ({"skip_write": True}, "did not write the task file"),
    ({"missing_file": True}, "Missing file: script.js"),
    ({"empty_file": True}, "Empty file: style.css"),
])
def test_generation_failure(tmp_path, options, expected):
    result = list(generate_project(EXAMPLE_PROMPT, output_root=tmp_path, llm=calculator_model(**options)))[-1]
    assert expected in result[0]
    assert result[-1] is None
    assert not list(tmp_path.rglob("*.zip"))


def test_verify_unrecorded_write(files):
    model = calculator_model()
    (files.root / "index.html").write_text("Existing file", encoding="utf-8")
    assert "No successful write recorded: index.html" in verify_project(files, model.plan, model.task_plan)


def test_verify_extra_empty_file(files):
    model = calculator_model()
    files.write_files("unplanned.txt", "")
    assert "Empty file: unplanned.txt" in verify_project(files, model.plan, model.task_plan)


def test_empty_and_missing_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("agent.graph.load_dotenv", lambda *args: None)
    assert "Enter application requirements" in list(generate_project("  ", output_root=tmp_path))[-1][0]
    assert "Set GROQ_API_KEY" in list(generate_project(EXAMPLE_PROMPT, output_root=tmp_path))[-1][0]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("agent", ["Planner", "Architect"])
def test_workflow_rejects_unsafe_model_paths(tmp_path, agent):
    llm = calculator_model()
    if agent == "Planner":
        llm.plan.files[0].path = "../outside.txt"
    else:
        llm.task_plan.implementation_steps[0].filepath = "../outside.txt"
    result = list(generate_project(EXAMPLE_PROMPT, output_root=tmp_path, llm=llm))[-1]
    assert f"Generation failed during {agent}" in result[0]
    assert "relative path" in result[0]
    assert not list(tmp_path.rglob("outside.txt"))
    assert result[-1] is None


def test_provider_error_does_not_expose_details(tmp_path, monkeypatch):
    def fail_configuration():
        raise RuntimeError("sensitive provider request details")

    monkeypatch.setattr("agent.application.create_llm", fail_configuration)
    result = list(generate_project(EXAMPLE_PROMPT, output_root=tmp_path))[-1]
    assert "Generation failed during configuration" in result[0]
    assert "sensitive provider request details" not in result[0]


def test_gradio_interface():
    demo = build_demo()
    components = demo.config["components"]
    labels = {component["props"].get("label") for component in components}
    assert {"Application requirements", "Workflow progress", "Planner output",
            "Architect implementation steps", "Coder execution status", "Generated files",
            "Download generated project (ZIP)"} <= labels
    assert [item["props"]["label"] for item in components if item["type"] == "tabitem"] == [
        "Planner", "Architect", "Coder"
    ]
    generate = next(item for item in demo.config["dependencies"] if item.get("api_name") == "generate")
    assert len(generate["outputs"]) == 6
    download = next(item for item in components if item["id"] == generate["outputs"][-1])
    assert download["type"] == "downloadbutton"
    assert download["props"]["interactive"] is False
