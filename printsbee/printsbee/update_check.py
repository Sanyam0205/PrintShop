"""Update checking is disabled: this build never contacts an external release feed."""

latest_version: str | None = None


def is_newer(candidate: str, current: str) -> bool:  # noqa: ARG001
    """Always False; update checks are disabled."""
    return False


def is_update_available() -> bool:
    """Always False; update checks are disabled."""
    return False




def schedule_tasks(_scheduler: object) -> None:
    """No-op; nothing to schedule."""
