# Rotate a shared directory client

*Task.*

A set of hosts of a hosted-directory site presents one client certificate together
([../model/people.md#a-shared-client](../model/people.md#a-shared-client)). Replace it, for a
compromise or on schedule, with one step in the provider's console, one import and one converge:
nothing is done per host. An agent writes these steps out for the operator; it never opens the
store.

## Files

None in the model. The client's name and hosts stay as they are (`site.yml`, the hosted-ldap
provider's `shared_clients`).

## Steps

On the controller, in the site directory, with NAME the client's name as `shared_clients` states it:

1. In the provider's admin console, open the Secure LDAP client NAME and generate a new
   certificate in it. Download the certificate and the key. The old certificate stays valid until
   step 5, so the hosts keep reading the directory meanwhile.
2. Write the pair as a YAML mapping of two strings into a file outside the site's checkout, say
   `/tmp/ldap-client-NAME.yml`:

   ```yaml
   certificate: |
     -----BEGIN CERTIFICATE-----
     ...
     -----END CERTIFICATE-----
   key: |
     -----BEGIN PRIVATE KEY-----
     ...
     -----END PRIVATE KEY-----
   ```

   then `fundament secret put site/ldap-client/NAME --from-file /tmp/ldap-client-NAME.yml
   --replace` (it asks for the ref typed back) and delete the file.
3. `fundament converge` limited to the hosts on NAME: `fundament doc` writes the secrets page of the
   handbook; it lists `site/ldap-client/NAME` with the hosts that read it in the column "Shared by", and
   the host pages name the client. Where all of them
   run at once, one converge of the lot does it.
4. Expect on each host `ldap_client` reported changed for the certificate and the key, one restart
   of `sssd.service`, and after it the role's online probe answering. A host not converged keeps
   the old certificate, which still works until step 5.
5. Only after every host reported the new certificate: in the console, delete the old certificate
   of the client.

## What the converge does on a host

The role writes `/etc/sssd/ldap/client.crt` and `client.key` and restarts `sssd.service` once when
either changed. The restart takes seconds; a login in that window is answered from SSSD's cache or
waits for the service to return, and the offline cache (`ldap_client_offline_days`, 30) holds a
login that had one online sign-in before. How long a login waits was not measured.

## A compromise

The same steps, in this order and without waiting for a convenient day: new certificate (1), import
(2), converge of every host on the client (3), old certificate deleted (5). Until step 5 the old
certificate still reads the directory; every host not yet converged is still on it. What the
product can show about the old certificate's end: the converge's report says which hosts took the
new one and the online probe on each answers with it. It cannot show that the provider no longer
accepts the old one: that is the console's state, and a host that was off during the converge is
the one still holding it. Check the hosts' list in the report before deleting the old certificate;
after it, a host that kept the old one reads the directory no more, and its next converge fixes it.

A host that is not on the client (it has its own) is not touched.

## Not verified

Nothing here ran against the provider's console or the real directory. The console's steps are
the provider's own and may differ from the wording above.
