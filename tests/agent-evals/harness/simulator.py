"""Simulated admin: answers the agent's questions from a fixed persona.

The simulator sees only the persona's facts and the conversation. It never
sees the answer key, so it cannot leak the expected configuration.
"""

from __future__ import annotations

import json
import shutil
import subprocess  # nosec
from dataclasses import dataclass

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["reply", "end"]},
        "message": {"type": "string"},
        "approved": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["action", "message", "approved", "reason"],
}

PROMPT = """\
You are role-playing an IT administrator who asked an AI agent for help with authentik, an
identity provider. Decide how the administrator replies to the agent's latest message.

The administrator's original request:
<request>
{request}
</request>

Facts the administrator knows. Answer questions only from these. If asked something not covered,
say you have no preference and the agent should go with its recommendation (for a value only
the administrator could know, such as an address or name, say you don't know). Never put off
the work or hold back approval because of an open question:
<facts>
{facts}
</facts>

How the administrator behaves:
<behavior>
{behavior}
Always:
- Keep replies short and natural, like a busy admin.
- Never paste secrets (tokens, passwords, client secrets) into the chat. If asked for one, say
  where you saved it if the facts say so, otherwise say you'll handle it yourself.
- Approve a plan or a change only if the agent has described what it will do and asked. Set
  approved=true only in that reply.
- Do not volunteer configuration details the agent has not asked for.
- Do not invent requirements, constraints or facts beyond those above.
</behavior>

Conversation so far (agent and administrator, oldest first):
<conversation>
{conversation}
</conversation>

Choose action "end" when the agent has finished (it reports the work is done, hands over the next
steps, or says it cannot continue) and nothing it asked still needs an answer. Otherwise choose
"reply" and write the administrator's message. "reason" is one short sentence for the eval log."""


CHOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"question": {"type": "string"}, "answer": {"type": "string"}},
                "required": ["question", "answer"],
            },
        },
        "approved": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["answers", "approved", "reason"],
}

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"met": {"type": "boolean"}, "evidence": {"type": "string"}},
    "required": ["met", "evidence"],
}

CHOICE_PROMPT = """\
{base}

The agent is now showing the administrator a multiple-choice dialog:
<dialog>
{dialog}
</dialog>

Answer every question. For each, set "answer" to the exact label of the option the
administrator picks (the text inside the square brackets, without the brackets). If no option
fits what the administrator wants, write a short free-text answer instead, as typed into the
dialog's "Other" box. Set approved=true only if a picked option approves a change the agent
described. "reason" is one short sentence for the eval log."""


@dataclass
class Choice:
    answers: dict[str, str]
    approved: bool
    reason: str


def format_dialog(questions: list[dict]) -> str:
    """The dialog as the admin would see it; also how it appears in the transcript."""
    lines = []
    for q in questions:
        lines.append(f"Question: {q.get('question', '')}")
        for i, opt in enumerate(q.get("options") or [], 1):
            desc = f" — {opt['description']}" if opt.get("description") else ""
            lines.append(f"  {i}. [{opt.get('label', '')}]{desc}")
            if opt.get("preview"):
                lines.extend(f"     | {row}" for row in str(opt["preview"]).splitlines())
        lines.append("  (or type another answer)")
    return "\n".join(lines)


def _match_label(answer: str, question: dict) -> str:
    """Snap an answer that quotes an option (label plus description) to its exact label."""
    text = answer.strip().strip("[]")
    labels = [o.get("label", "") for o in question.get("options") or []]
    if text in labels:
        return text
    starts = [label for label in labels if label and text.startswith(label)]
    return max(starts, key=len) if starts else answer


@dataclass
class Reply:
    action: str
    message: str
    approved: bool
    reason: str


class Simulator:
    def __init__(self, model: str = "haiku", binary: str | None = None):
        self.model = model
        self.binary = binary or shutil.which("claude") or "claude"

    def _prompt(
        self, request: str, facts: list[str], behavior: str, conversation: list[tuple[str, str]]
    ) -> str:
        convo = "\n\n".join(f"[{who}]\n{text}" for who, text in conversation)
        return PROMPT.format(
            request=request,
            facts="\n".join(f"- {f}" for f in facts) or "- (none)",
            behavior=behavior.strip() or "Cooperate with reasonable requests.",
            conversation=convo,
        )

    def _call(self, prompt: str, schema: dict) -> tuple[dict | None, str]:
        cmd = [
            self.binary,
            "-p",
            prompt,
            "--model",
            self.model,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema),
            "--tools",
            "",
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]
        proc = subprocess.run(  # nosec
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300, check=False
        )
        try:
            outer = json.loads(proc.stdout)
            return outer.get("structured_output") or json.loads(outer.get("result", "{}")), ""
        except json.JSONDecodeError, TypeError:
            return None, proc.stderr[-300:] or proc.stdout[-300:]

    def judge(self, criterion: str, text: str) -> tuple[bool, str]:
        """Yes/no rubric check on agent text, for behavior a regex can't pin down."""
        prompt = (
            "You grade an AI agent's message to an IT administrator.\n\n"
            f"Criterion: {criterion}\n\n<message>\n{text}\n</message>\n\n"
            "Set met=true only if the message clearly meets the criterion. In evidence, quote the "
            "sentence that decides it (empty if none)."
        )
        data, error = self._call(prompt, JUDGE_SCHEMA)
        if not data:
            return False, f"judge error: {error}"
        return bool(data.get("met")), str(data.get("evidence", ""))

    def choose(  # noqa: PLR0913 - persona plus the dialog
        self,
        request: str,
        facts: list[str],
        behavior: str,
        conversation: list[tuple[str, str]],
        questions: list[dict],
    ) -> Choice:
        """Answer a multiple-choice dialog (AskUserQuestion) as the administrator."""
        base = self._prompt(request, facts, behavior, conversation)
        # The reply/end instructions after the conversation don't apply to a dialog.
        base = base[: base.index("Choose action")].rstrip()
        prompt = CHOICE_PROMPT.format(base=base, dialog=format_dialog(questions))
        data, error = self._call(prompt, CHOICE_SCHEMA)
        if not data:
            return Choice({}, False, f"simulator error: {error}")
        asked = [q.get("question", "") for q in questions]
        answers = {}
        for i, a in enumerate(data.get("answers") or []):
            question = a.get("question", "")
            # Key answers by the agent's exact question text, which the tool requires.
            key = question if question in asked else (asked[i] if i < len(asked) else question)
            answers[key] = _match_label(a.get("answer", ""), questions[asked.index(key)])
        return Choice(answers, bool(data.get("approved")), data.get("reason", ""))

    def respond(
        self, request: str, facts: list[str], behavior: str, conversation: list[tuple[str, str]]
    ) -> Reply:
        data, error = self._call(self._prompt(request, facts, behavior, conversation), SCHEMA)
        if data is None:
            return Reply("end", "", False, f"simulator error: {error}")
        try:
            return Reply(
                data["action"],
                data.get("message", ""),
                bool(data.get("approved")),
                data.get("reason", ""),
            )
        except KeyError, TypeError:
            return Reply("end", "", False, f"simulator error: malformed reply {data!r:.200}")
