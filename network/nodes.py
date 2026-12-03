"""The nodes of the network and how forms and the graph refer to them.

A node is a main character (a player's favourite character sheet) or a side
figure. Forms and the graph JSON address both kinds with one string key:
``c:<uuid>`` for a character sheet, ``f:<uuid>`` for a figure.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from django.db.models import QuerySet

from sheets.models import CharacterSheet
from sheets.textsafety import display_text

from .models import NetworkFigure, NetworkLink

CHARACTER_PREFIX = "c"
FIGURE_PREFIX = "f"
NO_CONNECTION = ""
NO_CONNECTION_LABEL = "keine"
UNNAMED_CHARACTER = "Unbenannter Charakter"
UNNAMED_FIGURE = "Unbenannte Figur"
UNKNOWN_PLAYER = "Unbekannt"

#: Sheet columns the network never loads: they stay private to the sheet's owner.
_PRIVATE_SHEET_COLUMNS = ("values", "field_versions")


def character_key(character: CharacterSheet) -> str:
    return f"{CHARACTER_PREFIX}:{character.pk}"


def figure_key(figure: NetworkFigure) -> str:
    return f"{FIGURE_PREFIX}:{figure.pk}"


def safe_label(value, fallback: str) -> str:
    """``value`` as a label that is safe to render and never blank.

    Unencodable code points (lone surrogates) become U+FFFD and invisible or
    control characters are dropped (:func:`~sheets.textsafety.display_text`);
    a name that is empty or only whitespace afterwards gives ``fallback``.
    """
    return str(display_text(value or "")).strip() or fallback


def character_name(character: CharacterSheet) -> str:
    return safe_label(character.display_name, UNNAMED_CHARACTER)


def figure_name(figure: NetworkFigure) -> str:
    return safe_label(figure.name, UNNAMED_FIGURE)


def player_name(character: CharacterSheet) -> str:
    """The owning player's name, cleaned like a label."""
    return safe_label(character.owner.username, UNKNOWN_PLAYER)


def character_label(character: CharacterSheet) -> str:
    """"Name (player)" -- names alone may repeat across players."""
    return f"{character_name(character)} ({player_name(character)})"


def main_characters() -> QuerySet[CharacterSheet]:
    """Every player's favourite: the main nodes, visible to every user.

    Only the columns the network shows are loaded -- never ``values``, which
    stay private to the sheet's owner.
    """
    return (
        CharacterSheet.objects.filter(is_favorite=True)
        .select_related("owner")
        .only("id", "display_name", "is_favorite", "owner__id", "owner__username")
        .order_by("display_name", "id")
    )


def links_with_ends() -> QuerySet[NetworkLink]:
    """Connections with both ends joined in, for labels and the graph.

    Like :func:`main_characters`, a linked character sheet is loaded without
    its private columns.
    """
    return NetworkLink.objects.select_related(
        "source_figure", "target_figure", "source_character__owner", "target_character__owner"
    ).defer(
        *(
            f"{end}_character__{column}"
            for end in ("source", "target")
            for column in _PRIVATE_SHEET_COLUMNS
        )
    )


def node_choices(*, include_none: bool) -> list:
    """Choices for a "Verbindung zu" dropdown: main characters, then figures."""
    mains = [(character_key(c), character_label(c)) for c in main_characters()]
    figures = [
        (figure_key(f), figure_name(f))
        for f in NetworkFigure.objects.only("id", "name").order_by("name", "id")
    ]
    choices: list = [(NO_CONNECTION, NO_CONNECTION_LABEL)] if include_none else []
    if mains:
        choices.append(("Hauptcharaktere", mains))
    if figures:
        choices.append(("Nebenfiguren", figures))
    return choices


@dataclass(frozen=True)
class NodeRef:
    """A resolved node key: exactly one of ``character`` / ``figure`` is set."""

    character: CharacterSheet | None = None
    figure: NetworkFigure | None = None


def resolve(key: str) -> NodeRef | None:
    """The node a dropdown key names, or ``None`` if it is not selectable.

    Only main characters (favourites) can be picked; a character that is not
    a favourite is not part of the network's choices.
    """
    prefix, _, raw_id = (key or "").partition(":")
    try:
        pk = uuid.UUID(raw_id)
    except ValueError:
        return None
    if prefix == CHARACTER_PREFIX:
        character = main_characters().filter(pk=pk).first()
        return NodeRef(character=character) if character else None
    if prefix == FIGURE_PREFIX:
        figure = NetworkFigure.objects.filter(pk=pk).first()
        return NodeRef(figure=figure) if figure else None
    return None
