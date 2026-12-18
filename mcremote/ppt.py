"""
PowerPoint control through AppleScript executed in-process with NSAppleScript.

Every call runs on the macOS main thread, handed over from the asyncio
thread: when the server is started from iTerm, NSAppleScript on any other
thread never gets a reply and times out, while the main thread answers in
~15 ms. Scripts are compiled once and
cached by source text;
only integers and escaped strings taken from PowerPoint itself are ever put
into a script, never raw input from the phone.

Lessons from the pilots that shape this module:
- loop over AppleScript objects by number, never "repeat with x in ...";
- "document window 1" is the frontmost window, so the selected slide of a
  presentation is read from the window whose presentation matches it;
- "show with presenter" must be on, otherwise PowerPoint mirrors displays;
- "go to next slide" loses a press after the last animation and "go to
  slide" fails in a show, so navigation uses arrow key presses.
"""

from AppKit import NSRunningApplication, NSScreen
from Foundation import NSAppleScript

from .mainthread import on_main

BUNDLE_ID = "com.microsoft.Powerpoint"
RS = "\x1e"
US = "\x1f"
KEY_RIGHT = 124
KEY_LEFT = 123
MAX_STEPS = 400

HELPERS = '''
on selectedSlide(p)
    tell application "Microsoft PowerPoint"
        set target to full name of p
        set m to count of document windows
        repeat with j from 1 to m
            try
                set w to document window j
                if full name of presentation of w is target then
                    return slide index of slide of view of w
                end if
            end try
        end repeat
    end tell
    return 1
end selectedSlide

on findPresentation(fullName)
    tell application "Microsoft PowerPoint"
        set n to count of presentations
        repeat with i from 1 to n
            if full name of presentation i is fullName then return presentation i
        end repeat
    end tell
    error "presentation not open"
end findPresentation

on notesOf(p, k)
    tell application "Microsoft PowerPoint"
        try
            return content of text range of text frame of place holder 2 of notes page of slide k of p
        end try
    end tell
    return ""
end notesOf

on raiseShow()
    tell application "System Events" to tell process "Microsoft PowerPoint"
        set frontmost to true
        try
            perform action "AXRaise" of (first window whose name starts with "PowerPoint Slide Show")
        end try
    end tell
end raiseShow
'''

SCRIPT_LIST = '''
set RS to ASCII character 30
set US to ASCII character 31
set acc to ""
tell application "Microsoft PowerPoint"
    set n to count of presentations
    repeat with i from 1 to n
        set p to presentation i
        set acc to acc & (full name of p) & US & (name of p) & US & (count of slides of p) & US & my selectedSlide(p) & RS
    end repeat
end tell
return acc
''' + HELPERS

SCRIPT_STATE = '''
set US to ASCII character 31
tell application "Microsoft PowerPoint"
    if (count of slide show windows) is 0 then return "0"
    set w to slide show window 1
    set p to presentation of w
    set k to slide index of slide of slide show view of w
    set total to count of slides of p
    set nextNotes to ""
    if k < total then set nextNotes to my notesOf(p, k + 1)
    set scr to "running"
    try
        set showState to slide state of slide show view of w
        if showState is slide show state black screen then set scr to "black"
        if showState is slide show state white screen then set scr to "white"
    end try
    return "1" & US & (name of p) & US & k & US & total & US & my notesOf(p, k) & US & nextNotes & US & scr
end tell
''' + HELPERS

SCRIPT_START = '''
tell application "Microsoft PowerPoint"
    set p to my findPresentation("{full_name}")
    set k to 1
    if {from_selected} then set k to my selectedSlide(p)
    set sss to slide show settings of p
    set range type of sss to slide show range show all
    set show with presenter of sss to true
    run slide show sss
    set s0 to 0
    repeat 30 times
        try
            if (count of slide show windows) > 0 then
                set s0 to slide index of slide of slide show view of slide show window 1
                exit repeat
            end if
        end try
        delay 0.1
    end repeat
    if k is 1 then return 1
    my raiseShow()
    set presses to 0
    set s1 to s0
    repeat while s1 < k and presses < {max_steps}
        tell application "System Events" to key code {key_right}
        set presses to presses + 1
        delay 0.05
        set s1 to slide index of slide of slide show view of slide show window 1
    end repeat
    return s1
end tell
''' + HELPERS

SCRIPT_SHOW_FRAME = '''
set US to ASCII character 31
tell application "System Events" to tell process "Microsoft PowerPoint"
    set w to first window whose name starts with "PowerPoint Slide Show"
    set {x, y} to position of w
    set {ww, hh} to size of w
    return (x as text) & US & (y as text) & US & (ww as text) & US & (hh as text)
end tell
'''

SCRIPT_GOTO = '''
tell application "Microsoft PowerPoint"
    if (count of slide show windows) is 0 then return "noshow"
    set k to {target}
    set s1 to slide index of slide of slide show view of slide show window 1
end tell
if s1 is k then return s1
my raiseShow()
set presses to 0
if s1 > k then
    set floor to k - 1
    if floor < 1 then set floor to 1
    repeat while s1 > floor and presses < {max_steps}
        tell application "System Events" to key code {key_left}
        set presses to presses + 1
        delay 0.05
        tell application "Microsoft PowerPoint" to set s1 to slide index of slide of slide show view of slide show window 1
    end repeat
end if
repeat while s1 < k and presses < {max_steps}
    tell application "System Events" to key code {key_right}
    set presses to presses + 1
    delay 0.05
    tell application "Microsoft PowerPoint" to set s1 to slide index of slide of slide show view of slide show window 1
end repeat
return s1
''' + HELPERS

SCRIPT_SCREEN = '''
tell application "Microsoft PowerPoint"
    if (count of slide show windows) is 0 then return "noshow"
    set slide state of slide show view of slide show window 1 to {state}
end tell
return "ok"
'''

SCREEN_STATES = {
    "running": "slide show state running",
    "black": "slide show state black screen",
    "white": "slide show state white screen",
}

SCRIPT_STEP = '''
tell application "Microsoft PowerPoint"
    if (count of slide show windows) is 0 then return "noshow"
end tell
my raiseShow()
tell application "System Events" to key code {key}
return "ok"
''' + HELPERS

SCRIPT_END = '''
tell application "Microsoft PowerPoint"
    if (count of slide show windows) is 0 then return "noshow"
    try
        exit slide show slide show view of slide show window 1
        return "ok"
    end try
end tell
my raiseShow()
tell application "System Events" to key code 53
return "ok"
''' + HELPERS


"""
Raised when an AppleScript call fails.
"""
class PowerPointError(Exception):
    pass


"""
Escape a Python string so it can be placed inside an AppleScript string
literal.
"""
def _quote(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


"""
Turn PowerPoint paragraph breaks into newlines.
"""
def _clean(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0b", "\n").strip()


"""
Runs AppleScript on the main thread and caches compiled scripts.
"""
class PowerPoint:

    """
    Start with an empty script cache.
    """
    def __init__(self):
        self._cache = {}

    """
    Compile (once) and run a script; return its text.
    """
    def _run_sync(self, source):
        script = self._cache.get(source)
        if script is None:
            script = NSAppleScript.alloc().initWithSource_(source)
            ok, err = script.compileAndReturnError_(None)
            if not ok:
                raise PowerPointError(str(err))
            if len(self._cache) < 64:
                self._cache[source] = script
        result, err = script.executeAndReturnError_(None)
        if err:
            raise PowerPointError(str(err.get("NSAppleScriptErrorMessage", err)))
        return result.stringValue() or ""

    """
    Run a script on the main thread and await its text.
    """
    async def _run(self, source):
        return await on_main(self._run_sync, source)

    """
    Frame of the slide show window as (x, y, width, height) in Cocoa global
    points (origin bottom-left of the main display), or None when there is
    no show window. Takes ~0.7 s, so it is read once per show.
    """
    async def show_frame(self):
        try:
            raw = await self._run(SCRIPT_SHOW_FRAME)
        except PowerPointError:
            return None
        x, y, w, h = (float(v.replace(",", ".")) for v in raw.split(US))
        main_h = await on_main(lambda: NSScreen.screens()[0].frame().size.height)
        return (x, main_h - (y + h), w, h)

    """
    True when PowerPoint is running. Checked before every poll so that
    polling never launches PowerPoint by itself.
    """
    def is_running(self):
        return len(NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE_ID)) > 0

    """
    List open presentations as dicts with full_name, name, slides, selected.
    """
    async def presentations(self):
        raw = await self._run(SCRIPT_LIST)
        items = []
        for rec in raw.split(RS):
            if not rec:
                continue
            full_name, name, slides, selected = rec.split(US)
            items.append({
                "full_name": full_name,
                "name": name,
                "slides": int(slides),
                "selected": int(selected),
            })
        return items

    """
    Read the slide show state: None when no show is running, otherwise a
    dict with name, slide, total, notes and next_notes.
    """
    async def state(self):
        raw = await self._run(SCRIPT_STATE)
        if raw == "0":
            return None
        _, name, slide, total, notes, next_notes, screen = raw.split(US)
        return {
            "screen": screen,
            "name": name,
            "slide": int(slide),
            "total": int(total),
            "notes": _clean(notes),
            "next_notes": _clean(next_notes),
        }

    """
    Start the slide show of the presentation with this full name, from the
    first slide or from the slide selected in its editor window.
    """
    async def start(self, full_name, from_selected):
        source = SCRIPT_START.format(
            full_name=_quote(full_name),
            from_selected="true" if from_selected else "false",
            max_steps=MAX_STEPS,
            key_right=KEY_RIGHT,
        )
        return await self._run(source)

    """
    Go to slide k in the running show with arrow key presses, landing on
    the start of the slide: forward with right arrows; backward with left
    arrows to the slide before k, then one right arrow. ("go to slide"
    does not work in a show.)
    """
    async def goto(self, k):
        source = SCRIPT_GOTO.format(target=int(k), max_steps=MAX_STEPS, key_left=KEY_LEFT, key_right=KEY_RIGHT)
        return await self._run(source)

    """
    Set the show screen to "running", "black" or "white" without a key
    press. Returns False when no show is running.
    """
    async def set_screen(self, mode):
        state = SCREEN_STATES.get(mode)
        if state is None:
            raise PowerPointError("unknown screen mode")
        return await self._run(SCRIPT_SCREEN.format(state=state)) == "ok"

    """
    Press the right (forward=True) or left arrow in the running show.
    Returns False when no show is running.
    """
    async def step(self, forward):
        source = SCRIPT_STEP.format(key=KEY_RIGHT if forward else KEY_LEFT)
        return await self._run(source) == "ok"

    """
    End the running show: ask PowerPoint to exit it, and press Esc on the
    show window if that fails. Returns False when no show is running.
    """
    async def end_show(self):
        return await self._run(SCRIPT_END) == "ok"
