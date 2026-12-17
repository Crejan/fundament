"""`fundament person status`: what a type must say of a leaver, and what the report never says."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, leaver, load_site
from fundament_model.leaver import NO_ANSWER, NOT_ASKED, NOTHING, Holder, report

LINE = '  leaver: {do: "wiki-admin logout <mail> on its host, then delete the account there"}\n'


def test_a_type_that_keeps_users_says_how_a_leaver_is_ended(copy):
    copy.replace("catalogue/service-types.yml", LINE, "")
    with pytest.raises(ModelError) as refused:
        copy.load()
    text = "\n".join(refused.value.problems)
    assert "wiki" in text and "keeps users (" in text and "leaver: {do:" in text


def test_a_holder_that_did_not_answer_is_never_nothing():
    plan = [Holder("idp", "idp-host", ask="idp"), Holder("dashboards", "dash-host", ask="x"),
            Holder("scratch", "nfs-host", ask="y"), Holder("slots", ask="store")]
    answers = [{"holder": "idp", "host": "idp-host", "state": NOTHING},
               # a state that is none of the four is no answer
               {"holder": "dashboards", "host": "dash-host", "state": "ok"}]
    rows = {r["holder"]: r for r in report(plan, answers, unreached=["nfs-host"])}
    assert rows["idp"]["state"] == NOTHING
    assert rows["dashboards"]["state"] == NOT_ASKED and NO_ANSWER in rows["dashboards"]["detail"]
    assert rows["scratch"]["state"] == NOT_ASKED and "not reached" in rows["scratch"]["detail"]
    assert rows["slots"]["state"] == NOT_ASKED
    assert report(plan, [])[0]["state"] == NOT_ASKED


def test_the_groups_row_names_the_memberships_beyond_the_profile(sites_dir):
    """a_person_holds_only_the_groups_of_their_profile, as a row an administrator reads: the
    provider lists addresses, a membership beyond the profile is named, and a provider that
    could not be read is `not asked`, never `nothing`. Nothing ran against a real provider."""
    site = load_site(sites_dir / "example-hosted")
    plan = leaver.holders(site, "ann")
    hosted = next(h for h in plan if h.ask == "hosted_directory")

    def row(answer: dict) -> dict[str, str]:
        answers = [{"holder": hosted.holder, "host": hosted.host, "state": "held", **answer}]
        rows = leaver.report(plan, answers)
        leaver.add_groups_row(site, "ann", plan, answers, rows)
        return next(r for r in rows if r["holder"] == leaver.GROUPS)

    assert row({"groups": ["engineers@example.org"]})["state"] == NOTHING
    beyond = row({"groups": ["engineers@example.org", "admins-it@example.org"]})
    assert (beyond["state"], beyond["detail"]) == ("held", "admins-it")
    assert row({})["state"] == NOT_ASKED
