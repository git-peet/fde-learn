import { useQuery } from "@tanstack/react-query"
import { createFileRoute, redirect } from "@tanstack/react-router"
import { useState } from "react"

import { AdminCatalogService, CatalogService, UsersService } from "@/client"
import AddProduct from "@/components/Admin/AddProduct"
import { productColumns } from "@/components/Admin/ProductsTable"
import { DataTable } from "@/components/Common/DataTable"
import { QueryState } from "@/components/Common/QueryState"
import { Skeleton } from "@/components/ui/skeleton"

export const Route = createFileRoute("/_layout/admin/products")({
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
            <DataTable columns={productColumns} data={products.data} />
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}
