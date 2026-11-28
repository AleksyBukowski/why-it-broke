"""Why It Broke - entry point.

    python main.py path/to/app.log
    python main.py path/to/app.log --context "Docker Compose on Ubuntu 22.04"
    type app.log | python main.py
    python main.py            # paste the log interactively
"""

from __future__ import annotations

import argparse
import sys

from core.analyzer import DEFAULT_MAX_QUESTION_ROUNDS


def main() -> int:
    parser = argparse.ArgumentParser(prog="why-it-broke", description="Explain why your app broke, from its logs.")
    parser.add_argument("log", nargs="?", help="Path to a log file. Omit to read from stdin or paste interactively.")
    parser.add_argument("-c", "--context", help="Where the log comes from, OS, what you were doing, etc.")
    parser.add_argument("-q", "--max-questions", type=int, default=DEFAULT_MAX_QUESTION_ROUNDS,
                        help=f"Max rounds of clarifying questions (default: {DEFAULT_MAX_QUESTION_ROUNDS}).")
    parser.add_argument("-m", "--model", help="Groq model id (default: GROQ_MODEL env or built-in default).")
    parser.add_argument("--json", action="store_true", help="Print the final report as JSON.")
    parser.add_argument("--gui", action="store_true", help="Open the desktop window (coming in stage 2).")
    args = parser.parse_args()

    if args.gui:
        print("The GUI is coming in stage 2.")
        return 0

    from ui.cli import run
    return run(args.log, args.context, args.max_questions, args.model, args.json)


if __name__ == "__main__":
    sys.exit(main())
