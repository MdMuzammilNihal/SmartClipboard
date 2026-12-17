"""Source app on macOS: the frontmost app. NOT TESTED ON A MAC.

macOS has no clipboard owner, so the only hint is which app is in front when
the change is noticed. It is less accurate than on Windows: the app can change
between the copy and the poll (up to about 0.5 seconds). The result is marked
FOREGROUND so the accuracy can be measured later, as on Windows.

The name is the app's bundle identifier in lower case (for example
"com.example.fakemanager"), not its display name: it does not change with the
language and contains no user data. Exclusion-list entries use the same form.
"""

from typing import Protocol

from smartclip.sourceapp import UNKNOWN_SOURCE, SourceApp, SourceMethod, exe_name


class FrontmostApi(Protocol):
    def frontmost_bundle_id(self) -> str | None: ...


class NSWorkspaceFrontmost:
    """The real lookup through pyobjc. Untested: it needs a Mac."""

    def frontmost_bundle_id(self) -> str | None:
        from AppKit import NSWorkspace  # type: ignore[import-not-found]

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        identifier = app.bundleIdentifier() if app is not None else None
        return str(identifier) if identifier else None


def find_source_app(api: FrontmostApi) -> SourceApp:
    """The frontmost app as a SourceApp, or UNKNOWN_SOURCE if there is none."""
    name = exe_name(api.frontmost_bundle_id())
    if name is None:
        return UNKNOWN_SOURCE
    return SourceApp(name, SourceMethod.FOREGROUND)
