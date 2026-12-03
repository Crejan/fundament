# Fed to `manage.py shell` as the zulip user (tasks/accounts.yml): the organisation where the
# server has none, and each wanted bot with its zuliprc. No documented command makes a bot, so
# this calls into Zulip's code: check it again at every bump of zulip_version.
import json
import os
import sys
from email.headerregistry import Address

from django.conf import settings
from django.core.management import call_command
from zerver.actions.create_user import do_create_user, notify_created_bot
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

if want["bots"]:
    active = list(organisations.filter(deactivated=False))
    found = [r for r in active if r.string_id == ""] or active
    if len(found) != 1:
        sys.exit(f"{len(active)} active organisations, none at the root of the server's name: "
                 "the bots' organisation is not decided")
    realm = found[0]
    owner = realm.get_human_owner_users().order_by("id").first()
    if owner is None:
        sys.exit(f"organisation {realm.name} has no owner to own a bot")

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
