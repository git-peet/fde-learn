import { test as base, expect } from "@playwright/test"

import {
  actAs,
  clearCart,
  createProduct,
  type OwnedProduct,
  registerShopper,
  removeProduct,
  type Shopper,
  superuserHeaders,
} from "./utils/shop"

type Shop = {
  shopper: Shopper
  admin: { Authorization: string }
  single: OwnedProduct
  multi: OwnedProduct
  empty: OwnedProduct
}

// Own shopper and stock levels: seeded stock is shared state another spec may
// have consumed.
const test = base.extend<Shop>({
  shopper: async ({ request }, use) => {
    await use(await registerShopper(request, "stock"))
  },
  admin: async ({ request }, use) => {
    await use(await superuserHeaders(request))
  },
  single: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "single",
      stock: 1,
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
  multi: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "multi",
      stock: 5,
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
  empty: async ({ request, admin }, use) => {
    const product = await createProduct(request, admin, {
      label: "empty",
      stock: 0,
    })
    await use(product)
    await removeProduct(request, admin, product.id)
  },
})

test.beforeEach(async ({ page, shopper }) => {
  await actAs(page, shopper)
  await clearCart(page.request, shopper.headers)
})

test("a single unit of stock disables adding after one click", async ({
  page,
  single,
}) => {
  await page.goto(`/products/${single.slug}`)

  await expect(page.getByText("1 more can be added.")).toBeVisible()

  await page.getByRole("button", { name: "Add to cart" }).click()

  await expect(page.getByText("Added to cart")).toBeVisible()
  await expect(
    page.getByText("All available stock is already in your cart."),
  ).toBeVisible()
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
  await expect(
    page.getByRole("button", { name: "Increase quantity" }),
  ).toBeDisabled()

  await page.getByRole("link", { name: "View cart" }).click()
  await expect(page.getByRole("heading", { name: "Your cart" })).toBeVisible()
  await expect(page.getByText(single.name)).toBeVisible()

  await page.goto(`/products/${single.slug}`)
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
})

test("the quantity control stops at the remaining stock", async ({
  page,
  multi,
}) => {
  await page.goto(`/products/${multi.slug}`)

  await expect(page.getByText("5 more can be added.")).toBeVisible()

  const increase = page.getByRole("button", { name: "Increase quantity" })
  for (let i = 0; i < 4; i += 1) {
    await increase.click()
  }
  await expect(
    page.getByRole("status", { name: "Quantity to add" }),
  ).toHaveText("5")
  await expect(increase).toBeDisabled()

  await page.getByRole("button", { name: "Add to cart" }).click()
  await expect(page.getByText("Added to cart")).toBeVisible()
  await expect(
    page.getByText("All available stock is already in your cart."),
  ).toBeVisible()
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
})

test("adding a chosen quantity still reaches the cart", async ({
  page,
  multi,
}) => {
  await page.goto(`/products/${multi.slug}`)

  await page.getByRole("button", { name: "Increase quantity" }).click()
  await page.getByRole("button", { name: "Add to cart" }).click()

  await expect(page.getByText("Added to cart")).toBeVisible()
  await expect(page.getByText("3 more can be added.")).toBeVisible()
})

test("an out-of-stock product stays disabled", async ({ page, empty }) => {
  await page.goto(`/products/${empty.slug}`)

  await expect(page.getByText("Out of stock.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Add to cart" })).toBeDisabled()
})

test.describe("anonymous visitors", () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test("are asked to log in and never request the cart", async ({
    page,
    multi,
  }) => {
    // The file's beforeEach signs a shopper in; this case starts signed out.
    await page.evaluate(() => localStorage.removeItem("access_token"))
    const cartRequests: string[] = []
    page.on("request", (request) => {
      if (request.url().includes("/api/v1/cart")) {
        cartRequests.push(request.url())
      }
    })

    await page.goto(`/products/${multi.slug}`)

    await expect(
      page.getByRole("link", { name: "Log in to add this to your cart" }),
    ).toBeVisible()
    await expect(page.getByRole("button", { name: "Add to cart" })).toHaveCount(
      0,
    )
    expect(cartRequests).toHaveLength(0)
  })
})
