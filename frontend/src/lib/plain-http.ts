// Browsers leave out navigator.clipboard on a plain http:// address other than localhost, which is how a home
// server is usually opened. The copy buttons for the wishlist link and the invite link then did nothing.

if (!navigator.clipboard) {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: copyThroughSelection },
  })
}

/** The older way to copy. It selects a hidden element, not an input, so an open dialog keeps its focus. */
async function copyThroughSelection(text: string): Promise<void> {
  const holder = document.createElement("span")
  holder.textContent = text
  holder.style.cssText =
    "position:fixed;top:0;opacity:0;white-space:pre;user-select:text;-webkit-user-select:text"
  document.body.append(holder)
  const selection = window.getSelection()
  const onCopy = (event: ClipboardEvent) => {
    event.preventDefault()
    event.stopImmediatePropagation()
    event.clipboardData?.setData("text/plain", text)
  }
  document.addEventListener("copy", onCopy, true)
  try {
    selection?.selectAllChildren(holder)
    if (!document.execCommand("copy"))
      throw new Error("The browser refused to copy.")
  } finally {
    document.removeEventListener("copy", onCopy, true)
    selection?.removeAllRanges()
    holder.remove()
  }
}

export {}
