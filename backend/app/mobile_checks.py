"""The self-check for phones and tablets: what's asked, and how to check and fix each item.

Nothing is read from the phone. The person goes through these checks with
the phone in hand and answers each one: "done", "not_yet" or "not_sure".
"Not sure" counts as not done; the steps say how to find out.

These are the only checks there are: answers must cover exactly the checks
for the device's kind (see validate_answers). Settings menus move between
versions and, on Android, between makers, so the steps name the setting to
look for rather than promising every tap.

In the security score, a self-checked item counts half as much as one the
device checker verified (see score.py), and checks older than
STALE_AFTER_DAYS stop counting.
"""

from dataclasses import asdict, dataclass

KINDS = ("iphone", "ipad", "android")
KIND_LABELS = {"iphone": "iPhone", "ipad": "iPad", "android": "Android"}
ANSWERS = ("done", "not_yet", "not_sure")

RECHECK_AFTER_DAYS = 90
STALE_AFTER_DAYS = 180


@dataclass(frozen=True)
class Check:
    id: str
    title: str  # phrased as the thing that should be true, to answer yes or no to
    why: str
    how: str  # where to look, and what to turn on
    core: bool = False  # a failure here leaves the device badly exposed

    @property
    def short(self) -> str:
        """What to fix, in a list of things to fix. The title would say there that it's on already."""
        return SHORT[self.id]


SHORT = {
    "passcode": "passcode", "up_to_date": "latest update", "auto_updates": "automatic updates", "find_my": "Find My",
    "backup": "backup", "auto_lock": "Auto-Lock", "previews": "notification previews", "stolen_device": "Stolen Device Protection",
    "screen_lock": "screen lock", "play_protect": "Google Play Protect", "find_hub": "Find Hub", "unknown_apps": "unknown apps",
    "lock_notifications": "lock-screen notifications", "theft_lock": "Theft Detection Lock",
}


_IOS_PASSCODE = Check(
    "passcode", "A passcode is on (6 digits or more, or letters)",
    "Without a passcode, anyone holding the phone can read your email, messages and saved passwords.",
    "Open Settings › Face ID & Passcode (or Touch ID & Passcode). If it says Turn Passcode On, tap it. "
    "Under Passcode Options, choose 6-Digit Numeric Code or Custom Alphanumeric Code, not 4 digits.",
    core=True,
)
_IOS_UP_TO_DATE = Check(
    "up_to_date", "Software Update says it's up to date",
    "Updates fix security holes that attackers already know about.",
    "Open Settings › General › Software Update. If an update is offered, tap Update Now (or Download and Install). "
    "If the device can't get the current version any more, plan to replace it.",
    core=True,
)
_IOS_AUTO_UPDATES = Check(
    "auto_updates", "Automatic updates are on",
    "Security fixes arrive without anyone having to remember.",
    "Open Settings › General › Software Update › Automatic Updates. Turn on downloading and installing updates, "
    "and Security Responses & System Files.",
)
_IOS_AUTO_LOCK = Check(
    "auto_lock", "Auto-Lock is 5 minutes or less",
    "A phone left unlocked on a table can be read by anyone who picks it up.",
    "Open Settings › Display & Brightness › Auto-Lock and choose 5 minutes or less (1 or 2 is better).",
)
_IOS_PREVIEWS = Check(
    "previews", "Notification previews show only when unlocked",
    "Sign-in codes and private messages can otherwise be read from the lock screen.",
    "Open Settings › Notifications › Show Previews and choose When Unlocked.",
)


def _ios_find_my(device: str) -> Check:
    return Check(
        "find_my", "Find My is on",
        f"If the {device} is lost or stolen, you can find it, lock it and erase it from another device.",
        f"Open Settings, tap your name, then Find My › Find My {device}. Turn on Find My {device}, "
        "Find My network and Send Last Location.",
    )


def _ios_backup(device: str) -> Check:
    return Check(
        "backup", "iCloud Backup (or a computer backup) is on",
        f"If the {device} is lost or broken, a backup brings back your photos, messages and settings.",
        f"Open Settings, tap your name, then iCloud › iCloud Backup and turn on Back Up This {device}. "
        "If you back up to a computer instead, check that it has happened in the last week.",
    )


IPHONE = (
    _IOS_PASSCODE,
    _IOS_UP_TO_DATE,
    _IOS_AUTO_UPDATES,
    _ios_find_my("iPhone"),
    _ios_backup("iPhone"),
    _IOS_AUTO_LOCK,
    _IOS_PREVIEWS,
    Check(
        "stolen_device", "Stolen Device Protection is on",
        "If a thief watches you type your passcode and takes the phone, they still can't change your Apple "
        "Account password or turn off Find My without your face or fingerprint.",
        "Open Settings › Face ID & Passcode and turn on Stolen Device Protection. It needs a recent iOS, "
        "Find My, and Face ID or Touch ID.",
    ),
)

IPAD = (
    _IOS_PASSCODE,
    _IOS_UP_TO_DATE,
    _IOS_AUTO_UPDATES,
    _ios_find_my("iPad"),
    _ios_backup("iPad"),
    _IOS_AUTO_LOCK,
    _IOS_PREVIEWS,
)

ANDROID = (
    Check(
        "screen_lock", "A screen lock is on (a PIN or password, not swipe)",
        "Without a screen lock, anyone holding the phone can read your email, messages and saved passwords.",
        "Open Settings and search for Screen lock (often under Security & privacy › Device unlock). "
        "Choose a PIN of 6 digits or more, or a password. Swipe and None don't protect anything, and a "
        "pattern is easy to see over your shoulder.",
        core=True,
    ),
    Check(
        "up_to_date", "Its last security update is from the last 3 months",
        "Updates fix security holes that attackers already know about.",
        "Open Settings and search for Software update (or System update), and install anything offered. "
        "Then search for Security update to see its date. If it's more than 3 months old and nothing is "
        "offered, the maker has stopped updating this phone: plan to replace it.",
        core=True,
    ),
    Check(
        "play_protect", "Google Play Protect is on",
        "It checks your apps for known harmful ones, including apps installed from outside the Play Store.",
        "Open the Play Store app, tap your profile picture, then Play Protect › Settings (the gear). "
        "Turn on Scan apps with Play Protect.",
    ),
    Check(
        "find_hub", "Find Hub (formerly Find My Device) is on",
        "If the phone is lost or stolen, you can find it, lock it and erase it from another device.",
        "Open Settings and search for Find Hub (on older phones, Find My Device). Turn it on, and keep "
        "Location on.",
    ),
    Check(
        "backup", "Backup by Google is on",
        "If the phone is lost or broken, a backup brings back your photos, messages and settings.",
        "Open Settings and search for Backup (often Settings › Google › Backup). Turn on Backup by Google One "
        "(on Samsung phones, Samsung Cloud backup works too) and check the last backup is recent.",
    ),
    Check(
        "unknown_apps", "No app is allowed to install unknown apps",
        "Most Android malware arrives as an app installed from a link or a message, outside the Play Store.",
        "Open Settings and search for Install unknown apps (under Apps › Special app access). Every app "
        "in the list should say Not allowed. Turn off any you don't recognise a reason for.",
    ),
    Check(
        "lock_notifications", "Lock-screen notifications hide sensitive content",
        "Sign-in codes and private messages can otherwise be read from the lock screen.",
        "Open Settings and search for Notifications on lock screen (or Lock screen). Choose to hide sensitive "
        "content, and turn off Sensitive notifications if your phone has that switch.",
    ),
    Check(
        "theft_lock", "Theft Detection Lock is on",
        "If someone snatches the phone while it's unlocked and runs, it locks itself.",
        "Open Settings and search for Theft protection (often Settings › Google › All services › Theft "
        "protection). Turn on Theft Detection Lock, and Offline Device Lock if it's offered.",
    ),
)

CHECKS: dict[str, tuple[Check, ...]] = {"iphone": IPHONE, "ipad": IPAD, "android": ANDROID}


def checks_for(kind: str) -> tuple[Check, ...]:
    return CHECKS[kind]


def as_dicts(kind: str) -> list[dict]:
    return [asdict(check) for check in CHECKS[kind]]


def validate_answers(kind: str, answers: dict[str, str]) -> str | None:
    """None if the answers are exactly one valid answer for each of this kind's checks, else why not."""
    expected = {check.id for check in CHECKS[kind]}
    given = set(answers)
    if given - expected:
        return f"Unknown check: {', '.join(sorted(given - expected))}"
    if expected - given:
        return f"Answer every check. Missing: {', '.join(sorted(expected - given))}"
    bad = sorted(key for key, value in answers.items() if value not in ANSWERS)
    if bad:
        return f"Each answer must be one of {', '.join(ANSWERS)} ({', '.join(bad)})"
    return None


def count(answers: dict[str, str]) -> tuple[int, int]:
    """(done, not done). "Not sure" counts as not done."""
    done = sum(1 for value in answers.values() if value == "done")
    return done, len(answers) - done


def not_done(kind: str, answers: dict[str, str]) -> list[Check]:
    return [check for check in CHECKS[kind] if answers.get(check.id) != "done"]
