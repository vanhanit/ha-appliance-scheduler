"""Texts that are not translated by Home Assistant: labels and notifications."""

from __future__ import annotations

from typing import Final

from .domain.programs import Program

TEXTS: Final[dict[str, dict[str, str]]] = {
    "en": {
        "program": "Program {number}",
        "hours": "{hours} h {minutes} min",
        "minutes": "{minutes} min",
        "remote_off": "Remote start is off, so it cannot start by itself. "
        "Switch it on at the machine.",
        "no_start": "The machine did not start. Start it by hand.",
        "too_late": "There was not enough time left, so it was not started.",
    },
    "sv": {
        "program": "Program {number}",
        "hours": "{hours} h {minutes} min",
        "minutes": "{minutes} min",
        "remote_off": "Fjärrstart är av, så den kan inte starta själv. "
        "Slå på fjärrstart på maskinen.",
        "no_start": "Maskinen startade inte. Starta den för hand.",
        "too_late": "Det fanns inte tillräckligt med tid kvar, så den startades inte.",
    },
}


def text(language: str, key: str, **values: object) -> str:
    """Return a text in the language, or in English."""
    texts = TEXTS.get(language.split("-", maxsplit=1)[0], TEXTS["en"])
    return texts[key].format(**values)


def program_name(program: Program, language: str) -> str:
    """Return the name the user gave, or its number."""
    return program.name or text(language, "program", number=program.number)


def program_label(program: Program, language: str) -> str:
    """Return the name, energy and length of a program."""
    profile = program.profile
    energy = f"{sum(profile) / 60000:.1f}"
    if language.startswith("sv"):
        energy = energy.replace(".", ",")
    hours, minutes = divmod(len(profile), 60)
    length = text(
        language, "hours" if hours else "minutes", hours=hours, minutes=minutes
    )
    return f"{program_name(program, language)} · {energy} kWh · {length}"
