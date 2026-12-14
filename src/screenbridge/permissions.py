"""macOS privacy checks. Capture needs Screen Recording; input needs Accessibility.

macOS grants these to the app that launched the process (the terminal running Claude
Code, or the Claude desktop app), not to Python itself.
"""

import HIServices
import Quartz

from .errors import BridgeError

_WHO = (
    "the app that launches this server (your terminal app, such as Terminal, iTerm or "
    "Ghostty, or the Claude desktop app)"
)

SCREEN_RECORDING_MISSING = (
    "Screen Recording permission is missing, so the game window cannot be captured. "
    "Open System Settings > Privacy & Security > Screen & System Audio Recording, "
    f"turn it on for {_WHO}, then quit and reopen that app."
)

ACCESSIBILITY_MISSING = (
    "Accessibility permission is missing, so mouse and keyboard input cannot be sent. "
    "Open System Settings > Privacy & Security > Accessibility, "
    f"turn it on for {_WHO}, then quit and reopen that app."
)


def screen_recording_granted() -> bool:
    return bool(Quartz.CGPreflightScreenCaptureAccess())


def accessibility_granted() -> bool:
    return bool(HIServices.AXIsProcessTrusted())


def require_screen_recording() -> None:
    if not screen_recording_granted():
        raise BridgeError(SCREEN_RECORDING_MISSING)


def require_accessibility() -> None:
    if not accessibility_granted():
        raise BridgeError(ACCESSIBILITY_MISSING)


def status() -> dict[str, bool]:
    return {
        "screen_recording": screen_recording_granted(),
        "accessibility": accessibility_granted(),
    }
