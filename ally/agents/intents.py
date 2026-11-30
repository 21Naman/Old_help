"""Things too important to leave to a model: answering the neighbour question, asking for help,
going to sleep, wanting a call. Matched on her words first; the model handles everything else."""

from __future__ import annotations

import re

_B = r"(?<![\wऀ-ॿ])"
_E = r"(?![\wऀ-ॿ])"


def _any(*phrases: str) -> re.Pattern[str]:
    return re.compile(_B + "(?:" + "|".join(phrases) + ")" + _E, re.I)


YES = _any("yes", "yeah", "yep", "okay call", "please do", "haan", "haa", "ha ji", "ji haan", "bula do", "bulao", "हाँ", "हां", "जी हाँ", "बुला दो", "बुलाओ")
NO = _any("no", "nope", "don'?t", "do not", "nahi", "nahin", "mat", "नहीं", "नही", "मत")
HELP = _any("help me", "i need help", "need help now", "please help", "bachao", "bachaao", "madad chahiye", "madad karo", "बचाओ", "मदद चाहिए", "मदद करो", "मेरी मदद")
SLEEP = _any("good night", "goodnight", "going to sleep", "going to bed", "sone ja rah[ie]", "so rah[ie] hoon", "सोने जा रही", "सोने जा रहा", "सो रही हूँ", "शुभ रात्रि", "गुड नाइट")
OKAY_AGAIN = _any("i am okay", "i'?m okay", "i am fine", "i'?m fine", "theek hoon", "ठीक हूँ", "ठीक हूं")


TAKEN = _any("i took(?: it| my \\w+)?", "i have taken", "i've taken", "taken it", "already took", "done it", "kha li", "le li", "kha liya", "le liya", "खा ली", "खा लिया", "ले ली", "ले लिया", "खाली", "खा चुकी", "ले चुकी", "कर लिया", "हो गया")
NOT_YET = _any("not", "haven'?t", "didn'?t", "nahi", "nahin", "नहीं", "नही", "भूल")


def yes_no(text: str) -> str | None:
    """"yes" / "no" only when it is clearly one of them."""
    if NO.search(text):
        return "no"
    return "yes" if YES.search(text) else None
