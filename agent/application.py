from collections.abc import Iterator
from pathlib import Path

from groq import APIConnectionError, AuthenticationError, NotFoundError, RateLimitError
from langgraph.errors import GraphRecursionError
from pydantic import ValidationError

from agent.graph import WorkflowError, build_agent, create_llm
from agent.output import OUTPUT_ROOT, create_project, create_zip, verify_project
from agent.tools import ProjectPathError

GenerationUpdate = tuple[str, str, str, str, str, str | None]


def generate_project(
    requirements: str, *, output_root: Path = OUTPUT_ROOT, llm=None
) -> Iterator[GenerationUpdate]:
    """Stream completed LangGraph node events and the final archive to the UI."""
    planner = architect = coder = generated = ""
    requirements = requirements.strip()
    if not requirements:
        yield "Enter application requirements to generate a project.", planner, architect, coder, generated, None
        return

    files = None
    stage = "configuration"
    try:
        if llm is None:
            llm = create_llm()
        files = create_project(output_root)
        workflow = build_agent(llm, files)
        stage = "Planner"
        yield "Generation started. Waiting for Planner.", planner, architect, coder, generated, None

        for event in workflow.stream({"user_prompt": requirements}, stream_mode="updates", config={"recursion_limit": 100}):
            if "planner" in event:
                plan = event["planner"]["plan"]
                planner = plan.model_dump_json(indent=2, exclude={"user_prompt"})
                stage = "Architect"
                progress = "Planner completed. Waiting for Architect."
            elif "architect" in event:
                task_plan = event["architect"]["task_plan"]
                architect = "\n\n".join(
                    f"{index}. {step.filepath}\n{step.task_description}"
                    for index, step in enumerate(task_plan.implementation_steps, 1)
                )
                stage = "Coder"
                progress = "Architect completed. Waiting for Coder."
                coder = f"0/{len(task_plan.implementation_steps)} steps completed."
            elif "coder" in event:
                state = event["coder"]["coder_state"]
                completed = state.current_step_index
                total = len(state.task_plan.implementation_steps)
                name = state.task_plan.implementation_steps[completed - 1].filepath
                coder += f"\n{completed}/{total} completed: {name}"
                generated = "\n".join(files.file_paths())
                progress = f"Coder completed step {completed} of {total}."
            else:
                continue
            yield progress, planner, architect, coder, generated, None

        stage = "verification"
        failures = verify_project(files, plan, task_plan)
        if failures:
            yield "Verification failed.\n" + "\n".join(failures), planner, architect, coder, generated, None
            return
        stage = "ZIP export"
        archive = create_zip(files)
        yield "Generation complete. All expected files passed verification.", planner, architect, coder, generated, str(archive)
    except Exception as error:
        if files is not None:
            try:
                generated = "\n".join(files.file_paths())
            except (OSError, ValueError):
                generated = "Unable to list generated files safely."
        if isinstance(error, (WorkflowError, ProjectPathError)):
            message = str(error)
        elif isinstance(error, AuthenticationError):
            message = "Groq rejected the API key. Check GROQ_API_KEY."
        elif isinstance(error, NotFoundError):
            message = "The configured Groq model is unavailable. Check GROQ_MODEL."
        elif isinstance(error, RateLimitError):
            message = "Groq rate limit reached. Try again later."
        elif isinstance(error, APIConnectionError):
            message = "Could not connect to Groq. Check your network connection."
        elif isinstance(error, ValidationError):
            message = "Agent response did not match the required structured output."
        elif isinstance(error, GraphRecursionError):
            message = "The workflow reached its step limit. Try a smaller project."
        else:
            # Raw provider and tool errors may contain request data or credentials.
            message = f"{type(error).__name__}. Check your configuration and try again."
        yield f"Generation failed during {stage}. {message}", planner, architect, coder, generated, None
