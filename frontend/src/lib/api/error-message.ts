/**
 * Every backend error response is FastAPI's own `{"detail": "..."}`
 * shape (a plain HTTPException, or Pydantic validation's own detail
 * array — the latter isn't unwrapped here, "Something went wrong" is a
 * reasonable fallback for a validation shape no call site in this app
 * should actually trigger, since forms validate before submitting).
 * One shared extractor instead of each call site re-deriving it —
 * duplicated three times in checkout/page.tsx alone before this existed.
 */
export function errorMessage(err: unknown, fallback = "Something went wrong — please try again."): string {
  if (err && typeof err === "object" && "response" in err) {
    const response = (err as { response?: { data?: { detail?: string } } }).response;
    if (typeof response?.data?.detail === "string") return response.data.detail;
  }
  return fallback;
}
