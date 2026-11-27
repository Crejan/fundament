# Move the release pin

*Task.*

`site.yml` `release` names the product release the site is written against: the major.minor of
`fundament --version`, quoted (`release: "0.6"`). `converge` and `play` refuse another
major.minor with exit 2 before the store opens; `check` lists it as a `release:` line. Another
patch of the same major.minor passes. Nothing moves the pin for you, and no flag accepts an
older release ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)).

## Files

- `site.yml` `release`, quoted.
- `policy.lock`, as the new release renders the rules.
- Whatever the new release reads differently: a renamed role in `catalogue/profiles.yml` and in
  host, hardware and CPU `params` is refused at load by its old name
  ([../model/roles.md#what-a-site-provides](../model/roles.md#what-a-site-provides)).

## Commands

In this order, with the new release installed on the controller
([../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli)):

| Command | Expect |
|---|---|
| `fundament --version` | the new release and the commit it was built from: `fundament <version> (built from <commit>)` |
| `fundament check SITE` | a `release:` line naming the pin and the installed version; every `model:` line is a change the site must adapt to; every new `finding:` line is something the new release refuses on a host ([read-findings.md](read-findings.md)) |
| `fundament flows --site SITE` | per host the rules the new release adds, removes or widens, and the appliance's; review each |
| `fundament flows --site SITE --apply` | `written: policy.lock` |
| edit `release` in `site.yml`, `fundament check SITE` | no `release:` line |
| `fundament secret SITE slots` | new `gate=stop` slots the new release derives |
| `fundament doc SITE` | `findings.md` and the host pages, to diff against the build from the old release |

Commit the pin, the lock and the adaptations together; the message names the product commit
`fundament --version` printed: `repinned to <commit>`. That line is where the site records the
commit it was read against, not its README
([site-pages.md#the-product-commit](site-pages.md#the-product-commit)). A new build of the same
major.minor moves no pin: where the site adapts to one all the same, its commit says
`repinned to <commit>` too.

## Who does what

- **Agent:** adapts the files to what the check and the lock show, runs the commands above, commits;
  the operator's list: the release to install, new `stop` slots, the converge.
- **Operator:** installs the release (`make install` in the product checkout at the release,
  [install-release.md](install-release.md#build-and-install)), imports, then
  `fundament converge SITE --check` and the real run.

What the product does not give: a changelog per release or a list of what changed between two
releases. The lock and the findings are the only machine view of a repin.

## Concept page

[../converge/index.md#the-release-pin](../converge/index.md#the-release-pin);
the lock: [../model/policy.md#policylock](../model/policy.md#policylock).
