import { test as base, expect } from "@playwright/test"

import {
  API,
  addToCart,
  createAddress,
  createProduct,
  type OwnedProduct,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
  uniqueSuffix,
} from "./utils/shop"

interface Shop {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
}

const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "flow"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, { label: "flow" })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

async function placePaidOrder(
  page: import("@playwright/test").Page,
  shopper: Shopper,
  productId: string,
): Promise<string> {
  await addToCart(page.request, shopper.headers, productId)
  const addressId = await createAddress(page.request, shopper.headers)
  const checkout = await page.request.post(`${API}/api/v1/checkout`, {
    headers: { ...shopper.headers, "Idempotency-Key": uniqueSuffix() },
    data: { address_id: addressId, payment_method: "4242424242424242" },
  })
  expect(checkout.ok()).toBeTruthy()
  const orderId = (await checkout.json()).order.id
  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `${API}/api/v1/orders/${orderId}`,
          { headers: shopper.headers },
        )
        return response.ok() ? (await response.json()).status : "missing"
      },
      { timeout: 15_000 },
    )
    .toBe("paid")
  return orderId
}

async function assertTimeline(
  page: import("@playwright/test").Page,
  orderId: string,
  labels: string[],
): Promise<void> {
  await page.goto(`/orders/${orderId}`)
  const items = page
    .getByRole("list", { name: "Order timeline" })
    .getByRole("listitem")
  await expect(items).toHaveCount(labels.length)
  for (const [index, label] of labels.entries()) {
    await expect(items.nth(index)).toContainText(label)
  }
}

test("the shop works across shopper and admin roles", async ({
  page,
  shopper,
  admin,
  product,
}) => {
  await page.goto("/")
  await page.evaluate(
    (token: string) => localStorage.setItem("access_token", token),
    shopper.token,
  )

  const orderId = await placePaidOrder(page, shopper, product.id)

  // Admin ships, then delivers, using the endpoints the screens call.
  for (const action of ["ship", "deliver"]) {
    const response = await page.request.post(
      `${API}/api/v1/admin/orders/${orderId}/${action}`,
      { headers: admin },
    )
    expect(response.ok()).toBeTruthy()
  }

  // The shopper reviews the delivered item.
  await page.goto(`/orders/${orderId}`)
  await page.getByRole("button", { name: "Write a review" }).click()
  await page
    .getByLabel("Your review", { exact: true })
    .fill("Grinds evenly at every setting.")
  await page.getByRole("button", { name: "Save review" }).click()
  await expect(page.getByText("Review saved")).toBeVisible()

  // The shopper asks for a refund; the admin approves it.
  const requested = await page.request.post(
    `${API}/api/v1/orders/${orderId}/refund-requests`,
    {
      headers: shopper.headers,
      data: { reason: "Changed my mind." },
    },
  )
  expect(requested.ok()).toBeTruthy()
  const requestId = (await requested.json()).id
  const approved = await page.request.post(
    `${API}/api/v1/admin/refund-requests/${requestId}/approve`,
    { headers: admin },
  )
  expect(approved.ok()).toBeTruthy()

  await expect
    .poll(
      async () => {
        const response = await page.request.get(
          `${API}/api/v1/orders/${orderId}`,
          { headers: shopper.headers },
        )
        return response.ok() ? (await response.json()).status : "missing"
      },
      { timeout: 15_000 },
    )
    .toBe("refunded")

  // The timeline reflects every transition, in order, derived from the outbox.
  await assertTimeline(page, orderId, [
    "Order placed",
    "Payment received",
    "Shipped",
    "Delivered",
    "Refund requested",
    "Refund approved",
  ])

  // The review survives the refund and still shows on the product page.
  await page.goto(`/products/${product.slug}`)
  await expect(page.getByText("Grinds evenly at every setting.")).toBeVisible()
  await expect(page.getByText("5.0 out of 5")).toBeVisible()
})
