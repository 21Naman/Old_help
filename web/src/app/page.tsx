import Link from "next/link";

const REPO = "https://github.com/21Naman/Old_help";

/** What it is built with (real dependencies, not customer logos). */
const BUILT_WITH = ["WEAR OS", "ANDROID", "NEXT.JS", "FASTAPI", "CEDAR", "GROQ WHISPER", "GEMINI", "GOOGLE CALENDAR", "TWILIO"];

const FEATURES = [
  ["Voice companion", "Speak in Hindi, Hinglish or English and hear the answer.", "mic"],
  ["Medicine reminders", "Set by voice. Family sees done or not done.", "pill"],
  ["Daily routine", "Steps from the phone, wake time and good night.", "steps"],
  ["Call booking", "\"Ask my son to call in the evening\" finds a free time.", "calendar"],
  ["Fall check", "Watch or phone senses a fall and asks aloud.", "alert"],
  ["Privacy by voice", "The parent decides who hears what.", "lock"],
] as const;

const ICONS: Record<string, string> = {
  mic: "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Zm-6 8a6 6 0 0 0 12 0M12 17v4M8 21h8",
  pill: "M10.5 20.5a5 5 0 0 1-7-7l10-10a5 5 0 0 1 7 7l-10 10ZM8.5 8.5l7 7",
  steps: "M4 20h4v-4h4v-4h4V8h4",
  calendar: "M4 6h16v15H4zM4 10h16M8 3v5M16 3v5",
  alert: "M12 4 21 20H3L12 4Zm0 6v4m0 3v.5",
  lock: "M6 11h12v10H6zM8 11V8a4 4 0 0 1 8 0v3",
};

function Icon({ name }: { name: string }) {
  return (
    <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#000" strokeWidth="2" strokeLinecap="square" aria-hidden>
      <path d={ICONS[name]} />
    </svg>
  );
}

const wrap = "mx-auto max-w-6xl px-5 md:px-8";

export default function LandingPage() {
  return (
    <div className="land">
      <header className="fixed inset-x-0 top-0 z-50 h-20 border-b-2 border-black bg-[var(--sage)]">
        <div className={`${wrap} flex h-full items-center justify-between gap-4`}>
          <Link href="/" className="face flex items-center gap-2.5 text-2xl text-black no-underline">
            <span className="flex h-10 w-10 items-center justify-center bg-black text-[var(--sage)]">S</span>
            Suraksha
          </Link>
          <nav className="hidden items-center gap-8 font-bold md:flex">
            <a className="text-black" href="#features">Features</a>
            <a className="text-black" href="#fall">After a fall</a>
            <a className="text-black" href="#people">Who it is for</a>
          </nav>
          <Link href="/parent" className="push push-dark">Open the app</Link>
        </div>
      </header>

      <main>
        <section className="dots border-b-2 border-black pt-32 pb-20">
          <div className={`${wrap} grid items-center gap-14 lg:grid-cols-2`}>
            <div>
              <p className="m-0 inline-block rounded-full border-2 border-black bg-white px-4 py-1.5 text-sm font-bold">
                Voice first, for parents in India who live alone
              </p>
              <h1 className="mt-6 text-[clamp(3rem,8vw,6rem)] leading-[0.95]">
                Care without <span className="outline-word">watching</span>.
              </h1>
              <p className="mt-6 max-w-[44ch] text-lg">
                A parent talks to Suraksha. Their family sees how the day is going and hears from it when someone is needed.
              </p>
              <div className="mt-8 flex flex-wrap gap-5">
                <Link href="/parent" className="push push-lg push-dark">Open the parent screen</Link>
                <Link href="/home" className="push push-light">Open the family screen</Link>
              </div>
            </div>

            {/* A drawing of the family screen with example entries, labelled as such. */}
            <div className="overflow-hidden rounded-2xl border-2 border-black bg-white shadow-[12px_12px_0_0_#000]">
              <div className="flex items-center gap-2 bg-black px-4 py-3">
                {["#ff5f57", "#febc2e", "#28c840"].map((c) => (
                  <span key={c} className="h-3 w-3 rounded-full" style={{ background: c }} />
                ))}
                <span className="ml-auto text-xs font-bold text-white">Family screen, example</span>
              </div>
              <div className="grid grid-cols-2 gap-3 p-4">
                <div className="col-span-2 border-2 border-black bg-[var(--sage-deep)] p-4">
                  <p className="face m-0 text-2xl">Aunty is okay</p>
                  <p className="m-0 text-sm">Nothing needs you.</p>
                </div>
                <div className="col-span-2 flex items-center justify-between gap-3 border-2 border-black p-4">
                  <span>BP tablet, after breakfast</span>
                  <span className="border-2 border-black bg-[var(--paper)] px-2 py-0.5 text-sm font-bold">Done</span>
                </div>
                <div className="bg-[var(--dark)] p-4 text-white">
                  <p className="m-0 text-sm">Steps today</p>
                  <div className="mt-3 h-3 border-2 border-white">
                    <div className="h-full w-2/3 bg-[var(--sage-deep)]" />
                  </div>
                </div>
                <div className="bg-[var(--dark)] p-4 text-white">
                  <p className="m-0 text-sm">Next call</p>
                  <p className="face m-0 mt-1 text-xl">This evening</p>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="relative border-b-2 border-black bg-[var(--dark)] py-5" aria-label="Built with">
          <input id="pause-strip" type="checkbox" className="peer sr-only" />
          <div className="marquee overflow-hidden">
            <div className="strip">
              {[0, 1].map((copy) => (
                <ul key={copy} aria-hidden={copy === 1} className="m-0 flex list-none gap-12 p-0 pr-12">
                  {BUILT_WITH.map((name) => (
                    <li key={name} className="face whitespace-nowrap text-2xl text-[var(--sage-deep)]">{name}</li>
                  ))}
                </ul>
              ))}
            </div>
          </div>
          <label htmlFor="pause-strip" className="mx-auto mt-3 block w-max cursor-pointer text-xs font-bold text-[var(--sage)] underline">
            Pause or play
          </label>
        </section>

        <section className="py-20">
          <div className={`${wrap} grid gap-8 md:grid-cols-2`}>
            <div className="rounded-3xl border-2 border-dashed border-gray-400 bg-[#f4f4f5] p-8">
              <h2 className="text-3xl text-gray-700">Today</h2>
              <ul className="m-0 mt-5 list-none space-y-4 p-0 font-bold text-gray-700">
                {["Calls get missed, and texting is hard", "Cameras take away privacy", "A fall alert ends at \"I'm OK\" or an SOS"].map((t) => (
                  <li key={t} className="flex gap-3"><span aria-hidden>✕</span>{t}</li>
                ))}
              </ul>
            </div>
            <div className="box-lg dots rounded-3xl! p-8">
              <h2 className="text-3xl">With Suraksha</h2>
              <ul className="m-0 mt-5 list-none space-y-4 p-0 font-bold">
                {["The parent just talks", "No camera, and no view of their conversations", "A middle step: \"please give them a call\""].map((t) => (
                  <li key={t} className="flex gap-3"><span aria-hidden>✓</span>{t}</li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section id="features" className="dots scroll-mt-20 border-y-2 border-black py-20">
          <div className={wrap}>
            <h2 className="text-5xl">What it does</h2>
            <div className="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map(([title, body, icon]) => (
                <article key={title} className="tile box bg-white p-6">
                  <div className="tile-icon flex h-16 w-16 items-center justify-center border-2 border-black"><Icon name={icon} /></div>
                  <h3 className="mt-5 text-2xl">{title}</h3>
                  <p className="m-0 mt-2">{body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="fall" className="scroll-mt-20 bg-[var(--dark)] py-24 text-white">
          <div className={wrap}>
            <h2 className="text-5xl text-white">After a fall</h2>
            <ol className="relative m-0 mt-14 grid list-none gap-10 p-0 md:grid-cols-3">
              <span aria-hidden className="absolute top-12 right-[16%] left-[16%] hidden h-1 bg-[#272727] md:block" />
              {[
                ["1", "It asks", "The watch or phone senses the fall and Suraksha asks aloud.", "var(--sage-deep)"],
                ["2", "It listens", "If they say they are fine but the sensors cannot confirm it, a child is asked to call.", "var(--sage)"],
                ["3", "It reaches someone", "No answer: family is alerted, and a neighbour if the parent switched that on.", "#fff"],
              ].map(([n, title, body, ring]) => (
                <li key={n} className="relative text-center">
                  <span className="face mx-auto flex h-24 w-24 items-center justify-center rounded-full border-4 bg-[var(--dark)] text-4xl" style={{ borderColor: ring }}>{n}</span>
                  <h3 className="mt-5 text-2xl text-white">{title}</h3>
                  <p className="mx-auto mt-2 max-w-[32ch] text-[#dcd9d1]">{body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="people" className="scroll-mt-20 py-20">
          <div className={wrap}>
            <h2 className="text-5xl">Who it is for</h2>
            <div className="mt-10 grid gap-6 md:grid-cols-3">
              {[
                ["Parent", "A big mic and a Help button, on a screen or a watch.", "box bg-[var(--sage-deep)]"],
                ["Family", "What needs them, today's reminders, medicines and steps.", "box-lg bg-[var(--sage)]"],
                ["Neighbour", "A blank screen until someone is needed at the door.", "box bg-[#272727] text-white"],
              ].map(([who, what, cls]) => (
                <article key={who} className={`${cls} p-7`}>
                  <span className="inline-block rounded-full border-2 border-black bg-white px-3 py-1 text-sm font-bold text-black">{who}</span>
                  <p className="face m-0 mt-8 text-3xl leading-tight">{what}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="border-y-2 border-black bg-[var(--sage-deep)] py-20">
          <div className={wrap}>
            <h2 className="text-5xl">What it will not do</h2>
            <div className="mt-10 grid gap-6 md:grid-cols-3">
              {[
                ["No camera", "Family sees the day, never a live view."],
                ["No siren on its own", "It calls people the parent knows. It does not dial emergency services."],
                ["Not a medical device", "In an emergency in India, call 112."],
              ].map(([title, body]) => (
                <article key={title} className="rounded-[2px] rounded-tr-3xl rounded-bl-3xl border-2 border-black bg-white p-7">
                  <h3 className="text-2xl">{title}</h3>
                  <p className="m-0 mt-2">{body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="dots py-24 text-center">
          <div className={wrap}>
            <h2 className="text-[clamp(2.5rem,6vw,4.5rem)] leading-none">See it for yourself</h2>
            <div className="mt-9 flex flex-wrap justify-center gap-5">
              <Link href="/parent" className="push push-lg push-dark">Open the parent screen</Link>
              <Link href="/home" className="push push-light">Open the family screen</Link>
            </div>
            <p className="m-0 mt-6 text-sm">On either screen, choose who you are from the menu at the top.</p>
          </div>
        </section>
      </main>

      <footer className="bg-[var(--dark)] py-14 text-[#dcd9d1]">
        <div className={`${wrap} grid gap-10 sm:grid-cols-2 md:grid-cols-4`}>
          <div>
            <p className="face m-0 text-2xl text-white">Suraksha</p>
            <p className="m-0 mt-2 text-sm">Care without watching.</p>
          </div>
          {[
            ["Screens", [["Parent", "/parent"], ["Family", "/home"], ["Privacy log", "/parent/privacy"]]],
            ["This page", [["Features", "#features"], ["After a fall", "#fall"], ["Who it is for", "#people"]]],
            ["Project", [["Code on GitHub", REPO], ["Call 112", "tel:112"]]],
          ].map(([title, links]) => (
            <div key={title as string}>
              <p className="face m-0 text-lg text-white">{title as string}</p>
              <ul className="m-0 mt-3 list-none space-y-2 p-0 text-sm">
                {(links as string[][]).map(([label, href]) => (
                  <li key={label}><a className="text-[#dcd9d1]" href={href}>{label}</a></li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </footer>
    </div>
  );
}
