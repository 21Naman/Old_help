"""A silent or near-silent clip must never come back as words (it would read as "she's fine")."""

import io
import math
import struct
import wave

from voice import transcribe


def clip(amplitude: int, seconds: float = 2.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(amplitude * math.sin(i / 6))) for i in range(int(16000 * seconds))))
    return buf.getvalue()


async def test_silence_never_reaches_the_speech_model(monkeypatch):
    async def boom(*_):
        raise AssertionError("silent clip was sent for transcription")

    monkeypatch.setattr(transcribe, "_groq_whisper", boom)
    for amplitude in (0, 150):
        out = await transcribe.transcribe_wav(clip(amplitude), "hi-IN")
        assert out.text == "" and out.provider == "silence_gate"


async def test_invented_words_count_as_nothing_but_real_words_pass(monkeypatch):
    for said, expected in [("Thank you.", ""), (".", ""), ("मैं ठीक हूँ।", "मैं ठीक हूँ।"), ("theek hoon", "theek hoon")]:
        async def fake(raw, preferred, said=said):
            return said, "hi-IN"

        monkeypatch.setattr(transcribe, "WISPR_API_KEY", "")
        monkeypatch.setattr(transcribe, "_groq_whisper", fake)
        assert (await transcribe.transcribe_wav(clip(3000), "hi-IN")).text == expected


async def test_unrelated_words_do_not_close_a_fall(seeded, repo, pushes, monkeypatch):
    from agents import companion, orchestrator
    from agents.schemas import CompanionReply

    monkeypatch.setattr(orchestrator, "NAIVE_MODE", False)

    async def chatter(parent_id, text, *, investigating, source):
        return CompanionReply(say="What are we making today?", language="hi-IN"), companion.RunEffects(), type("G", (), {"denied_tools": []})()

    monkeypatch.setattr(companion, "respond", chatter)
    await orchestrator.on_watch("amma", "fall")
    out = await orchestrator.on_parent_turn("amma", "I'm going to show you how to make a", source="voice", duration_sec=3.0)
    assert repo.open_investigation("amma") is not None
    assert "आप ठीक हैं" in out["say"]
    assert repo.list_alerts("amma")[0]["status"] != "resolved"
