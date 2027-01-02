# What it could cost

**A plan only.** Nothing is for sale, there's no way to pay, and no account was made anywhere. Written January 2, 2027.

## The short answer

- **Charge nobody yet.** First [watch three people use it](../user-testing.md), and run it for people you know.
- When you do charge, start with two prices:

| | For | Price | What they get |
|---|---|---|---|
| **Free** | Anyone | $0 | The 2-minute check, "I think I got hacked", the guides, and one person's own list, checklist and to-do |
| **Household** | Up to 6 people | **$39 a year** | Everything, for everyone at home |
| **Small business** | Up to 10 people | **$15 a month**, or $150 a year | Everything, with members, the audit log and the report |

- **Running it on your own computer** isn't for sale or for free today: the [license](../../LICENSE) lets people read the code, not use it. Whether others may run it at home is its own decision (number 5 below).

These numbers are a starting guess, built on what similar apps ask and what a server costs. Only real people can tell you if they're right.

## What others ask

There's no app quite like this one, so these are the things people would compare it with. US prices before tax, read on each company's own page on January 2, 2027, except where the table says otherwise.

| App | What it does | For a home | For a small business |
|---|---|---|---|
| [1Password](https://1password.com/pricing/password-manager) | Passwords | $5.99 a month, 5 people, paid yearly. New customers pay less the first year | Not on the page we read |
| Bitwarden, [personal](https://bitwarden.com/pricing/) and [business](https://bitwarden.com/pricing/business/) | Passwords | $47.88 a year, 6 people | $4 a person a month, paid yearly |
| [Aura](https://www.aura.com/pricing) | Watches for identity theft | $32 a month, 5 adults and any number of children, paid yearly. $50 paid monthly | By phone |
| [Fing](https://www.fing.com/pricing/) | Shows what's on the Wi-Fi | $7.99 a month, or $79.99 a year, 2 networks | $16.99 a month, or $169.99 a year, 3 networks |
| [CyberHoot](https://cyberhoot.com/pricing/) | Teaches staff about scams | | $2.50 a person a month, from 50 people: $125 a month |
| [Huntress](https://www.huntress.com/pricing) | Experts who watch computers day and night | | $8.99 a computer a month (list price) |

Two we couldn't read: Norton's small-business page turned us away, and Malwarebytes Teams showed no numbers.

**What that says:**

- A household pays $48 to $80 a year for a tool it uses, and a lot more for somebody who watches over them. We're a tool. $39 is a little under the cheapest one here.
- For a business with 5 people, tools start at about $20 a month (Bitwarden). CyberHoot starts at 50 people, and Aura for a business is a phone call. **A shop with 5 people doesn't have much made for it.**
- A business pays for the whole shop, not per person. Then nobody leaves someone out to save $4.
- We don't watch anything day and night, insure anyone or answer a phone. So we can't ask Aura's or Huntress's price, and must never sound like them.

## What must stay free

Whatever happens with the prices:

- **"I think I got hacked."** Nobody pays on the worst day.
- The 2-minute check, the guides and the help pages.
- Two-step sign-in, and everything else that protects the account itself.
- Taking your data with you, and deleting it.
- Reading what you already wrote, after you stop paying. The list stays; adding to it stops.

And never: ads, selling data, a price that goes up after the first year without being shown from the start, or a hard way to cancel.

## Does it pay for itself?

The server costs about $27 a month ([launch plan](../launch-plan.md#where-and-what-it-costs)). A company that takes cards keeps a part: [Stripe](https://stripe.com/pricing) asks 2.9% + 30¢ for a card, and 0.7% more for subscriptions (from a search on January 2, 2027; check before deciding).

| | They pay | Card costs | Left, a month |
|---|---|---|---|
| Household, yearly | $39.00 a year | $1.70 | **$3.11** |
| Household, if it were $4 a month | $4.00 | $0.44 | $3.56 |
| Business, monthly | $15.00 | $0.84 | **$14.16** |

- **9 households, or 2 businesses, pay for the server.**
- Small monthly payments lose 11% to card costs, yearly ones 4%. That's why the household price is by the year.
- Leak alerts ($4.39 a month) need one or two more households.
- **Not in here:** your time, tax, a lawyer, and the security review. Those are the real costs. At these prices, a review for $5,000 (a made-up number, ask for offers) is 135 households for a year.

So this pays for a server soon, and for a person only much later. A business brings in more than four times what a household does, and likely asks more of you too.

## In what order

1. **Now:** free, at home and for people you know. Ask what they pay for today, not whether they'd pay you.
2. **When ten people use it every week without you asking:** tell them what it'll cost one day. Watch who stays.
3. **Before the first dollar:** everything under "strangers" in the [launch plan](../launch-plan.md), plus terms, a refund rule and an answer about sales tax. Ask the lawyer and a tax adviser.
4. **Then businesses first,** with a 30-day trial that needs no card. Two of them pay for the server.
5. People who helped test it keep it free for life. They earned it, and it costs close to nothing.

## What would have to be built

Nothing of this exists. It needs your yes, because it means an account, money and an outside company.

- A plan for each workspace, and what each plan can do. **Checked on the server,** not by hiding buttons.
- A page at the payment company where people pay, change and cancel. Card numbers never reach our server.
- A signed message from that company when someone paid or stopped, checked before it's believed.
- What happens when a card fails: a kind email, 14 days, then reading only.

## Decisions for Josh

| # | Question | Recommended |
|---|---|---|
| 1 | Charge now? | No. Watch people first |
| 2 | By person, or one price? | One price for the home or the shop |
| 3 | $39 a year and $15 a month? | Yes, as a first try |
| 4 | Does "I think I got hacked" stay free? | Yes, always |
| 5 | May people run it on their own computer? | Not yet. It's easy to allow later, and hard to take back. Ask the lawyer about it with the terms |
