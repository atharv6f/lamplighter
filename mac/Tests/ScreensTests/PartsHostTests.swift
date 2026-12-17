// The hosts of other areas' parts: a host draws the parts of its own kind
// that the gate plugged in and this build has a view for, and the side menu
// plugs in its parts whatever route is open, once their capability is listed.

import Core
import SwiftUI
import Testing

@testable import Screens

private let startLine = PartLine(
    into: .home, kind: .homeStart, screens: ["MainMadeUp"], needs: "made_up")
private let composerLine = PartLine(
    into: .home, kind: .homeComposer, screens: ["MainMadeUp"], needs: "made_up")
private let folderRow = PartLine(
    into: .home, kind: .sideFolders, screens: ["MainMadeUp"], needs: "made_up_folders")
private let newFolder = PartLine(
    into: .home, kind: .sideChatsHeading, screens: ["MainMadeUp"], needs: "made_up_folders")

@MainActor private func view(of line: PartLine) -> PartViewLine {
    PartViewLine(line: line) { _ in AnyView(EmptyView()) }
}

@MainActor @Test func aHostDrawsOnlyThePluggedPartsOfItsKind() {
    let views = [view(of: startLine), view(of: composerLine)]
    let plugged = [startLine, composerLine]
    #expect(PartsHost.drawn(.homeStart, plugged: plugged, views: views).map(\.line) == [startLine])
    #expect(PartsHost.drawn(.homeStart, plugged: [composerLine], views: views).isEmpty)
}

@MainActor @Test func aPluggedPartWithNoViewInThisBuildIsLeftOut() {
    #expect(PartsHost.drawn(.homeStart, plugged: [startLine], views: []).isEmpty)
}

@Test func theSideMenuPlugsInItsPartsOnceTheirCapabilityIsListed() {
    let lines = RouteLines(routes: [], parts: [startLine, folderRow, newFolder])
    #expect(
        lines.sideMenuParts(offered: ["made_up", "made_up_folders"]) == [folderRow, newFolder])
    #expect(lines.sideMenuParts(offered: ["made_up"]).isEmpty)
}
