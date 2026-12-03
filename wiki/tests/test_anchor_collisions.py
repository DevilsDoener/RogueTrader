"""Generated heading ids stay unique, and only colliding ones move (B5)."""
import re

import pytest
from django.urls import reverse


def _ids(make_repository, body):
    chapter = make_repository({"01-Chapter.md": body}).get_chapter("chapter")
    return [(s.title, s.id) for s in chapter.sections if not s.is_intro]


def test_a_numeric_suffix_cannot_collide_with_a_heading_slug(make_repository):
    ids = _ids(
        make_repository,
        "# Chapter\n\n## Foo\na\n\n## Foo\nb\n\n## Foo 2\nc\n\n## Bar\nd\n",
    )
    anchors = [anchor for _, anchor in ids]
    assert len(set(anchors)) == len(anchors)
    # The first claimant keeps the contested anchor; only the later one moves.
    assert ids == [("Foo", "foo"), ("Foo", "foo-2"), ("Foo 2", "foo-2-2"), ("Bar", "bar")]


def test_the_replacement_never_takes_an_anchor_another_heading_owns(make_repository):
    ids = _ids(
        make_repository,
        "# Chapter\n\n## Foo\na\n\n## Foo\nb\n\n## Foo 2\nc\n\n## Foo 2 2\nd\n\n## Foo 3\ne\n",
    )
    anchors = [anchor for _, anchor in ids]
    assert len(set(anchors)) == len(anchors)
    # "Foo 2 2" has no collision of its own and keeps its id; "Foo 2" gives way.
    assert dict(ids)["Foo 2 2"] == "foo-2-2"
    assert dict(ids)["Foo 3"] == "foo-3"
    assert dict(ids)["Foo 2"] == "foo-2-3"


def test_headings_that_do_not_collide_keep_their_ids(make_repository):
    body = (
        "# Chapter\n\n## Alpha\na\n\n## Alpha\nb\n\n## Alpha\nc\n\n"
        "## Beta\nd\n\n### Alpha\ne\n\n## Gamma Delta\nf\n"
    )
    ids = _ids(make_repository, body)
    anchors = [anchor for _, anchor in ids]
    assert len(set(anchors)) == len(anchors)
    # Exactly what the numbering scheme produced before the collision pass.
    assert anchors == ["alpha", "alpha-2", "alpha-3", "beta", "beta--alpha", "gamma-delta"]


@pytest.mark.django_db
def test_rendered_page_has_no_duplicate_section_ids(
    client, user_factory, make_repository
):
    make_repository(
        {"01-Chapter.md": "# Chapter\n\n## Foo\na\n\n## Foo\nb\n\n## Foo 2\nc\n"}, install=True
    )
    client.force_login(user_factory())
    html = client.get(reverse("wiki:chapter", kwargs={"chapter_slug": "chapter"})).content.decode()
    ids = re.findall(r'<section id="(sec-[^"]+)"', html)
    assert len(ids) == len(set(ids)) == 3
