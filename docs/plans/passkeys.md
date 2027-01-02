# Plan: signing in with a passkey

Status: a plan, written January 2, 2027. Nothing here is built or installed.

## What it is

A passkey signs you in with your fingerprint, face or screen lock instead of a password. The phone or computer keeps
the secret part, and the server only keeps a public part that's useless to a thief. It also only works on the real
website, so a fake sign-in page gets nothing. That last part is what codes from an app can't do.

## The catch: it needs a web address

Browsers only allow passkeys on a real name with HTTPS, or on `localhost`. [An IP address isn't allowed](https://web.dev/articles/webauthn-rp-id).

| Where you open Security Hub | Passkeys? |
|---|---|
| A copy on your own computer, at `http://localhost:8000` | Yes, on that computer only |
| The same copy from your phone, at an address like `http://192.168.…:8000` | **No** |
| A server with its own web address and HTTPS | Yes, everywhere |

A passkey belongs to one address for good. One made on `localhost` doesn't work on a later website.

**So: build this after the site has its web address, not before.** Until then it would work on one computer, and the
phone would still need the password.

## The package to say yes to

[`webauthn`](https://pypi.org/project/webauthn/) 3.1.0, by Duo Labs (part of Cisco), BSD license. It checks what the
browser sends: signatures in several formats, which is easy to get wrong by hand. That's why this isn't something to
write ourselves.

It brings four more: `cbor2`, `pyasn1`, `pyasn1-modules` and `pyOpenSSL`. The last one needs `cryptography` below
version 52, and we use 51, so they fit today. It also means `cryptography` can't move to 52 until `pyOpenSSL` allows it.
On January 2, 2027, the package index listed no known weaknesses for `webauthn` or the four it brings.

**Nothing new in the browser half.** Browsers can do it themselves
([all the big ones since March 2025](https://developer.mozilla.org/en-US/docs/Web/API/PublicKeyCredential/parseCreationOptionsFromJSON_static)).
An older one just doesn't show the button.

## How it would work

1. **Account → Passkeys → Add one.** First your password, and your two-step code if you use one. Then the browser asks for your fingerprint or face.
2. **At sign-in:** a button, **Use a passkey**. The password stays as a second way in.
3. **A passkey counts as both steps**, but only when the device checked that it's you (fingerprint, face or PIN).
4. Each one has a name, the day it was added and the day it was last used. You can remove any of them. An email tells you about each new one.

## The rules it must keep

- **Getting into someone's email is never enough.** Resetting a password doesn't add, remove or skip a passkey.
- Losing every device must not lock a person out: the password, two-step codes and recovery codes keep working.
- Adding a passkey asks for the password again, so an open computer isn't enough.
- Each sign-in uses a new random question, good for 5 minutes and one try.
- Tries count toward the same limits as passwords.
- A copied passkey is noticed where the device keeps count. Many synced ones don't, so it's a hint and not proof.

## What it takes

One new table (whose, public key, name, dates), about six addresses on the server, one card on the Account page and one
button at sign-in. Three pull requests: adding and removing, signing in, then the help page and the threat model.

Testing works without real devices: Chrome has a pretend authenticator for exactly this, and our page tests already
steer Chrome.

## Decisions for Josh

1. **May `webauthn` be installed** (with the four it brings)?
2. **Wait for the web address?** The advice here is yes.
3. **Should a passkey skip the two-step code?** The advice is yes, if the device checked that it's you. It's safer than a code.
