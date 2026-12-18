// The router: a route opens through its view line with the parts the gate
// plugged in, and says why it cannot be shown when the gate refuses it or no
// view line draws it, even where a picture counts it as built.

import Core
import SwiftUI
import Testing

@testable import Screens

private let lines = RouteLines(
    routes: [RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"])],
    parts: [PartLine(into: .jobs, kind: .cardBody, screens: ["JobsMadeUp"], needs: "coding")])

private let jobsView = ViewLine(route: .jobs) { _, _, _ in AnyView(EmptyView()) }

@MainActor @Test func aRouteOpensThroughItsViewLineWithTheListedParts() {
    let drawn = Router.drawing(
        .jobs, lines: lines, views: [jobsView], offered: ["jobs"], built: [.jobs])
    #expect(drawn?.0.route == .jobs)
    #expect(drawn?.1 == [])
    let withPart = Router.drawing(
        .jobs, lines: lines, views: [jobsView], offered: ["jobs", "coding"], built: [.jobs])
    #expect(withPart?.1 == lines.parts)
}

@MainActor @Test func aRouteTheServiceCannotServeIsNotDrawn() {
    #expect(
        Router.drawing(.jobs, lines: lines, views: [jobsView], offered: [], built: [.jobs]) == nil)
}

@MainActor @Test func aRouteWithNoViewLineIsNotDrawnEvenWhenCountedAsBuilt() {
    #expect(
        Router.drawing(
            .jobs, lines: lines, views: [], offered: ["jobs"], built: Set(RouteName.allCases))
            == nil)
}

@MainActor @Test func aShutRouteSaysTheServiceLacksItOnlyWhenThisAppDrawsIt() {
    #expect(Router.why(.jobs, lines: lines, views: [jobsView], built: [.jobs]) == .notOfferedHere)
    #expect(
        Router.why(.jobs, lines: lines, views: [], built: Set(RouteName.allCases)) == .notInThisApp)
}
