"""dns-zone: the load refuses a zone the resolvers cannot forward, a zone served twice and a
source without an adapter."""

from __future__ import annotations

import pytest

from fundament_model import ModelError

ZONE = "cloud-names:\n  type: dns-zone\n  provided_by: {host: hv2}\n  segments: [admin]\n"


@pytest.mark.parametrize(("text", "why"), [
    (ZONE.replace("cloud-names", "more-names") + "  params: {zone: nodes, source: static}\n",
     "zone nodes.example.net is served by cloud-names already"),
    ("x:\n  type: dns-zone\n  provided_by: {host: hv2}\n"
     "  params: {zone: names.example.com., source: static}\n",
     "zone names.example.com is under no domain the site's resolvers answer for"),
    ("x:\n  type: dns-zone\n  provided_by: {host: hv2}\n  params: {zone: admin, source: static}\n",
     "zone admin.example.net is a segment's zone"),
    ("x:\n  type: dns-zone\n  provided_by: {host: hv2}\n  params: {zone: x, source: far-box}\n",
     "source far-box is neither static nor a cloud provider"),
    ("x:\n  type: dns-zone\n  provided_by: {host: hv1}\n  params: {zone: x, source: static}\n",
     "host hv1 provides a dns service"),
    ("x:\n  type: dns-zone\n  provided_by: {host: hv2}\n"
     "  params: {zone: x, source: static, records: [{name: a, type: A, value: 2001:db8::1}]}\n",
     "is no IPv4 address"),
])
def test_a_zone_the_resolvers_cannot_forward_is_refused(copy_two, text, why):
    copy_two.append("services.yml", text)
    with pytest.raises(ModelError, match=why):
        copy_two.load()


def test_a_source_without_an_adapter_is_refused(copy_two):
    copy_two.replace("site.yml", "driver: verda", "driver: other-cloud")
    with pytest.raises(ModelError, match="driver 'other-cloud', for which the product ships no"):
        copy_two.load()


def test_a_zone_needs_a_resolver(copy_two):
    copy_two.replace("services.yml", "resolver:\n  type: dns\n", "resolver:\n  type: ntp\n")
    copy_two.replace("services.yml", "  params: {upstreams: [203.0.113.53]}\n", "")
    with pytest.raises(ModelError, match="the site has no dns service to forward"):
        copy_two.load()


def test_a_zone_job_carries_durations_the_scrape_binding_reads(copy_two):
    from fundament_model.bindings import _seconds
    site = copy_two.load()
    jobs = [job for name, job in site.jobs.items() if name.startswith("dns-zone-")]
    assert jobs
    for job in jobs:
        for schedule in job.schedules:
            _seconds(schedule.stale_after, job.name)
            _seconds(schedule.timeout, job.name)
