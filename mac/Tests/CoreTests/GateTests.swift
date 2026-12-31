// The gate and the checks on the lines: needs met and not met, a part left
// out, a route with no view, and each way a set of lines can be wrong.

import Core
import Testing
import TestKit

private let jobsLine = RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"])
private let homeLine = RouteLine(route: .home, screens: ["Main"], needs: ["watch"])
private let foldersPart = PartLine(into: .home, kind: .homeFolders, screens: [], needs: "folders")
private let quietPart = PartLine(into: .home, kind: .homeQuiet, screens: [], needs: "jobs")
private let lines = RouteLines(routes: [jobsLine, homeLine], parts: [foldersPart, quietPart])
private let everyRoute = Set(RouteName.allCases)

@Test func aRouteOpensWhenTheServiceListsEveryNeed() {
    #expect(
        gate(.jobs, lines: lines, offered: ["link", "watch", "jobs"], built: everyRoute)
            == .opens(parts: []))
}

@Test func aRouteWhoseNeedIsNotListedNeedsANewerLamplighter() {
    #expect(
        gate(.jobs, lines: lines, offered: ["link", "watch"], built: everyRoute) == .needsNewer)
    #expect(gate(.home, lines: lines, offered: ["link"], built: everyRoute) == .needsNewer)
}

@Test func aPartWhoseNeedIsNotListedIsLeftOutAndTheRouteOpens() {
    #expect(
        gate(.home, lines: lines, offered: ["link", "watch", "folders"], built: everyRoute)
            == .opens(parts: [foldersPart]))
    #expect(
        gate(.home, lines: lines, offered: ["link", "watch", "folders", "jobs"], built: everyRoute)
            == .opens(parts: [foldersPart, quietPart]))
}

@Test func aPanelOfAChatGetsTheChatsPartsAndItsOwn() {
    let chatLine = RouteLine(route: .chat, screens: ["Chat"], needs: ["watch"])
    let detailsLine = RouteLine(route: .runDetails, screens: ["ChatDetails"], needs: ["watch"])
    let chipPart = PartLine(into: .chat, kind: .chatComposer, screens: [], needs: "modes")
    let detailsPart = PartLine(into: .runDetails, kind: .chatPanel, screens: [], needs: "modes")
    let chatLines = RouteLines(
        routes: [chatLine, detailsLine], parts: [chipPart, detailsPart])
    let offered: Set<String> = ["link", "watch", "modes"]
    #expect(
        gate(.runDetails, lines: chatLines, offered: offered, built: everyRoute)
            == .opens(parts: [chipPart, detailsPart]))
    #expect(
        gate(.chat, lines: chatLines, offered: offered, built: everyRoute)
            == .opens(parts: [chipPart]))
}

@Test func theBodyOfAQuestionsCardGoesOnEveryPage() {
    let jobsLine = RouteLine(route: .jobs, screens: ["Jobs"], needs: ["watch"])
    let bodyPart = PartLine(into: .chat, kind: .cardBody, screens: [], needs: "jobs")
    let chipPart = PartLine(into: .chat, kind: .chatComposer, screens: [], needs: "jobs")
    let all = RouteLines(routes: [jobsLine], parts: [bodyPart, chipPart])
    #expect(
        gate(.jobs, lines: all, offered: ["link", "watch", "jobs"], built: everyRoute)
            == .opens(parts: [bodyPart]))
    #expect(
        gate(.jobs, lines: all, offered: ["link", "watch"], built: everyRoute)
            == .opens(parts: []))
}

@Test func aRouteWithNoViewOrNoLineNeedsANewerLamplighter() {
    let offered: Set<String> = ["link", "watch", "jobs"]
    #expect(gate(.jobs, lines: lines, offered: offered, built: [.home]) == .needsNewer)
    #expect(gate(.notices, lines: lines, offered: offered, built: everyRoute) == .needsNewer)
}

@Test func aShutRouteSaysWhetherThisAppOrTheServiceLacksIt() {
    // The service does not list `jobs`: the page is this app's, and the
    // service on this Mac does not offer it.
    #expect(
        gate(.jobs, lines: lines, offered: ["link", "watch"], built: everyRoute) == .needsNewer)
    #expect(whyShut(.jobs, lines: lines, built: everyRoute) == .notOfferedHere)
    // This build draws no jobs page, or no line names the route.
    #expect(whyShut(.jobs, lines: lines, built: [.home]) == .notInThisApp)
    #expect(whyShut(.notices, lines: lines, built: everyRoute) == .notInThisApp)
}

@Test func linesThatCoverTheirScreensHaveNoProblem() {
    let main = RouteLine(route: .home, screens: ["Main"], needs: ["watch", "sessions"])
    let board = PartLine(into: .home, kind: .homeQuiet, screens: [], needs: "jobs")
    let repos = PartLine(into: .home, kind: .homeComposer, screens: [], needs: "coding")
    #expect(
        routeLineProblems(RouteLines(routes: [main], parts: [foldersPart, board, repos])).isEmpty)
}

@Test func eachWayLinesCanBeWrongIsSaid() {
    let twice = RouteLines(
        routes: [
            RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs", "artifacts"]),
            RouteLine(route: .status, screens: ["Jobs"], needs: ["jobs", "artifacts"]),
        ],
        parts: [])
    #expect(routeLineProblems(twice) == ["Jobs is named by 2 lines"])
    let unknown = RouteLines(
        routes: [
            RouteLine(
                route: .jobs, screens: ["Jobs", "MadeUp"],
                needs: ["jobs", "artifacts", "made_up"])
        ],
        parts: [])
    #expect(
        routeLineProblems(unknown) == ["MadeUp is not a screen", "made_up is not a capability"])
    // "Main" reads the folders and lists the repositories, and no line of the
    // home route needs either.
    let uncovered = RouteLines(
        routes: [RouteLine(route: .home, screens: ["Main"], needs: ["watch", "sessions"])],
        parts: [quietPart])
    #expect(
        routeLineProblems(uncovered) == [
            "Main calls into coding, which no line of home needs",
            "Main calls into folders, which no line of home needs",
        ])
}

@Test func aScreenNamedByAPartIsCoveredByItsRoutesLines() {
    let chat = RouteLine(route: .chat, screens: ["Chat"], needs: ["sessions", "chat_model"])
    let code = PartLine(into: .chat, kind: .cardBody, screens: ["ChatCode"], needs: "coding")
    #expect(routeLineProblems(RouteLines(routes: [chat], parts: [code])).isEmpty)
    let bare = PartLine(into: .chat, kind: .cardBody, screens: ["ChatCode"], needs: "made_up")
    #expect(
        routeLineProblems(RouteLines(routes: [chat], parts: [bare])) == [
            "ChatCode calls into coding, which no line of chat needs",
            "made_up is not a capability",
        ])
}

@Test func onlyTheSideMenusKindsOfPartGoInTheSideMenu() {
    #expect(
        PartKind.allCases.filter(\.isInTheSideMenu) == [
            .sideChats, .sideFolders, .sideChatsHeading,
        ])
}
