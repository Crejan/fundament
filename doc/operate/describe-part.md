# Describe a part of a site that travels

*Task.*

A setup that travels from a site, a node with twins of some of the site's guests and the
site's machines of some classes, is a part of that site: one file in the site's directory,
and the host files of the part's own machines ([../model/part.md](../model/part.md)). It has
no directory, `site.yml`, catalogue, identity, store or CA of its own.

## Files

- `parts/<part>.yml`:

  ```
  node: <the part's node>
  controller: {segment: <segment of the part>}
  twins: [<guest of the site> | {<guest of the site>: {note: <text>}}, ...]
  twin_storage: <storage of the part's virt rows>
  travels: {classes: [<class of the site>, ...], offset: <n>}
  ranges: {tag_offset: <n>, <segment of the site>: <prefix>, ...}
  homes: [<login>, ...]
  shares: [<share of the site>, ...]
  not_needed: {<service of the site>: <reason>, ...}
  attachments: {<segment>: {<index>: {owner: <host of the part>, interface: <name>}}}
  policy: {groups: ..., flows: ...}
  ```

  `ranges` each segment of the site the part has, with its prefix there; `travels` the
  classes whose machines travel (implied ones count) and what the part adds to their index;
  `twins` the site's guests the part runs on its node; `attachments` the addresses of the
  part's own machines; `policy` the part's flows, as in `policy.yml`. What differs from the
  site beyond that is stated under `segments`, `services`, `storage`, `virt` or `values`, each
  in the form of the site file ([../model/part.md#the-file-partsnameyml](../model/part.md#the-file-partsnameyml)).
  `controller` where the site's controller sits on a segment the part has not.
- `hosts/<host>.yml` of each of the part's own machines: `part: <part>`.
- In the site's `attachments/`, where the node keeps an address at home: its row in a
  device's form (`{owner: <node>, mac: <its MAC>}`).
- Not written: the twins' and the travelling machines' host files and rows, the segments of
  `ranges`, the services a twin or a class of the part provides, the rows that keep the part
  from the site, anything of a CA.
- Where a twin provides the site's directory: its row under `services`, with
  `params: {restored_copy: true}`; without it the load refuses.

## Commands

| Command | Expect |
|---|---|
| `fundament check` | no `model:` line; the site's lines, then the part's behind `part <part>: ` |
| `fundament flows --site SITE/<part> --baseline` | writes `parts/<part>.lock`, the part's rule set |
| `fundament secret slots` | the part's slots after the site's, each with `part=<part>` and its half under `public/parts/<part>/` |
| `fundament secret init --site SITE/<part> <ref>` | fills a slot of the part, in the site's store behind `parts/<part>/` |
| `fundament converge --site SITE/<part>` | a run of the part alone ([../model/part.md#the-commands](../model/part.md#the-commands)) |

A finding of the part is acknowledged in the site's `acknowledged.yml`, by an entry with
`part: <part>`.

A finding `part <part>: service <service> of site ...` names a service a travelling machine
reaches at the site and the part lacks: state it under `services`, or name it under
`not_needed` with the reason
([../model/findings.md#finding-part-lacks-service](../model/findings.md#finding-part-lacks-service)).
A line `travelling machine <host>: its firewall in site ...` means the site's rules keep the
part's admin sources from the machine's ssh: the fix is a flow in the site, which converges
the machine
([../model/findings.md#finding-travelling-ssh-unadmitted](../model/findings.md#finding-travelling-ssh-unadmitted)).
A line `twin <host>: ... dropped` names values of the site for a role the twin does not run
here; acknowledge it, or state the service here if the twin should run the role
([../model/findings.md#finding-twin-left-behind](../model/findings.md#finding-twin-left-behind)).

## Who does what

- **Agent:** writes the part's file and the `part:` line of its host files, runs the check,
  commits.
- **Operator:** decides what travels, the ranges, and each reason under `not_needed`.

## Concept page

[../model/part.md](../model/part.md).
