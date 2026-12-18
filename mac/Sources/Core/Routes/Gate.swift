// The gate: whether a route opens on this service, and with which parts. A
// capability the service does not list, or a route this build has no view
// for, is a route that says it needs a newer Lamplighter.

/// What the gate says of a route.
public enum GateAnswer: Sendable, Equatable {
    /// The route opens, with these parts plugged in.
    case opens(parts: [PartLine])
    /// "This needs a newer Lamplighter" in place of the content, with the
    /// side menu as usual.
    case needsNewer
}

/// Opens the route when the service lists every capability of its route
/// lines and this build has a view for it; then each part whose capability
/// is listed is plugged in and the rest are left out. With no route line
/// the route cannot be drawn.
///
/// `built` is the routes this build has a view line for. In a picture every
/// route counts as built, so the side menu does not change on the day
/// another area's views merge.
///
/// A route drawn on another route's page also gets that page's parts: a
/// chat's card or chip stays while one of its panels is open.
public func gate(
    _ route: RouteName, lines: RouteLines, offered: Set<String>, built: Set<RouteName>
) -> GateAnswer {
    let routeLines = lines.routes.filter { $0.route == route }
    guard built.contains(route), !routeLines.isEmpty,
        routeLines.allSatisfy({ $0.needs.isSubset(of: offered) })
    else { return .needsNewer }
    let pages = Set([route, route.drawnOnPageOf].compactMap { $0 })
    let parts = lines.parts.filter { pages.contains($0.into) && offered.contains($0.needs) }
    return .opens(parts: parts)
}

extension RouteName {
    /// The route whose page draws this one, for a panel or a stretch of a
    /// chat that is drawn on the chat's own page. Nil for a page of its own.
    public var drawnOnPageOf: RouteName? {
        switch self {
        case .chatAround, .runStep, .runChanges, .runDetails, .undoPlan: .chat
        default: nil
        }
    }
}
