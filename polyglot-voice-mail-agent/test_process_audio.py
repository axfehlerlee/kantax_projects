import unittest
from unittest.mock import AsyncMock, patch

from contacts import sync_contacts
from process_audio import AudioDraft, process_audio
from web_preview import render_voice_draft


class ProcessAudioTest(unittest.IsolatedAsyncioTestCase):
    async def test_new_recording_clears_previous_recipient_selection(self):
        state = sync_contacts(
            {
                "audio_path": "sample.wav",
                "iteration_count": 0,
                "recipient_name": "Yuki Sato",
            },
            selected_email="sato@hoshi.example",
        )
        draft = AudioDraft(
            recipient_name="Mina Lee",
            spoken_email="mina@example.com",
            transcript="Mina Lee에게 일정을 알려 주세요.",
            subject="Meeting schedule",
            body="Could we confirm the meeting time?",
        )
        with (
            patch("process_audio.read_audio", return_value=b"test recording"),
            patch("process_audio.build_audio_model") as build_model,
        ):
            model = build_model.return_value.with_structured_output.return_value
            model.ainvoke = AsyncMock(return_value=draft)
            result = await process_audio(state)

        self.assertEqual(result["recipient_name"], draft.recipient_name)
        self.assertEqual(result["contacts_db"], state["contacts_db"])
        self.assertEqual(result["contact_candidates"], [])
        self.assertIsNone(result["recipient_email"])
        with self.assertRaisesRegex(ValueError, "받는 사람을 먼저 선택"):
            render_voice_draft(result)
