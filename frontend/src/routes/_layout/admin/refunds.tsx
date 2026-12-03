import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useState } from "react"

import { AdminRefundsService, UsersService } from "@/client"
import RefundQueue from "@/components/Admin/RefundQueue"
import { QueryState } from "@/components/Common/QueryState"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"

const PAGE_SIZE = 50
const FILTERS = [
  "requested",
  "approving",
  "approved",
  "rejected",
  "withdrawn",
] as const

export const Route = createFileRoute("/_layout/admin/refunds")({
  component: AdminRefunds,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({ to: "/" })
    }
  },
  head: () => ({
    meta: [{ title: "Refunds - Kade Koffie" }],
  }),
})

function AdminRefunds() {
  const [status, setStatus] = useState<string>("requested")

  const requestsQuery = useQuery({
    queryKey: ["admin-refunds", status],
    queryFn: async () =>
      (
        await AdminRefundsService.refundsListRefundRequests({
          query: { status, skip: 0, limit: PAGE_SIZE },
        })
      ).data,
  })

  const requests = requestsQuery.data

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Refunds</h1>
        <p className="text-muted-foreground">
          Approving refunds the payment through the provider. A failed attempt
          stays open so you can retry it.
        </p>
      </div>

      <Tabs value={status} onValueChange={setStatus}>
        <TabsList>
          {FILTERS.map((filter) => (
            <TabsTrigger key={filter} value={filter}>
              {filter}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <QueryState
        isPending={requestsQuery.isPending}
        isError={requestsQuery.isError}
        error={requestsQuery.error}
        isEmpty={requests?.length === 0}
        emptyTitle="Nothing waiting here"
        emptyHint="Refund requests appear when a customer asks for one."
        onRetry={() => {
          void requestsQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        {requests ? <RefundQueue requests={requests} /> : null}
      </QueryState>
    </div>
  )
}
