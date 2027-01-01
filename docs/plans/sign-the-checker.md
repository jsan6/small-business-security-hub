# Plan: sign the checker

A plan only. Nothing here is built, and no key exists.

## The problem

The checker runs on people's own computers. Today its download is compared with a fingerprint (SHA-256), but the **server** hands out both the download and the fingerprint. Someone who takes over the server can change both.

It's worse than that: installing and updating is a command people copy from the Devices page. A taken-over server can show any command at all. So adding a signature to the download isn't enough. **Something that isn't the server has to check it.**

## The idea

1. Each release of the checker is signed with a key that is never on the server, in the repository or in GitHub's checks.
2. The checker that's already installed knows the matching public key. A public key is no secret.
3. Updating becomes one fixed command that never changes and doesn't come from the server: `python3 "…/check.py" --update`. The installed checker downloads the new version, checks the signature, and refuses anything else.

A person still starts every update. The checker never updates by itself.

| Situation | Today | After this |
|---|---|---|
| The download is changed on the way | Refused | Refused |
| The server is taken over, and someone runs the update command they know | Bad code runs | Refused |
| The server is taken over, and shows a different command to paste | Bad code runs | **Still possible** if they paste it. The page and the checker both say: "An update is always this command" |
| The server is taken over, and someone installs for the first time | Bad code runs | **Still possible**, see below |
| The signing key is stolen | No key | Bad code can be signed, until the key is replaced |

## What gets signed

A small text file next to the download: the version, the platform, the SHA-256 and the date. The signature is over that file. The installed checker checks, in this order:

1. The signature is from a key it knows.
2. The platform is this one.
3. The version is **newer** than what's installed. Otherwise an old version with a known hole could be offered again, with a real signature.
4. The download has that SHA-256.

Only then is anything unpacked, first beside the old version and then in its place, so a failed update leaves the old one working.

The downloads already have the same bytes every time they're built, so one signature per release is enough, for the hosted site and for everyone's own copy. The signature is a file in the repository. Someone who changes their own copy of the checker gets "This checker was changed, so it has no signature", and can still update the way it works now.

## Which tool

- **Mac:** `ssh-keygen -Y verify`, which is part of macOS, so nothing has to be installed. Tried on one Mac (OpenSSH 10.5) with a made-up file: the right signature was accepted, and a changed file was refused.
- **Windows:** not settled. OpenSSH is an optional part of Windows, so it may be missing. Windows PowerShell can check RSA and ECDSA signatures itself. That probably means a second signature of another kind for Windows. To try before building.

## The keys

Two keys, both on small hardware keys that need a touch for every signature:

- **The release key** signs every release. It stays with whoever makes releases.
- **The spare key** signs nothing until it's needed. It's kept somewhere else, such as a safe or a relative's home.

Every checker knows both public keys from its first signed version on.

To try before buying: whether the `ssh-keygen` of the oldest macOS we support can check signatures made with a hardware key. If not, two ordinary key files with strong passphrases on two USB sticks do the same job, a little less safely.

### If the release key is lost

1. Make a new key.
2. Sign the next release with the **spare** key. That release knows the new key and no longer the lost one.
3. People update as always. They notice nothing.

Nothing is urgent, because lost isn't stolen.

### If the release key is stolen, or might be

1. The same, but today. Until someone updates, their checker still trusts the stolen key.
2. Tell everyone to update, by email and on the site, and say why.
3. Say it on GitHub too, in case the site is the problem.

Whoever has the key **also** needs to get a download in front of people, so it takes the key and the server together.

### If both are lost

No signed update is possible any more. Everyone has to install again by hand, once. That's the real cost of losing both, and why the spare is kept in another place. Once a year: take it out, sign a made-up file, check it, put it back.

## The first install

The first time, nothing on the computer knows our key yet. Two ways to make that better:

- **For free:** the install command and both public keys are also in the README on GitHub. Careful people can compare. Most won't.
- **For money:** a real Mac installer, signed with an Apple Developer ID and checked by Apple (notarized). macOS then checks who made it before it opens. Windows has the same with a code-signing certificate.

Until then, the README keeps saying it plainly: the first install trusts the server.

## Costs

Looked up on January 1, 2027. Check again before buying.

| What | Cost | Needed for |
|---|---|---|
| Signing with our own key | Free | Safe updates |
| Two hardware keys | About $58 each ([Yubico](https://www.yubico.com/vg/product/yubikey-5c-nfc/)), once | Safer than key files. Optional |
| Apple Developer Program | $99 a year ([Apple](https://developer.apple.com/programs/enroll/)) | A Mac installer that macOS checks |
| Windows code signing | Not known. [Microsoft's price page](https://azure.microsoft.com/en-us/pricing/details/artifact-signing/) for its signing service didn't show an amount, and we don't know yet whether a single person may sign up | A Windows installer that Windows checks |

Each release also takes a few minutes of someone's time with the key in their hand. That's on purpose: no automatic process can sign.

## In which order

1. Try it on the oldest macOS we support, and on Windows, with made-up keys.
2. Make the two keys, and write down where the spare is (not in this repository).
3. One release, installed the way it works now, that knows both keys and has `--update`.
4. The release after that is the first one that's really checked. The Devices page then shows the fixed command.
5. A test that must fail for each of: a changed download, a wrong key, an older version, the other platform, no signature.
6. Later, with strangers as customers: the Apple installer.

Steps 2 and 6 need the owner.

## To decide

- Hardware keys or key files?
- Who holds the spare?
- The Apple installer before strangers sign up, or after? Suggestion: signed updates before, the installer once people pay.
