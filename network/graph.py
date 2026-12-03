"""The JSON the Netzwerk page draws (``static/js/network-graph.js``).

Nodes: every main character (favourite), every character a connection still
points at although it is no longer a favourite, and every figure. A
character's sheet link is only included for its own owner -- the sheet itself
stays private, only name and player are shared.
"""
from __future__ import annotations

from django.urls import reverse

from sheets.models import CharacterSheet

from .models import NetworkFigure
from .nodes import (
    character_key,
    character_name,
    figure_key,
    figure_name,
    links_with_ends,
    main_characters,
    player_name,
)


def _character_node(character: CharacterSheet, user) -> dict:
    own = character.owner_id == user.id
    return {
        "id": character_key(character),
        "kind": "main" if character.is_favorite else "character",
        "label": character_name(character),
        "player": player_name(character),
        "url": reverse("sheets:character_detail", args=[character.pk]) if own else "",
    }


def _end_key(figure: NetworkFigure | None, character: CharacterSheet | None) -> str:
    return figure_key(figure) if figure is not None else character_key(character)


def graph_data(user) -> dict:
    links = list(links_with_ends().order_by("created_at", "id"))
    characters = {c.pk: c for c in main_characters()}
    for link in links:
        for character in (link.source_character, link.target_character):
            if character is not None:
                characters.setdefault(character.pk, character)

    nodes = [_character_node(c, user) for c in characters.values()]
    nodes += [
        {
            "id": figure_key(figure),
            "kind": "figure",
            "label": figure_name(figure),
            "faction": figure.faction,
            "metAt": figure.met_at,
            "description": figure.description,
            "url": reverse("network:figure_detail", args=[figure.pk]),
        }
        for figure in NetworkFigure.objects.order_by("name", "id")
    ]
    edges = [
        {
            "id": str(link.pk),
            "from": _end_key(link.source_figure, link.source_character),
            "to": _end_key(link.target_figure, link.target_character),
            "label": link.relation,
        }
        for link in links
    ]
    return {"nodes": nodes, "edges": edges}
