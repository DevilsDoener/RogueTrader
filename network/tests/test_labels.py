"""Node labels: never blank, never unencodable (lone surrogates)."""
from __future__ import annotations

import pytest
from django.template import Context, Template

from network.graph import _character_node
from network.models import NetworkFigure
from network.nodes import character_label, character_name, figure_name, player_name
from sheets.models import CharacterSheet


def _unsaved(owner, display_name):
    """A character with a name SQLite would refuse to store: only the label
    code is under test, so it is never saved."""
    return CharacterSheet(owner=owner, display_name=display_name, is_favorite=True)


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["\ud800", "a\udfffb", "\ud83d"])
def test_a_lone_surrogate_in_a_name_is_replaced_not_raised(owner, name):
    character = _unsaved(owner, name)
    label = character_name(character)
    assert "�" in label
    label.encode("utf-8")
    character_label(character).encode("utf-8")
    node = _character_node(character, owner)
    for value in node.values():
        value.encode("utf-8")


@pytest.mark.django_db
def test_a_lone_surrogate_in_a_player_name_is_replaced(user_factory):
    player = user_factory(username="plain")
    player.username = "x\ud800y"
    character = _unsaved(player, "Lucian")
    assert player_name(character) == "x�y"
    character_label(character).encode("utf-8")


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["", "   ", "\t​ ", "‮"])
def test_a_blank_name_gets_the_fallback_label(owner, name):
    assert character_name(_unsaved(owner, name)) == "Unbenannter Charakter"
    assert figure_name(NetworkFigure(name=name)) == "Unbenannte Figur"


@pytest.mark.django_db
def test_a_blank_player_name_gets_a_fallback(user_factory):
    player = user_factory(username="plain")
    player.username = "  "
    assert player_name(_unsaved(player, "Lucian")) == "Unbekannt"


@pytest.mark.django_db
def test_ordinary_names_are_unchanged(owner):
    assert character_name(_unsaved(owner, "  Lucian von Bräu ")) == "Lucian von Bräu"
    assert figure_name(NetworkFigure(name="Elias Voss")) == "Elias Voss"


@pytest.mark.django_db
def test_graph_json_and_page_label_a_whitespace_name_with_the_fallback(
    client, owner, character_factory
):
    character = character_factory(owner=owner, display_name="   ", is_favorite=True)
    client.force_login(owner)

    nodes = client.get("/network/graph.json").json()["nodes"]
    assert [n["label"] for n in nodes] == ["Unbenannter Charakter"]

    html = client.get("/network/").content.decode()
    link = f'href="/characters/{character.pk}/">Unbenannter Charakter</a>'
    assert link in html


def test_template_filters_clean_like_the_json(owner):
    character = CharacterSheet(owner=owner, display_name="\ud800")
    rendered = Template(
        "{% load network_labels %}{{ c|character_name }}|{{ c|player_name }}"
    ).render(Context({"c": character}))
    assert rendered == f"�|{owner.username}"
    rendered.encode("utf-8")
