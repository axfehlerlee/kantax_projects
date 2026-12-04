import unittest

from contacts import contacts, sync_contacts
from voice_mail_state import VoiceMailState


def draft_for(name: str, email: str | None) -> VoiceMailState:
    return {
        "audio_path": "sample.wav",
        "iteration_count": 0,
        "recipient_name": name,
        "spoken_email": email,
    }


class ContactSyncTest(unittest.TestCase):
    def test_missing_or_malformed_spoken_address_is_not_registered(self):
        for email in (
            None,
            "",
            "not an email",
            "local-only",
            "first@@example.com",
            "one@example.com, two@example.com",
            "One <one@example.com>",
        ):
            with self.subTest(email=email):
                result = sync_contacts(draft_for("New Contact", email))
                self.assertEqual(result["contacts_db"], contacts)
                self.assertEqual(result["contact_candidates"], [])
                self.assertIsNone(result["recipient_email"])

    def test_new_address_is_retained_once_and_requires_selection(self):
        address = "조달+demo@example.com"
        result = sync_contacts(draft_for("New Contact", address))
        second = sync_contacts({**result, "spoken_email": None})
        self.assertEqual(second["contact_candidates"], [("New Contact", "", address)])
        self.assertEqual(len(second["contacts_db"]), len(contacts) + 1)
        self.assertIsNone(second["recipient_email"])
        selected = sync_contacts(second, selected_email=address)
        self.assertEqual(selected["recipient_email"], address)

    def test_existing_name_keeps_both_recipients_until_selection(self):
        result = sync_contacts(draft_for("사토 유키", "new@example.com"))
        self.assertEqual(result["contact_candidates"], contacts)
        self.assertIsNone(result["recipient_email"])
        with self.assertRaises(ValueError):
            sync_contacts(result, selected_email="new@example.com")
