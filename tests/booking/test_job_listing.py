"""`job ls`: waiting bookings in the table, machines as blocks below it.

A ready booking's login line must survive rendering as one line, so it is
never a cell; a booking without a machine has nothing to paste and stays a
row. The empty message must not print above blocks.
"""

from __future__ import annotations

from fundament_booking import views

LOGIN = "ssh -o HostKeyAlias=verda-00027 alice@alice-test.nodes.example.org"


def _job(job_id, state, **kw):
    base = {"job_id": job_id, "owner": "alice", "name": f"j{job_id}",
            "state": state, "hardware": ["1RTXPRO6000.30V", "2RTXPRO6000.60V"],
            "regions": ["FIN-03"]}
    return {**base, **kw}


def test_machines_become_blocks_and_waiting_stays_a_row():
    reply = {"jobs": [
        _job("00031", "queued", message="waiting for hardware"),
        _job("00027", "ready", login=LOGIN,
             instance={"hostname": "alice-test", "instance_type": "1RTXPRO6000.30V",
                       "ip": "192.0.2.186"}),
        _job("00025", "paused",
             instance={"hostname": "alice-cpu", "instance_type": "CPU.4V.16G",
                       "ip": "192.0.2.190"}),
    ]}
    listing = views.jobs(reply)
    assert [r[0] for r in listing.rows] == ["00031"]
    assert listing.rows[0][4] == "1RTXPRO6000.30V, 2RTXPRO6000.60V"
    ready, paused = listing.notes[1], listing.notes[2]
    assert ready.startswith("00027  j00027  ready  1RTXPRO6000.30V  FIN-03  alice-test  192.0.2.186")
    assert ready.endswith(LOGIN)
    assert "job resume 00025" in paused


def test_no_table_message_above_blocks():
    reply = {"jobs": [_job("00027", "ready", login=LOGIN,
                           instance={"hostname": "h", "instance_type": "t", "ip": "1.2.3.4"})]}
    listing = views.jobs(reply)
    assert listing.rows == [] and listing.empty == "" and listing.notes


def test_nothing_at_all_says_so():
    listing = views.jobs({"jobs": []})
    assert listing.empty == "There are no open bookings of yours."
    assert listing.notes == []


def test_finished_is_a_plain_table():
    reply = {"jobs": [_job("00020", "cancelled",
                           instance={"hostname": "h", "instance_type": "t", "ip": "1.2.3.4"})]}
    listing = views.jobs(reply, finished=True)
    assert [r[0] for r in listing.rows] == ["00020"] and listing.notes == []
