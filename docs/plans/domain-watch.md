# Plan: watching for look-alike domains

Status: a plan, written January 2, 2027. Nothing here is built, and nothing has been asked of any service except one
look at `example.com`, to find the terms.

## Why

Someone who wants to fool a shop's customers registers a name one dash or letter away from the real one, and sends
invoices from it. The owner hears about it from an angry customer. We could tell them in the first week instead.

It's also good to know that your own domain is about to run out. If it does, anyone can buy it, and get your email.

## Three ways to know

| | Who we'd ask | What they'd learn | Cost | Their terms |
|---|---|---|---|---|
| **A. Ask the internet's address book (DNS)** whether look-alike names exist | The DNS server this app already uses | The look-alike names | Nothing | Whatever that DNS server's owner says. Browsers ask it the same kind of question all day |
| **B. Ask the registry (RDAP)** when a name was registered, and when it runs out | The registry itself: Verisign for `.com` and `.net` | The names we ask about | Nothing | For lawful use, and not for ["high volume, automated"](https://www.verisign.com/domain-names/registration-data-access-protocol/terms-service/index.xhtml) questions. They may block anyone. Every other ending has its own registry and terms |
| **C. Search the public list of certificates** for names like yours | [SSLMate](https://sslmate.com/ct_search_api/) | The name being watched | Free up to 100 single-name and 10 whole-domain searches an hour. Then $50 a month | Needs an account for real use. We haven't read their full terms |

`crt.sh` does what C does without an account. We found nothing that says how much you may ask or how long it stays up, so it's not something to build on.

## The advice: A, and a little of B

1. **Make the list ourselves.** From the real name: a letter missing, doubled or swapped, a dash, letters that look alike (`rn` for `m`, `1` for `l`), and a few other endings (`.net`, `.co`, `.shop`). At most 200 names. [dnstwist](https://github.com/elceef/dnstwist) does this well and is free (Apache 2.0), but the part we need is small, so no new package.
2. **Once a week, ask DNS** which of them exist. Spread out, not all at once.
3. **Something new?** Then ask the registry one question: when was it registered? We read a few questions a month for each domain as within their terms. With thousands of customers that changes, and then we ask them first.
4. **Say it calmly:** "A name like yours was registered 3 days ago, and it can receive email. It may be nothing. Here's what to do if it isn't yours."
5. **Your own domain:** ask the registry once a month when it runs out, and remind the owner 60, 30 and 7 days before.

Only names that are set up for email are worth a reminder. Most others are parked pages that someone hopes to sell.

## The rules it must keep

- Only for a domain the workspace has **proven** is theirs, like the certificate watch today. Otherwise this is a tool for finding good names for a fraud.
- Off until an owner turns it on. The page says whom we ask, and what they learn.
- We never open a look-alike website, and never link to it. Its name is shown as text.
- Never "this is a scam". We only know that it exists and when it was registered.
- When DNS doesn't answer, that's "couldn't look this week", not "nothing found".

## What it can't do

It finds names that are close to yours, not every fake. Your name with "-orders-online" behind it would slip through.
C would find some of those, which is the reason to look at it again once paying customers ask for it.

## What it takes

One small table (domain, name, first seen, what the owner said about it), one job in the hourly run that already
exists, and a card on the Domain check page. Two pull requests. It's for businesses: few households have a domain.

## Decisions for Josh

1. **May the server ask DNS about look-alike names, and the registry about a few of them?** Nothing is sent about the workspace, but those services do see the names.
2. **C later, or never?** It needs an account, and money above the free part.
