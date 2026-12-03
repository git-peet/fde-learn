/** One place that turns any thrown value into text for a person. */

interface ErrorLike {
  message?: unknown
  response?: { data?: { detail?: unknown } }
}

/** The server detail, when the API answered with one. */
export function apiDetail(error: unknown): string | null {
  const detail = (error as ErrorLike | undefined)?.response?.data?.detail
  if (typeof detail === "string" && detail.trim() !== "") {
    return detail
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: unknown } | undefined
    if (typeof first?.msg === "string" && first.msg.trim() !== "") {
      return first.msg
    }
  }
  return null
}

/**
 * The message a person should see, in this order:
 *
 * 1. the server's detail, when the API sent one;
 * 2. for a failure with no HTTP response (network down, or a non-HTTP error
 *    we threw ourselves) its own message, which names the actual cause;
 * 3. the caller's fallback.
 *
 * A response without a usable detail deliberately falls through to the fallback:
 * Axios's "Request failed with status code 500" is noise next to the sentence
 * the screen was written to show.
 */
export function errorMessage(
  error: unknown,
  fallback = "Something went wrong.",
): string {
  const detail = apiDetail(error)
  if (detail) return detail

  const like = error as ErrorLike | undefined
  if (like?.response === undefined) {
    const message = like?.message
    if (typeof message === "string" && message.trim() !== "") {
      return message
    }
  }
  return fallback
}
