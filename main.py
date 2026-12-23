import gradio as gr

from agent.application import generate_project

EXAMPLE_PROMPT = (
    "Create a simple calculator web application with HTML, CSS and JavaScript. "
    "Include addition, subtraction, multiplication and division, and handle invalid input."
)


def build_demo():
    with gr.Blocks(title="Code Buddy", analytics_enabled=False) as demo:
        gr.Markdown("# Code Buddy\nGenerate an application with the Planner, Architect and Coder agents.")
        with gr.Row():
            with gr.Column(scale=2):
                requirements = gr.Textbox(
                    label="Application requirements", placeholder=EXAMPLE_PROMPT, lines=6
                )
                generate = gr.Button("Generate project", variant="primary")
                progress = gr.Textbox(label="Workflow progress", interactive=False, lines=4)
                generated = gr.Textbox(label="Generated files", interactive=False, lines=5)
                download = gr.File(label="Download generated project (ZIP)", interactive=False)
            with gr.Column(scale=3):
                planner = gr.Textbox(label="Planner output", interactive=False, lines=9)
                architect = gr.Textbox(label="Architect implementation steps", interactive=False, lines=9)
                coder = gr.Textbox(label="Coder execution status", interactive=False, lines=6)

        def generate_from_prompt(prompt):
            yield from generate_project(prompt)

        generate.click(
            generate_from_prompt,
            inputs=requirements,
            outputs=[progress, planner, architect, coder, generated, download],
            api_name="generate",
        )
    return demo.queue()


if __name__ == "__main__":
    build_demo().launch(server_name="127.0.0.1", share=False, show_error=False)
