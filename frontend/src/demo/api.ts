import type {
  AxiosAdapter,
  AxiosResponse,
  InternalAxiosRequestConfig,
} from "axios"
import { AxiosError } from "axios"
import { budget, categories, items, OWNER_ID, priceHistory, user } from "./data"

// The demo's whole backend: every API call the app makes lands here and reads or
// changes the in-memory data in ./data. A reload starts over.

type Body = Record<string, unknown>
type Handler = (params: string[], body: Body) => unknown

const DAY = 86_400_000
const now = () => new Date().toISOString()

function currentCents(): number {
  const elapsed = Date.now() - Date.parse(budget.last_updated_at)
  const rate = budget.monthly_rate_cents ?? 0
  return Math.round(
    (budget.cents_at_last_update ?? 0) + (rate * elapsed) / (30 * DAY),
  )
}

function flushBudget() {
  if (budget.freeze_until && Date.parse(budget.freeze_until) < Date.now()) {
    budget.cents_at_last_update = currentCents()
    budget.monthly_rate_cents = budget.stashed_monthly_rate_cents ?? 60_000
    budget.stashed_monthly_rate_cents = null
    budget.freeze_until = null
  }
  budget.cents_at_last_update = currentCents()
  budget.last_updated_at = now()
}

function requiredDays(price: number): number {
  let days = budget.cooloff_base_days ?? 0
  if (budget.cooloff_scaling_cents) {
    days = Math.max(
      days,
      Math.floor(
        (price / budget.cooloff_scaling_cents) *
          (budget.cooloff_scaling_days ?? 0),
      ),
    )
  }
  return days
}

function notFound() {
  return Object.assign(new Error("Not found"), { status: 404 })
}

function find(itemId: string) {
  const item = items.find((i) => i.id === itemId)
  if (!item) throw notFound()
  return item
}

function list() {
  return { data: items, count: items.length }
}

function purchase([itemId]: string[]) {
  const item = find(itemId)
  const waived = "cooldown_waived_at" in item && item.cooldown_waived_at
  const readyAt =
    Date.parse(item.added_at) + requiredDays(item.price_cents) * DAY
  flushBudget()
  budget.cents_at_last_update =
    (budget.cents_at_last_update ?? 0) - item.price_cents
  if (!waived && readyAt > Date.now()) {
    budget.stashed_monthly_rate_cents = budget.monthly_rate_cents
    budget.monthly_rate_cents = 0
    budget.freeze_until = new Date(
      Date.now() + (budget.freeze_penalty_days ?? 7) * DAY,
    ).toISOString()
  }
  Object.assign(item, { status: "purchased", purchased_at: now() })
  return item
}

function addItem(_: string[], body: Body) {
  const categoryIds = (body.category_ids as string[] | undefined) ?? []
  const item = {
    id: crypto.randomUUID(),
    owner_id: OWNER_ID,
    title: String(body.title ?? "New item"),
    price_cents: Number(body.price_cents ?? 0),
    image_url: (body.image_url as string) ?? null,
    product_url: (body.product_url as string) ?? null,
    description: (body.description as string) ?? null,
    added_at: now(),
    status: "wishlisted" as const,
    categories: categories.filter((c) => categoryIds.includes(c.id)),
  }
  items.unshift(item)
  return item
}

function setStatus(status: "archived" | "wishlisted") {
  return (_: string[], body: Body) => {
    const ids = (body.item_ids as string[]) ?? []
    for (const item of items.filter((i) => ids.includes(i.id))) {
      Object.assign(item, {
        status,
        archived_at: status === "archived" ? now() : undefined,
      })
    }
    return { updated_count: ids.length, item_ids: ids }
  }
}

function removeItems(ids: string[]) {
  for (const itemId of ids) {
    const index = items.findIndex((i) => i.id === itemId)
    if (index >= 0) items.splice(index, 1)
  }
}

const routes: [string, RegExp, Handler][] = [
  ["GET", /^\/users\/me$/, () => user],
  ["PATCH", /^\/users\/me$/, (_, body) => Object.assign(user, body)],
  ["GET", /^\/users\/signup-mode$/, () => ({ mode: "closed" })],
  [
    "POST",
    /^\/login\/access-token$/,
    () => ({ access_token: "demo", token_type: "bearer" }),
  ],
  [
    "GET",
    /^\/budget\/$/,
    () => {
      flushBudget()
      return budget
    },
  ],
  [
    "PATCH",
    /^\/budget\/$/,
    (_, body) => {
      flushBudget()
      return Object.assign(budget, body)
    },
  ],
  [
    "POST",
    /^\/budget\/unfreeze$/,
    () => {
      budget.freeze_until = new Date(Date.now() - 1).toISOString()
      flushBudget()
      return budget
    },
  ],
  [
    "GET",
    /^\/categories\/$/,
    () => ({ data: categories, count: categories.length }),
  ],
  ["POST", /^\/categories\/suggestions$/, () => ({ suggestions: [] })],
  ["GET", /^\/wishlist\/$/, list],
  ["POST", /^\/wishlist\/$/, addItem],
  [
    "GET",
    /^\/wishlist\/user\/[^/]+$/,
    () => ({ ...list(), owner_cooloff_settings: budget }),
  ],
  ["POST", /^\/wishlist\/items\/archive$/, setStatus("archived")],
  ["POST", /^\/wishlist\/items\/unarchive$/, setStatus("wishlisted")],
  [
    "DELETE",
    /^\/wishlist\/items\/bulk$/,
    (_, body) => {
      const ids = (body.item_ids as string[]) ?? []
      removeItems(ids)
      return { deleted_count: ids.length }
    },
  ],
  ["POST", /^\/wishlist\/([^/]+)\/purchase$/, purchase],
  [
    "POST",
    /^\/wishlist\/([^/]+)\/undo$/,
    ([itemId]) => {
      const item = find(itemId)
      if (item.status === "purchased") {
        flushBudget()
        budget.cents_at_last_update =
          (budget.cents_at_last_update ?? 0) + item.price_cents
      }
      return Object.assign(item, { status: "wishlisted" })
    },
  ],
  [
    "POST",
    /^\/wishlist\/([^/]+)\/waive-cooldown$/,
    ([itemId]) => Object.assign(find(itemId), { cooldown_waived_at: now() }),
  ],
  [
    "POST",
    /^\/wishlist\/([^/]+)\/most-desired$/,
    ([itemId]) => {
      const item = find(itemId)
      return Object.assign(item, { is_most_desired: !item.is_most_desired })
    },
  ],
  ["GET", /^\/wishlist\/([^/]+)$/, ([itemId]) => find(itemId)],
  [
    "PATCH",
    /^\/wishlist\/([^/]+)$/,
    ([itemId], body) => Object.assign(find(itemId), body),
  ],
  [
    "DELETE",
    /^\/wishlist\/([^/]+)$/,
    ([itemId]) => {
      removeItems([find(itemId).id])
      return { message: "Item deleted" }
    },
  ],
  [
    "GET",
    /^\/price-tracking\/([^/]+)\/history$/,
    ([itemId]) => {
      const item = find(itemId)
      const tracking = "price_tracking" in item ? item.price_tracking : null
      return {
        item_id: itemId,
        current_price_cents: item.price_cents,
        tracking: tracking ?? { enabled: false, eligible: true, paused: false },
        points: priceHistory(itemId),
      }
    },
  ],
  [
    "POST",
    /^\/url-parser\/parse$/,
    (_, body) => ({
      title: "Linen shirt",
      description: null,
      image_url:
        "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?w=600&auto=format&fit=crop",
      price_cents: 8_900,
      currency: "USD",
      source_url: body.url,
      brand: null,
      extraction_method: "demo",
    }),
  ],
  [
    "GET",
    /^\/notifications\/$/,
    () => ({ data: [], count: 0, unread_count: 0 }),
  ],
  ["GET", /^\/notifications\/unread-count$/, () => ({ unread_count: 0 })],
  ["GET", /^\/shares\/(?:with-me)?$/, () => ({ data: [], count: 0 })],
  ["GET", /^\/tracking$/, () => ({ data: [], count: 0 })],
  [
    "GET",
    /^\/public\/lists\/[^/]+$/,
    () => ({
      owner_name: user.full_name,
      items: items.filter((i) => i.status === "wishlisted"),
    }),
  ],
]

function respond(
  config: InternalAxiosRequestConfig,
  status: number,
  data: unknown,
): AxiosResponse {
  return { data, status, statusText: String(status), headers: {}, config }
}

export const demoAdapter: AxiosAdapter = async (config) => {
  const url = new URL(config.url ?? "", "http://demo")
  const path = url.pathname.replace(/^.*\/api\/v1/, "")
  const method = (config.method ?? "get").toUpperCase()
  const body: Body =
    typeof config.data === "string" && config.data
      ? JSON.parse(config.data)
      : {}

  for (const [verb, pattern, handler] of routes) {
    const match = verb === method ? pattern.exec(path) : null
    if (!match) continue
    try {
      return respond(
        config,
        200,
        structuredClone(handler(match.slice(1), body)),
      )
    } catch (error) {
      const status = (error as { status?: number }).status ?? 400
      const message = (error as Error).message
      const response = respond(config, status, { detail: message })
      throw new AxiosError(message, String(status), config, null, response)
    }
  }
  // Anything the demo doesn't model (push, email, admin) succeeds and does nothing.
  return respond(
    config,
    200,
    method === "GET" ? { data: [], count: 0 } : { message: "OK" },
  )
}
