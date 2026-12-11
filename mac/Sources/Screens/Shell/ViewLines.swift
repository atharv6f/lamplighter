// What makes a route drawable in this build: a view line, one for each route
// line, in the file of the area that owns the route. The router finds the
// route's view line here, and a route with none says it needs a newer
// Lamplighter, as a service that lacks the route's capability would.

import Core
import LinkRecords
import SwiftUI

/// What a screen's view is handed: the source that drew it, that source's
/// act runner, and the shell's place in the window. A view has no other way
/// to reach anything, so a press goes to the runner of the source it was
/// drawn from.
struct ScreenContext {
    /// The source the screen is drawn from.
    let source: Source
    /// That source's act runner. The reader has none, so a screen drawn
    /// from it has none either.
    let acts: ActRunner?
    /// Where the shell is in the window.
    let navigation: Navigation
}

/// The view for a route line: given the route with what it shows, the parts
/// the gate plugged in, and the screen's context.
struct ViewLine {
    /// The route it draws.
    let route: RouteName
    /// Draws it.
    let draw: @MainActor (Route, [PartLine], ScreenContext) -> AnyView
}
