import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import { AdminCatalogService, CatalogService, UsersService } from "@/client"
import AddProduct from "@/components/Admin/AddProduct"
import { productColumns } from "@/components/Admin/ProductsTable"
import { DataTable } from "@/components/Common/DataTable"
import { QueryState } from "@/components/Common/QueryState"
import { Skeleton } from "@/components/ui/skeleton"

const PAGE_SIZES = [5, 10, 25, 50]

interface ProductsSearch {
  page: number
  pageSize: number
}

function positiveInteger(value: unknown): number | undefined {
  const parsed = typeof value === "string" ? Number(value) : value
  if (typeof parsed !== "number" || !Number.isFinite(parsed)) return undefined
  const rounded = Math.floor(parsed)
  return rounded > 0 ? rounded : undefined
}

export const Route = createFileRoute("/_layout/admin/products")({
  validateSearch: (search: Record<string, unknown>): ProductsSearch => {
    const size = positiveInteger(search.pageSize)
    return {
      page: positiveInteger(search.page) ?? 1,
      pageSize: size !== undefined && PAGE_SIZES.includes(size) ? size : 10,
    }
  },
  component: AdminProducts,
  beforeLoad: async () => {
    const { data: user } = await UsersService.readUserMe()
    if (!user.is_superuser) {
      throw redirect({
        to: "/",
      })
    }
  },
  head: () => ({
    meta: [{ title: "Products - Kade Koffie" }],
  }),
})

function AdminProducts() {
  const [categoryId, setCategoryId] = useState("")
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const pageSize = search.pageSize
  const pagination = { pageIndex: search.page - 1, pageSize }

  const productsQuery = useQuery({
    queryKey: ["admin-products"],
    queryFn: async () =>
      (
        await AdminCatalogService.catalogReadProductsAdmin({
          query: { skip: 0, limit: 100 },
        })
      ).data,
  })

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: async () => (await CatalogService.readCategories()).data,
  })

  const products = productsQuery.data
  const categories = categoriesQuery.data?.data ?? []
  const pageCount = Math.max(
    1,
    Math.ceil((products?.data.length ?? 0) / pageSize),
  )

  // Clamp an out-of-range page (a deep link, or deleting the last row) instead
  // of leaving an empty table.
  useEffect(() => {
    if (!productsQuery.isPending && search.page > pageCount) {
      void navigate({
        search: (previous) => ({ ...previous, page: pageCount }),
        replace: true,
      })
    }
  }, [navigate, pageCount, productsQuery.isPending, search.page])

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">Products</h1>
        <p className="text-muted-foreground">
          Create products, edit their details, adjust stock and withdraw them
          from sale. Deactivation is the usual way to stop selling a product;
          deleting only works while no order or stock history refers to it.
        </p>
      </div>

      <div>
        <AddProduct
          categoryId={categoryId}
          categories={categories.map((category) => ({
            id: category.id,
            name: category.name,
          }))}
          onCategoryChange={setCategoryId}
        />
      </div>

      <QueryState
        isPending={productsQuery.isPending}
        isError={productsQuery.isError}
        error={productsQuery.error}
        isEmpty={products?.data.length === 0}
        emptyTitle="No products yet"
        emptyHint="Create the first product, or run the seed script."
        onRetry={() => {
          void productsQuery.refetch()
        }}
        skeleton={<Skeleton className="h-64 w-full" />}
      >
        {products ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-muted-foreground" aria-live="polite">
              {products.count === 1
                ? "1 product in the catalogue"
                : `${products.count} products in the catalogue`}
            </p>
            <DataTable
              columns={productColumns}
              data={products.data}
              pagination={pagination}
              onPaginationChange={(updater) => {
                const next =
                  typeof updater === "function" ? updater(pagination) : updater
                void navigate({
                  search: (previous) => ({
                    ...previous,
                    page: next.pageIndex + 1,
                    pageSize: next.pageSize,
                  }),
                })
              }}
            />
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}
