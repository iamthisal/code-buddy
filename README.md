# Code Buddy

Code Buddy is a local multi-agent AI application that turns application requirements into a downloadable source-code project. It uses Groq for language-model inference and LangGraph to coordinate a Planner, Architect and Coder. The Gradio interface displays the completed agent stages, implementation steps, file list, verification result and ZIP download.

## Dashboard

Enter a project brief or use the built-in calculator example to get started.

![Code Buddy dashboard with the calculator brief filled in and all three agents waiting](docs/screenshots/dashboard-brief.png)

After file verification passes, the dashboard shows the completed agent steps, generated files and enabled ZIP download. This example uses mocked model responses.

![Completed calculator example showing all three agents finished, the generated files and the enabled ZIP button](docs/screenshots/dashboard-complete.png)

## Run locally

Install Python 3.12+ and [uv](https://docs.astral.sh/uv/). From the repository root, install the agent dependencies and test tools.

```sh
uv sync --extra agents --extra dev
```

Copy `.env.example` to `.env` and set your Groq API key. The application loads the repository's `.env` at generation time and also respects environment variables already set in your shell.

```dotenv
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

`GROQ_MODEL` is optional and defaults to the model above. Use a Groq model available to your account that supports structured output and tool calling. Never commit your `.env` file.

Start Gradio.

```sh
uv run --extra agents python main.py
```

Open `http://127.0.0.1:7860` (or the local URL printed in the terminal). Enter your requirements or select **Use example**, then click **Generate project**. Follow the agent status cards and open each agent's output tab for details. The ZIP button becomes available after verification succeeds. An empty prompt or missing API key produces a message in the workflow panel.

### Example prompt

> Create a simple calculator web application with HTML, CSS and JavaScript. Include addition, subtraction, multiplication and division, and handle invalid input.

## Multi-agent architecture

```mermaid
flowchart TD
    UI[Gradio requirements input] --> Run[Create isolated project directory]
    Run --> P[Planner]
    P -->|Pydantic Plan| A[Architect]
    A -->|Pydantic TaskPlan| C[Coder]
    C <-->|Tool calls| T[Read, write and list project files]
    T <--> F[(Isolated project files)]
    C --> D{All implementation steps complete?}
    D -->|No, advance step| C
    D -->|Yes| V[Verify expected files and successful writes]
    F --> V
    V -->|Passed| Z[ZIP archive]
    V -->|Failed| E[Verification error]
    Z --> UI2[Gradio download]
    E --> UI2
    P -. Completed node event .-> Progress[Gradio progress and agent output]
    A -. Completed node event .-> Progress
    C -. Completed node event .-> Progress
```

- **Planner** converts the submitted requirements into a Pydantic `Plan` containing the application name, description, stack, features and expected files.
- **Architect** turns the plan into a Pydantic `TaskPlan` of ordered file implementation tasks.
- **Coder** uses LangGraph's ReAct agent and guarded LangChain tools to read existing content, write each task file and list project files. The shared `CoderState` tracks the current implementation step. The graph loops until all steps have completed.
- **Output verification** checks that expected files from the plan and task list exist, and that every generated file contains non-whitespace content and has a successful recorded write. Each Coder step must also write its target file before advancing.

The graph uses typed shared state and conditional edges. Gradio consumes actual LangGraph `updates` stream events to report completed nodes and Coder steps during execution. Verification and ZIP export run after the graph finishes.

## File-operation guardrails

Each request gets a unique directory under `generated_projects/`, with generated source in `files/` and the download archive in an adjacent `project.zip`. Files from earlier requests are excluded from a new project and its archive. This output directory is Git-ignored.

File tools accept relative paths, resolve them against the project root and reject absolute paths, directory traversal, reserved Windows paths and resolved paths outside the root. The scoped file tools provide no shell execution or environment-variable access. Generated code is never automatically run. Provider exceptions are reported without printing their raw contents or API credentials.

## Technology stack

| Component | Technology |
| --- | --- |
| Agent orchestration | LangGraph, LangChain ReAct |
| LLM inference | Groq via `langchain-groq` |
| Structured output and state | Pydantic, Python TypedDict |
| User interface | Gradio |
| Output | Python pathlib, tempfile and zipfile |
| Environment and testing | python-dotenv, uv, pytest |

## Tests and verification

```sh
uv run --extra agents --extra dev pytest tests -q
uv run --extra agents --extra dev pytest backend/tests -q
```

Local verification produced **24 passed, 1 skipped** for agent tests and **84 passed** for the existing SiteForge backend tests (108 passed in total). The skipped test requires Windows symbolic-link creation permission. The agent tests use mocked model responses for the existing calculator example, actual LangGraph execution and actual file tool calls. They check path restrictions, file operations, structured state, isolation, ZIP contents, workflow events, error handling and Gradio component configuration. No API calls are needed for these tests.

The Gradio server also returned HTTP 200 locally, handled empty requirements and missing credentials, and streamed all three agent stages using the mocked calculator model. The downloaded ZIP contained both `index.html` and `style.css` from the existing example. A subsequent live Groq run using `openai/gpt-oss-120b` completed the Planner, Architect and three Coder steps, verified a self-contained `index.html` and successfully downloaded its ZIP. Calculator behavior requires runtime testing.

## Limitations

- Live LLM generation requires a configured Groq API key and network access. Inference availability, rate limits and output quality depend on the model and account.
- Verification checks the presence and contents of files and recorded writes. Application behavior, build success and dependency installation require independent testing. The workflow does not run or debug the generated application.
- The workflow has a 100-step graph recursion limit and uses three agents. Large projects can exceed model or workflow limits.
- Generated files and ZIPs remain on disk until you remove their directories. The interface is designed for local use.

## Repository structure

```text
agent/
  application.py       Streaming generation and error handling
  graph.py             Planner, Architect and Coder graph
  state.py             Pydantic models and shared graph state
  prompts.py           Agent prompts
  tools.py             Request-scoped file tools
  output.py            Project isolation, verification and ZIP export
  generated_project/   Existing calculator example
main.py                Gradio entry point
tests/                 Offline agent workflow tests
generated_projects/    Request output (created at runtime)
backend/               Existing SiteForge API, engine and tests
frontend/              Existing SiteForge React application
docs/                  Existing SiteForge documentation
pyproject.toml         Dependencies and test configuration
uv.lock                Locked dependency versions
.env.example           Environment configuration template
```

The existing SiteForge application is still available in `backend/` and `frontend/`. Its technical documentation lives in [docs/architecture.md](docs/architecture.md), [docs/api.md](docs/api.md) and [docs/testing.md](docs/testing.md).
