"""Chat: istalgan faol xodim istalgan faol xodimga yoza oladi (tashkilot cheklovi yo'q), nofaol xodim - yo'q."""
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from chat.models import Conversation, Message
from chat.services import (
    add_group_members, create_group_conversation, get_or_create_direct_conversation, hide_conversation, touch_online,
)
from main.testing import make_employee, make_org


class ChatAccessTests(TestCase):
    def setUp(self):
        self.org_a = make_org("client")
        self.org_b = make_org("worker")
        self.user_a, self.a = make_employee(self.org_a, first="Alisher", last="Aliyev")
        self.user_a2, self.a2 = make_employee(self.org_a, first="Anvar", last="Aliyev")
        self.user_b, self.b = make_employee(self.org_b, first="Bobur", last="Boboyev")
        self.user_off, self.off = make_employee(self.org_b, first="Nofaol", last="Boboyev", active=False)
        self.api = APIClient()
        self.api.force_authenticate(self.user_a)

    def _names(self, response):
        return {item["name"] for item in response.json()["results"]}

    def test_contacts_include_other_organizations(self):
        names = self._names(self.api.get("/api/v1/chat/contacts/", {"q": "Boboyev"}))
        self.assertTrue(any("Bobur" in n for n in names))

    def test_contacts_exclude_inactive_and_self(self):
        names = self._names(self.api.get("/api/v1/chat/contacts/"))
        self.assertFalse(any("Nofaol" in n for n in names))
        self.assertFalse(any("Alisher" in n for n in names))
        self.assertTrue(any("Anvar" in n for n in names))

    def test_open_direct_chat_with_other_organization(self):
        response = self.api.post("/api/v1/chat/open/", {"target": self.b.id}, format="json")
        self.assertEqual(response.status_code, 200)
        conversation = Conversation.objects.get(pk=response.json()["conversation_id"])
        self.assertTrue(conversation.has_participant(self.a))
        self.assertTrue(conversation.has_participant(self.b))

    def test_cannot_open_chat_with_inactive_employee(self):
        response = self.api.post("/api/v1/chat/open/", {"target": self.off.id}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_group_mixes_organizations_but_skips_inactive(self):
        group = create_group_conversation(self.a, "Aralash", [self.a2.id, self.b.id, self.off.id])
        ids = set(group.participants.values_list("id", flat=True))
        self.assertEqual(ids, {self.a.id, self.a2.id, self.b.id})

    def test_add_members_skips_inactive(self):
        _, extra = make_employee(self.org_a, first="Qo'shimcha", last="Xodim")
        group = create_group_conversation(self.a, "Guruh", [self.a2.id, self.b.id])
        added = add_group_members(group, [extra.id, self.off.id])
        self.assertEqual(set(added), {extra.id})

    def test_api_contacts_and_open(self):
        api = APIClient()
        api.force_authenticate(self.user_a)
        names = {x["name"] for x in api.get("/api/v1/chat/contacts/", {"q": "Boboyev"}).json()["results"]}
        self.assertTrue(any("Bobur" in n for n in names))
        self.assertFalse(any("Nofaol" in n for n in names))
        self.assertEqual(api.post("/api/v1/chat/open/", {"target": self.b.id}, format="json").status_code, 200)
        self.assertEqual(api.post("/api/v1/chat/open/", {"target": self.off.id}, format="json").status_code, 404)

    def test_ai_and_saved_conversations_still_open(self):
        for target in ("ai", "saved"):
            with mock.patch("chat.realtime._send"):
                response = self.api.post("/api/v1/chat/open/", {"target": target}, format="json")
            self.assertEqual(response.status_code, 200, target)


class ConversationListTests(TestCase):
    """Suhbatlar ro'yxati: so'rovlar soni suhbat soniga bog'liq emas, natija esa avvalgidek."""

    def setUp(self):
        self.org = make_org("client")
        self.user, self.me = make_employee(self.org, first="Alisher", last="Aliyev")
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def _list(self):
        with CaptureQueriesContext(connection) as ctx:
            rows = self.api.get("/api/v1/chat/conversations/").json()["results"]
        return rows, len(ctx)

    def _chat(self, i, group=False):
        _, other = make_employee(self.org, first=f"X{i}", last="Boboyev")
        if group:
            _, third = make_employee(self.org, first=f"Y{i}", last="Boboyev")
            conv = create_group_conversation(self.me, f"Guruh {i}", [other.id, third.id])
        else:
            conv = get_or_create_direct_conversation(self.me, other)
        Message.objects.create(conversation=conv, sender=other, body="eski")
        Message.objects.create(conversation=conv, sender=other, body=f"yangi {i}")
        touch_online(other)
        return conv, other

    def test_query_count_is_constant(self):
        for i in range(2):
            self._chat(i, group=bool(i % 2))
        self._list()                                           # birinchi so'rovdagi bir martalik yuklashlar
        _, few = self._list()
        for i in range(2, 12):
            self._chat(i, group=bool(i % 2))
        rows, many = self._list()
        self.assertEqual(len(rows), 12)
        self.assertEqual(many, few)

    def test_row_values(self):
        conv, other = self._chat(1)
        Message.objects.create(conversation=conv, sender=other, body="o'chirilgan", is_deleted=True)
        Message.objects.create(conversation=conv, sender=self.me, body="javob")
        row = self._list()[0][0]
        self.assertEqual((row["last_message"], row["unread_count"], row["online"], row["title"]), ("javob", 2, True, other.full_name))

        hide_conversation(conv, self.me)                       # "o'chirgandan" keyin faqat yangi xabarlar ko'rinadi
        conv.hidden_for.remove(self.me)
        row = self._list()[0][0]
        self.assertEqual((row["last_message"], row["unread_count"], row["last_message_at"]), ("", 0, None))
        Message.objects.create(conversation=conv, sender=other, body="qaytdi")
        row = self._list()[0][0]
        self.assertEqual((row["last_message"], row["unread_count"]), ("qaytdi", 1))

    def test_group_flags_and_empty_chat(self):
        self._chat(2, group=True)
        row = self._list()[0][0]
        self.assertEqual((row["member_count"], row["is_admin"], row["other_id"]), (3, True, None))
        get_or_create_direct_conversation(self.me, make_employee(self.org, first="Z", last="Boboyev")[1])
        empty = [r for r in self._list()[0] if r["kind"] == "direct"][0]
        self.assertEqual((empty["last_message"], empty["unread_count"], empty["online"]), ("", 0, False))
