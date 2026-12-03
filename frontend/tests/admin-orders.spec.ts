import { test as base, expect } from "@playwright/test"

import {
  createProduct,
  type OwnedProduct,
  paidOrderFor,
  placeOrder,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
  waitForOrderStatus,
} from "./utils/shop"

const DECLINED_CARD = "4000000000000002"

interface Shop {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
}

// Orders are created by a spec-owned shopper: the admin list sees every order,
// but a shared buyer's cart would be emptied by another spec's settle.
const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "admin-orders"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "admin-orders",
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

test.beforeEach(async ({ page }) => {
  // The admin UI runs as the storage-state superuser; only the order creation
  // uses the spec-owned shopper (see placeOrderFor).
  await page.goto("/admin/orders")
})

test("a paid order can be shipped and then delivered", async ({
  page,
  shopper,
  product,
}) => {
  const orderId = await paidOrderFor(page, shopper, product.id)
  await waitForOrderStatus(page.request, shopper.headers, orderId, "paid")

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "paid", exact: true }).click()

  await page.getByRole("button", { name: `Ship order ${orderId}` }).click()

  // The paid filter no longer matches, so follow the order to its new state.
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "shipped", exact: true }).click()
  await expect(
    page.getByRole("button", { name: `Deliver order ${orderId}` }),
  ).toBeVisible()

  await page.getByRole("button", { name: `Deliver order ${orderId}` }).click()
  await expect(
    page.getByRole("button", { name: `Deliver order ${orderId}` }),
  ).toHaveCount(0)
  await waitForOrderStatus(page.request, shopper.headers, orderId, "delivered")
})

async function cancelledOrderFor(
  page: Parameters<typeof paidOrderFor>[0],
  shopper: Shopper,
  productId: string,
): Promise<string> {
  const placed = await placeOrder(page.request, shopper.headers, productId, {
    card: DECLINED_CARD,
  })
  await waitForOrderStatus(
    page.request,
    shopper.headers,
    placed.id,
    "cancelled",
  )
  return placed.id
}

test("a cancelled order offers no actions", async ({
  page,
  shopper,
  product,
}) => {
  const orderId = await cancelledOrderFor(page, shopper, product.id)

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "cancelled", exact: true }).click()

  await expect(
    page.getByRole("button", { name: `Ship order ${orderId}` }),
  ).toHaveCount(0)
})

test("the status filter narrows the table", async ({
  page,
  shopper,
  product,
}) => {
  const paidOrder = await paidOrderFor(page, shopper, product.id)
  const cancelledOrder = await cancelledOrderFor(page, shopper, product.id)
  await waitForOrderStatus(
    page.request,
    shopper.headers,
    cancelledOrder,
    "cancelled",
  )

  await page.goto("/admin/orders")
  await page.getByLabel("Filter orders by status").click()
  await page.getByRole("option", { name: "paid", exact: true }).click()

  await expect(
    page.getByRole("button", { name: `Ship order ${paidOrder}` }),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: `Ship order ${cancelledOrder}` }),
  ).toHaveCount(0)
})
