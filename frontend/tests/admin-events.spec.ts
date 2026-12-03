import { test as base, expect } from "@playwright/test"

import {
  createProduct,
  type OwnedProduct,
  placeOrder,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
  waitForOrderStatus,
} from "./utils/shop"

interface Shop {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
}

// Orders come from a spec-owned shopper and product: settling a payment
// empties the buyer's cart, so a shared account makes this spec flaky.
const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "admin-events"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "admin-events",
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

test.beforeEach(async ({ page, shopper, product }) => {
  // Create a paid order for this spec's shopper; the admin UI itself runs as
  // the storage-state superuser.
  const placed = await placeOrder(page.request, shopper.headers, product.id)
  await waitForOrderStatus(page.request, shopper.headers, placed.id, "paid")
})

test("the audit feed shows the recorded actions", async ({ page }) => {
  await page.goto("/admin/events")
  await expect(page.getByRole("heading", { name: "Events" })).toBeVisible()

  await page.getByLabel("Filter by action or entity").fill("order_created")
  await expect(page.getByText("order_created").first()).toBeVisible()
})

test("the outbox feed shows the published events", async ({ page }) => {
  await page.goto("/admin/events")
  await page.getByRole("tab", { name: "Outbox events" }).click()
  await page.getByLabel("Filter by event type").fill("order_paid")

  await expect(page.getByText("order_paid").first()).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Sequence" }),
  ).toBeVisible()
})
