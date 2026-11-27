"""A note (`notes`) links only Markdown pages under the site's own `doc/`, which the handbook
carries: a link out of it, or to a page it lacks, is refused with the entry named; a URL
stays as written."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError

NOTE = "note: The one hypervisor; its guests stop with it."
OUTSIDE = "outside the site's doc/"


@pytest.mark.parametrize(("target", "why"), [
    ("README.md", OUTSIDE),
    ("doc/../../example-two/doc/by-hand.md", OUTSIDE),
    ("#a-heading", OUTSIDE),
    ("doc/missing.md#a-heading", "no such page under the site's doc/"),
])
def test_a_note_links_only_into_the_sites_doc(copy, target, why):
    copy.replace("hosts/hv1.yml", NOTE, f"note: See [the page]({target}).")
    with pytest.raises(ModelError, match=re.escape(f"host hv1: note links {target}: {why}")):
        copy.load()


def test_a_note_keeps_a_url(copy):
    note = "Racked as the vendor says ([manual](https://example.org/manual))."
    copy.replace("hosts/hv1.yml", NOTE, f"note: {note}")
    assert copy.load().hosts["hv1"].note == note
