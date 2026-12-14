"""Key names to macOS virtual key codes (Carbon kVK_* values, US layout)."""

from dataclasses import dataclass

from .errors import BridgeError

MAX_SEQUENCE = 16

KEYCODES: dict[str, int] = {
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06,
    "x": 0x07, "c": 0x08, "v": 0x09, "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E,
    "r": 0x0F, "y": 0x10, "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15,
    "6": 0x16, "5": 0x17, "=": 0x18, "9": 0x19, "7": 0x1A, "-": 0x1B, "8": 0x1C,
    "0": 0x1D, "]": 0x1E, "o": 0x1F, "u": 0x20, "[": 0x21, "i": 0x22, "p": 0x23,
    "return": 0x24, "l": 0x25, "j": 0x26, "'": 0x27, "k": 0x28, ";": 0x29,
    "\\": 0x2A, ",": 0x2B, "/": 0x2C, "n": 0x2D, "m": 0x2E, ".": 0x2F,
    "tab": 0x30, "space": 0x31, "`": 0x32, "delete": 0x33, "escape": 0x35,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61,
    "f7": 0x62, "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F,
    "home": 0x73, "pageup": 0x74, "forwarddelete": 0x75, "end": 0x77,
    "pagedown": 0x79, "left": 0x7B, "right": 0x7C, "down": 0x7D, "up": 0x7E,
}  # fmt: skip

ALIASES: dict[str, str] = {
    "enter": "return", "esc": "escape", "backspace": "delete", "del": "forwarddelete",
    "minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "quote": "'", "grave": "`",
    "leftbracket": "[", "rightbracket": "]",
    "arrowleft": "left", "arrowright": "right", "arrowup": "up", "arrowdown": "down",
}  # fmt: skip

# name -> (CGEventFlags mask, key code of the left-hand modifier key)
MODIFIERS: dict[str, tuple[int, int]] = {
    "cmd": (0x100000, 0x37),
    "shift": (0x020000, 0x38),
    "alt": (0x080000, 0x3A),
    "ctrl": (0x040000, 0x3B),
}
MODIFIER_ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl"}


@dataclass(frozen=True)
class Combo:
    name: str
    keycode: int
    flags: int
    modifier_keycodes: tuple[int, ...]


def parse_combo(text: str) -> Combo:
    """Parse "space", "shift+tab" or "cmd+shift+a". Names are case-insensitive."""
    parts = [p.strip().lower() for p in text.split("+")]
    if not text.strip() or any(not p for p in parts):
        raise BridgeError(f"bad key {text!r}: use names like 'space', 'escape' or 'shift+tab'")
    *mods, key = parts
    flags = 0
    mod_codes: list[int] = []
    for mod in mods:
        mod = MODIFIER_ALIASES.get(mod, mod)
        if mod not in MODIFIERS:
            raise BridgeError(f"unknown modifier {mod!r} in {text!r}; use cmd, shift, alt or ctrl")
        flag, code = MODIFIERS[mod]
        if not flags & flag:
            flags |= flag
            mod_codes.append(code)
    key = ALIASES.get(key, key)
    if key not in KEYCODES:
        raise BridgeError(f"unknown key {key!r} in {text!r}")
    return Combo(text, KEYCODES[key], flags, tuple(mod_codes))


def parse_sequence(keys: list[str]) -> list[Combo]:
    if not keys:
        raise BridgeError("no keys given")
    if len(keys) > MAX_SEQUENCE:
        raise BridgeError(f"at most {MAX_SEQUENCE} keys per call, got {len(keys)}")
    return [parse_combo(k) for k in keys]
