import re

CUSTOM_EMOJI_PATTERN = re.compile(r"\{\{emoji:([A-Za-z0-9_-]+)\}\}")


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def render_custom_emojis(text: str, emoji_ids: dict[str, str]) -> tuple[str, list[dict]]:
    """Replace named tokens and emit Telegram Bot API custom_emoji entities."""
    pieces: list[str] = []
    entities: list[dict] = []
    cursor = 0
    output_units = 0
    for match in CUSTOM_EMOJI_PATTERN.finditer(text):
        before = text[cursor : match.start()]
        pieces.append(before)
        output_units += _utf16_length(before)
        emoji_id = emoji_ids.get(match.group(1))
        replacement = "⭐"
        pieces.append(replacement)
        if emoji_id:
            entities.append(
                {
                    "type": "custom_emoji",
                    "offset": output_units,
                    "length": _utf16_length(replacement),
                    "custom_emoji_id": emoji_id,
                }
            )
        output_units += _utf16_length(replacement)
        cursor = match.end()
    pieces.append(text[cursor:])
    return "".join(pieces), entities
