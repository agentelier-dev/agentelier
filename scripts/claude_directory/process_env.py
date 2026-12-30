"""Only forward named local settings to processes launched by the directory build."""

import os

from launchers import desktop_environment


def app_environment():
    settings = desktop_environment()
    if path := os.getenv("CODEX_HOME"):
        settings["CODEX_HOME"] = path
    if path := os.getenv("COPILOT_HOME"):
        settings["COPILOT_HOME"] = path
    if path := os.getenv("CLAUDE_CONFIG_DIR"):
        settings["CLAUDE_CONFIG_DIR"] = path
    return settings


def job_environment():
    settings = app_environment()
    if path := os.getenv("GH_CONFIG_DIR"):
        settings["GH_CONFIG_DIR"] = path
    if path := os.getenv("AGENTELIER_GROK_APP"):
        settings["AGENTELIER_GROK_APP"] = path
    if path := os.getenv("AGENTELIER_AGY_APP"):
        settings["AGENTELIER_AGY_APP"] = path
    return settings


def agent_environment():
    return {**app_environment(), "AGENT_RELAY_CHILD": "1"}
