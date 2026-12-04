from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from domain.approval import require_approval, revised
from domain.voice_mail_state import VoiceMailState


ModelStep = Callable[[VoiceMailState], Awaitable[VoiceMailState]]
MailSender = Callable[[VoiceMailState], VoiceMailState]


@dataclass(frozen=True)
class MailFlow:
    analyze: ModelStep
    review: ModelStep
    rewrite: ModelStep
    deliver: MailSender

    async def create(self, state: VoiceMailState) -> VoiceMailState:
        draft = await self.analyze(state)
        return {**draft, "draft_version": 1, "approved_version": None, "approved": None}

    async def refine(self, state: VoiceMailState) -> VoiceMailState:
        draft = await self.rewrite(state)
        return {**draft, **revised(state)}

    def send(self, state: VoiceMailState) -> VoiceMailState:
        require_approval(state)
        return self.deliver(state)
