# Code health

Inventory as of the P4.12 pass (commit `bc1b895`), the changes that pass made, and the rules future PBIs should follow.

## Inventory before the pass

- **No TODO/FIXME in application code.**
- **Backend routes stay thin**: `api/routes/cart.py` 267, `api/routes/orders.py` 171, `api/routes/admin_orders.py` 123, `api/routes/admin_refunds.py` 130 lines; logic lives in services (`refunds/service.py` 440, `orders/checkout.py` 397).
- **Largest hand-written frontend file**: `routes/_storefront/checkout.tsx` at 299 lines.
- **Idioms repeat** across the recent PBIs rather than being reinvented per PBI.

## What the pass changed

| Seam | Before | After |
|---|---|---|
| Refund state on the order detail | two sources: timeline events (page) and request rows (panel) | one source: `requests` from `GET /orders/{id}/refund-requests`, owned by the page; timeline is history only |
| Error text | 4 local `errorDetail` helpers + 3 hand-rolled `instanceof Error` sites + `QueryState`'s own builder + `extractErrorMessage` | one module, `lib/errors.ts` (`apiDetail`, `errorMessage`), used by components, `QueryState` and `handleError` |
| Mutation feedback | invalidate + toast + error repeated across components (23 `invalidateQueries` calls in 22 files) | `hooks/useAppMutation.ts` owns the three; converted the storefront and admin shop components |
| Spec helpers | `addFromDetail`, `addProductFromDetail`, `selectOrCreateAddress`, `paidOrderFor`, `placeOrderFor` duplicated in specs | all in `frontend/tests/utils/shop.ts`; specs keep only their fixtures |

## Rules

1. **One error path.** Never read `error.response.data.detail` in a component. Use `errorMessage(error, fallback)` for text and `apiDetail(error)` only where a server detail is shown inline instead of a toast. Precedence is server detail, then a *no-response* classification (network/non-HTTP), then the call-site fallback — an HTTP response without a detail always yields the screen's own sentence, never Axios's "Request failed with status code …".
2. **One mutation path.** Use `useAppMutation({ mutationFn, successMessage, invalidate, invalidateOn, fallbackMessage, onSuccess, onError })` for shop and admin mutations. `invalidateOn` defaults to `"success"`; a screen that must refetch after a *refused* request (it used to invalidate in `onSettled`) passes `"settled"` and says why. `onError` exists for inline alerts; omit it to get the error toast.
3. **One source per fact.** Refund state comes from the refund request rows; the outbox timeline is the notification history. Do not derive a fact from a second stream.
4. **Spec helpers live in `frontend/tests/utils/`.** A spec keeps its fixtures (shopper, products, stock) and imports the mechanics (`addFromDetail`, `selectOrCreateAddress`, `placeOrder`, `paidOrderFor`, `waitForOrderStatus`).
5. **Do not restructure what is already clear.** Route handlers stay thin, logic stays in services, and copy stays at the call site.

## Deliberately left alone

- `Admin/OrdersTable.tsx` and `Admin/EditProduct.tsx` keep their `useMutation` because they route a server detail to an inline alert and everything else to a toast; they use `apiDetail` / `errorMessage` rather than the mutation helper.
- Template-owned components (`Admin/AddUser`, `Admin/EditUser`, `Admin/DeleteUser`, `Items/*`, `UserSettings/*`) keep their own convention.
- The four accepted `admin.spec.ts` failures are untouched; their 5 s toast waits are a separate timing decision.

## Review ordering

`/plan` → approval → review the plan or the diff → `/implement` → `/premortem` of the result is the intended order; the P4.12 premortem ran after implementation because approval and implementation were requested in one message. It found two regressions (invalidation timing, error precedence) that a pre-implementation review would have caught for free.
