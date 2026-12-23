// The home route's line: what it cannot be drawn without, and what its
// screens call that only the parts plugged into it read. A route no area
// has a line for is shut.

import Core
import LinkRecords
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
            "Main calls into coding, which no line of home needs",
            "Main calls into folders, which no line of home needs",
            "Main calls into jobs, which no line of home needs",
        ])
}

@Test func aRouteNoAreaHasALineForNeedsANewerLamplighter() {
    let everything = Set(Calls.all.map(\.capability))
    let everyRoute = Set(RouteName.allCases)
    let lined = Set(areaLines.routes.map(\.route))
    #expect(lined.contains(.home))
    for route in RouteName.allCases where !lined.contains(route) {
        #expect(
            gate(route, lines: areaLines, offered: everything, built: everyRoute) == .needsNewer)
    }
}
