import { useState } from "react"

import { type CartPublic, CartService } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAppMutation } from "@/hooks/useAppMutation"

interface CouponFormProps {
  cart: CartPublic
}

export default function CouponForm({ cart }: CouponFormProps) {
  const [code, setCode] = useState("")
  const [error, setError] = useState<string | null>(null)
  const apply = useAppMutation({
    mutationFn: (value: string) =>
      CartService.applyCoupon({ body: { code: value } }),
    successMessage: "Coupon applied",
    invalidate: [["cart"]],
    fallbackMessage: "The coupon was refused",
    onSuccess: () => {
      setCode("")
      setError(null)
    },
    onError: setError,
  })

  const remove = useAppMutation({
    mutationFn: () => CartService.removeCoupon(),
    successMessage: "Coupon removed",
    invalidate: [["cart"]],
    onSuccess: () => setError(null),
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
