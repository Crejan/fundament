# Take hosts and identity from an origin site

*Task.*

A site whose machines travel to it from another site of the same repository, and whose realm
is that site's, names that site as its origin instead of restating its devices and identity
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
  ```

  `classes` the origin's classes whose machines travel (implied ones count); `segments` each
  segment both sites hold under one zone, with the offset the site adds to the origin index.
- Deleted: the host file and the attachment of every machine that is now a visitor, and
  `identity.yml` with `identity: origin`.
- `policy.lock`, as the composed site renders it.

## Commands

| Command | Expect |
|---|---|
| `fundament check SITE` | no `model:` line; each refusal names what to delete or map ([../model/origin.md#visitors](../model/origin.md#visitors)) |
| `fundament doc SITE` | each visitor's host page names its origin |
| `fundament flows --site SITE` | the lock unchanged where the visitors and the identity equal what the site restated |
| `fundament secret SITE slots` | slots the origin's identity adds (an account's keytab), none of a visitor |
| `fundament check ORIGIN` | unchanged: the origin knows nothing of the site |

A `finding:` line `visitor <host>: its firewall in origin ...` means the origin's rules keep
this site's controller from the visitor's ssh: the fix is a flow in the origin, which converges
the machine ([../model/findings.md#finding-visitor-ssh-unadmitted](../model/findings.md#finding-visitor-ssh-unadmitted)).

## Who does what

- **Agent:** edits both files and deletes the restated ones, runs the commands, commits; the
  operator's list: none for the visitors, which no run of this site reaches; new `stop` slots of
  the taken identity, if any.
- **Operator:** converges the site as before. A visitor is converged from its origin only, and a
  `--limit` naming it is refused.

## Concept page

[../model/origin.md](../model/origin.md).
