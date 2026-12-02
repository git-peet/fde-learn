import { AlertCircle, Inbox } from "lucide-react"
import type { ReactNode } from "react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

interface QueryStateProps {
  /** True while the first request is still in flight. */
  isPending: boolean
  isError: boolean
  error?: unknown
  /** True when the request succeeded but returned no rows. */
  isEmpty?: boolean
  emptyTitle?: string
  emptyHint?: string
  onRetry?: () => void
  skeleton?: ReactNode
  children: ReactNode
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message
  }
  return "The request failed. Check that the API is running and try again."
}

/**
 * Shared loading / error / empty rendering for data screens, so every screen
 * behaves the same way and none of them silently shows a blank area.
 */
export function QueryState({
  isPending,
  isError,
  error,
  isEmpty = false,
  emptyTitle = "Nothing to show yet",
  emptyHint,
  onRetry,
  skeleton,
  children,
}: QueryStateProps) {
  if (isPending) {
    return (
      <div aria-busy="true" aria-live="polite">
        <span className="sr-only">Loading</span>
        {skeleton ?? <Skeleton className="h-40 w-full" />}
      </div>
    )
  }

  if (isError) {
    return (
      <Alert variant="destructive" role="alert">
        <AlertCircle />
        <AlertTitle>Something went wrong</AlertTitle>
        <AlertDescription>
          <p>{errorMessage(error)}</p>
          {onRetry ? (
            <Button
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={onRetry}
            >
              Try again
            </Button>
          ) : null}
        </AlertDescription>
      </Alert>
    )
  }

  if (isEmpty) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed px-6 py-16 text-center">
        <Inbox className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
        <div>
          <p className="font-medium">{emptyTitle}</p>
          {emptyHint ? (
            <p className="text-sm text-muted-foreground">{emptyHint}</p>
          ) : null}
        </div>
      </div>
    )
  }

  return <>{children}</>
}
