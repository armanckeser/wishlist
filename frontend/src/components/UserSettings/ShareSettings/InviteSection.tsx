import { useMutation } from "@tanstack/react-query"
import { Check, Copy, UserPlus } from "lucide-react"
import { useState } from "react"
import { UsersService } from "@/client"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Separator } from "@/components/ui/separator"
import useCustomToast from "@/hooks/useCustomToast"
import useSignupMode from "@/hooks/useSignupMode"
import { handleError } from "@/utils"

function InviteSection() {
  const { showErrorToast } = useCustomToast()
  const { data } = useSignupMode()
  const [link, setLink] = useState("")
  const [copied, setCopied] = useState(false)

  const inviteMutation = useMutation({
    mutationFn: () => UsersService.createInvite(),
    onSuccess: ({ token }) =>
      setLink(`${window.location.origin}/signup?invite=${token}`),
    onError: handleError.bind(showErrorToast),
  })

  if (data?.mode !== "invite") return null

  const handleCopy = async () => {
    await navigator.clipboard.writeText(link)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <>
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <UserPlus className="h-4 w-4" />
          <span className="text-sm font-medium">Invite Someone</span>
        </div>
        {link ? (
          <div className="flex gap-2">
            <Input
              value={link}
              readOnly
              onFocus={(e) => e.currentTarget.select()}
              className="font-mono text-xs"
              aria-label="Invite link"
            />
            <Button
              variant="outline"
              size="icon"
              onClick={handleCopy}
              className="shrink-0"
              aria-label="Copy invite link"
            >
              {copied ? (
                <Check className="h-4 w-4 text-green-600" />
              ) : (
                <Copy className="h-4 w-4" />
              )}
            </Button>
          </div>
        ) : (
          <Button
            variant="outline"
            onClick={() => inviteMutation.mutate()}
            disabled={inviteMutation.isPending}
          >
            Create invite link
          </Button>
        )}
        <p className="text-xs text-muted-foreground">
          Sign-up on this server is invite-only. Anyone with the link can create
          an account for the next 7 days.
        </p>
      </section>
      <Separator />
    </>
  )
}

export default InviteSection
