import { useMutation, useQueryClient } from "@tanstack/react-query"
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
import useCustomToast from "@/hooks/useCustomToast"

interface DeleteProductProps {
  product: ProductAdmin
}

const DeleteProduct = ({ product }: DeleteProductProps) => {
  const [isOpen, setIsOpen] = useState(false)
  const [blocked, setBlocked] = useState(false)
  const queryClient = useQueryClient()
  const { showSuccessToast } = useCustomToast()

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-products"] })
    void queryClient.invalidateQueries({ queryKey: ["products"] })
    void queryClient.invalidateQueries({ queryKey: ["product", product.slug] })
  }

  const remove = useMutation({
    mutationFn: () =>
      AdminCatalogService.catalogDeleteProduct({
        path: { product_id: product.id },
      }),
    onSuccess: () => {
      showSuccessToast("Product deleted")
      invalidate()
      setIsOpen(false)
    },
    onError: () => {
      // The API answers 409 when orders or stock history still reference it.
      setBlocked(true)
    },
  })

  const deactivate = useMutation({
    mutationFn: () =>
      AdminCatalogService.catalogUpdateProduct({
        path: { product_id: product.id },
        body: { is_active: false },
      }),
    onSuccess: () => {
      showSuccessToast("Product deactivated instead")
      invalidate()
      setIsOpen(false)
    },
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
            Deletion is only possible for a product that no order or stock
            history refers to.
          </DialogDescription>
        </DialogHeader>

        {blocked ? (
          <Alert variant="destructive">
            <AlertTitle>This product cannot be deleted</AlertTitle>
            <AlertDescription>
              Orders or stock history still refer to it. Deactivate it instead:
              it disappears from the storefront and stays in this table.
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
