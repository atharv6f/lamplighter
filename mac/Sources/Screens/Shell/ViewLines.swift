// What makes a route drawable in this build: a view line, one for each route
// line, in the file of the area that owns the route. The router finds the
// route's view line here, and a route with none says it needs a newer
// Lamplighter, as a service that lacks the route's capability would.

import Core
import LinkRecords
import SwiftUI

/// What a screen's view is handed: the source that drew it, that source's
/// act runner, the shell's place in the window, the main source's state, the
/// zone times are drawn in, the time now on the app's clock, the Mac's zone
/// and the app's services. A view has no other way to reach anything, so a
/// press goes to the runner of the source it was drawn from, and a step runs
/// as that source.
@dynamicMemberLookup struct ScreenContext {
    /// The source the screen is drawn from.
    let source: Source
    /// That source's act runner. The reader has none, so a screen drawn
    /// from it has none either.
    let acts: ActRunner?
    /// Where the shell is in the window.
    let navigation: Navigation
    /// The main source's state, which says what may be sent.
    let state: WatcherState
    /// The lamp the window draws.
    let lamp: Lamp
    /// The zone every time on the page is drawn in.
    let zone: DrawingZone
    /// The time now, on the app's clock.
    let now: @MainActor () -> Date
    /// The views of every part this build draws, for a page's hosts.
    let partViews: [PartViewLine]
    /// What only the views hold, by names each led by its area's. A picture
    /// takes it from its fixture; in the apps it is empty.
    let local: [String: Json]
    /// Whether the gate opens a route: a control that leads to a route it
    /// would refuse is not drawn.
    let opens: (Route) -> Bool
    /// The Mac's time zone now, by its name.
    let macZone: @MainActor () -> String
    /// The app's services. A screen reads each as its own, as in
    /// `context.steps` or `context.seen`.
    let services: ShellServices

    /// One of the app's services.
    @MainActor subscript<Service>(dynamicMember path: KeyPath<ShellServices, Service>) -> Service {
        services[keyPath: path]
    }
}

/// The view for a route line: given the route with what it shows, the parts
/// the gate plugged in, and the screen's context.
struct ViewLine {
    /// The route it draws.
    let route: RouteName
    /// Draws it.
    let draw: @MainActor (Route, [PartLine], ScreenContext) -> AnyView
}
