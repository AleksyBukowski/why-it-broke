"""Console interface. Only renders results and collects answers; all logic lives in core."""

from __future__ import annotations

import json
import sys

from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from core.analyzer import AnalysisSession
from core.llm import LLMClient, LLMError
from core.schema import NeedsContext, Report

console = Console()

CONFIDENCE_COLORS = {"low": "red", "medium": "yellow", "high": "green"}


def read_log(path: str | None) -> str:
    if path:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    if not sys.stdin.isatty():
        return sys.stdin.read()
    console.print("[bold]Paste your log below and press Enter.[/] "
                  "[dim](Alt+Enter adds a new line when typing by hand, Ctrl+C cancels.)[/]")
    return paste_prompt()


def _paste_bindings() -> KeyBindings:
    kb = KeyBindings()

    @kb.add("enter")
    def _(event):
        # A pasted log arrives as one bracketed-paste event, so its own newlines never
        # reach this handler: Enter is only the user's "submit".
        if event.current_buffer.text.strip():
            event.current_buffer.validate_and_handle()

    @kb.add("escape", "enter")
    def _(event):
        event.current_buffer.insert_text("\n")

    return kb


def paste_prompt(input=None, output=None) -> str:
    session = PromptSession(multiline=True, key_bindings=_paste_bindings(), input=input, output=output)
    return session.prompt("> ", prompt_continuation="  ")


def ask_questions(result: NeedsContext) -> list[str]:
    console.print(
        Panel(escape(result.missing), title="I need a bit more context", border_style="cyan", title_align="left")
    )
    console.print("[dim]Press Enter to skip a question.[/]")
    return [Prompt.ask(f"[cyan]{i}.[/] {escape(q)}", default="", show_default=False)
            for i, q in enumerate(result.questions, 1)]


def render_report(report: Report) -> None:
    a = report.analysis
    color = CONFIDENCE_COLORS[a.confidence]

    console.print()
    console.print(Panel(f"[bold]{escape(report.headline)}[/]", border_style=color))

    meta = f"Confidence: [{color}]{a.confidence}[/]   Category: [magenta]{a.error_category}[/]"
    console.print(meta)
    if a.is_hypothesis:
        note = " (question limit reached)" if report.forced_answer else ""
        console.print(f"[yellow]⚠ This is a hypothesis - one of the possible causes, not a confirmed one{note}.[/]")

    console.print("\n[bold]Probable cause[/]")
    console.print(escape(a.probable_cause))

    console.print("\n[bold]Relevant lines[/]")
    if a.relevant_lines:
        table = Table(show_header=False, box=None, padding=(0, 1))
        table.add_column(style="red", overflow="fold")
        table.add_column(style="dim", no_wrap=True)
        for rl in a.relevant_lines:
            table.add_row(f"▸ {escape(rl.text.strip())}", f"(line {rl.line_number})")
            table.add_row(f"  [dim italic]{escape(rl.why)}[/]", "")
        console.print(table)
    else:
        console.print("[dim]No cited line could be verified against the log.[/]")

    console.print("\n[bold]Diagnostic steps[/]")
    for i, step in enumerate(a.diagnostic_steps, 1):
        console.print(f"  {i}. {escape(step)}")

    if a.assumptions:
        console.print("\n[bold]Assumptions[/]")
        for item in a.assumptions:
            console.print(f"  • {escape(item)}")

    if report.rejected_lines:
        console.print(
            f"\n[dim]Discarded {len(report.rejected_lines)} cited line(s) that do not exist in the log.[/]"
        )


def run(path: str | None, context: str | None, max_questions: int, model: str | None, as_json: bool) -> int:
    try:
        log_text = read_log(path)
        session = AnalysisSession(log_text, context=context, max_question_rounds=max_questions,
                                  llm=LLMClient(model=model))
    except (KeyboardInterrupt, EOFError):
        console.print("[dim]Cancelled.[/]")
        return 130
    except (OSError, ValueError, LLMError) as exc:
        console.print(f"[red]Error:[/] {escape(str(exc))}")
        return 1

    try:
        with console.status("Reading the log..."):
            result = session.start()
        while isinstance(result, NeedsContext):
            answers = ask_questions(result)
            with console.status("Thinking..."):
                result = session.answer(answers)
    except (KeyboardInterrupt, EOFError):
        console.print("[dim]Cancelled.[/]")
        return 130
    except LLMError as exc:
        console.print(f"[red]Error:[/] {escape(str(exc))}")
        return 1

    if as_json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        render_report(result)
    return 0
