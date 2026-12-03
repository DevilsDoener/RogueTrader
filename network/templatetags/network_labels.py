"""Template filters that print node names like the graph JSON does.

The same cleanup (:mod:`network.nodes`) as in ``graph.json``: unencodable code
points are replaced and a blank name shows a fallback label instead of an empty
link.
"""
from django import template

from network.nodes import character_name, figure_name, player_name

register = template.Library()

register.filter("character_name", character_name)
register.filter("figure_name", figure_name)
register.filter("player_name", player_name)
