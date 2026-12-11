// The router: draws the route the shell shows now, through the gate. A route
// the gate refuses is drawn as the page that says it needs a newer
// Lamplighter, with the side menu as usual around it.

import Core
import Design
import SwiftUI

/// The page of the route shown now.
struct Router: View {
    let context: ScreenContext
    let lines: RouteLines
    let views: [ViewLine]
    /// The routes that count as built. The app passes those of its view
    /// lines; a picture passes every route, so the side menu in a saved
    /// picture does not change on the day another area's views merge.
    let built: Set<RouteName>

    var body: some View {
        let route = context.navigation.current
        let offered = Set(context.source.store.facts?.hello.capabilities ?? [])
        if let (line, parts) = Self.drawing(
            route.name, lines: lines, views: views, offered: offered, built: built)
        {
            line.draw(route, parts, context)
        } else {
            NeedsNewerPage()
        }
    }

    /// The view line that draws the route, with the parts the gate plugged
    /// in, or nil when the gate refuses the route or no view line draws it.
    static func drawing(
        _ route: RouteName, lines: RouteLines, views: [ViewLine], offered: Set<String>,
        built: Set<RouteName>
    ) -> (ViewLine, [PartLine])? {
        guard case .opens(let parts) = gate(route, lines: lines, offered: offered, built: built),
            let line = views.first(where: { $0.route == route })
        else { return nil }
        return (line, parts.filter { _ in false })
    }
}

/// In place of a route this service or this build cannot draw.
struct NeedsNewerPage: View {
    var body: some View {
        PlainPage {
            Phrase(ShellWords.needsNewer, .lead)
        }
    }
}
