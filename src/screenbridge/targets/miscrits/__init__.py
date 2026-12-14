"""GAME-SPECIFIC: Miscrits: World of Creatures (Steam, Godot, native macOS).

The bridge itself works on any window. This package holds what is specific to the game:
the window name, the paid-button guard every click goes through, how to read its screens,
and the local agent that plays it.
"""

WINDOW_NAME = "Miscrits"  # the app's process and window owner name
BUNDLE_ID = "com.worldofmiscrits.miscrits"  # used only by `screenbridge doctor`
