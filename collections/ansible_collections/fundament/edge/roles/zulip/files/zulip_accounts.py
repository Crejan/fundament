# Fed to `manage.py shell` as the zulip user (tasks/accounts.yml): the organisation where the
# server has none, each wanted bot with its zuliprc, each filled slot's key checked against the
# server's bot (a restored server may lack the bot or hold another key), and where the site
# states the push service the organisations' end-to-end requirement. No documented command makes
# a bot, so this calls into Zulip's code: check it again at every bump of zulip_version.
import configparser
import hmac
import json
import os
import sys
from email.headerregistry import Address

from django.conf import settings
from django.core.management import call_command
from zerver.actions.create_user import do_create_user, notify_created_bot
from zerver.actions.realm_settings import do_set_realm_property
from zerver.models import Realm, UserProfile
from zerver.models.users import get_user_by_delivery_email

want = json.loads(os.environ["FUNDAMENT_ZULIP_ACCOUNTS"])
organisations = Realm.objects.exclude(string_id=settings.SYSTEM_BOT_REALM)

if not organisations.exists():
    # Zulip's documented command; without a password the owner signs in at the issuer or
    # sets one by Zulip's reset mail. Zulip makes every API key.
    call_command("create_realm", want["organization"], want["owner"]["email"],
                 want["owner"]["full_name"])
    print("fundament: made the organisation")

# Without it an app older than 12.0 gets message content in clear through the vendor's service.
# Only ever set on: a server that never had the push service has nothing to protect, and the
# role does not undo what an administrator chose.
if want["require_e2ee_push"]:
    for realm in organisations.filter(deactivated=False):
        if not realm.require_e2ee_push_notifications:
            do_set_realm_property(realm, "require_e2ee_push_notifications", True,
                                  acting_user=None)
            print("fundament: set the end-to-end requirement")

if want["bots"] or want["check"]:
    active = list(organisations.filter(deactivated=False))
    found = [r for r in active if r.string_id == ""] or active
    if len(found) != 1:
        sys.exit(f"{len(active)} active organisations, none at the root of the server's name: "
                 "the bots' organisation is not decided")
    realm = found[0]
    owner = realm.get_human_owner_users().order_by("id").first()
    if owner is None:
        sys.exit(f"organisation {realm.name} has no owner to own a bot")

# A filled slot is left as it is, but a key the server does not know fails the run before anything
# is made: the readers (alert bridge, booking notifier) would fail at their next post and the
# converge stay quiet. The role removes no store value: that is the operator's step
# (doc/adr/chat-server-writes-its-bots-credentials.md). No key is printed.
refused = []
for bot in want["check"]:
    stored = configparser.ConfigParser(interpolation=None)
    stored.read(os.path.join(want["dir"], bot["name"] + ".stored"))
    email = Address(username=bot["name"] + "-bot", domain=realm.get_bot_domain()).addr_spec
    try:
        user = get_user_by_delivery_email(email, realm)
    except UserProfile.DoesNotExist:
        refused.append((bot["ref"], f"{email} is no bot of this server"))
        continue
    key = stored.get("api", "key", fallback="")
    if not (user.is_bot and user.is_active and key and hmac.compare_digest(key, user.api_key)):
        refused.append((bot["ref"], f"the bot {email} does not accept the key the slot holds"))
if refused:
    sys.exit("; ".join(f"slot {ref}: {why}" for ref, why in refused)
             + ". The server holds other bots or keys than the store (a restore from a dump older "
             "than the bot, or a key renewed in Zulip). The operator removes the slot's value and "
             "converges again, and the next run makes a bot or writes the server's key "
             "(doc/adr/chat-server-writes-its-bots-credentials.md); the role removes no value.")

os.umask(0o077)
for bot in want["bots"]:
    email = Address(username=bot["name"] + "-bot", domain=realm.get_bot_domain()).addr_spec
    try:
        user = get_user_by_delivery_email(email, realm)
    except UserProfile.DoesNotExist:
        user = do_create_user(email, None, realm, bot["full_name"],
                              bot_type=UserProfile.DEFAULT_BOT, bot_owner=owner,
                              acting_user=owner)
        notify_created_bot(user)
        print("fundament: made the bot " + email)
    if not (user.is_bot and user.is_active):
        sys.exit(f"{email} exists and is no active bot: reactivate it, or free the address")
    with open(os.path.join(want["dir"], bot["name"] + ".zuliprc"), "w") as handle:
        handle.write(f"[api]\nemail={user.delivery_email}\nkey={user.api_key}\n"
                     f"site={realm.url}\n")
