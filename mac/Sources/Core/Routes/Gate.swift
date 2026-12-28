// The gate: whether a route opens on this service, and with which parts. A
// capability the service does not list, or a route this build has no view
// for, is a route that says it cannot be shown, and why.

/// What the gate says of a route.
public enum GateAnswer: Sendable, Equatable {
    /// The route opens, with these parts plugged in.
    case opens(parts: [PartLine])
    /// A page that says why it cannot be shown in place of the content,
    /// with the side menu as usual.
    case needsNewer
}

/// Why the gate shuts a route.
public enum RouteShut: Sendable, Equatable {
    /// This app has no page for it: a newer app has.
    case notInThisApp
    /// The service on this Mac does not list a capability the page needs.
    /// A service that does may not exist yet, so the page says only that
    /// this one does not offer it.
    case notOfferedHere
}

/// Why the gate shuts the route. It asks only of a route the gate shuts.
public func whyShut(_ route: RouteName, lines: RouteLines, built: Set<RouteName>) -> RouteShut {
    let named = lines.routes.contains { $0.route == route }
    return built.contains(route) && named ? .notOfferedHere : .notInThisApp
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
/// chat's card or chip stays while one of its panels is open. The bodies of
/// a question's card go wherever a question is asked, which is any page.
public func gate(
    _ route: RouteName, lines: RouteLines, offered: Set<String>, built: Set<RouteName>
) -> GateAnswer {
    let routeLines = lines.routes.filter { $0.route == route }
    guard built.contains(route), !routeLines.isEmpty,
        routeLines.allSatisfy({ $0.needs.isSubset(of: offered) })
    else { return .needsNewer }
    let pages = Set([route, route.drawnOnPageOf].compactMap { $0 })
    let parts = lines.parts.filter {
        (pages.contains($0.into) || $0.kind == .cardBody) && offered.contains($0.needs)
    }
    return .opens(parts: parts)
}

extension RouteName {
    /// The route whose page draws this one, for a panel or a stretch of a
    /// chat that is drawn on the chat's own page. Nil for a page of its own.
    public var drawnOnPageOf: RouteName? {
        switch self {
        case .chatAround, .chatDetails, .runStep, .runChanges, .runDetails, .undoPlan, .artifact:
            .chat
        default: nil
        }
    }
}
