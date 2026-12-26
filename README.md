**Wishlist is a self-hosted price tracker and a wishlist you can share.**

Paste a product link and Wishlist fills in the name, photo and price. Wishlist then checks the shop once a day, draws the price history, and tells you when the price changes. Make your list public, and friends can claim a gift without an account.

<p align="center">
  <img src="img/price-tracking.png" alt="A linen shirt added at $89, now $71: the price history shows the drop, 20% below the price on the day the shirt was added" width="370" />
</p>

## Run Wishlist

You need Docker Compose 2.34 or newer.

```bash
docker compose -f oci://ghcr.io/armanckeser/wishlist-stack:latest up -d
```

Then open `http://<server>:8080` and sign up. Settings, a one-container image and security notes are in [deployment.md](deployment.md).

To look first, try [the demo](https://getwishlist.armanckeser.com/demo/) in your browser. The demo runs on sample data and saves nothing. Guides are at [getwishlist.armanckeser.com](https://getwishlist.armanckeser.com/).

<details>
<summary>Install from your server's app store</summary>

**From your server's app store:** add the catalog once, then install Wishlist like any other app.

| Server | Where | Paste |
| --- | --- | --- |
| Cosmos | Market → Sources → Add Source | `https://armanckeser.github.io/selfhost-apps/servapps.json` |
| Umbrel | App Store → ⋯ → Community App Stores | `https://github.com/armanckeser/selfhost-apps` |
| CasaOS / ZimaOS | App Store → Add Source | `https://github.com/armanckeser/selfhost-apps/archive/refs/heads/casaos.zip` |
| Runtipi | Settings → App Stores → Add App Store | `https://github.com/armanckeser/selfhost-apps` |
| Portainer | Settings → App Templates → URL | `https://armanckeser.github.io/selfhost-apps/portainer/templates.json` |

Unraid's Community Apps doesn't list Wishlist yet; [selfhost-apps](https://github.com/armanckeser/selfhost-apps#add-the-catalog-to-your-server) has the template to add by hand.

</details>

## What Wishlist does

- **Daily price checks.** Every saved item with a link is checked, and you get a notification when the price drops or goes up. Some shops block automatic checks; the item then says why the check failed.
- **A public list.** Friends open your link and claim an item. The item then leaves the list, so two people don't claim the same gift.
- **A monthly allowance.** Set an amount and your balance grows by the second. Each purchase comes off the balance.
- **A wait before you buy.** Set a rule like "3 days for every $100". Buying an item too early stops your allowance growing for 7 days. You can change that number.

<table>
  <tr>
    <td width="50%"><img src="img/hero.gif" alt="The balance ticks up from $214.80; buying $165 sneakers that are still cooling off drops the balance to $49.80 and freezes the allowance for 7 days" /></td>
    <td width="50%"><img src="img/gift.png" alt="Gift This Item: a friend gifts a Pearl Necklace with an optional name, personal message and tracking link" /></td>
  </tr>
  <tr>
    <td><sub><b>Allowance.</b> Buying too early pauses the allowance.</sub></td>
    <td><sub><b>Gifts.</b> Friends can add a name and a message. Signed-in friends can also add a tracking link.</sub></td>
  </tr>
</table>

## When to pick something else

- [PriceBuddy](https://github.com/jez500/pricebuddy) compares one product across several shops, watches stock, and sends alerts by email, Telegram, Discord or ntfy. Wishlist follows one link per item.
- [changedetection.io](https://github.com/dgtlmoon/changedetection.io) watches any web page for changes, and also tracks prices and restocks with graphs and alert thresholds.
- [cmintey/wishlist](https://github.com/cmintey/wishlist) fits families who mainly want gift lists: separate groups, suggestions on each other's lists, and sign-in through your own identity provider.

<details>
<summary>Why this exists</summary>

I built this for my wife. Research for one purchase meant a dozen open tabs, and tapping
"buy" online doesn't feel like spending money. A number that goes up and down makes
spending concrete again.

</details>

Wishlist was built with AI coding agents (Claude Code) and has a test suite that runs in CI.

If Wishlist is useful to you, starring the repo helps other people find Wishlist. More apps from the same author are on [GitHub](https://github.com/armanckeser).

Developing: [development.md](development.md). Self-hosting: [deployment.md](deployment.md).

## License

Released under the GNU Affero General Public License v3.0 — see [LICENSE](LICENSE). If you run a modified version where other people can reach it, the AGPL asks you to publish your changes too.
