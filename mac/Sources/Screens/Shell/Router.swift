// The router: draws the route the shell shows now, through the gate. A route
// the gate refuses is drawn as the page that says why it cannot be shown,
// with the side menu as usual around it.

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
            NeedsNewerPage(why: Self.why(route.name, lines: lines, views: views, built: built))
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
        return (line, parts)
    }

    /// Why the route is not drawn. A route counted as built that no view
    /// line draws, as in a picture, is one this build has no page for.
    static func why(
        _ route: RouteName, lines: RouteLines, views: [ViewLine], built: Set<RouteName>
    ) -> RouteShut {
        let drawn = built.filter { name in views.contains { $0.route == name } }
        return whyShut(route, lines: lines, built: drawn)
    }
}

/// In place of a route this service or this build cannot draw. A view line
/// handed a route it does not draw, which the gate never does, says this
/// build has no page for it.
struct NeedsNewerPage: View {
    var why: RouteShut = .notInThisApp

    var body: some View {
        PlainPage {
            Phrase(ShellWords.shut(why), .lead)
        }
    }
}
