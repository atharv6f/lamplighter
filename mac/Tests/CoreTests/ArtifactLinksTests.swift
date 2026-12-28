// The menu at an artifact's head: its groups in their order, what each entry
// says, and where it leads.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let here = SessionId(rawValue: "here")
private let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
private let noon = Time(text: "2026-12-09T12:00:00Z")!

private func link(
    _ how: ArtifactLinkKind, _ id: String, kind: LinkedKind = .artifact,
    type: ArtifactType? = nil, rows: Int? = nil
) -> ArtifactLink {
    ArtifactLink(
        how: how, thingKind: kind, id: id, title: "About \(id)", artifactType: type, rows: rows,
        at: noon)
}

private func groups(_ links: ArtifactLink...) -> [ArtifactLinkGroup] {
    artifactLinkGroups(
        ArtifactLinksReturns(links: links, atPos: 1), beside: here, now: noon.date, in: utc)
}

@Test func linksAreGroupedByHowAndNoGroupIsEmpty() {
    #expect(artifactLinkGroups(nil, beside: here, now: noon.date, in: utc).isEmpty)
    let found = groups(
        link(.usedIn, "log", type: .page), link(.madeIn, "gym", kind: .chat),
        link(.usedIn, "trip", kind: .chat))
    #expect(found.map(\.heading.text) == ["Made in", "Used in"])
    #expect(found[0].entries.map(\.page) == [.chat(SessionId(rawValue: "gym"))])
    // Another artifact opens beside the same chat.
    #expect(
        found[1].entries.map(\.page) == [
            .artifact(here, ArtifactId(rawValue: "log")), .chat(SessionId(rawValue: "trip")),
        ])
}

@Test func anEntrySaysWhatItIs() {
    let found = groups(
        link(.rowsIn, "a", type: .sheet, rows: 214), link(.rowsIn, "b", type: .sheet, rows: 1),
        link(.rowsIn, "c", type: .page), link(.rowsIn, "d", kind: .chat))
    #expect(
        found[0].entries.map(\.detail.text) == [
            "Sheet, 214 rows", "Sheet, 1 row", "Page", "Chat, today",
        ])
}

@Test func aKindOrAWayThisAppDoesNotKnowIsLeftOut() {
    #expect(groups(link(.madeIn, "x", kind: LinkedKind(rawValue: "star"))).isEmpty)
    #expect(groups(link(ArtifactLinkKind(rawValue: "near"), "x", type: .page)).isEmpty)
}
