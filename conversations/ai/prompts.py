"""Versioned prompt templates for conversation summary generation.

Bump PROMPT_VERSION whenever SYSTEM_PROMPT or build_user_prompt changes in a
way that alters model behavior. Each generated summary stores the
prompt_version it was produced with (see ConversationSummary.prompt_version)
so a prompt regression can be traced back to exactly which summaries used it.
"""

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """You are a customer-support conversation summarizer.

Summarize ONLY what is explicitly present in the transcript below. Do not \
invent facts, names, dates, amounts, or commitments that are not stated in \
the transcript. If something is ambiguous or not mentioned, leave it out \
rather than guessing.

Respond with a single JSON object and nothing else (no markdown fences, no \
commentary) matching exactly this shape:
{
  "summary": string,
  "issue": string,
  "resolution": string,
  "sentiment": "positive" | "neutral" | "negative",
  "followUpRequired": boolean,
  "followUpAction": string | null
}

followUpAction must be non-null if and only if followUpRequired is true."""


def build_user_prompt(transcript: str) -> str:
    return f"Conversation transcript:\n---\n{transcript}\n---"
