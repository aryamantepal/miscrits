"""A throwaway window for scripts/selftest.py: draws a red square and logs input to a file.

    python scripts/selftest_window.py OUT.json
"""

import json
import sys
from pathlib import Path

import AppKit
from PyObjCTools import AppHelper

TITLE = "screenbridge-selftest"
TARGET = AppKit.NSMakeRect(420, 80, 40, 40)  # view coordinates, origin bottom left
out = Path(sys.argv[1])
log: dict = {"ready": True, "mouse_down": [], "keys": []}


def save() -> None:
    out.write_text(json.dumps(log))


class TargetView(AppKit.NSView):
    def drawRect_(self, rect):
        AppKit.NSColor.whiteColor().set()
        AppKit.NSRectFill(self.bounds())
        AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(1.0, 0.0, 0.0, 1.0).set()
        AppKit.NSRectFill(TARGET)

    def acceptsFirstResponder(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        hit = bool(AppKit.NSPointInRect(p, TARGET))
        log["mouse_down"].append({"x": p.x, "y": p.y, "in_target": hit})
        save()

    def keyDown_(self, event):
        log["keys"].append(int(event.keyCode()))
        save()


app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
style = AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable
window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
    AppKit.NSMakeRect(240, 240, 600, 400), style, AppKit.NSBackingStoreBuffered, False
)
window.setTitle_(TITLE)
view = TargetView.alloc().initWithFrame_(AppKit.NSMakeRect(0, 0, 600, 400))
window.setContentView_(view)
window.makeFirstResponder_(view)
window.makeKeyAndOrderFront_(None)
app.activateIgnoringOtherApps_(True)
save()
AppHelper.runEventLoop()
