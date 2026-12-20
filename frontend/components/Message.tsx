/** An error or status line. Screen readers announce it when it appears. */
export function ErrorLine({ text }: { text: string | null }) {
  return (
    <p role="alert" className={text ? "error" : "sr-only"}>
      {text}
    </p>
  );
}

export function StatusLine({ text }: { text: string | null }) {
  return (
    <p role="status" className={text ? "ok" : "sr-only"}>
      {text}
    </p>
  );
}
