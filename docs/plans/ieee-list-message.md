# Draft: asking IEEE about its list of device makers

Status: a draft for Josh to read, change and send. **Nothing has been sent.** Until there's a clear yes, the download stays off (`SECURITY_HUB_MAKER_LIST`).

**Where to send it:** the [IEEE Registration Authority's contact page](https://standards.ieee.org/products-programs/regauth/contact/). If they send you on, IEEE also has a [form for copyright permissions](https://standards.ieee.org/ipr/copyright-permissions-form/).

**Why ask:** the list can be downloaded by anyone, but we found no licence or terms that say what may be done with it. Other programs using it isn't permission for us.

## The message

Subject: May we use the public MA-L (OUI) list in our software?

> Hello,
>
> I make Security Hub, a small program that helps households and small businesses see which devices are on their own network and how to protect them. It's free now, and a paid version may follow.
>
> I'd like to use your public MA-L assignment list (oui.csv) to show the likely maker of a device, such as "Made by Example Inc.", from the first half of its network address.
>
> What the software would do:
>
> - Each copy's server downloads the whole list from your public address, at most once a month, and looks makers up in its own copy.
> - It shows only the name of the organization. It doesn't publish, sell or offer the list for download.
> - It names IEEE as the source, without your logo and without suggesting that IEEE endorses it.
>
> My questions:
>
> 1. Is this allowed, both for a free and for a paid product?
> 2. Is there a licence or agreement we need, or a fee?
> 3. Would you rather that we download the list once and include it with our software, instead of every copy downloading it?
> 4. Is there wording you'd like us to use when we name the source?
> 5. Does the same go for the MA-M and MA-S lists?
>
> Thank you for your help.
>
> [Your name]
> [Your email address]

## After the answer

| The answer | What we do |
|---|---|
| Yes | Switch the download on, with their wording on the privacy page, and keep the answer with our records |
| Yes, with a fee or a contract | Decide then. The app works without the list: devices that name their own maker are still recognized |
| No, or no answer after a few weeks | It stays off. Ask once more, or look for a list with a clear licence |
