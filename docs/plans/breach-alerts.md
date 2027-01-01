# Breach alerts: what it costs, what's sent, and how to switch it on

**Built, tested against a stand-in on this computer, and switched off.** Nothing was ever sent to the real service. Switching it on is a decision for whoever runs the server.

## What it does

Someone types their own email address and ticks a yes. If it isn't the confirmed address of their account, we email a code to it first. Once a day the server asks [Have I Been Pwned](https://haveibeenpwned.com) whether that address is in a data breach. What was known before they started is shown. A newer breach rings the bell, with what leaked and what to do.

## What's sent

- **The whole email address**, over HTTPS, once a day, to Have I Been Pwned. If there's no answer, it's asked again an hour later. Their servers are in the western United States. They say they don't store searches, but keep web server logs for up to 31 days.
- **Not sent:** whose it is, their name, the workspace, or anything else from Security Hub. Have I Been Pwned does see the server's own IP address and the key, so it can tell that all questions come from the same customer.
- There's a way to ask with only the first characters of a scrambled address (k-anonymity), but it needs the Pro plan, from $379 a month.

## What it costs

Read on their [subscription page](https://haveibeenpwned.com/Subscription) on December 31, 2026. Prices are in US dollars, per month, paid by the year.

| Plan | A minute | A month | A year |
|---|---|---|---|
| Core 1 | 10 | $4.39 | $52.68 |
| Core 2 | 50 | $21.59 | $259.08 |
| Core 3 | 100 | $36.99 | $443.88 |
| Core 4 | 500 | $159 | $1,908 |

**Core 1 is enough to start with.** This code asks at most 100 addresses in each hourly round, so about 2,400 a day. More than that needs a change here as well as a bigger plan. Addresses that never get an answer are asked first each hour, so 100 of those would hold up the rest. Worth fixing before there are that many.

## Their rules, and how this keeps to them

| They say | Here |
|---|---|
| Allowed in a product you charge for, for your own users' addresses | That's what this is |
| Not for looking up people who didn't ask | You have to show that the address is yours: it's your account's confirmed address, or you typed in a code that was emailed to it. Until then it's never looked up. This needs email to be set up on the server |
| Name them, with a link, wherever results are shown | On the page, always |
| Not a search engine for breaches | It only watches, and adds what to do next |
| Don't share the key | It's read from a setting, and never logged or shown |

Read their [terms](https://haveibeenpwned.com/TermsOfUse) yourself before paying. This is a summary, not legal advice.

## What it can't tell

Breaches on sensitive websites are left out of their answers. No result doesn't mean an address never leaked. The page says both.

## Switching it on

1. Buy a key at [haveibeenpwned.com/API/Key](https://haveibeenpwned.com/API/Key).
2. Put these in the server's settings, **never in the code or in git**: `BREACH_ALERTS=on` and `HIBP_API_KEY=` followed by the key.
3. Restart the site. With a missing or mistyped key it says so when it starts, and stays off.

To stop: remove `BREACH_ALERTS`. Checks stop at once, and people can still delete what they watched.
