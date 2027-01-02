"""Switch the browser's direct-chat persona at a turn boundary."""
import re

from core.persona import MessageContext, get_companion_agent


def choices(context: MessageContext) -> dict[str, str]:
    if context.platform != "command" or context.audience != "private":
        return {}
    roles = get_companion_agent(context.agent_id).get("personas", {})
    return {"default": "Default", **{
        key: role.get("name", key) for key, role in roles.items() if key != "default"
    }}


def switch_persona(context: MessageContext, name: str) -> str:
    options = choices(context)
    if not options:
        return "Persona switching is available only in Command Center direct chat."
    matches = [key for key, label in options.items() if label.casefold() == name.casefold()]
    if len(matches) != 1:
        return "Choose a unique persona using Active Companion. Available names: " + ", ".join(options.values())
    # Only accept standalone requests from the current typed message. Never
    # authorize a switch from history, retrieved text or an uploaded document.
    pattern = (
        r"(?:(?:can|could|would) you )?(?:please[ ,]+)?"
        r"(?:/persona|switch(?: back)? to|change to|become|play as|roleplay as|use|be) "
        r"(?:the )?(?:persona )?" + re.escape(name) +
        r"(?: persona)?(?:,? please)?[.!?]*"
    )
    if not re.fullmatch(pattern, context.switch_request.strip(), re.IGNORECASE):
        return f"No change. Ask the user to send “Switch to {name}” as a separate message."
    context.next_persona_id = matches[0]
    mode = get_companion_agent(context.agent_id).get("personas", {}).get(matches[0], {}).get("memory", "shared")
    return f"Selected {options[matches[0]]} for your next message. Memory mode: {mode}."
