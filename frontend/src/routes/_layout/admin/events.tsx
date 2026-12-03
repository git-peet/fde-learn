import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"

import { AdminEventsService, UsersService } from "@/client"
import EventFeed from "@/components/Admin/EventFeed"
import { QueryState } from "@/components/Common/QueryState"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

const PAGE_SIZE = 50

interface EventsSearch {
  page: number
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = typeof value === "string" ? Number(value) : value
  if (typeof parsed !== "number" || !Number.isFinite(parsed)) return undefined
  const rounded = Math.floor(parsed)
  return rounded > 0 ? rounded : undefined
}

export const Route = createFileRoute("/_layout/admin/events")({
  validateSearch: (search: Record<string, unknown>): EventsSearch => ({
    page: positiveInteger(search.page) ?? 1,
  }),
  component: AdminEvents,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({ to: "/" })
    }
  },
  head: () => ({
    meta: [{ title: "Events - Kade Koffie" }],
  }),
})

function AdminEvents() {
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const skip = (search.page - 1) * PAGE_SIZE

  const auditQuery = useQuery({
    queryKey: ["admin-audit", search.page],
    queryFn: async () =>
      (
        await AdminEventsService.eventsListAudit({
          query: { skip, limit: PAGE_SIZE },
        })
      ).data,
  })

  const eventsQuery = useQuery({
    queryKey: ["admin-events", search.page],
    queryFn: async () =>
      (
        await AdminEventsService.eventsListEvents({
          query: { skip, limit: PAGE_SIZE },
        })
      ).data,
  })

  const goToPage = (page: number) => {
    void navigate({
      search: (previous) => ({ ...previous, page: Math.max(1, page) }),
    })
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Events</h1>
        <p className="text-muted-foreground">
          Every recorded action and every published outbox event, newest first.
          The outbox has no consumer yet; the sequence is an ordering aid only.
        </p>
      </div>

      <QueryState
        isPending={auditQuery.isPending || eventsQuery.isPending}
        isError={auditQuery.isError || eventsQuery.isError}
        error={auditQuery.error ?? eventsQuery.error}
        isEmpty={
          (auditQuery.data?.length ?? 0) + (eventsQuery.data?.length ?? 0) === 0
        }
        emptyTitle="Nothing recorded yet"
        emptyHint="Events appear as orders move through their lifecycle."
        onRetry={() => {
          void auditQuery.refetch()
          void eventsQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        <EventFeed
          audit={auditQuery.data ?? []}
          events={eventsQuery.data ?? []}
        />
      </QueryState>

      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={search.page <= 1}
          onClick={() => goToPage(search.page - 1)}
        >
          Newer
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={
            (auditQuery.data?.length ?? 0) < PAGE_SIZE &&
            (eventsQuery.data?.length ?? 0) < PAGE_SIZE
          }
          onClick={() => goToPage(search.page + 1)}
        >
          Older
        </Button>
        <span className="text-sm text-muted-foreground" aria-live="polite">
          Page {search.page}
        </span>
      </div>
    </div>
  )
}
