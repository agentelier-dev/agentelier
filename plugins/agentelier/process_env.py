"""Use the caller's configured tools in a direct marketplace installation."""

import os


def job_environment():
    # A parent Git command can point at an unrelated checkout or index.
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def agent_environment():
    return {**os.environ, "AGENT_RELAY_CHILD": "1"}


def app_environment():
    return None  # Inherit the signed-in client's local configuration.
