import {
  type QueryKey,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query"

import useCustomToast from "@/hooks/useCustomToast"
import { errorMessage } from "@/lib/errors"

interface AppMutationOptions<TData, TVars> {
  mutationFn: (vars: TVars) => Promise<TData>
  /** Copy shown on success; a function receives the result and variables. */
  successMessage?: string | ((data: TData, vars: TVars) => string)
  /** Query keys invalidated after the mutation settles. */
  invalidate?: QueryKey[]
  /**
   * When those keys are invalidated. `success` (the default) refetches only
   * when the change landed; `settled` refetches even on failure, which call
   * sites that showed server state after a refusal relied on.
   */
  invalidateOn?: "success" | "settled"
  /** Fallback when the failure carries no message of its own. */
  fallbackMessage?: string
  onSuccess?: (data: TData, vars: TVars) => void
  /** Inline alert instead of the error toast. */
  onError?: (message: string) => void
}

/**
 * One mutation path for the shop: invalidate, toast, and error reporting are
 * written once. Call sites that route a server detail to an inline alert pass
 * `onError`; everything else gets the error toast.
 */
export function useAppMutation<TData, TVars>({
  mutationFn,
  successMessage,
  invalidate = [],
  invalidateOn = "success",
  fallbackMessage,
  onSuccess,
  onError,
}: AppMutationOptions<TData, TVars>) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const invalidateKeys = () => {
    for (const key of invalidate) {
      void queryClient.invalidateQueries({ queryKey: key })
    }
  }

  return useMutation({
    mutationFn,
    onSuccess: (data, vars) => {
      if (invalidateOn === "success") {
        invalidateKeys()
      }
      if (successMessage) {
        showSuccessToast(
          typeof successMessage === "function"
            ? successMessage(data, vars)
            : successMessage,
        )
      }
      onSuccess?.(data, vars)
    },
    onError: (error) => {
      const message = errorMessage(error, fallbackMessage)
      if (onError) {
        onError(message)
        return
      }
      showErrorToast(message)
    },
    onSettled: () => {
      if (invalidateOn === "settled") {
        invalidateKeys()
      }
    },
  })
}
