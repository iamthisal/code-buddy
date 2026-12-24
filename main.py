import re
from pathlib import Path

import gradio as gr

from agent.application import generate_project

EXAMPLE_PROMPT = (
    "Create a simple calculator web application with HTML, CSS and JavaScript. "
    "Include addition, subtraction, multiplication and division, and handle invalid input."
)
AGENT_NAMES = ("Planner", "Architect", "Coder")


def render_workflow(progress: str = "") -> str:
    states = [("waiting", "Waiting")] * len(AGENT_NAMES)
    if progress.startswith("Generation started."):
        states[0] = ("active", "Running")
    elif progress.startswith("Planner completed."):
        states[:2] = [("complete", "Complete"), ("active", "Running")]
    elif progress.startswith("Architect completed."):
        states = [("complete", "Complete")] * 2 + [("active", "Running")]
    elif match := re.match(r"Coder completed step (\d+) of (\d+)\.", progress):
        completed, total = match.groups()
        states = [("complete", "Complete")] * 2 + [
            ("complete" if completed == total else "active", f"{completed} of {total} steps")
        ]
    elif progress.startswith((
        "Generation complete.", "Verification failed.",
        "Generation failed during verification.", "Generation failed during ZIP export.",
    )):
        states = [("complete", "Complete")] * len(AGENT_NAMES)
    else:
        for index, name in enumerate(AGENT_NAMES):
            if progress.startswith(f"Generation failed during {name}."):
                states[:index] = [("complete", "Complete")] * index
                states[index] = ("error", "Needs attention")
                break

    cards = "".join(
        f'<li class="agent-card {state}"><span class="agent-dot" aria-hidden="true"></span>'
        f'<div><strong>{name}</strong><span>{label}</span></div></li>'
        for name, (state, label) in zip(AGENT_NAMES, states)
    )
    return f'<ol class="agent-flow" aria-label="Agent progress" aria-live="polite">{cards}</ol>'


def build_demo():
    stylesheet = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
    with gr.Blocks(title="Code Buddy", analytics_enabled=False, css=stylesheet) as demo:
        with gr.Column(elem_id="code-buddy-dashboard"):
            gr.HTML(
                '<header class="dashboard-header"><div class="brand-mark" aria-hidden="true">&lt;/&gt;</div>'
                '<div><h1>Code Buddy</h1><p>Generate a software project from your requirements.</p></div></header>',
                padding=False,
            )
            with gr.Row(elem_classes="dashboard-grid"):
                with gr.Column(scale=2, min_width=320, elem_classes="dashboard-stack"):
                    with gr.Column(elem_classes=["dashboard-card", "brief-card"]):
                        gr.Markdown("## Project brief", elem_classes="card-heading")
                        requirements = gr.Textbox(
                            label="Application requirements", lines=7, max_lines=14,
                            placeholder="Describe the application, its key features, and any technology preferences.",
                            elem_classes="requirements-input",
                        )
                        with gr.Row(elem_classes="brief-actions"):
                            generate = gr.Button("Generate project", variant="primary", elem_id="generate-project")
                            example = gr.Button("Use example", elem_id="use-example", min_width=110)
                    with gr.Column(elem_classes=["dashboard-card", "files-card"]):
                        gr.Markdown("## Project files", elem_classes="card-heading")
                        generated = gr.Textbox(
                            label="Generated files", show_label=False, interactive=False, lines=3,
                            max_lines=8, container=False, placeholder="Files appear here as Coder writes them.",
                            elem_classes="file-list",
                        )
                        download = gr.DownloadButton(
                            label="Download generated project (ZIP)", interactive=False,
                            elem_id="project-download",
                        )
                with gr.Column(scale=3, min_width=460, elem_classes="dashboard-stack"):
                    with gr.Column(elem_classes=["dashboard-card", "workflow-card"]):
                        gr.Markdown("## Agent workflow", elem_classes="card-heading")
                        workflow = gr.HTML(render_workflow(), padding=False)
                        progress = gr.Textbox(
                            label="Workflow progress", show_label=False, interactive=False, lines=2,
                            max_lines=8, container=False, autoscroll=False, placeholder="Ready to generate.",
                            elem_classes="workflow-message",
                        )
                    with gr.Column(elem_classes=["dashboard-card", "outputs-card"]):
                        gr.Markdown("## Agent outputs", elem_classes="card-heading")
                        with gr.Tabs(elem_classes="agent-tabs"):
                            with gr.Tab("Planner"):
                                planner = gr.Textbox(
                                    label="Planner output", show_label=False, interactive=False,
                                    lines=11, max_lines=22, container=False,
                                    placeholder="The application plan appears here.", elem_classes="agent-output mono",
                                )
                            with gr.Tab("Architect"):
                                architect = gr.Textbox(
                                    label="Architect implementation steps", show_label=False,
                                    interactive=False, lines=11, max_lines=22, container=False,
                                    placeholder="Ordered implementation steps appear here.", elem_classes="agent-output",
                                )
                            with gr.Tab("Coder"):
                                coder = gr.Textbox(
                                    label="Coder execution status", show_label=False, interactive=False,
                                    lines=11, max_lines=22, container=False,
                                    placeholder="Completed file-writing steps appear here.", elem_classes="agent-output mono",
                                )

        def generate_from_prompt(prompt):
            yield from generate_project(prompt)

        def update_workflow(progress_message):
            return render_workflow(progress_message), gr.update(
                interactive=progress_message.startswith("Generation complete.")
            )

        generate.click(
            generate_from_prompt,
            inputs=requirements,
            outputs=[progress, planner, architect, coder, generated, download],
            api_name="generate",
            show_progress="minimal",
        )
        example.click(lambda: EXAMPLE_PROMPT, outputs=requirements, queue=False, api_name=False)
        progress.change(
            update_workflow, inputs=progress, outputs=[workflow, download],
            queue=False, api_name=False, show_progress="hidden",
        )
    return demo.queue()


if __name__ == "__main__":
    build_demo().launch(server_name="127.0.0.1", share=False, show_error=False)
