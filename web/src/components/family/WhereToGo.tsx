/** Where she is, and the number for an emergency. Suraksha never dials 112 itself: a person does. */
export function WhereToGo({ address }: { address?: string | null }) {
  return (
    <div className="mt-3">
      {address && (
        <p className="m-0 text-[1.15rem] font-semibold text-ink">
          Go to: {address}
        </p>
      )}
      <a href="tel:112" className="btn btn-ghost btn-lg btn-block mt-2 no-underline">
        Call 112
      </a>
    </div>
  );
}
