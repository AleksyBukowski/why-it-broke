# Why It Broke

Turn a long, messy application log into:

- the lines that actually matter,
- the most likely cause,
- concrete diagnostic steps.

If the log alone is not enough, the app asks a few clarifying questions first, for example where the log comes from, the code that triggered the error, or the OS. The number of question rounds is limited, so it never loops forever. When the limit is reached, it gives the most likely cause and marks it as a hypothesis.

Powered by an LLM on [Groq](https://console.groq.com).

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # then put your GROQ_API_KEY in .env
```

## Usage

```powershell
python main.py samples\python_keyerror.log
python main.py samples\ambiguous_exit_137.log          # will ask for context
python main.py samples\nginx_502.log -c "Ubuntu 24.04, gunicorn behind nginx"
python main.py samples\long_spring_permission.log --json
Get-Content app.log | python main.py
python main.py                                          # paste a log, then press Enter
```

Options: `-c/--context`, `-q/--max-questions` (default 2), `-m/--model`, `--json`.

## How it works

```
core/         logic, no user I/O
  schema.py      Pydantic models of the response (NeedsContext | Analysis) and the final Report
  preprocess.py  internal L<n>: line numbering, trimming of long logs
  prompts.py     explicit prompt template with constraints
  llm.py         Groq client: JSON mode, temperature 0, one repair retry on invalid output
  analyzer.py    AnalysisSession: question loop with a hard limit, verification of cited lines
ui/
  cli.py         console interface (rich)
samples/      demo logs
eval/         evaluation harness (stage 2)
```

Guardrails enforced in code, not only in the prompt:

- **Cited lines are verified.** The model sees `L<n>:` prefixes and returns a number and the line's text. The code checks that the line really exists and always shows the user the original text from the log. Lines that cannot be matched are discarded.
- **Question limit.** After `max_question_rounds`, only a final analysis is accepted, and it is marked as a hypothesis.
- **Schema validation.** Every response is validated with Pydantic. On a mismatch, the error is sent back to the model once to fix.
