from pathlib import Path
from tempfile import mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

from agent.state import Plan, TaskPlan
from agent.tools import ProjectFiles

OUTPUT_ROOT = Path(__file__).resolve().parents[1] / "generated_projects"


def create_project(output_root: Path = OUTPUT_ROOT) -> ProjectFiles:
    output_root.mkdir(parents=True, exist_ok=True)
    run_directory = Path(mkdtemp(prefix="project-", dir=output_root))
    project = run_directory / "files"
    project.mkdir()
    return ProjectFiles(project)


def verify_project(files: ProjectFiles, plan: Plan, task_plan: TaskPlan) -> list[str]:
    expected = {files.safe_path_for_project(file.path) for file in plan.files}
    expected.update(files.safe_path_for_project(step.filepath) for step in task_plan.implementation_steps)
    expected.update(files.safe_path_for_project(name) for name in files.file_paths())
    failures = []
    written = set(files.written_paths)
    for path in sorted(expected):
        name = path.relative_to(files.root).as_posix()
        if not path.is_file():
            failures.append(f"Missing file: {name}")
        elif not path.read_text(encoding="utf-8").strip():
            failures.append(f"Empty file: {name}")
        if path not in written:
            failures.append(f"No successful write recorded: {name}")
    return failures


def create_zip(files: ProjectFiles) -> Path:
    archive = files.root.parent / "project.zip"
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as zipped:
        for name in files.file_paths():
            zipped.write(files.safe_path_for_project(name), arcname=name)
    return archive
