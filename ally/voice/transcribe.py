"""Speech-to-text for 16 kHz PCM16 WAV clips from the browser recorder.

Wispr Flow is the primary provider; it takes the WAV as-is. Groq Whisper is the second provider,
used when Wispr has no key or fails. Both handle Hindi, Indian English and a mix of the two, and
both are told the parent's language first so she never has to choose one.
"""

from __future__ import annotations

import array
import base64
import io
import re
import wave
from dataclasses import dataclass

import httpx

from config import GROQ_STT_MODEL, WISPR_API_KEY, WISPR_API_URL
from core.errors import AllyError
from core.log import log

MAX_CLIP_SECONDS = 12
LANGUAGE_OPTIONS = ["en-IN", "hi-IN"]
# Speech models invent words from silence ("Thank you."). After a fall that would read as "she's fine",
# so a clip with no audible sound is never sent, and these inventions count as nothing heard.
# Erring this way only means she is asked again, and silence goes on to call family.
SPEECH_RMS = 300
INVENTED = {"", "thank you", "thanks", "thank you for watching", "thanks for watching", "you", "bye", "धन्यवाद"}


class BadAudio(AllyError):
    status = 400
    code = "bad_audio"


@dataclass
class Transcript:
    text: str
    language: str
    duration_sec: float
    provider: str = ""


def pcm_from_wav(raw: bytes) -> tuple[bytes, int, float]:
    try:
        with wave.open(io.BytesIO(raw), "rb") as wav:
            rate, width, channels = wav.getframerate(), wav.getsampwidth(), wav.getnchannels()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise BadAudio("That recording could not be read. Please try again.", detail=repr(exc)) from exc
    if width != 2 or channels != 1:
        raise BadAudio("Unsupported recording format.", detail=f"width={width} channels={channels}")
    duration = len(frames) / 2 / rate
    if duration > MAX_CLIP_SECONDS + 0.5:
        raise BadAudio("That recording was too long. Please keep it short.", detail=f"{duration:.1f}s")
    return frames, rate, duration


def _bcp47(code: str | None, preferred: str) -> str:
    """Providers answer with "hi"/"en" (or "hindi"); the rest of Ally speaks hi-IN / en-IN."""
    code = (code or "").lower()
    if code.startswith("hi"):
        return "hi-IN"
    if code.startswith("en"):
        return "en-IN"
    return preferred if preferred in LANGUAGE_OPTIONS else "hi-IN"


async def _wispr(raw: bytes, preferred: str) -> tuple[str, str]:
    first = "hi" if preferred == "hi-IN" else "en"
    body = {
        "audio": base64.b64encode(raw).decode(),
        "language": [first, "en" if first == "hi" else "hi"],
        "context": {"app": {"type": "other"}},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(WISPR_API_URL, json=body, headers={"Authorization": f"Bearer {WISPR_API_KEY}"})
    resp.raise_for_status()
    data = resp.json()
    return str(data.get("text") or ""), _bcp47(data.get("detected_language"), preferred)


async def _groq_whisper(raw: bytes, preferred: str) -> tuple[str, str]:
    import litellm

    async def run(forced: str | None) -> tuple[str, str]:
        clip = io.BytesIO(raw)
        clip.name = "clip.wav"
        resp = await litellm.atranscription(
            model=f"groq/{GROQ_STT_MODEL}",
            file=clip,
            response_format="verbose_json",
            prompt="Hindi in Devanagari, Hinglish or Indian English.",
            **({"language": forced} if forced else {}),
        )
        detected = getattr(resp, "language", None) or (resp.get("language") if hasattr(resp, "get") else None)
        return str(resp.text or ""), str(detected or "")

    text, detected = await run(None)
    if unexpected(text, detected):
        text, detected = await run("hi" if re.search(r"[\u0600-\u06FF]", text) else preferred[:2])
    return text, _bcp47(detected, preferred)


def audible(pcm: bytes, rate: int) -> bool:
    """Is any stretch of the clip louder than a quiet room? Needs about a quarter second of it."""
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])
    window = max(1, rate // 20)  # 50 ms
    loud = 0
    for start in range(0, len(samples) - window + 1, window):
        chunk = samples[start : start + window]
        if sum(s * s for s in chunk) / window >= SPEECH_RMS**2:
            loud += 1
    return loud >= 5


def unexpected(text: str, detected: str) -> bool:
    """She speaks Hindi or English. Urdu script, or any other language, means it guessed wrong."""
    wrong_script = any(c.isalpha() and not (c < "\u0250" or "\u0900" <= c <= "\u097f") for c in text)
    return wrong_script or (bool(detected) and not detected.lower().startswith(("en", "hi")))


def heard_words(text: str) -> str:
    """The transcript, or "" when it is punctuation or a known invention."""
    bare = re.sub(r"[^\w\u0900-\u097F ]+", "", text).strip().lower()
    return "" if bare in INVENTED else text.strip()


async def transcribe_wav(raw: bytes, preferred_language: str) -> Transcript:
    pcm, rate, duration = pcm_from_wav(raw)
    if not audible(pcm, rate):
        log("stt_silent_clip", duration=round(duration, 1))
        return Transcript("", preferred_language, duration, "silence_gate")
    if WISPR_API_KEY:
        try:
            text, language = await _wispr(raw, preferred_language)
            return Transcript(heard_words(text), language, duration, "wispr")
        except Exception as exc:  # fall through to the second provider; logged, not hidden
            log("stt_failover", frm="wispr", to="groq_whisper", error=repr(exc))
    text, language = await _groq_whisper(raw, preferred_language)
    return Transcript(heard_words(text), language, duration, "groq_whisper")
