import { useState } from "react"

import { AdminCatalogService, type ProductAdmin } from "@/client"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { LoadingButton } from "@/components/ui/loading-button"
import { useAppMutation } from "@/hooks/useAppMutation"

interface DeleteProductProps {
  product: ProductAdmin
}

const DeleteProduct = ({ product }: DeleteProductProps) => {
  const [isOpen, setIsOpen] = useState(false)
  const [blocked, setBlocked] = useState(false)
  const invalidate = [
    ["admin-products"],
    ["products"],
    ["product", product.slug],
  ]

  const remove = useAppMutation({
    mutationFn: () =>
      AdminCatalogService.catalogDeleteProduct({
        path: { product_id: product.id },
      }),
    successMessage: "Product deleted",
    invalidate,
    onSuccess: () => setIsOpen(false),
    // The API answers 409 when orders or stock history still reference it.
    onError: () => setBlocked(true),
  })

  const deactivate = useAppMutation({
    mutationFn: () =>
      AdminCatalogService.catalogUpdateProduct({
        path: { product_id: product.id },
        body: { is_active: false },
      }),
    successMessage: "Product deactivated instead",
    invalidate,
    onSuccess: () => setIsOpen(false),
  })

  return (
    <Dialog
      open={isOpen}
      onOpenChange={(open) => {
        setIsOpen(open)
        if (!open) setBlocked(false)
      }}
    >
      <DialogTrigger asChild>
        <Button type="button" variant="ghost" size="sm">
          Delete
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete {product.name}?</DialogTitle>
          <DialogDescription>
            Deletion is only possible for a product that no order, stock history
            or review refers to.
          </DialogDescription>
        </DialogHeader>

        {blocked ? (
          <Alert variant="destructive">
            <AlertTitle>This product cannot be deleted</AlertTitle>
            <AlertDescription>
              Orders, stock history or a review still refer to it. Deactivate it
              instead: it disappears from the storefront and stays in this
              table.
            </AlertDescription>
          </Alert>
        ) : null}

        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={remove.isPending}>
              Cancel
            </Button>
          </DialogClose>
          {blocked ? (
            <LoadingButton
              type="button"
              loading={deactivate.isPending}
              onClick={() => deactivate.mutate()}
            >
              Deactivate instead
            </LoadingButton>
          ) : (
            <LoadingButton
              type="button"
              variant="destructive"
              loading={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete product
            </LoadingButton>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default DeleteProduct
