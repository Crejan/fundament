# OIDC google preset: read the signing user's own groups, by email address

`google-groups.diff` is against `webserver.js` of the 1.3.2 tag, whose lines end in LF. The npm
package carries the same file with CRLF; `../meshcentral-google-groups.patch` is this change for
it, and the two change together.

## Problem

With `custom.preset: google`, `getGroups` calls Cloud Identity `groups.list` with
`parent=customers/<customer_id>` (or `identitysources/<identitysource>`). That lists every group
of the customer, not the user's memberships, and takes their `displayName` as the user's groups.
So `groups.required` and `groups.siteadmin` match everyone who may list the groups, or nobody.
The `azure` preset asks for the user's own memberships (`me/memberOf`).

## Change

The `google` preset asks `groups.memberships.searchDirectGroups` (`groups/-`) for the groups the
signing user's email address is a member of, follows the pages, and returns each group's email
address (`groupKey.id`). A failed request, on any page, leaves the user without groups from the
API and writes the status and Google's answer to the log. The scope is unchanged
(`cloud-identity.groups.readonly`). The `azure` preset, SAML and the plain OIDC claim are
untouched.

## What changes for an existing configuration

- `required`, `siteadmin` and `sync` under the google preset name groups by email address, in
  lower or upper case exactly as Google returns it, no longer by display name.
- Only direct memberships count; a member of a nested group is not a member of the outer one.
  `searchTransitiveGroups` would follow nesting, but Google offers it only in some editions.
- Neither `custom.customer_id` nor `custom.identitysource` narrows the search any more, and with
  `custom.preset: google` stated nothing else reads them (they only pick the preset where none is
  stated). Groups mapped from an external identity source are not searched.
- Groups whose memberships the user may not view are left out by Google without an error.

## Not tried

Neither the call nor this change has run against Google. Open: whether a user's own token may
search that user's memberships in every edition and with every group visibility setting.
