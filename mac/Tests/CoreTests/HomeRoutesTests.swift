// The home route's line: what it cannot be drawn without, and what its
// screens call that only the parts plugged into it read.

import Core
import TestKit
import Testing

@Test func theHomeNeedsTheWatchAndTheSessions() {
    let everyRoute = Set(RouteName.allCases)
    let lines = RouteLines(routes: HomeRoutes.lines, parts: [])
    #expect(
        gate(.home, lines: lines, offered: ["link", "watch", "sessions"], built: everyRoute)
            == .opens(parts: []))
    // A service that lists only the link, as the service's fake does.
    #expect(gate(.home, lines: lines, offered: ["link"], built: everyRoute) == .needsNewer)
    #expect(
        gate(.home, lines: lines, offered: ["link", "watch"], built: everyRoute) == .needsNewer)
    #expect(
        gate(.home, lines: lines, offered: ["link", "sessions"], built: everyRoute) == .needsNewer)
}

@Test func whatTheHomeCallsBeyondItsNeedsIsLeftToItsParts() {
    #expect(
        routeLineProblems(RouteLines(routes: HomeRoutes.lines, parts: [])) == [
            "Main calls into folders, which no line of home needs",
            "Main calls into jobs, which no line of home needs",
        ])
}
