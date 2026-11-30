# Suraksha

**Voice-first care for a parent who lives alone.** She talks to it in Hindi, Hinglish or English. Her children see how her day is going. There is no camera, and they never see her conversations.

[Demo video (3 minutes)](https://youtu.be/OrykQnrGVhk) · [Parent screen](https://suraksha-atreides-web.onrender.com/parent/) · [Family screen](https://suraksha-atreides-web.onrender.com/home/)

Built by team Atreides.

## Try it in two minutes

Open the two screens side by side. Use **a normal window for one and an incognito window for the other**. Two tabs of the same kind share one sign-in, so the second would replace the first.

| Window | Open | Username | Password |
|---|---|---|---|
| Parent | https://suraksha-atreides-web.onrender.com/parent/ | `amma` | `password` |
| Child | https://suraksha-atreides-web.onrender.com/home/ | `rahul` | `password` |

The server is on a free plan, so the first sign-in can take about a minute.

Then, on the parent screen, allow the microphone, tap it, speak, and tap again to send:

1. **Set a medicine reminder.** "रात 9 बजे BP की गोली याद दिलाना" or "Remind me to take my BP tablet at 9 pm." It appears on the child's screen.
2. **Set a reminder for a meeting.** "Remind me about my meeting at 5 pm."
3. **Ask for a call.** "Beta ko bolo shaam ko call kare" or "Ask my son to call me this evening." The child's screen shows the booked call.
4. **Press मदद चाहिए ("I need help")**, the large button further down the parent screen. Suraksha answers her out loud, and the child's screen changes to "Getting someone to Aunty".

The child's screen refreshes every few seconds. If you would rather type, press **More** (और) on the parent screen. `priya` (daughter) and `sunita` (neighbour) use the same password.

This is a shared demo with made-up data, so you may see reminders another visitor created.

## What makes it different

- **One mic, no menus.** Someone who finds apps hard only has to talk, and can switch between Hindi and English mid-sentence.
- **Care without surveillance.** The family sees reminders, medicines, steps, wake and sleep times. They do not see what she said.
- **She sets the privacy rules by voice.** "Don't tell Priya about my health" becomes a Cedar policy that is checked before any agent tool runs, and she can read the log of what was allowed or refused.
- **It asks her before alarming anyone.** After a fall it asks aloud if she is alright. No answer alerts the family. "I'm fine" that the sensors cannot confirm becomes a request to her daughter to call.
- **It saves her from asking twice.** A call request is booked into a time her son is free and she is awake.
- **The model talks; code decides.** Language models understand and phrase. Who gets alerted, and when, is decided by code that is covered by tests.
- **It covers the whole path.** Web screens for parent, child and neighbour, a Wear OS watch app, an Android phone app and one server.

The problem is real: in a UK study of people over 90, about four in five who fell while alone and could not get up did not use their call alarm (Fleming and Brayne, BMJ 2008).

## What works where

| Feature | Live demo | With your own hardware or accounts |
|---|---|---|
| Talking in Hindi or English, spoken replies | Yes | Yes |
| Medicine and meeting reminders, seen by the child | Yes | Yes |
| Call requests, seen by the child | Yes, against sample busy hours | Google Calendar, once linked |
| Help button and family alert | Yes, on screen | Also rings phones |
| Fall detection | No | Needs a Wear OS watch or an Android phone running our app |
| Real phone calls | No | Needs Twilio |
| Steps from her body | No | Needs the watch or phone |

Why some things are not in the live demo:

- **Falls and steps need hardware.** A browser has no watch on her wrist. The demo video shows both on real devices.
- **Phone calls are tied to specific numbers.** They need a Twilio account, API keys, a calling number and the family's own numbers set up for it. We left these off the public demo so that no visitor can ring anyone.
- **Google Calendar is tied to one family.** It needs that child's calendar and a service-account key.

Not built yet: heart rate and stress on the family screen. Fall accuracy and false-alarm rates have not been measured. Suraksha is not a medical device and does not call emergency services; alert screens show 112.

## Run it on your computer

You need macOS or Linux (on Windows, use WSL), Python 3.11+ and Node.js 20+.

**1. Get the code**

```bash
git clone https://github.com/21Naman/Old_help.git
cd Old_help
```

**2. Add a key so you can talk to it.** A free key from [console.groq.com](https://console.groq.com) is enough. Put it in a file called `ally/.env`:

```
GROQ_API_KEY=your-key-here
# optional, used first for replies when present:
GEMINI_API_KEY=your-key-here
```

**3. Start it**

```bash
sh start.sh
```

The first run installs the dependencies and needs internet. When it prints "Suraksha is running", open:

- Parent: <http://localhost:3000/parent>
- Child: <http://127.0.0.1:3000/home> (choose Family or Neighbour at the top)

There is no password on your own computer, and the two addresses can sit in ordinary tabs. Stop it with Ctrl-C.

**Without any key** it still starts: screens, Help, alerts, typed call requests and spoken replies work, but it cannot understand speech or chat. Log messages about a missing key are expected then. A `GROQ_API_KEY` or `GEMINI_API_KEY` already set in your terminal takes priority over `ally/.env`, so unset an old one if you see "Invalid API Key".

Google Calendar and phone call settings are listed in [`ally/.env.example`](ally/.env.example).

## How it works

```
Parent screen / watch / phone
        │  speech
        ▼
FastAPI server (ally/)
  speech to text  →  agent  →  Cedar consent check  →  action  →  spoken reply
        │
        ▼
Child and neighbour screens
```

| Part | Uses |
|---|---|
| Server | Python, FastAPI, SQLite (Postgres supported) |
| Agents | Strands Agents; Gemini Flash-Lite with a Groq model as fallback |
| Speech to text | Groq Whisper |
| Spoken replies | Edge neural voices (`edge-tts`) |
| Consent | Cedar |
| Calendar and calls | Google Calendar API, Twilio |
| Web | Next.js, TypeScript |
| Watch | Kotlin, Wear OS 2 and later; tried on a Fossil Gen 5E |
| Phone | Kotlin, Android |

The code includes a Wispr Flow speech-to-text provider that is tried first when `WISPR_API_KEY` is set. Its API needs approved access, which we do not have, so speech goes to Groq Whisper.

## Where to look in the code

| Folder or file | What is there |
|---|---|
| [`ally/agents/`](ally/agents) | The companion agent and its tools |
| [`ally/policy/`](ally/policy) | Cedar consent rules and the check before every tool call |
| [`ally/escalation/`](ally/escalation) | Who is asked, in what order, after an alert |
| [`ally/proactive/`](ally/proactive) | Reminders, call booking, the morning check-in |
| [`ally/getup/`](ally/getup) | The sensor check after a fall |
| [`ally/tests/`](ally/tests) | 194 server tests |
| [`web/`](web) | Parent, child and neighbour screens |
| [`wear-os/`](wear-os/README.md) | Watch app |
| [`phone/`](phone/README.md) | Android phone app |

Run the tests (no network needed):

```bash
cd ally
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

Other folders and the `SURAKSHA_BIBLE_*` files come from earlier versions and planning; the demo does not use them.

## Host your own copy

In [Render](https://render.com), choose New, then Blueprint, and pick this repository. [`render.yaml`](render.yaml) sets up the server and web app; you enter a Groq key, a Gemini key and a password for the demo users. A hosted copy cannot ring anyone, and its data resets when it restarts.
