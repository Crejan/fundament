# Loading a site

*Explanation.*

How a site directory becomes a loaded `Site`: the stages the loader runs, what
each refuses, and what a site that loads still carries as findings. The entry is
`load_site(site_dir, *, product=None)` in `loader.py`; a site that loads is a
site every query can answer. Terms: [terms.md](terms.md).

Two processes load a site in one converge: the runner, the `fundament
converge` or `fundament play` process on the controller, and the child, the
`ansible-playbook` process the runner starts, whose inventory plugin and
pre-flight load the site again
([../converge/index.md#the-command](../converge/index.md#the-command),
[../converge/index.md#convergeyml](../converge/index.md#convergeyml)).

## The stages

A page that says "at load" means one of these; the name says which.

| Stage | Name | Stops the load |
|---|---|---|
| 0 | the link check | at once, before anything is read |
| 1 | settings and catalogue | a catalogue problem at once; a `site.yml` problem with the rest |
| 2 | the layout check | with the rest |
| 3 | parsing | with the rest |
| 4 | resolution | with the rest |
| 5 | the staged checks | each runs only when nothing before it failed |
| 6 | the storage checks | with the rest |
| 7 | the public halves | with the rest |
| 8 | the findings | never: a finding loads |

A problem of stages 0 to 7 is a load problem (a load refusal): the load fails
and nothing reads the site. A finding of stage 8 is no problem: the site loads
and carries it.

## In order

0. **The link check.** Any link among the layout's directories
   (`loader.LAYOUT`) and their entries, and anywhere under `collections/`, is
   refused, each by path, before anything is read. A committed link passes a
   clean-tree check, git tracking only its text, and would let a reader read a
   file no commit holds; a site holds no links. `load_site_info` refuses them
   the same way. Before it, a converge's `as_of` (the pinned commit's time) is
   checked.
1. **Settings and catalogue.** `site.yml`, then the site's roles directory:
   its `collections/`, or the shared directory `site_roles` names, resolved
   inside the site's repository without a link on the way or under it
   ([site-roles.md#shared-between-the-sites-of-one-repository](site-roles.md#shared-between-the-sites-of-one-repository)).
   Then the catalogue: the product's from the package, the site's
   `catalogue/` merged on top, its roles read from that directory
   ([catalogue.md](catalogue.md)). `product` replaces the package's for
   tests only.
2. **The layout check.** The site layout is closed, so a misspelt path is
   refused by name, never ignored. `loader.LAYOUT` lists every directory the
   loader reads (the top level, `hosts/`, `attachments/`, `catalogue/`,
   `catalogue/hardware/`) with the files and subdirectories each names; the
   top level's files are `loader.SITE_FILES`, the catalogue's
   `catalogue.CATALOGUE_FILES`, and the others hold one file per entity
   (`cloud.yml` and `people.yml` at the top, `profiles.yml` and `cpus.yml` in
   `catalogue/`, among them; a site's `catalogue/roles.yml` is refused by
   name, [site-roles.md](site-roles.md)). In each, a YAML suffix other than
   `.yml` in any case, a `.yml` a fixed directory does not name, and a
   directory the layout does not name (nested ones included) are refused. Dot
   files (editor swap files, a desktop's metadata) are skipped, being no typo
   of a model file, and a file without a YAML suffix (a README) is left alone.
   The top level also names the secret store's `public/`
   (`fundament_secrets.store.PUBLIC_DIR`, imported, one home), the one
   directory the product writes into a site directory: the public halves
   `init` writes
   ([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)).
   The loader reads named files there in stage 7
   ([The public halves](#the-public-halves)); nothing else under it is read or
   checked. It also names `collections/`, which has its own check, run by the
   converge and not here
   ([site-roles.md#the-tree-check](site-roles.md#the-tree-check)).
   `loader.layout_reads(rel)` names the files some reader of the site reads (a
   named model file, a `*.yml` of a table or hardware directory, a public half,
   any file under `collections/`), for the converge's check of ignored files
   ([../converge/index.md#the-boundary](../converge/index.md#the-boundary)).
3. **Parsing.** Every file is parsed into entities, each by its own `load_*`
   module. Parsing refuses shapes and vocabulary; it resolves nothing. Every
   pattern check matches the whole value
   ([Whole-name patterns](#whole-name-patterns)). `yamlio.load_bounded` is the
   one reader of a site's YAML: the load (`read_yaml`), the tree check, the
   surface check and `fundament-catalogue-roles`, with and without `--site`.
   It refuses, naming the file:
   - before anything is parsed, a file past its ceiling (`yamlio.MAX_BYTES`,
     for a role's two declaration files `yamlio.MAX_META_BYTES`: they are read
     at every load whether a row names the role or not);
   - before anything is parsed, within one `load_site`, the file that takes
     the load past `yamlio.MAX_LOAD_BYTES` (`yamlio.load_budget`). It counts
     the files under the site directory only, and each load apart: the
     runner's and the child's;
   - a composed document past `yamlio.MAX_NODES` nodes or `yamlio.MAX_CHARS`
     scalar characters, an alias counted at every use;
   - a document nested past `yamlio.MAX_DEPTH`, naming the first keys down to
     the deepest level, since every later walker recurses (`yaml.dump` of a
     site role's params among them);
   - a mapping key holding a newline or a NUL, since a key lands in problems
     and report lines as it stands.
4. **Resolution.** Hosts and consoles are validated, addresses and names
   resolve, then the network, guest, mount, cloud, service, DHCP and policy
   checks run against them (the forward clash check only when nothing before
   it failed).
5. **The staged checks**, each only when everything before it passed:
   identity and people (derived flows read services and groups validated
   above); edge and the IdP; rules and operations; then the servers and
   resolvers ([services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers)),
   dynamic zones and jobs ([../network.md#dynamic-zones](../network.md#dynamic-zones)),
   the online signer ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)),
   approvals ([approvals.md#checks](approvals.md#checks)), the secret slot
   derivation ([secrets.md](secrets.md)), the profile table with every
   host's role list and parameter values ([roles.md](roles.md)), the kernel
   blocks ([../linux.md#the-kernel-block](../linux.md#the-kernel-block)), the
   inventory's group and host names
   ([inventory.md#the-projection](inventory.md#the-projection)) and the play
   targets' carriers
   ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge)).
   A later stage on a broken earlier one would report consequences instead of
   causes.
6. **The storage checks.** They run whatever stage 5 found.
7. **The public halves** ([below](#the-public-halves)); the approval keys are
   checked against them when nothing before failed.
8. **The findings.** The loaded site's `findings`
   (`inventory.check_findings`): what loads but a converge or a play refuses,
   and what no converge refuses but a reader should see:
   - the hosts no connection derives for
     ([inventory.md#unreachable-hosts](inventory.md#unreachable-hosts));
   - the inputs a host gets no value for: a binding refuses them, they are
     required and no level sets them, or a service the host provides leaves
     out a `role_only` param
     ([inventory.md#refused-inputs](inventory.md#refused-inputs));
   - the grants of every command (`people.full_root`,
     [people.md#grants](people.md#grants));
   - the plain `sec=sys` NFS shares
     ([storage.md#transport-security](storage.md#transport-security));
   - a forward limited to a source no flow admits at the provider
     ([services.md#forwards](services.md#forwards));
   - a peer route no flow uses
     ([policy.md#the-appliances-own-inbound-set](policy.md#the-appliances-own-inbound-set));
   - a host port that admits an appliance's tunnel address where the passes it
     translates to that address carry senders no flow gives the port, and an
     appliance whose derived tunnel source NAT its converge does not configure
     ([policy.md#nat](policy.md#nat));
   - a carrier without its key's public half
     ([site-roles.md#on-a-play-target](site-roles.md#on-a-play-target));
   - the policy modes' findings
     ([policy.md#policy-modes](policy.md#policy-modes));
   - an agent's host without its host key's public half
     ([approvals.md#findings](approvals.md#findings));
   - a host whose rendered rules no firewall enforces, and a flow to a class
     whose ports open a service port wider than the service's own flows
     ([policy.md#the-firewall-on-the-endpoints](policy.md#the-firewall-on-the-endpoints)).

Every problem is collected and raised together as one `ModelError`, each line
naming its file and entity. `load_site_info(site_dir)` reads and validates
`site.yml` alone, for a reader that needs the site's settings and not its
model.

## The public halves

Stage 7 reads the public halves the store writes under `public/`: the
automation key's, each estate's node key, each cluster member's cluster key,
each carrier's carrier key, each converged host's SSH host key, the command
accounts' keys, the site CA's certificate, online signer certificate and SSH CA
key, the approvals CA's key, the broker's signing key, each firewall's config
push key, and the realm CA's file. Every file is read under the same rules
(`loader._public_text`: no link on any component, a regular file, the ceiling,
ASCII; absent is `None`). A key's half is one whole SSH public key line, as the
automation key's below; the site CA's and the online signer's certificate is one
certificate block; the SSH CA's half one `@cert-authority * <key>` line; the
realm CA's file has its own checks below.

### The automation key's public half

`Site.automation_public` holds the public half of the managed class's
slot `loader.AUTOMATION_KEY`, read from `<site>/public/<slot>.pub`
(the store's `PUBLIC_DIR`, one home). A link or a non-directory at any
component below the site (`public/`, `public/site`) is a load problem, as
it would hand the loader a file from elsewhere; the leaf is `lstat`ed: a
link or anything but a regular file is a load problem, and so is a file past
`yamlio.MAX_BYTES`, refused by name before it is read, since `SSH_KEY` has no
length (its own ceiling, outside the load's budget), and content that is
not one whole SSH public key line (`load_identity.SSH_KEY`, full match,
one trailing newline allowed). An absent file is `None`, never a problem:
the secret CLI loads the site before `init` writes the half.

It is model data, not a role-side read: `bind_admin_keys` emits it into
root's key file ([../linux.md#admin_keys](../linux.md#admin_keys)), and it
is the same snapshot file the runner checks its agent against
([../converge/index.md#the-agent](../converge/index.md#the-agent)), so the
key a run logs in with is the key the file installs. Without it the
binding refuses the input
([roles.md#bindings](roles.md#bindings)).

### The realm CA's public file

`Site.realm_ca` holds the realm CA's certificates from
`<site>/public/realm-ca.pem` (`bindings.REALM_CA`), each its DER as
read, one canonical base64 string; `people.realm_ca(site)` is the
query. `.pem`, not `.pub`, so the store's walk of public halves never
takes it for an orphan; top-level under `public/`, so it collides with no
namespace directory of the store. The read follows the automation key's
rules (no link on any component, a regular file, the ceiling, ASCII). The file
is checked whole:

- certificate blocks and whitespace only, as a full match of the text:
  the reader skips text outside blocks, so this policy is the model's;
- every block a certificate `cryptography.x509.load_pem_x509_certificates`
  reads;
- no certificate twice, compared on the DER.

A failure is a load problem naming the file; a repeated certificate names
both blocks. Not checked: expiry, the CA flag, the signature; a load does
not read the clock, and trust is the operator's commit. The model takes
`cryptography` for this and depends on no host package.

Absent is `None`, never a problem. The bindings that need it
(`bind_identity_client`, `bind_ca_trust`) refuse the input naming the file
and where the certificate comes from, and the pre-flight refuses every
realm member and every realm CA consumer as a target
([../linux.md#identity_client](../linux.md#identity_client)). `layout_reads` admits the
path, so a git-ignored file is refused by the converge's ignored-file
check rather than loading as missing. Why one string per certificate: no
bound value may hold a control character
([roles.md#bindings](roles.md#bindings)); the consumers wrap it at 64
columns.

## Whole-name patterns

Every pattern that checks a value (`_check.NAME`, `DOTTED`, `LOGIN`, the
slot and catalogue row patterns, the hash patterns, the store's ref
segment, route and kind patterns, `tools/worktree.py`'s slug) is applied
with `re.fullmatch` and written without `^` and `$`. `$` matches before a
trailing newline, so a `match` against `^...$` admitted `name\n`, which
reached a ref, a path or a config line. A capture that reads a prefix on
purpose (the hash scheme in `fundament_secrets.kinds`) stays a prefix
match; the line beside it refuses a line break. Patterns that parse
rather than check (metric text, version scans) are not checks and are
unchanged. Role code is held to the same rule by the role-surface check's
`regex-anchor` rule ([roles.md#the-role-surface](roles.md#the-role-surface)).

## Queries over a loaded site

Queries take `(site, ...)` and are pure functions of the loaded `Site`.
An unknown name raises `ModelError` through the public accessors
`query.require_host`, `require_segment` and `require_service`; no module
imports another's private name.
Derived values are never stored back and never exported as declared
([model/README.md#declared-and-derived](../../model/README.md#declared-and-derived)).
A query states the model whole; where a renderer needs less, it has its
own query (`all_flows` for what reaches what, `rendered_flows` for the
firewall rules, [policy.md#duplicates-and-coverage](policy.md#duplicates-and-coverage)).
