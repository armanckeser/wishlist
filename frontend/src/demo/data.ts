import type {
  ArchivedItemPublic,
  BudgetPublic,
  CategoryPublic,
  PricePointPublic,
  PurchasedItemPublic,
  UserPublic,
  WishlistedItemPublic,
} from "@/client"

type Item = WishlistedItemPublic | PurchasedItemPublic | ArchivedItemPublic

export const OWNER_ID = "00000000-0000-4000-8000-000000000001"
const DAY = 86_400_000
const ago = (days: number) => new Date(Date.now() - days * DAY).toISOString()
const img = (id: string) =>
  `https://images.unsplash.com/${id}?w=600&auto=format&fit=crop`

export const user: UserPublic = {
  id: OWNER_ID,
  email: "demo@example.com",
  full_name: "Alex",
  is_active: true,
  is_superuser: true,
  wishlist_visibility: "public",
}

export const budget: BudgetPublic = {
  id: "00000000-0000-4000-8000-000000000002",
  user_id: OWNER_ID,
  cents_at_last_update: 21_480,
  monthly_rate_cents: 60_000,
  last_updated_at: new Date().toISOString(),
  freeze_until: null,
  stashed_monthly_rate_cents: null,
  freeze_penalty_days: 7,
  cooloff_scaling_cents: 10_000,
  cooloff_scaling_days: 3,
  cooloff_min_threshold_cents: null,
  cooloff_min_threshold_days: 7,
  cooloff_base_days: 1,
  cooloff_max_days: null,
}

const category = (id: number, name: string): CategoryPublic => ({
  id: `00000000-0000-4000-8000-0000000001${String(id).padStart(2, "0")}`,
  name,
  parent_id: null,
  created_at: ago(30),
})

export const categories: CategoryPublic[] = [
  category(1, "Clothes"),
  category(2, "Home"),
  category(3, "Tech"),
]

let n = 0
const id = () =>
  `00000000-0000-4000-8000-0000000002${String(++n).padStart(2, "0")}`

const wish = (
  title: string,
  price: number,
  daysAgo: number,
  image: string,
  cat: CategoryPublic,
  extra: Partial<WishlistedItemPublic> = {},
): WishlistedItemPublic => ({
  id: id(),
  owner_id: OWNER_ID,
  title,
  price_cents: price,
  image_url: img(image),
  product_url: "https://example.com/product",
  added_at: ago(daysAgo),
  status: "wishlisted",
  categories: [cat],
  is_most_desired: false,
  ...extra,
})

export const items: Item[] = [
  wish(
    "Noise-cancelling headphones",
    27_900,
    12,
    "photo-1505740420928-5e560c06d30e",
    categories[2],
    {
      is_most_desired: true,
      price_tracking: {
        enabled: true,
        eligible: true,
        paused: false,
        original_price_cents: 32_900,
        lowest_price_cents: 27_900,
        previous_price_cents: 29_900,
        price_changed_at: ago(2),
        last_checked_at: ago(0.2),
      },
    },
  ),
  wish(
    "Running shoes",
    16_500,
    2,
    "photo-1542291026-7eec264c27ff",
    categories[0],
  ),
  wish(
    "Wool scarf",
    4_500,
    10,
    "photo-1520903920243-00d872a2d1c9",
    categories[0],
  ),
  wish(
    "Leather tote",
    21_000,
    3,
    "photo-1590874103328-eac38a683ce7",
    categories[0],
  ),
  wish(
    "Ceramic mug set",
    3_800,
    0.1,
    "photo-1514228742587-6b1558fcca3d",
    categories[1],
  ),
  wish(
    "Film camera",
    42_000,
    20,
    "photo-1526170375885-4d8ecf77b99f",
    categories[2],
  ),
  {
    id: id(),
    owner_id: OWNER_ID,
    title: "Hardcover notebook",
    price_cents: 2_200,
    image_url: img("photo-1531346878377-a5be20888e57"),
    product_url: "https://example.com/product",
    added_at: ago(25),
    status: "purchased",
    purchased_at: ago(15),
    categories: [categories[1]],
  },
  {
    id: id(),
    owner_id: OWNER_ID,
    title: "Smart watch",
    price_cents: 34_900,
    image_url: img("photo-1523275335684-37898b6baf30"),
    product_url: "https://example.com/product",
    added_at: ago(40),
    status: "archived",
    archived_at: ago(18),
    categories: [categories[2]],
  },
]

export function priceHistory(itemId: string): PricePointPublic[] {
  const item = items.find((i) => i.id === itemId)
  if (!item) return []
  const tracking = "price_tracking" in item ? item.price_tracking : null
  if (!tracking?.original_price_cents) {
    return [
      {
        recorded_at: item.added_at,
        price_cents: item.price_cents,
        source: "added",
      },
    ]
  }
  return [
    {
      recorded_at: item.added_at,
      price_cents: tracking.original_price_cents,
      source: "added",
    },
    { recorded_at: ago(7), price_cents: 29_900, source: "scheduled" },
    { recorded_at: ago(2), price_cents: item.price_cents, source: "scheduled" },
  ]
}
