from pathlib import Path

from app.extraction.client import ChatMessage

PROMPTS_DIR = Path(__file__).parent / "prompts"

REPAIR_INSTRUCTION = (
    "Your previous answer was not valid for the required json shape: {error}. "
    "Return the corrected json object only. The same rules apply: copy values as written, "
    "never calculate or fill in missing values."
)


def load_prompt(version: str) -> str:
    """Read prompts/extract_{version}.md; a missing version raises FileNotFoundError."""
    return (PROMPTS_DIR / f"extract_{version}.md").read_text(encoding="utf-8")


def build_messages(system_prompt: str, invoice_text: str) -> list[ChatMessage]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": invoice_text},
    ]


def build_repair_messages(
    first: list[ChatMessage], bad_content: str, error: str
) -> list[ChatMessage]:
    return [
        *first,
        {"role": "assistant", "content": bad_content},
        {"role": "user", "content": REPAIR_INSTRUCTION.format(error=error)},
    ]
