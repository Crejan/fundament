# Fed to `manage.py shell` as the zulip user by restore_run.py: what the run reads of the chat
# server's own state, and, on the machine that is dumped, the marker it makes. Prints lines
# "probe: <key> <value>"; no secret is read.
import os

from django.conf import settings
from zerver.lib.streams import create_stream_if_needed
from zerver.models import Realm, Stream, UserProfile

marker = os.environ["FUNDAMENT_RESTORE_MARKER"]
organisations = Realm.objects.exclude(string_id=settings.SYSTEM_BOT_REALM)

if os.environ.get("FUNDAMENT_RESTORE_MAKE") == "1":
    create_stream_if_needed(organisations.get(), marker)

stamps = sorted(f"{r.id}:{int(r.date_created.timestamp())}" for r in organisations)
print("probe: realms", organisations.count())
print("probe: realm_stamps", ",".join(stamps) or "-")
print("probe: bots", UserProfile.objects.filter(is_bot=True, realm__in=organisations).count())
print("probe: marker", Stream.objects.filter(name=marker, realm__in=organisations).count())
