/** Today's steps against the daily goal. `count` is null until her phone has reported. */
export function StepsBar({ count, goal, who, hi }: { count: number | null; goal: number; who: "She" | "You"; hi?: boolean }) {
  const done = count !== null && count >= goal;
  const note =
    count === null
      ? hi
        ? "फ़ोन से अभी गिनती नहीं आई।"
        : "No count from the phone yet."
      : done
        ? hi
          ? "आज का लक्ष्य पूरा हुआ।"
          : `${who} met today's goal.`
        : hi
          ? `${(goal - count).toLocaleString("en-IN")} कदम और।`
          : `${(goal - count).toLocaleString("en-IN")} steps to go.`;
  return (
    <div className="mt-3">
      <p className="m-0 text-[1.6rem] font-bold leading-none text-ink">
        {count === null ? "—" : count.toLocaleString("en-IN")}
        <span className="text-base font-medium text-ink-faint">
          {" "}
          / {goal.toLocaleString("en-IN")} {hi ? "कदम" : "steps"}
        </span>
      </p>
      <div
        className="mt-2 h-3.5 overflow-hidden rounded border-2 border-ink bg-paper-sunk"
        role="progressbar"
        aria-label={hi ? "आज के कदम" : "Steps today"}
        aria-valuemin={0}
        aria-valuemax={goal}
        aria-valuenow={Math.min(count ?? 0, goal)}
      >
        <div className={done ? "h-full bg-ok" : "h-full bg-ink-soft"} style={{ width: `${Math.min(100, ((count ?? 0) / goal) * 100)}%` }} />
      </div>
      <p className={done ? "m-0 mt-2 font-bold text-ok" : "m-0 mt-2 text-ink-soft"}>{note}</p>
    </div>
  );
}
