import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { type CartPublic, CartService } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

interface CouponFormProps {
  cart: CartPublic
}

export default function CouponForm({ cart }: CouponFormProps) {
  const [code, setCode] = useState("")
  const [error, setError] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["cart"] })
  }

  const apply = useMutation({
    mutationFn: (value: string) =>
      CartService.applyCoupon({ body: { code: value } }),
    onSuccess: () => {
      setCode("")
      setError(null)
      showSuccessToast("Coupon applied")
      invalidate()
    },
    onError: (err) => {
      const detail = (err as { response?: { data?: { detail?: string } } })
        .response?.data?.detail
      setError(
        typeof detail === "string"
          ? detail
          : err instanceof Error
            ? err.message
            : "The coupon was refused",
      )
    },
  })

  const remove = useMutation({
    mutationFn: () => CartService.removeCoupon(),
    onSuccess: () => {
      setError(null)
      showSuccessToast("Coupon removed")
      invalidate()
    },
    onError: handleError.bind(showErrorToast),
  })

  if (cart.coupon) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg border p-3">
        <span className="text-sm">
          Coupon <span className="font-medium">{cart.coupon.code}</span> applied
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
        >
          Remove coupon
        </Button>
      </div>
    )
  }

  return (
    <form
      className="flex flex-col gap-2"
      aria-label="Apply a coupon"
      onSubmit={(event) => {
        event.preventDefault()
        if (code.trim() !== "") apply.mutate(code.trim())
      }}
    >
      <Label htmlFor="coupon-code">Coupon code</Label>
      <div className="flex gap-2">
        <Input
          id="coupon-code"
          value={code}
          placeholder="E2E10"
          onChange={(event) => setCode(event.target.value)}
        />
        <Button type="submit" variant="secondary" disabled={apply.isPending}>
          Apply
        </Button>
      </div>
      {error ? (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      ) : null}
    </form>
  )
}
