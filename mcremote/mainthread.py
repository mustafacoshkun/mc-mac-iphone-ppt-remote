"""
Run work on the macOS main thread from the asyncio server thread.

The main thread runs the Cocoa run loop: AppleScript only gets replies
there (see ppt.py) and the pointer overlay window must be driven from
there. The asyncio server runs on a background thread and hands work to
the main thread through these helpers.
"""

import asyncio
import concurrent.futures

from PyObjCTools import AppHelper


"""
Schedule fn(*args) on the main thread and return a concurrent future
with its result or exception.
"""
def submit(fn, *args):
    future = concurrent.futures.Future()

    """
    Executed on the main thread: run fn and settle the future.
    """
    def call():
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(fn(*args))
        except BaseException as err:
            future.set_exception(err)

    AppHelper.callAfter(call)
    return future


"""
Await fn(*args) executed on the main thread.
"""
async def on_main(fn, *args):
    return await asyncio.wrap_future(submit(fn, *args))


"""
Fire-and-forget fn(*args) on the main thread.
"""
def post(fn, *args):
    AppHelper.callAfter(fn, *args)
