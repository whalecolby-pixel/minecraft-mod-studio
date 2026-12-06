"""Ask Claude to explain a crash or build error (optional; needs an Anthropic API key).

The key comes from Settings or the ANTHROPIC_API_KEY environment variable. Only the
crash text and a few project facts are sent, never other files.
"""

from __future__ import annotations

import os

MODEL = "claude-opus-5-5"
SYSTEM = (
    "You help a beginner Minecraft mod developer understand why their game or build crashed. "
    "Explain the cause in plain words in 2-4 short sentences, then give numbered, concrete steps "
    "to fix it in their project. Mention the exact mod, class, file or line when the log shows it. "
    "If the log is not enough to be sure, say what to check. Keep the whole answer under 250 words."
)


class AiUnavailable(RuntimeError):
    pass


def api_key(settings_key: str = "") -> str:
    return settings_key.strip() or os.environ.get("ANTHROPIC_API_KEY", "")


def explain(crash_text: str, project_facts: str, settings_key: str = "", local_findings: str = "") -> str:
    key = api_key(settings_key)
    if not key:
        raise AiUnavailable("Add an Anthropic API key in Settings (or set ANTHROPIC_API_KEY) to use Ask Claude.")
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover - dependency missing in an old install
        raise AiUnavailable("The 'anthropic' package is missing: run run.sh again to update the studio.") from exc

    client = anthropic.Anthropic(api_key=key)
    prompt = (f"Project: {project_facts}\n\n"
              + (f"The studio's own checks found:\n{local_findings}\n\n" if local_findings else "")
              + f"Crash or error log:\n<log>\n{crash_text}\n</log>")
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.AuthenticationError as exc:
        raise AiUnavailable("The Anthropic API key was rejected. Check it in Settings.") from exc
    except anthropic.RateLimitError as exc:
        raise AiUnavailable("Claude is rate limited right now. Try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise AiUnavailable(f"Claude API error ({exc.status_code}): {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise AiUnavailable("Could not reach the Claude API. Check your internet connection.") from exc
    if response.stop_reason == "refusal":
        raise AiUnavailable("Claude declined to answer this one.")
    return "\n".join(block.text for block in response.content if block.type == "text").strip()
