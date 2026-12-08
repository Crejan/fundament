from __future__ import annotations

DOCUMENTATION = r"""
module: secret_gate
author: fundament
short_description: Phase 0 of a run, the secret gates
description:
  - Runs once on the controller before any host changes. An absent C(stop) slot fails the
    run; all of them are named in the one failure. An absent C(generate) slot is created
    through its generator. An absent C(mint) slot is listed in C(to_mint) for the play.
    An absent optional slot is listed in C(disabled), so its feature goes off visibly.
  - Before creating or minting, the store's remote is checked; when it is down the gate
    stops before any change.
  - This is the bulk path. Missing values are created here, in one controller task with
    C(run_once), so parallel forks never queue on the store's lock (decision 34).
  - Check mode acts the same. A C(generate) slot is created, so a dry run's lookups find
    it, and C(generated) names it. A missing C(stop) slot fails the run.
  - An action plugin; this module only documents it.
options:
  slots:
    description:
      - The refs to gate, each derived by a slot. A list, the empty list included, gates
        exactly those refs; absent gates every slot of the site.
      - The converge passes the slots of its run (C(fundament_model.run_slots) over its
        targets and hubs), so a limited run creates and writes public halves for those
        hosts only.
    type: list
    elements: str
  awaited:
    description:
      - Refs of C(slots) that a host this run does not converge writes, each to that host
        (C(fundament_model.awaited_slots)). An absent one fails the run as a C(stop) slot
        does, naming the writer.
    type: dict
  public_dir:
    description:
      - Where the public halves the gate generates are written, existence-checked and
        walked; absolute, its own real path, its parent a directory. Absent is, in a run,
        the checkout's C(public/), outside one the site directory's.
      - The converge loads the site from its read-only snapshot of the checked commit and
        passes the operator's checkout, C("{{ fundament_run.checkout }}/public"), so the
        halves land where they are committed.
    type: path
"""

EXAMPLES = r"""
- name: Secret gates of the run
  fundament.core.secret_gate:
    slots: "{{ fundament_run.slots }}"
    public_dir: "{{ fundament_run.checkout }}/public"
  run_once: true

- name: Every slot of the site
  fundament.core.secret_gate:
  run_once: true
"""

RETURN = r"""
generated:
  description: Ref to the public fields of what was created.
  type: dict
  returned: always
to_mint:
  description: The refs the play mints and writes back with secret_put.
  type: list
  returned: always
disabled:
  description: Optional refs that are absent.
  type: list
  returned: always
missing:
  description: Required refs that stop the run.
  type: list
  returned: failed
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="secret_gate runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()
