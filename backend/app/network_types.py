"""What kind of device is it, and why do we think so?

Only from what a device announced about itself, its name, and its maker. Every
guess comes with its reason, in words the page can show. When nothing says,
the answer is "unknown": a wrong guess is worse than none.

"sure" is True only when the device said what it is. A name or a maker is a
hint, and the page words it that way ("Looks like a camera").
"""

import re
from dataclasses import dataclass

# Every type, with the name the page shows. The page picks the icon.
KINDS = {
    "router": "Router",
    "extender": "Wi-Fi extender",
    "computer": "Computer",
    "phone": "Phone",
    "tablet": "Tablet",
    "watch": "Watch",
    "tv": "TV",
    "streaming": "Streaming box",
    "speaker": "Speaker",
    "camera": "Camera",
    "doorbell": "Doorbell",
    "printer": "Printer",
    "console": "Game console",
    "plug": "Smart plug",
    "light": "Light",
    "hub": "Smart home hub",
    "lock": "Smart lock",
    "thermostat": "Thermostat",
    "appliance": "Appliance",
    "storage": "Storage device",
    "other": "Something else",
    "unknown": "Unknown",
}

CAMERAS = ("camera", "doorbell")

# What leaves the house with someone. Unknown too: it may well be a phone.
CARRIED = ("phone", "tablet", "watch", "computer", "unknown")


@dataclass(frozen=True)
class Guess:
    kind: str
    reason: str
    sure: bool = False


def _a(kind: str) -> str:
    """ "a printer", "an appliance", for the middle of a sentence."""
    name = KINDS[kind] if kind == "tv" else KINDS[kind].replace("Wi-Fi", "wi-fi").lower().replace("wi-fi", "Wi-Fi")
    return f"{'an' if name[0] in 'aeiou' else 'a'} {name}"


def called(name: str | None, kind: str, maker: str | None) -> str:
    """What to call a device: its name, or else "Arlo camera", "Printer", "Unknown device"."""
    if name:
        return name
    maker = _COMPANY.sub("", maker).strip(" ,") if maker else ""
    if kind == "unknown":
        return f"Unknown device by {maker}" if maker else "Unknown device"
    if not maker:
        return "Smart home device" if kind == "other" else KINDS[kind]
    return f"{maker} {'device' if kind == 'other' else _a(kind).split(' ', 1)[1]}"


_COMPANY = re.compile(r",?\s*\b(inc|llc|ltd|co|corp|corporation|company|limited|gmbh|technologies|technology|electronics|international)\b\.?", re.I)

# What Asset Inventory calls each type (the choices in its form, frontend/src/App.tsx).
_ASSET_TYPES = {
    "router": "Network Equipment", "extender": "Network Equipment", "phone": "Mobile Device", "watch": "Mobile Device",
    "tablet": "Tablet", "printer": "Printer",
}


def asset_type(kind: str, words: str) -> str:
    if kind == "computer":
        return "Laptop" if re.search(r"book|laptop|thinkpad|surface", words, re.I) else "Desktop"
    return _ASSET_TYPES.get(kind, "Other")


# Announcements that settle it.
_ANNOUNCES = (
    ("printer", ("_ipp._tcp", "_ipps._tcp", "_printer._tcp", "_pdl-datastream._tcp", "_scanner._tcp", "_uscan._tcp")),
    ("camera", ("_axis-video._tcp",)),
    ("speaker", ("_sonos._tcp", "_amzn-alexa._tcp")),
    ("tv", ("_viziocast._tcp", "_androidtvremote2._tcp")),
    ("streaming", ("_amzn-wplay._tcp",)),
    ("hub", ("_hue._tcp", "_leap._tcp", "_home-assistant._tcp")),
    ("light", ("_wled._tcp", "_nanoleafapi._tcp")),
    ("plug", ("_shelly._tcp",)),
    ("computer", ("_nvstream._tcp",)),
)

# The number a smart home device gives Apple Home for what it is.
_HOME_CATEGORIES = {
    "2": "hub", "5": "light", "6": "lock", "7": "plug", "9": "thermostat", "17": "camera", "18": "doorbell",
    "24": "streaming", "25": "speaker", "26": "speaker", "31": "tv", "32": "appliance", "33": "router",
    "35": "streaming", "36": "streaming",
}

# How Apple names its models: "MacBookPro18,1", "AudioAccessory5,1".
_APPLE_MODELS = (
    (r"MacBook|iMac|Macmini|MacPro|Mac\d", "computer", "Mac"),
    (r"iPhone", "phone", "iPhone"),
    (r"iPad", "tablet", "iPad"),
    (r"Watch", "watch", "Apple Watch"),
    (r"AppleTV", "streaming", "Apple TV"),
    (r"AudioAccessory", "speaker", "HomePod"),
)

_CASTS = (
    (r"\bhub\b|display|mini|home|audio|speaker|soundbar", "speaker"),
    (r"chromecast|google tv streamer|\bstick\b|shield", "streaming"),
)

# What a device's own description page calls it.
_DESCRIBES = {
    "ZonePlayer": "speaker", "Printer": "printer", "DigitalSecurityCamera": "camera", "WLANAccessPointDevice": "extender",
    "MediaRenderer": "tv", "RemoteControlReceiver": "tv", "MediaServer": "storage", "HVAC_System": "thermostat",
    "BinaryLight": "light", "DimmableLight": "light",
}

# Words in a name or model. Order matters: "Doorbell camera" is a doorbell.
_WORDS = (
    ("doorbell", r"door ?bell"),
    # The rest are model numbers: Linksys and TP-Link (RE), Netgear (EX, EAX, WN...RP), D-Link (DAP), Asus (RP-AC).
    ("extender", r"extender|repeater|\bmesh\b|range ?extender|access ?point|\bre\d{3,4}x?\b|(?<!epson )\bex\d{4}\b|\beax\d{2}\b"
                 r"|\bwn\d{4}rp|\bdap \d{4}\b|\brp (ac|ax|n)\d{2}"),
    ("camera", r"camera|\bcam\b|webcam|ip ?cam|babycam|baby ?monitor|\bnvr\b"),
    ("printer", r"printer|laserjet|officejet|deskjet|envy \d|pixma|ecotank|workforce|\bnpi[0-9a-f]{6}\b|\bepson[0-9a-f]{6}\b"),
    ("watch", r"\bwatch\b"),
    ("tablet", r"\bipad\b|\btablet\b|galaxy tab|\bsm [tx]\d{3}|\bkindle\b|fire hd"),
    ("phone", r"iphone|\bphone\b|galaxy (s|a|z|note) ?\d|galaxy z|\bsm [agsfn]\d{3}|\bpixel\b(?! ?(tablet|watch|book))|\bmoto [ge]\b|\boneplus\b|\bredmi\b"),
    ("streaming", r"\broku\b|chromecast|apple ?tv|fire ?tv|firestick|streaming stick"),
    ("tv", r"\btv\b|television|bravia|\boled\b|\bqled\b|\blgtv|webos ?tv|\bsmarttv\b"),
    ("speaker", r"speaker|homepod|\becho\b|sonos|soundbar|google home|nest (mini|audio|hub)"),
    ("console", r"games? console|xbox|playstation|\bps[45]\b|nintendo|\bswitch 2\b|steam ?deck|meta quest|oculus"),
    ("computer", r"macbook|\bimac\b|mac ?(mini|studio|pro)|laptop|desktop|\bpc\b|chromebook|thinkpad|surface|raspberry ?pi|pixelbook"),
    ("thermostat", r"thermostat|ecobee"),
    ("hub", r"smartthings|hue ?bridge|smart home hub"),
    ("lock", r"\block\b"),
    ("plug", r"\bplug\b|smart ?plug|\boutlet\b|\bwemo\b|\bhs1\d\d\b|\bkp1\d\d\b"),
    ("light", r"\bbulb\b|smart ?bulb|\blamp\b|\blights?\b|\bled strip\b"),
    ("storage", r"\bnas\b|diskstation|time ?capsule"),
    ("appliance", r"vacuum|roomba|roborock|washer|dryer|fridge|refrigerator|\boven\b|dishwasher|air purifier|coffee ?maker"),
)

# Makers that make (almost) only one kind of thing for the home.
_MAKERS = (
    (r"\bsonos\b", "speaker"), (r"\broku\b", "streaming"), (r"\bring llc|\bring\b", "camera"), (r"\barlo\b", "camera"),
    (r"\bwyze\b", "camera"), (r"\breolink\b", "camera"), (r"\bhikvision|\bdahua\b", "camera"),
    (r"\bnintendo\b", "console"), (r"\becobee\b", "thermostat"), (r"\birobot\b", "appliance"),
    (r"\baxis communications\b|\bamcrest\b|\blorex\b", "camera"),
    (r"\bbrother industries\b|\bepson\b|\blexmark\b|\bkyocera\b|\bxerox\b", "printer"),
    (r"\bvizio\b|\bhisense\b", "tv"), (r"\bsony interactive\b", "console"), (r"\broborock\b", "appliance"),
    (r"\bdell\b|\blenovo\b|\braspberry pi\b|\bintel corp", "computer"),
    (r"\bsynology\b|\bqnap\b", "storage"), (r"\bnanoleaf\b|\blifx\b", "light"), (r"\bshelly\b|\ballterco\b", "plug"),
)


# Makers of the parts, or of many different things, for the smart home.
_SMART_MAKERS = re.compile(r"\bespressif\b|\btuya\b|\bshenzhen bilian\b|\bchamberlain\b", re.I)


def _several(kind: str) -> str:
    """ "cameras", "TVs", for the middle of a sentence."""
    return _a(kind).split(" ", 1)[1] + "s"


def _from_words(text: str) -> str | None:
    text = re.sub(r"[-_]+", " ", text)  # "SM-S911U", "Living_Room-TV"
    for kind, words in _WORDS:
        if re.search(words, text, re.I):
            return kind
    return None


def guess(seen: dict, maker: str | None = None, *, router: bool = False, private: bool = False, behind: int = 0,
          has_checker: bool = False) -> Guess:
    """seen: what the scan found (names, services, details). behind: how many devices connect through it."""
    services = set(seen.get("services") or ())
    details = seen.get("details") or {}
    names = " / ".join(seen.get("names") or ())
    model = details.get("model") or ""

    if router:
        return Guess("router", "Your network connects to the internet through it", True)
    if behind:
        return Guess("extender", f"{behind} other devices connect through it", True)
    if has_checker:
        return Guess("computer", "It has the checker", True)

    for pattern, kind, called in _APPLE_MODELS:
        if re.match(rf"(?:{pattern})", model):
            return Guess(kind, f"Announces itself as {'an' if called[0] in 'iA' else 'a'} {called}", True)
    for kind, wanted in _ANNOUNCES:
        if services.intersection(wanted):
            return Guess(kind, f"Announces itself as {_a(kind)}", True)
    if "_hap._tcp" in services and (kind := _HOME_CATEGORIES.get(details.get("category", ""))):
        return Guess(kind, f"Announces itself to Apple Home as {_a(kind)}", True)
    if "_googlecast._tcp" in services:
        for pattern, kind in _CASTS:
            if re.search(pattern, model, re.I):
                return Guess(kind, "Announces that you can cast to it", True)
        return Guess("tv", "Announces that you can cast to it, as TVs do")
    if kind := _DESCRIBES.get(details.get("kind", "")):
        # Many things play or share media, so there a name says more.
        shares = kind in ("tv", "storage")
        if shares and (better := _from_words(f"{names} {model}")) and better != kind:
            return Guess(better, "Its name says so, and it describes itself as something that plays or shares media")
        return Guess(kind, f"Describes itself as {_a(kind)}" if kind != "storage" else "Shares photos, music or videos", not shares)
    if "_apple-mobdev2._tcp" in services:
        return Guess(_from_words(names) or "phone", "Announces itself as an iPhone or iPad")

    if kind := _from_words(model):
        return Guess(kind, f"Its model sounds like {_a(kind)}")
    if kind := _from_words(names):
        return Guess(kind, f"Its name sounds like {_a(kind)}")
    if maker:
        for pattern, kind in _MAKERS:
            if re.search(pattern, maker, re.I):
                return Guess(kind, f"Its maker mostly makes things like this: {_several(kind)}")
    if "_rtsp._tcp" in services:
        return Guess("camera", "Offers a live video stream, as cameras do")
    if "_xbmc-jsonrpc-h._tcp" in services:
        return Guess("streaming", "Can be controlled as a media player")
    if "_plexmediasvr._tcp" in services:
        return Guess("storage", "Shares films and music with your other devices")
    if services & {"_smb._tcp", "_afpovertcp._tcp", "_ssh._tcp", "_rfb._tcp", "_workstation._tcp", "_adisk._tcp"}:
        return Guess("computer", "Shares files or its screen, as computers do")
    if services & {"_airplay._tcp", "_raop._tcp", "_spotify-connect._tcp"}:
        return Guess("speaker", "Announces that it plays sound or video sent to it")

    if "_companion-link._tcp" in services:
        return Guess("unknown", "An Apple device, but it doesn't say which")
    if services & {"_hap._tcp", "_matter._tcp", "_matterc._udp", "_meshcop._udp", "_esphomelib._tcp", "_miio._udp"}:
        return Guess("other", "Announces itself as a smart home device")
    if re.search(r"\bandroid\b", names, re.I):
        return Guess("phone", "Calls itself an Android device: a phone, most often")
    if maker and _SMART_MAKERS.search(maker):
        return Guess("other", "Its maker mostly makes parts for smart home devices")
    if private:
        return Guess("unknown", "Uses a private address, as most phones, tablets and newer computers do")
    return Guess("unknown", "It doesn't say what it is")
