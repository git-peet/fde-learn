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

const API = process.env.VITE_API_URL ?? "http://localhost:8100"

interface Shop {
  shopper: Shopper
  admin: { Authorization: string }
  product: OwnedProduct
  requestId: string
}

// The order and its refund request belong to this spec's shopper; the admin UI
// runs as the storage-state superuser. Settling a payment empties the buyer's
// cart, so sharing one account across specs made these cases flaky.
const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "admin-refunds"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  product: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "admin-refunds",
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
  requestId: async ({ page, shopper, product }, use) => {
    const placed = await placeOrder(page.request, shopper.headers, product.id)
    await waitForOrderStatus(page.request, shopper.headers, placed.id, "paid")
    const created = await page.request.post(
      `${API}/api/v1/orders/${placed.id}/refund-requests`,
      {
        headers: shopper.headers,
        data: { reason: "The beans arrived stale." },
      },
    )
    expect(created.ok()).toBeTruthy()
    await use((await created.json()).id)
  },
})

async function refundStatus(
  request: {
    get: (
      url: string,
      options: { headers: { Authorization: string } },
    ) => Promise<{ json: () => Promise<unknown> }>
  },
  admin: { Authorization: string },
  requestId: string,
): Promise<string> {
  const response = await request.get(
    `${API}/api/v1/admin/refund-requests?limit=100`,
    { headers: admin },
  )
  const rows = (await response.json()) as { id: string; status: string }[]
  return rows.find((row) => row.id === requestId)?.status ?? "missing"
}

test("an open refund request can be approved", async ({
  page,
  admin,
  requestId,
}) => {
  await page.goto("/admin/refunds")
  await page
    .getByRole("button", { name: `Approve refund request ${requestId}` })
    .click()

  await expect
    .poll(async () => refundStatus(page.request, admin, requestId), {
      timeout: 15_000,
    })
    .toBe("approved")
})

test("a refund request needs a reason to be rejected", async ({
  page,
  admin,
  requestId,
}) => {
  await page.goto("/admin/refunds")
  await page
    .getByRole("button", { name: `Reject refund request ${requestId}` })
    .click()

  const dialog = page.getByRole("dialog")
  await expect(
    dialog.getByRole("heading", { name: "Reject the refund request" }),
  ).toBeVisible()

  const submit = dialog.getByRole("button", { name: "Reject request" })
  // An empty reason keeps the submit disabled and shows the hint on blur.
  await expect(submit).toBeDisabled()
  await dialog.getByLabel("Reason").click()
  await dialog
    .getByRole("heading", { name: "Reject the refund request" })
    .click()
  await expect(
    dialog.getByText("A reason of 1 to 500 characters is required."),
  ).toBeVisible()

  await dialog.getByLabel("Reason").fill("Outside the refund window.")
  await expect(submit).toBeEnabled()
  await submit.click()

  await expect
    .poll(async () => refundStatus(page.request, admin, requestId), {
      timeout: 15_000,
    })
    .toBe("rejected")
})
