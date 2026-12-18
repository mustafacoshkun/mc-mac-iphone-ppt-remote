"""
Laser pointer overlay on the slide show display.

A borderless, transparent, click-through window sits above everything,
including the full-screen slide show Space, and covers the slide show
window's frame. It draws one red dot. The phone works like a touchpad:
moves are relative and the dot stays where it was left. All methods must be
called on the main thread.
"""

import objc
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSScreen,
    NSScreenSaverWindowLevel,
    NSView,
    NSWindow,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
)
from Foundation import NSMakeRect

DOT = 18.0
GLOW = 34.0


"""
List the connected displays as (name, (x, y, width, height)) in Cocoa
global points. Must be called on the main thread.
"""
def list_screens():
    out = []
    for screen in NSScreen.screens():
        f = screen.frame()
        out.append((str(screen.localizedName()), (f.origin.x, f.origin.y, f.size.width, f.size.height)))
    return out


"""
View that draws the laser dot (a soft glow and a bright core) at its
current position; the rest stays transparent.
"""
class DotView(NSView):

    """
    Create the view with the dot at the centre.
    """
    def initWithFrame_(self, frame):
        self = objc.super(DotView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.dot = (frame.size.width / 2, frame.size.height / 2)
        return self

    """
    Draw glow and core around the dot position.
    """
    def drawRect_(self, rect):
        x, y = self.dot
        NSColor.colorWithCalibratedRed_green_blue_alpha_(1.0, 0.0, 0.0, 0.25).set()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - GLOW / 2, y - GLOW / 2, GLOW, GLOW)).fill()
        NSColor.colorWithCalibratedRed_green_blue_alpha_(1.0, 0.1, 0.1, 0.95).set()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - DOT / 2, y - DOT / 2, DOT, DOT)).fill()


"""
Owns the overlay window and the dot position.
"""
class Overlay:

    """
    Prepare an accessory app (no Dock icon, never takes focus); the window
    is created on first use.
    """
    def __init__(self):
        NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        self.window = None
        self.view = None
        self.frame = None

    """
    Create the window once.
    """
    def _ensure(self):
        if self.window is not None:
            return
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 100, 100), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False
        )
        window.setOpaque_(False)
        window.setBackgroundColor_(NSColor.clearColor())
        window.setHasShadow_(False)
        window.setIgnoresMouseEvents_(True)
        window.setLevel_(NSScreenSaverWindowLevel)
        window.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary
            | NSWindowCollectionBehaviorStationary
            | NSWindowCollectionBehaviorIgnoresCycle
        )
        window.setReleasedWhenClosed_(False)
        self.window = window

    """
    Cover the given frame (x, y, width, height in Cocoa global points,
    origin bottom-left) and put the dot in its centre. Stays hidden.
    """
    def place(self, frame):
        self._ensure()
        x, y, w, h = frame
        self.frame = frame
        rect = NSMakeRect(x, y, w, h)
        self.window.setFrame_display_(rect, False)
        self.view = DotView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
        self.window.setContentView_(self.view)

    """
    Show the dot (only when a frame is known).
    """
    def show(self):
        if self.view is None:
            return
        self.window.orderFrontRegardless()
        self.view.display()

    """
    Hide the dot; its position is kept.
    """
    def hide(self):
        if self.window is not None:
            self.window.orderOut_(None)

    """
    Move the dot by fractions of the display width (dx right, dy down on
    the phone), clamped to the slide show frame.
    """
    def move(self, dx, dy):
        if self.view is None:
            return
        _, _, w, h = self.frame
        x, y = self.view.dot
        step = w
        x = min(max(x + dx * step, 0), w)
        y = min(max(y - dy * step, 0), h)
        self.view.dot = (x, y)
        self.view.display()
