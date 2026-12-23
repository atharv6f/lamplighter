// The Mac's icons against their port's checks, with Finder as the app that
// every Mac has.

import MacAdapters
import PortChecks
import Testing

@MainActor @Test func theWorkspacesIconsPassTheAppIconsChecks() throws {
    try checkAppIcons(
        WorkspaceIcons(), installed: "com.apple.finder", missing: "made-up.not-an-app")
}
