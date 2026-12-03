import { expect, test } from "@playwright/test"

const FIRST_PAGE_PRODUCT = "AeroPress Clear"

test("admin products table lists seeded products with stock", async ({
  page,
}) => {
  await page.goto("/admin/products")

  await expect(
    page.getByRole("heading", { name: "Products", level: 1 }),
  ).toBeVisible()
  await expect(page.getByText(/products in the catalogue/)).toBeVisible()
  await expect(
    page.getByRole("cell", { name: new RegExp(FIRST_PAGE_PRODUCT) }).first(),
  ).toBeVisible()
  await expect(
    page.getByRole("button", { name: "Adjust stock" }).first(),
  ).toBeVisible()
})

test("an admin can create a product and adjust its stock", async ({ page }) => {
  const suffix = Date.now().toString(36)
  // The table shows ten rows per page in name order, so the created product
  // is named to sort onto the first page.
  const name = `Aaa Playwright Brewer ${suffix}`
  const slug = `aaa-playwright-brewer-${suffix}`

  await page.goto("/admin/products")

  await page.getByRole("button", { name: "Add Product" }).click()
  // Scope to the dialog: the router devtools also expose labels in dev mode.
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Name").fill(name)
  await dialog.getByLabel("Slug").fill(slug)
  await dialog.getByLabel("Description").fill("Created by the admin UI test.")
  await dialog.getByLabel("Price (EUR)").fill("12.50")
  await dialog.getByLabel("Initial stock").fill("7")
  await dialog.getByLabel("Category").click()
  await page.getByRole("option", { name: "Brewers", exact: true }).click()
  await dialog.getByRole("button", { name: "Save" }).click()

  await expect(page.getByText("Product created successfully")).toBeVisible()

  const row = page.getByRole("row").filter({ hasText: name })
  await expect(row).toBeVisible()
  await expect(row.getByRole("cell", { name: "€12.50" })).toBeVisible()

  await row.getByRole("button", { name: "Adjust stock" }).click()
  const stockDialog = page.getByRole("dialog")
  await stockDialog.getByLabel("Change").fill("3")
  await stockDialog.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText(/Stock is now 10/)).toBeVisible()
  // The dialog closes itself on success, so wait for it to go away.
  await expect(stockDialog).toHaveCount(0)
  await expect(
    page
      .getByRole("row")
      .filter({ hasText: name })
      .getByRole("cell", { name: "10", exact: true }),
  ).toBeVisible()

  await removeProduct(page, slug)
})

test("an impossible stock adjustment is refused", async ({ page }) => {
  await page.goto("/admin/products")

  const row = page
    .getByRole("row")
    .filter({ hasText: FIRST_PAGE_PRODUCT })
    .first()
  await row.getByRole("button", { name: "Adjust stock" }).click()
  await page.getByLabel("Change").fill("-100000")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText(/Something went wrong/i)).toBeVisible()
})

async function removeProduct(
  page: import("@playwright/test").Page,
  slug: string,
): Promise<void> {
  // Leave the shared catalogue as the other specs expect it: the seeded
  // out-of-stock product must stay on the first page of the public listing.
  const api = process.env.VITE_API_URL ?? "http://localhost:8100"
  const token = await page.evaluate(() => localStorage.getItem("access_token"))
  const headers = { Authorization: `Bearer ${token ?? ""}` }
  const listed = await page.request.get(
    `${api}/api/v1/admin/products?limit=100`,
    { headers },
  )
  if (!listed.ok()) return
  const body = (await listed.json()) as {
    data?: { id: string; slug: string }[]
  }
  const product = (body.data ?? []).find((row) => row.slug === slug)
  if (!product) return
  await page.request.delete(`${api}/api/v1/admin/products/${product.id}`, {
    headers,
  })
}

async function createProduct(
  page: import("@playwright/test").Page,
  name: string,
  slug: string,
): Promise<void> {
  await page.goto("/admin/products")
  await page.getByRole("button", { name: "Add Product" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Name").fill(name)
  await dialog.getByLabel("Slug").fill(slug)
  await dialog.getByLabel("Description").fill("Created by the admin UI test.")
  await dialog.getByLabel("Price (EUR)").fill("12.50")
  await dialog.getByLabel("Initial stock").fill("7")
  await dialog.getByLabel("Category").click()
  await page.getByRole("option", { name: "Brewers", exact: true }).click()
  await dialog.getByRole("button", { name: "Save" }).click()
  await expect(page.getByText("Product created successfully")).toBeVisible()
}

test("editing a product persists and the storefront shows it", async ({
  page,
}) => {
  const suffix = Date.now().toString(36)
  const name = `Aaa Edit Brewer ${suffix}`
  const slug = `aaa-edit-brewer-${suffix}`
  await createProduct(page, name, slug)

  const row = page.getByRole("row").filter({ hasText: name })
  await row.getByRole("button", { name: "Edit", exact: true }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Name").fill(`${name} v2`)
  await dialog.getByLabel("Price (EUR)").fill("14.90")
  await dialog.getByRole("button", { name: "Save changes" }).click()

  await expect(page.getByText("Product updated")).toBeVisible()
  const editedRow = page.getByRole("row").filter({ hasText: `${name} v2` })
  await expect(editedRow).toBeVisible()
  await expect(editedRow.getByRole("cell", { name: "€14.90" })).toBeVisible()

  await page.goto(`/products/${slug}`)
  await expect(page.getByRole("heading", { name: `${name} v2` })).toBeVisible()
  await expect(page.getByText("€14.90")).toBeVisible()

  await removeProduct(page, slug)
})

test("a deactivated product leaves the storefront but stays in admin", async ({
  page,
}) => {
  const suffix = Date.now().toString(36)
  const name = `Aaa Toggle Brewer ${suffix}`
  const slug = `aaa-toggle-brewer-${suffix}`
  await createProduct(page, name, slug)

  const row = page.getByRole("row").filter({ hasText: name })
  await row.getByRole("button", { name: `Deactivate ${name}` }).click()
  await expect(page.getByText("Product deactivated")).toBeVisible()
  await expect(row.getByText("Inactive")).toBeVisible()

  await page.goto("/products")
  await expect(page.getByText(name)).toHaveCount(0)

  await page.goto("/admin/products")
  const stillListed = page.getByRole("row").filter({ hasText: name })
  await expect(stillListed.getByText("Inactive")).toBeVisible()
  await stillListed.getByRole("button", { name: `Reactivate ${name}` }).click()
  await expect(page.getByText("Product reactivated")).toBeVisible()

  await removeProduct(page, slug)
})

test("an unreferenced product can be deleted", async ({ page }) => {
  const suffix = Date.now().toString(36)
  const name = `Aaa Delete Brewer ${suffix}`
  const slug = `aaa-delete-brewer-${suffix}`
  await createProduct(page, name, slug)

  const row = page.getByRole("row").filter({ hasText: name })
  await row.getByRole("button", { name: "Delete", exact: true }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByRole("button", { name: "Delete product" }).click()

  await expect(page.getByText("Product deleted")).toBeVisible()
  await expect(page.getByRole("row").filter({ hasText: name })).toHaveCount(0)
})

test("deleting a referenced product suggests deactivation", async ({
  page,
}) => {
  await page.goto("/admin/products")

  const row = page
    .getByRole("row")
    .filter({ hasText: FIRST_PAGE_PRODUCT })
    .first()
  await row.getByRole("button", { name: "Delete", exact: true }).click()

  const dialog = page.getByRole("dialog")
  await dialog.getByRole("button", { name: "Delete product" }).click()

  await expect(dialog.getByText("This product cannot be deleted")).toBeVisible()
  await expect(
    dialog.getByRole("button", { name: "Deactivate instead" }),
  ).toBeVisible()

  await dialog.getByRole("button", { name: "Cancel" }).click()
  await expect(
    page.getByRole("row").filter({ hasText: FIRST_PAGE_PRODUCT }),
  ).toBeVisible()
})

test("a refused stock change still refreshes the list", async ({ page }) => {
  const listRequests: string[] = []
  page.on("request", (request) => {
    if (request.url().includes("/api/v1/admin/products?")) {
      listRequests.push(request.url())
    }
  })

  await page.goto("/admin/products")
  const row = page
    .getByRole("row")
    .filter({ hasText: FIRST_PAGE_PRODUCT })
    .first()
  await expect(row).toBeVisible()
  const before = listRequests.length

  await page.route("**/api/v1/admin/products/*/stock", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Insufficient stock" }),
      })
      return
    }
    await route.continue()
  })

  await row.getByRole("button", { name: "Adjust stock" }).click()
  await page.getByLabel("Change").fill("-100000")
  await page.getByRole("button", { name: "Apply" }).click()

  await expect(page.getByText("Insufficient stock")).toBeVisible()
  // The screen invalidated on settle before the refactor, so it must refetch
  // even though the request failed.
  await expect.poll(() => listRequests.length).toBeGreaterThan(before)
})
