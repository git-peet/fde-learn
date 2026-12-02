import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { AdminCatalogService, type ProductAdmin } from "@/client"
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
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

interface AdjustStockProps {
  product: ProductAdmin
}

const AdjustStock = ({ product }: AdjustStockProps) => {
  const [isOpen, setIsOpen] = useState(false)
  const [delta, setDelta] = useState("")
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const parsedDelta = Number(delta)
  const deltaIsValid =
    delta.trim() !== "" &&
    Number.isInteger(parsedDelta) &&
    parsedDelta !== 0 &&
    Math.abs(parsedDelta) <= 1_000_000

  const mutation = useMutation({
    mutationFn: () =>
      AdminCatalogService.catalogAdjustProductStock({
        path: { product_id: product.id },
        body: { delta: parsedDelta, reason: "manual_adjustment" },
      }),
    onSuccess: (response) => {
      showSuccessToast(
        `Stock is now ${response.data.stock_qty} for ${product.name}`,
      )
      setDelta("")
      setIsOpen(false)
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-products"] })
      queryClient.invalidateQueries({ queryKey: ["products"] })
    },
  })

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm">
          Adjust stock
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Adjust stock</DialogTitle>
          <DialogDescription>
            {product.name} currently has {product.stock_qty} in stock. Use a
            negative number to remove stock and a positive number to add it.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-2 py-4">
          <Label htmlFor="stock-delta">Change</Label>
          <Input
            id="stock-delta"
            type="number"
            step="1"
            inputMode="numeric"
            placeholder="-3"
            value={delta}
            onChange={(event) => setDelta(event.target.value)}
          />
          {delta.trim() !== "" && !deltaIsValid ? (
            <p className="text-sm text-destructive" role="alert">
              Enter a whole number other than zero.
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">
              A negative result is refused by the API.
            </p>
          )}
        </div>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" disabled={mutation.isPending}>
              Cancel
            </Button>
          </DialogClose>
          <LoadingButton
            type="button"
            loading={mutation.isPending}
            disabled={!deltaIsValid}
            onClick={() => mutation.mutate()}
          >
            Apply
          </LoadingButton>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default AdjustStock
