"""Zulip notifications: a private channel per user, a topic per thing.

One channel, `bookings/<user>`, with three kinds of topic: `<job_id> <name>`
for a booking, `fundament-booking` for the commands the bot reads, and `general` for
what belongs to no single object (the heartbeat, the cost digest).

Fire-and-forget by design: a booking's state never depends on Zulip being up,
a failure is one warning in the journal, and every request carries an explicit
timeout. Off entirely until `zulip_rc` is configured.
"""

from __future__ import annotations

import json
import logging
import pwd
import time

import requests

log = logging.getLogger("fundament-booking")

# The topic the bot reads commands from, and the one for notices that belong
# to no booking. Both live in the user's ONE notification channel.
COMMAND_TOPIC = "fundament-booking"
GENERAL_TOPIC = "general"
# The channel the command topic replaced. Named only so the setup output and
# the docs can tell an admin which channels are now dead; nothing sends there.
LEGACY_COMMAND_SUFFIX = "/fundament-booking"


class ZulipNotifier:
    def __init__(self, site: str, bot_email: str, api_key: str, mode: str,
                 channel_template: str, email_templates: list[str],
                 email_map: dict[str, str] | None = None,
                 timeouts: tuple[float, float] = (10.0, 30.0)) -> None:
        self.site = site.rstrip("/")
        self.auth = (bot_email, api_key)
        self.mode = mode
        self.channel_template = channel_template
        self.email_templates = email_templates
        self.email_map = email_map or {}
        self.timeouts = timeouts
        # Channels this process has already ensured; one subscribe call per
        # (channel) lifetime is enough and keeps the send path to one request.
        self._ensured: set[str] = set()
        # user -> resolved Zulip user id; the lookup costs one API call.
        self._ids: dict[str, int] = {}
        # user -> (when, why) of a failed resolution. Without this, every
        # queued message during a Zulip outage pays the full member-list
        # timeout again, serially, on the poll thread.
        self._misses: dict[str, tuple[float, str]] = {}
        self._miss_ttl = 300.0
        self._my_id = 0  # the bot's own user id, so it can subscribe itself

    def _recipient_for(self, user: str) -> int:
        """The user's Zulip id, resolved against the member list.

        Accounts arrive through Keycloak under more than one address scheme,
        so each template builds a candidate - {user} is the lab username,
        {first}/{last} come from the account's gecos on this host. Matched
        against delivery_email AND email: with restricted address visibility
        the API email is synthetic, and only the id is scheme-proof.
        """
        if user in self._ids:
            return self._ids[user]
        missed = self._misses.get(user)
        if missed and time.monotonic() - missed[0] < self._miss_ttl:
            raise RuntimeError(f"{missed[1]} (cached; retried in a few minutes)")
        mapped = self.email_map.get(user, "")
        if mapped:
            # The deploy renders this from the model's persons or the
            # directory, so no guessing is needed.
            wanted = {mapped.lower()}
        else:
            try:
                gecos = pwd.getpwnam(user).pw_gecos.split(",")[0].strip()
            except KeyError:
                gecos = ""
            parts = gecos.split()
            ctx = {"user": user,
                   "first": parts[0].lower() if parts else user,
                   "last": parts[-1].lower() if parts else user}
            wanted = {t.format(**ctx).lower() for t in self.email_templates}
        try:
            response = requests.get(f"{self.site}/api/v1/users",
                                    auth=self.auth, timeout=self.timeouts)
            if response.status_code >= 300:
                raise RuntimeError(f"users: HTTP {response.status_code} "
                                   f"{response.text[:200]}")
        except Exception as exc:
            self._misses[user] = (time.monotonic(), str(exc))
            raise
        for member in response.json().get("members", []):
            addresses = {str(member.get("delivery_email") or "").lower(),
                         str(member.get("email") or "").lower()}
            if addresses & wanted:
                self._ids[user] = member["user_id"]
                self._misses.pop(user, None)
                return member["user_id"]
        self._misses[user] = (time.monotonic(), f"no Zulip account for {user}")
        raise RuntimeError(
            f"no Zulip account found for {user}; tried "
            f"{', '.join(sorted(wanted)) or '(no templates)'}. If the account "
            "exists, the bot may not be allowed to see delivery emails - "
            "check the organization's email address visibility.")

    def _post(self, path: str, data: dict) -> None:
        response = requests.post(f"{self.site}/api/v1/{path}", data=data,
                                 auth=self.auth, timeout=self.timeouts)
        if response.status_code >= 300:
            raise RuntimeError(f"{path}: HTTP {response.status_code} "
                               f"{response.text[:200]}")

    def _me(self) -> int:
        """The bot's own Zulip user id, fetched once."""
        if self._my_id:
            return self._my_id
        response = requests.get(f"{self.site}/api/v1/users/me",
                                auth=self.auth, timeout=self.timeouts)
        if response.status_code >= 300:
            raise RuntimeError(f"users/me: HTTP {response.status_code} "
                               f"{response.text[:200]}")
        self._my_id = int(response.json()["user_id"])
        return self._my_id

    def _ensure_channel(self, channel: str, user_id: int) -> None:
        if channel in self._ensured:
            return
        # The channel is private, and `principals` subscribes EXACTLY who it
        # names - so the bot has to name itself too. Left out, it creates a
        # channel it cannot then read: commands posted there are never seen, and
        # the next setup fails with "Unable to access channel". Needs a bot
        # allowed to subscribe others.
        try:
            self._post("users/me/subscriptions", {
                "subscriptions": json.dumps([{"name": channel}]),
                "principals": json.dumps([self._me(), user_id]),
                "invite_only": "true",
            })
        except RuntimeError as exc:
            # A private channel the bot is not in is invisible to it, and Zulip
            # will not let it join one - so this cannot be repaired from here.
            # Say who has to do what, rather than leaving the raw HTTP 400 to be
            # read as "the channel is broken, delete it".
            if "Unable to access channel" not in str(exc):
                raise
            raise RuntimeError(
                f"the channel {channel} exists but this bot is not subscribed to "
                "it, and a private channel cannot be joined from outside. Add the "
                "bot to it in Zulip (channel settings -> Subscribers); you are a "
                "member, so you may. Channels created from now on include the bot "
                f"from the start. Zulip said: {exc}") from exc
        self._ensured.add(channel)

    def send_or_raise(self, user: str, topic: str, content: str) -> None:
        """One message to the user's channel (or DM); the caller sees
        failures."""
        user_id = self._recipient_for(user)
        if self.mode == "dm":
            self._post("messages", {
                "type": "direct",
                "to": json.dumps([user_id]),
                "content": content,
            })
        else:
            channel = self.channel_template.format(user=user)
            self._ensure_channel(channel, user_id)
            self._post("messages", {
                "type": "stream",
                "to": channel,
                "topic": topic,
                "content": content,
            })

    def setup_user(self, user: str) -> str:
        """Create/subscribe the user's one notification channel - the explicit
        opt-in behind `fundament-booking zulip`. Raises so the CLI shows the real
        reason (unknown email, bot rights, ...)."""
        user_id = self._recipient_for(user)
        channel = self.channel_template.format(user=user)
        self._ensure_channel(channel, user_id)
        return channel

    def send(self, user: str, topic: str, content: str) -> None:
        """send_or_raise, demoted to one journal warning. Never raises."""
        try:
            self.send_or_raise(user, topic, content)
        except Exception as exc:
            log.warning("event=notify-failed user=%s error=%s", user, exc)
