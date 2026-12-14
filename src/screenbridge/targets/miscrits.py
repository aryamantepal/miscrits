"""GAME-SPECIFIC: Miscrits: World of Creatures (Steam, Godot, native macOS).

This is the only game-specific code in the bridge. Everything else works on any window
found by name, so if this file stays this small, one general screen-and-input MCP is enough.
"""

WINDOW_NAME = "Miscrits"  # the app's process and window owner name
BUNDLE_ID = "com.worldofmiscrits.miscrits"  # used only by `screenbridge doctor`
