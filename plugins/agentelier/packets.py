# ABOUTME: Builds a short desktop handover from sender-selected visible message positions.
# ABOUTME: Pages linked evidence on demand with byte offsets that preserve line endings.

import codecs
import json
import re
from io import BytesIO
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agy_desktop import packet_dir
from jobs import read_job, read_json, write_json

PAGE_BYTES = 16000
EXCERPT_CHARS = 400


class Highlight(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    number: int = Field(
        description="Position among this role's messages. 1 is first, -1 is last.",
        strict=True,
    )
    offset: int = Field(
        default=0,
        ge=0,
        strict=True,
        description="Character offset within the visible message.",
    )

    @field_validator("number")
    @classmethod
    def nonzero(cls, value):
        if not value:
            raise ValueError("Message numbers start at 1 or -1.")
        return value


def excerpts(messages, highlights):
    positions = {"user": [], "assistant": []}
    for i, message in enumerate(messages):
        if message.get("phase") != "commentary":
            positions[message["role"]].append(i)
    if highlights is None:
        highlights = [
            dict(role=role, number=-1) for role, indices in positions.items() if indices
        ]
    selected = {}
    for item in highlights:
        ref = Highlight.model_validate(item)
        try:
            index = positions[ref.role][
                ref.number - 1 if ref.number > 0 else ref.number
            ]
        except IndexError:
            raise ValueError(
                f"No visible {ref.role} message at position {ref.number}."
            ) from None
        text = messages[index]["text"]
        if ref.offset >= len(text):
            raise ValueError("Excerpt starts beyond the visible message.")
        end = ref.offset + EXCERPT_CHARS
        selected[index, ref.offset] = dict(
            section=f"message-{index + 1}",
            role=ref.role,
            offset=ref.offset,
            text=text[ref.offset : end],
            partial=ref.offset > 0 or end < len(text),
        )
    return [selected[key] for key in sorted(selected)]


def publish(folder, context, messages, highlights=None):
    # The full point-in-time snapshot remains local. Only the brief seeds a new session.
    links = {
        key: (folder / f"{key}.json").as_uri()
        for key in ("history", "context", "brief")
    }
    brief = dict(
        run_id=folder.name,
        kind=context["kind"],
        source=context["source"],
        source_session=context["source_session"],
        original=context["original"],
        workspace=context["workspace"],
        summary=context["summary"],
        next_steps=context["next_steps"],
        highlights=excerpts(messages, highlights) if messages is not None else [],
        message_count=len(messages) if messages is not None else 0,
        context=links["context"],
    )
    if checkout := context.get("checkout"):
        brief.update(branch=checkout.get("branch"), head=checkout.get("head"))
    if previous := context.get("previous"):
        brief["previous_id"] = previous["run_id"]
    context.update(brief=links["brief"], message_count=brief["message_count"])
    if messages is not None:
        context["history"] = brief["history"] = links["history"]
        write_json(folder / "history.json", messages)
    write_json(folder / "context.json", context)
    write_json(folder / "brief.json", brief)
    return brief


SECTIONS = {
    "brief": "brief.json",
    "context": "context.json",
    "history": "history.json",
    "report": "report.json",
    "patch": "changes.patch",
    **{key: f"{key}.patch" for key in ("staged", "unstaged", "untracked")},
    **{f"test-{n}": f"test-{n}.log" for n in range(1, 13)},
}


def _open_section(folder, section):
    message = re.fullmatch(r"message-([1-9][0-9]{0,8})", section)
    name = "history" if message else section
    if name not in SECTIONS:
        raise ValueError("Unknown Relay section.")
    path = folder / SECTIONS[name]
    if not path.is_file() or path.is_symlink():
        raise ValueError("That section is not available for this run.")
    if message:
        messages = read_json(path)
        index = int(message[1]) - 1
        if index >= len(messages):
            raise ValueError("No visible message with that number.")
        return BytesIO(json.dumps(messages[index], ensure_ascii=False).encode())
    if name == "report":
        # Reconcile a dead job with the same lock used by check() before reading.
        read_job(folder.name)
    return path.open("rb")


def context_page(run_id, section, offset):
    with _open_section(packet_dir(run_id), section) as stream:
        if not 0 <= offset <= stream.seek(0, 2):
            raise ValueError("Offset is beyond the requested section.")
        stream.seek(offset)
        chunk = stream.read(PAGE_BYTES)
        more = bool(stream.read(1))
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    text = decoder.decode(chunk, final=not more)
    buffered, _ = decoder.getstate()
    end = offset + len(chunk) - len(buffered)
    return dict(section=section, content=text, next_offset=end if more else None)
