# Take hosts, catalogue and identity from an origin site

*Task.*

A site whose machines travel to it from another site of the same repository, which runs
copies of some of that site's guests, and whose realm is that site's, names that site as its
origin instead of restating its devices, guests, catalogue and identity
([../model/origin.md](../model/origin.md)). Both sites pin one release; the origin itself
changes nothing.

## Files

- `site.yml`: `origin: ../<origin site directory>`.
- `origin.yml`, beside `site.yml`:

  ```
  identity: origin
  visitors:
    classes: [<origin class>, ...]
    segments:
      <segment>: {offset: <n>}
  stand_ins:
    placement: {parent: <host of this site>, storage: <storage of virt.yml>}
    hosts: [<origin guest> | {<origin guest>: {note: <text>}}, ...]
  ```

  `classes` the origin's classes whose machines travel (implied ones count); `segments` each
  segment both sites hold under one zone, with the offset the site adds to the origin index;
  `stand_ins` the origin's guests the site runs a copy of, on its own parent and storage, each
  with the note its page carries here where the origin note tells of roles it does not run
  ([../model/origin.md#stand-ins](../model/origin.md#stand-ins)).
- Deleted: the host file and the attachments of every machine that is now a visitor and of
  every guest that is now a stand-in; `identity.yml` with `identity: origin`; every row of
  `catalogue/` named like a row of the origin's catalogue (a class with its profiles, a
  hardware row, a service type, a profile), which the origin's layer now supplies. A class
  value the site keeps on an origin class wins over the origin's.
- `policy.lock`, as the composed site renders it.

## Commands

| Command | Expect |
|---|---|
| `fundament check SITE` | no `model:` line; each refusal names what to delete or map ([../model/origin.md#visitors](../model/origin.md#visitors), [../model/origin.md#stand-ins](../model/origin.md#stand-ins)) |
| `fundament doc SITE` | each visitor's and stand-in's host page names its origin; the site catalogue page lists each class value that overrides an origin value, with that value |
| `fundament flows --site SITE` | the lock unchanged where the visitors, the stand-ins and the identity equal what the site restated |
| `fundament secret SITE slots` | slots the origin's identity adds (an account's keytab), the stand-ins' as before (their own host keys), none of a visitor |
| `fundament check ORIGIN` | unchanged: the origin knows nothing of the site |

A `finding:` line `visitor <host>: its firewall in origin ...` means the origin's rules keep
this site's controller from the visitor's ssh: the fix is a flow in the origin, which converges
the machine ([../model/findings.md#finding-visitor-ssh-unadmitted](../model/findings.md#finding-visitor-ssh-unadmitted)).
A line `stand-in <host>: ... dropped` names origin values for a role the stand-in does not run
here; acknowledge it, or bind the service here if the stand-in should run the role
([../model/findings.md#finding-stand-in-left-behind](../model/findings.md#finding-stand-in-left-behind)).

What a converge of the site changes on its own hosts, beyond the lock: the origin's class
values reach every host of those classes, product classes such as `managed` included, and a
stand-in takes its origin host's attachments as they are (`static`, `plain`), values and MACs.
Compare the handbook's host pages, or the inventory, before and after, and set a site value
where the site keeps its own.

## Who does what

- **Agent:** edits both files and deletes the restated ones, runs the commands, commits; the
  operator's list: none for the visitors, which no run of this site reaches; new `stop` slots of
  the taken identity, if any.
- **Operator:** converges the site as before. A visitor is converged from its origin only, and a
  `--limit` naming it is refused; a stand-in is converged here like any guest.

## Concept page

[../model/origin.md](../model/origin.md).
