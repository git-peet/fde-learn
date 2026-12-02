import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"

import { CatalogService, type ProductSort } from "@/client"
import ProductFilters from "@/components/Storefront/ProductFilters"
import ProductResults from "@/components/Storefront/ProductResults"
import { Skeleton } from "@/components/ui/skeleton"

const PAGE_SIZE = 12
const SORT_VALUES: ProductSort[] = [
  "newest",
  "price_asc",
  "price_desc",
  "name_asc",
]

interface ProductSearch {
  category?: string
  min_price_cents?: number
  max_price_cents?: number
  in_stock?: boolean
  q?: string
  sort: ProductSort
  page: number
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = typeof value === "string" ? Number(value) : value
  if (typeof parsed !== "number" || !Number.isFinite(parsed)) return undefined
  const rounded = Math.floor(parsed)
  return rounded > 0 ? rounded : undefined
}

function toCents(value: string): number | undefined {
  if (value.trim() === "") return undefined
  const parsed = Number(value)
  if (!Number.isFinite(parsed) || parsed < 0) return undefined
  return Math.round(parsed * 100)
}

export const Route = createFileRoute("/_storefront/products/")({
  validateSearch: (search: Record<string, unknown>): ProductSearch => {
    const sort = search.sort
    return {
      category:
        typeof search.category === "string" && search.category
          ? search.category
          : undefined,
      min_price_cents: positiveInteger(search.min_price_cents),
      max_price_cents: positiveInteger(search.max_price_cents),
      in_stock: search.in_stock === true || search.in_stock === "true",
      q: typeof search.q === "string" && search.q ? search.q : undefined,
      sort: SORT_VALUES.includes(sort as ProductSort)
        ? (sort as ProductSort)
        : "newest",
      page: positiveInteger(search.page) ?? 1,
    }
  },
  component: ProductList,
  head: () => ({
    meta: [{ title: "Products - Kade Koffie" }],
  }),
})

function ProductList() {
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const [searchTerm, setSearchTerm] = useState(search.q ?? "")

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await CatalogService.readCategories()).data,
  })

  const apply = (patch: Partial<ProductSearch>) => {
    void navigate({ search: (previous) => ({ ...previous, ...patch }) })
  }

  const clearFilters = () => {
    setSearchTerm("")
    void navigate({
      search: { sort: "newest", page: 1 },
    })
  }

  const hasFilters =
    Boolean(search.category) ||
    Boolean(search.q) ||
    search.min_price_cents !== undefined ||
    search.max_price_cents !== undefined ||
    search.in_stock === true

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          Products
        </h1>
        <p className="text-muted-foreground">
          Filter by category, price and availability, or search the catalogue.
        </p>
      </div>

      {categoriesQuery.isPending ? (
        <Skeleton className="h-28 w-full" />
      ) : (
        <ProductFilters
          categories={categoriesQuery.data?.data ?? []}
          value={{
            category: search.category ?? "",
            q: searchTerm,
            minPrice:
              search.min_price_cents === undefined
                ? ""
                : (search.min_price_cents / 100).toFixed(2),
            maxPrice:
              search.max_price_cents === undefined
                ? ""
                : (search.max_price_cents / 100).toFixed(2),
            inStock: search.in_stock === true,
            sort: search.sort,
          }}
          onChange={(patch) => {
            const next: Partial<ProductSearch> = { page: 1 }
            if (patch.category !== undefined) {
              next.category = patch.category || undefined
            }
            if (patch.minPrice !== undefined) {
              next.min_price_cents = toCents(patch.minPrice)
            }
            if (patch.maxPrice !== undefined) {
              next.max_price_cents = toCents(patch.maxPrice)
            }
            if (patch.inStock !== undefined) {
              next.in_stock = patch.inStock ? true : undefined
            }
            if (patch.sort !== undefined) {
              next.sort = patch.sort
            }
            if (patch.q !== undefined) {
              setSearchTerm(patch.q)
              return
            }
            apply(next)
          }}
          onSearchSubmit={() => {
            apply({ q: searchTerm || undefined, page: 1 })
          }}
          onClear={clearFilters}
        />
      )}

      <ProductResults
        query={{
          category: search.category,
          min_price_cents: search.min_price_cents,
          max_price_cents: search.max_price_cents,
          in_stock: search.in_stock ? true : undefined,
          q: search.q,
          sort: search.sort,
          skip: (search.page - 1) * PAGE_SIZE,
          limit: PAGE_SIZE,
        }}
        page={search.page}
        pageSize={PAGE_SIZE}
        onPageChange={(page) => apply({ page })}
        emptyTitle={
          hasFilters ? "No products match these filters" : "No products yet"
        }
        emptyHint={
          hasFilters
            ? "Try clearing the search or widening the price range."
            : "Run the seed script to load the catalogue."
        }
      />
    </div>
  )
}
