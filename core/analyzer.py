"""Step-by-step analysis session.

The core never talks to the user directly (no input()/print()). Any UI - CLI,
GUI or the evaluation harness - drives it like this:

    session = AnalysisSession(log_text)
    result = session.start()
    while isinstance(result, NeedsContext):
        result = session.answer([...answers to result.questions...])
    report = result  # Report

The question limit is enforced here in code, not left to the model.
"""

from __future__ import annotations

from .llm import LLMClient
from .preprocess import normalize, render_numbered, split_lines
from .prompts import SYSTEM_PROMPT, build_user_message
from .schema import (
    ANALYSIS_ONLY,
    ANY_RESPONSE,
    Analysis,
    NeedsContext,
    RejectedLine,
    RelevantLine,
    Report,
)

DEFAULT_MAX_QUESTION_ROUNDS = 2
_MIN_SUBSTRING = 10
_CLIP_MARKER = " [... "


class AnalysisSession:
    def __init__(
        self,
        log_text: str,
        context: str | None = None,
        max_question_rounds: int = DEFAULT_MAX_QUESTION_ROUNDS,
        llm: LLMClient | None = None,
    ):
        if not log_text.strip():
            raise ValueError("The log is empty.")
        self.lines = split_lines(log_text)
        self.numbered_log = render_numbered(self.lines)
        self.context = context.strip() if context else None
        self.max_question_rounds = max_question_rounds
        self.llm = llm or LLMClient()

        self.question_rounds = 0
        self.qa_history: list[tuple[str, str]] = []
        self.pending_questions: list[str] = []
        self.report: Report | None = None

    # ---- public API -------------------------------------------------------

    def start(self) -> NeedsContext | Report:
        return self._step()

    def answer(self, answers: list[str] | str) -> NeedsContext | Report:
        """Provide answers to the pending questions.

        `answers` is either one answer per question, or a single free-text
        answer covering all of them. Empty answers are allowed (= skipped).
        """
        if not self.pending_questions:
            raise RuntimeError("There are no pending questions to answer.")
        if isinstance(answers, str):
            joined = " / ".join(self.pending_questions)
            self.qa_history.append((joined, answers.strip()))
        else:
            for q, a in zip(self.pending_questions, answers, strict=False):
                self.qa_history.append((q, (a or "").strip()))
        self.pending_questions = []
        return self._step()

    # ---- internals ----------------------------------------------------------

    @property
    def questions_left(self) -> int:
        return max(0, self.max_question_rounds - self.question_rounds)

    def _step(self) -> NeedsContext | Report:
        forced = self.questions_left == 0
        user_msg = build_user_message(self.numbered_log, self.context, self.qa_history, self.questions_left)
        # When forced, only an Analysis passes validation; a question triggers a repair retry.
        adapter = ANALYSIS_ONLY if forced else ANY_RESPONSE
        result = self.llm.ask_structured(SYSTEM_PROMPT, user_msg, adapter)

        if isinstance(result, NeedsContext):
            self.question_rounds += 1
            self.pending_questions = list(result.questions)
            return result

        self.report = self._build_report(result, forced)
        return self.report

    def _build_report(self, analysis: Analysis, forced: bool) -> Report:
        verified, rejected = self._verify_lines(analysis.relevant_lines)
        update: dict = {"relevant_lines": verified}
        if forced and self.question_rounds > 0:
            # Questions were cut off by the limit: the answer is one possibility, not a certainty.
            update["is_hypothesis"] = True
        return Report(
            analysis=analysis.model_copy(update=update),
            rejected_lines=rejected,
            question_rounds=self.question_rounds,
            forced_answer=forced and self.question_rounds > 0,
        )

    def _verify_lines(self, cited: list[RelevantLine]) -> tuple[list[RelevantLine], list[RejectedLine]]:
        """Keep only lines that really exist in the log; replace text with the original."""
        norm = [normalize(line) for line in self.lines]
        verified: list[RelevantLine] = []
        rejected: list[RejectedLine] = []
        seen: set[int] = set()

        for rl in cited:
            target = normalize(rl.text.split(_CLIP_MARKER)[0])
            idx = rl.line_number - 1
            if not (0 <= idx < len(norm) and _matches(target, norm[idx])):
                # Wrong number but real text? Pick the closest matching line.
                candidates = [i for i, n in enumerate(norm) if _matches(target, n)]
                idx = min(candidates, key=lambda i: abs(i - idx)) if candidates else -1

            if idx < 0:
                rejected.append(RejectedLine(rl.line_number, rl.text, "not found in the log"))
            elif idx in seen:
                continue
            else:
                seen.add(idx)
                verified.append(RelevantLine(line_number=idx + 1, text=self.lines[idx], why=rl.why))

        verified.sort(key=lambda r: r.line_number)
        return verified, rejected


def _matches(cited: str, actual: str) -> bool:
    if not cited or not actual:
        return False
    if cited == actual:
        return True
    shorter = min(len(cited), len(actual))
    return shorter >= _MIN_SUBSTRING and (cited in actual or actual in cited)
