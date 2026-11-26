"""Helpers for building welcome messages."""


def ensure_roles_directive(message: str, roles_channel_id: str) -> str:
    """Append a roles-channel call-to-action when the message lacks it.

    Every new member must be told where to pick roles, regardless of what the
    AI generated or whether the static fallback was used.
    """
    channel_id = (roles_channel_id or "").strip()
    if not channel_id or channel_id in message:
        return message
    return (
        f"{message.rstrip()}\n\n"
        f"🎭 **Pick your roles in <#{channel_id}>** - you have to grab them "
        "before the rest of the server unlocks. No roles, no degeneracy. 💀"
    )
