"""macOS pieces (CLAUDE.md section 18). Written on Windows, tested with fakes only.

NOTHING HERE HAS RUN ON A MAC. Claude cannot test on macOS. Every real call
(AppKit, launchd, file locks) sits behind a small interface with a fake in the
tests, and is imported only when used, so this package imports on Windows too.
Nothing in this package is used by the app yet; the Windows code does not
depend on it.
"""
