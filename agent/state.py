from typing import NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field


class File(BaseModel):
    path: str = Field(description="Relative path of the file to create or modify", min_length=1)
    purpose: str = Field(description="The purpose of the file")


class Plan(BaseModel):
    name: str = Field(description="The name of the app to be built")
    description: str = Field(description="A one-line description of the app")
    techstack: str = Field(description="The technology stack to be used")
    features: list[str] = Field(description="The features the app should have")
    files: list[File] = Field(description="The files to create", min_length=1)
    model_config = ConfigDict(extra="allow")


class ImplementationTask(BaseModel):
    filepath: str = Field(description="Relative path of the file to modify", min_length=1)
    task_description: str = Field(description="A description of the task to execute")


class TaskPlan(BaseModel):
    implementation_steps: list[ImplementationTask] = Field(
        description="Ordered implementation tasks", min_length=1
    )
    model_config = ConfigDict(extra="allow")


class CoderState(BaseModel):
    task_plan: TaskPlan
    current_step_index: int = Field(ge=0, description="Index of the next implementation step")
    current_file_content: str | None = None


class AgentState(TypedDict):
    user_prompt: str
    plan: NotRequired[Plan]
    task_plan: NotRequired[TaskPlan]
    coder_state: NotRequired[CoderState]
    status: NotRequired[str]
