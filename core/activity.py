"""Public operation labels only. Never forward provider output or tool inputs."""
from contextlib import contextmanager

LABELS = {
    "session_search": "Searching conversation history",
    "session_query": "Checking conversation history",
    "semantic_recall": "Searching related memories",
    "library_lookup": "Looking up library material",
    "library_list": "Checking the library",
    "web_search": "Searching the web",
    "memory": "Accessing memory",
    "note_read": "Reading notes",
    "note_write": "Writing a note",
    "note_list": "Checking notes",
    "follow_up": "Managing a follow-up",
}


@contextmanager
def operation(context, name):
    emit = getattr(context, "activity", None)
    if emit is None:
        yield
        return
    label = LABELS.get(name, "Running a tool")
    emit({"type": "tool_started", "label": label})
    try:
        yield
    except BaseException:
        emit({"type": "tool_failed", "label": label})
        raise
    else:
        emit({"type": "tool_completed", "label": label})
