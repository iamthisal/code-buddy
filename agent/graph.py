import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent

from agent.prompts import architect_prompt, coder_system_prompt, planner_prompt
from agent.state import AgentState, CoderState, Plan, TaskPlan
from agent.tools import ProjectFiles


class WorkflowError(Exception):
    """A generation failure with a user-facing message."""


def create_llm():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise WorkflowError("Set GROQ_API_KEY in your .env file or environment before generating.")
    return ChatGroq(model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), temperature=0)


def build_agent(llm, files: ProjectFiles):
    """Compile the original three-agent workflow with request-scoped tools."""

    def planner_agent(state: AgentState) -> dict:
        response = llm.with_structured_output(Plan).invoke(planner_prompt(state["user_prompt"]))
        if response is None:
            raise WorkflowError("Planner did not return a valid plan.")
        for file in response.files:
            files.safe_path_for_project(file.path)
        response.user_prompt = state["user_prompt"]
        return {"plan": response}

    def architect_agent(state: AgentState) -> dict:
        plan = state["plan"]
        response = llm.with_structured_output(TaskPlan).invoke(architect_prompt(plan))
        if response is None:
            raise WorkflowError("Architect did not return valid implementation steps.")
        for step in response.implementation_steps:
            files.safe_path_for_project(step.filepath)
        response.plan = plan
        return {"task_plan": response}

    def coder_agent(state: AgentState) -> dict:
        coder_state = state.get("coder_state") or CoderState(
            task_plan=state["task_plan"], current_step_index=0
        )
        steps = coder_state.task_plan.implementation_steps
        current_task = steps[coder_state.current_step_index]
        target = files.safe_path_for_project(current_task.filepath)
        existing_content = files.read_file(current_task.filepath)
        before = len(files.written_paths)
        user_prompt = (
            f"Task: {current_task.task_description}\n"
            f"File: {current_task.filepath}\n"
            f"Existing content:\n{existing_content}\n"
            "Use write_files(path, content) to save your changes to the task file."
        )
        react_agent = create_react_agent(llm, files.agent_tools())
        react_agent.invoke({"messages": [
            {"role": "system", "content": coder_system_prompt()},
            {"role": "user", "content": user_prompt},
        ]})
        if target not in files.written_paths[before:]:
            raise WorkflowError(f"Coder step {coder_state.current_step_index + 1} did not write the task file.")
        next_index = coder_state.current_step_index + 1
        return {
            "coder_state": coder_state.model_copy(update={"current_step_index": next_index}),
            "status": "DONE" if next_index == len(steps) else "IN_PROGRESS",
        }

    graph = StateGraph(AgentState)
    graph.add_node("planner", planner_agent)
    graph.add_node("architect", architect_agent)
    graph.add_node("coder", coder_agent)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "architect")
    graph.add_conditional_edges(
        "coder", lambda state: state["status"], {"DONE": END, "IN_PROGRESS": "coder"}
    )
    graph.add_edge("architect", "coder")
    return graph.compile()
