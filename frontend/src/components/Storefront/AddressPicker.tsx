import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { AddressesService, type AddressPublic } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import useCustomToast from "@/hooks/useCustomToast"
import { handleError } from "@/utils"

interface AddressPickerProps {
  addresses: AddressPublic[]
  selectedId: string | null
  onSelect: (addressId: string) => void
}

const emptyForm = {
  full_name: "",
  line1: "",
  line2: "",
  city: "",
  postal_code: "",
  country: "NL",
}

export default function AddressPicker({
  addresses,
  selectedId,
  onSelect,
}: AddressPickerProps) {
  const [isCreating, setIsCreating] = useState(addresses.length === 0)
  const [form, setForm] = useState(emptyForm)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()

  const create = useMutation({
    mutationFn: () =>
      AddressesService.createAddress({
        body: {
          full_name: form.full_name,
          line1: form.line1,
          line2: form.line2 === "" ? null : form.line2,
          city: form.city,
          postal_code: form.postal_code,
          country: form.country,
        },
      }),
    onSuccess: (response) => {
      showSuccessToast("Address saved")
      setForm(emptyForm)
      setIsCreating(false)
      onSelect(response.data.id)
      queryClient.invalidateQueries({ queryKey: ["addresses"] })
    },
    onError: handleError.bind(showErrorToast),
  })

  const update = (field: keyof typeof emptyForm, value: string) => {
    setForm((previous) => ({ ...previous, [field]: value }))
  }

  return (
    <div className="flex flex-col gap-4">
      {addresses.length > 0 ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-sm font-medium">Shipping address</legend>
          {addresses.map((address) => (
            <label
              key={address.id}
              className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm has-[:checked]:border-primary"
            >
              <input
                type="radio"
                name="address"
                className="mt-1"
                value={address.id}
                checked={selectedId === address.id}
                onChange={() => onSelect(address.id)}
              />
              <span>
                <span className="block font-medium">{address.full_name}</span>
                <span className="block text-muted-foreground">
                  {address.line1}
                  {address.line2 ? `, ${address.line2}` : ""}, {address.city},{" "}
                  {address.postal_code}, {address.country}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
      ) : null}

      {isCreating ? (
        <form
          className="grid gap-3 rounded-lg border p-4 sm:grid-cols-2"
          aria-label="New address"
          onSubmit={(event) => {
            event.preventDefault()
            create.mutate()
          }}
        >
          <div className="grid gap-2">
            <Label htmlFor="address-full-name">Full name</Label>
            <Input
              id="address-full-name"
              value={form.full_name}
              required
              onChange={(event) => update("full_name", event.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="address-line1">Address</Label>
            <Input
              id="address-line1"
              value={form.line1}
              required
              onChange={(event) => update("line1", event.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="address-line2">Address line 2 (optional)</Label>
            <Input
              id="address-line2"
              value={form.line2}
              onChange={(event) => update("line2", event.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="address-city">City</Label>
            <Input
              id="address-city"
              value={form.city}
              required
              onChange={(event) => update("city", event.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="address-postal-code">Postal code</Label>
            <Input
              id="address-postal-code"
              value={form.postal_code}
              required
              onChange={(event) => update("postal_code", event.target.value)}
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="address-country">Country</Label>
            <Input
              id="address-country"
              value={form.country}
              maxLength={2}
              required
              onChange={(event) => update("country", event.target.value)}
            />
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" disabled={create.isPending}>
              Save address
            </Button>
            {addresses.length > 0 ? (
              <Button
                type="button"
                variant="ghost"
                onClick={() => setIsCreating(false)}
              >
                Cancel
              </Button>
            ) : null}
          </div>
        </form>
      ) : (
        <Button
          type="button"
          variant="outline"
          className="self-start"
          onClick={() => setIsCreating(true)}
        >
          Use a new address
        </Button>
      )}
    </div>
  )
}
