import { useQuery } from "@tanstack/react-query"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { useEffect } from "react"

import { CatalogService, type catalogReadProductsData } from "@/client"
import { QueryState } from "@/components/Common/QueryState"
import ProductCard from "@/components/Storefront/ProductCard"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

export type ProductQuery = NonNullable<catalogReadProductsData["query"]>

interface ProductResultsProps {
  query: ProductQuery
  page?: number
  pageSize?: number
  onPageChange?: (page: number) => void
  /** Reports the real page count so the route can clamp an invalid page. */
  onPageCountChange?: (pageCount: number) => void
  emptyTitle?: string
  emptyHint?: string
}

function GridSkeleton() {
  return (
    <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
      {[0, 1, 2, 3, 4, 5].map((index) => (
        <Skeleton key={index} className="h-72 w-full" />
      ))}
    </div>
  )
}

export default function ProductResults({
  query,
  page,
  pageSize = 12,
  onPageChange,
  onPageCountChange,
  emptyTitle = "No products match these filters",
  emptyHint = "Try clearing the search or widening the price range.",
}: ProductResultsProps) {
  const productsQuery = useQuery({
    queryKey: ["products", query],
    queryFn: async () => (await CatalogService.readProducts({ query })).data,
  })

  const products = productsQuery.data?.data ?? []
  const total = productsQuery.data?.count ?? 0
  const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(total / pageSize)) : 1

  useEffect(() => {
    // Only report a real count: while the next page loads the data is empty and
    // reporting 1 would make the route clamp back to the first page.
    if (productsQuery.data !== undefined) {
      onPageCountChange?.(pageCount)
    }
  }, [onPageCountChange, pageCount, productsQuery.data])

  return (
    <QueryState
      isPending={productsQuery.isPending}
      isError={productsQuery.isError}
      error={productsQuery.error}
      isEmpty={products.length === 0}
      emptyTitle={emptyTitle}
      emptyHint={emptyHint}
      onRetry={() => {
        void productsQuery.refetch()
      }}
      skeleton={<GridSkeleton />}
    >
      <div className="flex flex-col gap-6">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {total === 1 ? "1 product" : `${total} products`}
        </p>
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {products.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>

        {onPageChange && page !== undefined && pageCount > 1 ? (
          <nav
            className="flex items-center justify-between gap-4 border-t pt-4"
            aria-label="Pagination"
          >
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onPageChange(page - 1)}
              disabled={page <= 1}
            >
              <ChevronLeft className="mr-1 h-4 w-4" aria-hidden="true" />
              Previous
            </Button>
            <span className="text-sm text-muted-foreground">
              Page {page} of {pageCount}
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onPageChange(page + 1)}
              disabled={page >= pageCount}
            >
              Next
              <ChevronRight className="ml-1 h-4 w-4" aria-hidden="true" />
            </Button>
          </nav>
        ) : null}
      </div>
    </QueryState>
  )
}
