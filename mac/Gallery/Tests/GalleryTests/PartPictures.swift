// A picture of the hosts of other areas' parts, each with a made-up part:
// on the home page, a start under the composer, a control in it and a line
// under the greeting; in the side menu, a row above the chats. No area plugs
// a real part in yet, so the parts and their views are this file's own.

import Core
import Design
import SwiftUI
import Testing

@testable import Screens

/// The made-up part lines, on a capability the main page's service lists.
private let madeUpParts = [
    PartLine(into: .home, kind: .homeQuiet, screens: [], needs: "sessions"),
    PartLine(into: .home, kind: .homeComposer, screens: [], needs: "sessions"),
    PartLine(into: .home, kind: .homeStart, screens: [], needs: "sessions"),
    PartLine(into: .home, kind: .sideFolders, screens: [], needs: "folders"),
]

/// A view for each made-up part, from the design's blocks.
@MainActor private let madeUpViews = [
    PartViewLine(line: madeUpParts[0]) { _ in
        AnyView(QuietLine(open: {}) { Text(verbatim: "A made-up line") })
    },
    PartViewLine(line: madeUpParts[1]) { _ in
        AnyView(TextLink("A made-up control") {})
    },
    PartViewLine(line: madeUpParts[2]) { _ in
        AnyView(Button("A made-up start") {}.buttonStyle(CanvasButtonStyle(.line)))
    },
    PartViewLine(line: madeUpParts[3]) { _ in
        AnyView(SideItem("A made-up folder", icon: .folder, isHere: false) {})
    },
]

@MainActor @Test func theHomePageAndTheSideMenuWithAMadeUpPartInEachHost() throws {
    let lines = RouteLines(
        routes: ShellLines.routes.routes, parts: ShellLines.routes.parts + madeUpParts)
    let window = ShellWindow(
        picturing: try mainFrame(after: [.home]), lines: lines, views: ShellLines.views,
        partViews: madeUpViews)
    expectPicture(
        of: window.frame(height: 900), width: 1440, named: "Home, with made-up parts",
        in: "frames")
}
