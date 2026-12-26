import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { Gift } from "lucide-react"
import { useState } from "react"
import type { PublicListItem } from "@/client"
import { PublicListService } from "@/client"
import { Appearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import useCustomToast from "@/hooks/useCustomToast"
import { formatCentsToDisplay } from "@/lib/budget"
import { handleError } from "@/utils"

export const Route = createFileRoute("/l/$userId")({
  component: PublicListPage,
  head: () => ({ meta: [{ title: "Wishlist" }] }),
})

function PublicListPage() {
  const { userId } = Route.useParams()
  const [giftItem, setGiftItem] = useState<PublicListItem | null>(null)
  const { data, isLoading, isError } = useQuery({
    queryKey: ["publicList", userId],
    queryFn: () => PublicListService.readPublicList({ userId }),
    retry: false,
  })

  return (
    <div data-app-scroll className="mx-auto w-full max-w-3xl px-4 py-6">
      <header className="mb-6 flex items-center justify-between">
        <Logo variant="full" className="h-8" asLink={false} />
        <Appearance />
      </header>

      {isLoading && <Skeleton className="h-40 w-full" />}
      {isError && (
        <p className="text-center text-muted-foreground">
          This list is private or doesn't exist.
        </p>
      )}
      {data && (
        <>
          <h1 className="mb-1 text-2xl font-semibold">
            {data.owner_name}'s wishlist
          </h1>
          <p className="mb-6 text-sm text-muted-foreground">
            Buying something from this list? Mark the item so nobody else buys
            the same thing.
          </p>
          {data.items.length === 0 ? (
            <p className="text-muted-foreground">
              Nothing on the list right now.
            </p>
          ) : (
            <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {data.items.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col overflow-hidden rounded-lg border"
                >
                  {item.image_url && (
                    <img
                      src={item.image_url}
                      alt=""
                      className="aspect-square w-full object-cover"
                      loading="lazy"
                    />
                  )}
                  <div className="flex flex-1 flex-col gap-2 p-3">
                    {item.product_url ? (
                      <a
                        href={item.product_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="line-clamp-2 text-sm font-medium underline-offset-4 hover:underline"
                      >
                        {item.title}
                      </a>
                    ) : (
                      <span className="line-clamp-2 text-sm font-medium">
                        {item.title}
                      </span>
                    )}
                    <span className="text-sm text-muted-foreground">
                      {formatCentsToDisplay(item.price_cents, item.currency)}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      className="mt-auto"
                      onClick={() => setGiftItem(item)}
                    >
                      <Gift className="h-4 w-4" />
                      I'll get this
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      {giftItem && (
        <GiftDialog
          userId={userId}
          item={giftItem}
          onClose={() => setGiftItem(null)}
        />
      )}
    </div>
  )
}

function GiftDialog({
  userId,
  item,
  onClose,
}: {
  userId: string
  item: PublicListItem
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [name, setName] = useState("")
  const [message, setMessage] = useState("")

  const giftMutation = useMutation({
    mutationFn: () =>
      PublicListService.giftPublicItem({
        userId,
        itemId: item.id,
        requestBody: {
          gifter_display_name: name.trim() || null,
          gift_message: message.trim() || null,
        },
      }),
    onSuccess: () => {
      showSuccessToast("Marked. The item is off the list now.")
      queryClient.invalidateQueries({ queryKey: ["publicList", userId] })
      onClose()
    },
    onError: handleError.bind(showErrorToast),
  })

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{item.title}</DialogTitle>
          <DialogDescription>
            The item leaves the list for everyone. Your name and note are
            optional.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <Input
            placeholder="Your name (optional)"
            value={name}
            maxLength={100}
            autoComplete="name"
            onChange={(e) => setName(e.target.value)}
          />
          <Textarea
            placeholder="A note (optional)"
            value={message}
            maxLength={500}
            onChange={(e) => setMessage(e.target.value)}
          />
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => giftMutation.mutate()}
            disabled={giftMutation.isPending}
          >
            I'll get this
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
