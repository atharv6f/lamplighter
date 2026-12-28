// The page of everything Lamplighter made: where each card says it comes
// from and leads, a job's earlier ones behind its newest, and what is asked
// for as the owner types.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
/// Midday on Wednesday, December 9, 2026.
private let now = Time(text: "2026-12-09T12:00:00Z")!.date

private func made(
    _ id: String, _ type: ArtifactType = .document, day: Int = 9, in session: String? = "gym",
    by job: ArtifactJob? = nil, line: String? = nil
) -> ListedArtifact {
    ListedArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: id), type: type, title: "About \(id)", private: false,
            outside: false, version: 1),
        changedAt: Time(text: "2026-12-0\(day)T08:00:00Z")!,
        session: session.map(SessionId.init(rawValue:)), job: job,
        line: line.map { MarkedText(text: $0, source: .model, unseen: [], cut: false) })
}

private func job(_ id: String, keeps: Bool = false) -> ArtifactJob {
    ArtifactJob(id: JobId(rawValue: id), name: id, keeps: keeps)
}

@MainActor private func state(
    _ pages: [[ListedArtifact]], _ page: AllArtifacts = AllArtifacts(), more: MorePages = .end
) -> AllArtifactsState {
    let held = pages.map {
        ArtifactAllReturns(artifacts: $0, rev: Rev(rawValue: "r"), atPos: 1)
    }
    return allArtifactsState(
        .loaded(PagedList(pages: held, more: more)), page, now: now, zone: utc)
}

@MainActor private func cards(
    _ artifacts: ListedArtifact..., on page: AllArtifacts = AllArtifacts()
) -> [ArtifactCardRow] {
    guard case .cards(let rows, _) = state([artifacts], page) else { return [] }
    return rows
}

@MainActor @Test func aCardSaysWhereItComesFrom() {
    let rows = cards(
        made("a", by: job("log", keeps: true)), made("b"), made("c", day: 8, by: job("news")),
        made("d", day: 6, in: nil), made("e", day: 1))
    #expect(
        rows.map(\.from.text) == [
            "Kept by a job", "Today, from a chat", "Yesterday, from a job", "Sunday",
            "December 1, from a chat",
        ])
}

@MainActor @Test func aCardOpensBesideItsChatOrAloneOnceThatIsDeleted() {
    let rows = cards(made("a"), made("b", in: nil))
    #expect(
        rows.map(\.opens) == [
            .artifact(SessionId(rawValue: "gym"), ArtifactId(rawValue: "a")),
            .artifactAlone(ArtifactId(rawValue: "b")),
        ])
}

@MainActor @Test func aJobsEarlierOnesStandBehindItsNewestUntilTheyAreAskedFor() throws {
    let list = [
        [made("new", by: job("news")), made("mine")],
        // On a later page, and one of another type and another job's between.
        [
            made("old", by: job("news")), made("rows", .sheet, by: job("news")),
            made("other", by: job("log")), made("oldest", by: job("news")),
        ],
    ]
    let page = AllArtifacts()
    func ids() -> [String] {
        guard case .cards(let rows, _) = state(list, page) else { return [] }
        return rows.map(\.id.rawValue)
    }
    #expect(ids() == ["new", "mine", "rows", "other"])
    guard case .cards(let rows, _) = state(list, page) else { return }
    #expect(rows.map(\.earlier?.words.text) == ["2 earlier", nil, nil, nil])
    let made = try #require(rows[0].earlier?.made)
    page.turn(made)
    #expect(ids() == ["new", "old", "oldest", "mine", "rows", "other"])
    guard case .cards(let opened, _) = state(list, page) else { return }
    #expect(opened[0].earlier?.words.text == "Hide earlier")
    page.turn(made)
    #expect(ids() == ["new", "mine", "rows", "other"])
}

@MainActor @Test func whatAJobKeepsIsNeverPutBehindAnother() {
    let kept = job("log", keeps: true)
    #expect(cards(made("a", by: kept), made("b", by: kept)).map(\.earlier) == [nil, nil])
}

@MainActor @Test func aSearchGivesEachOneFoundWithItsWords() {
    let rows = cards(
        made("a", by: job("news"), line: "the boiler"), made("b", by: job("news")),
        on: AllArtifacts(search: "boiler"))
    #expect(rows.map(\.line?.text) == ["the boiler", nil])
    #expect(rows.map(\.earlier) == [nil, nil])
}

@MainActor @Test func anEmptyPageSaysWhy() async {
    #expect(state([[]]) == .nothing("Nothing here yet"))
    #expect(state([[]], AllArtifacts(search: "boiler")) == .nothing("Nothing found"))
    let page = AllArtifacts()
    page.type = .sheet
    await page.ask(after: .zero)
    #expect(state([[]], page) == .nothing("Nothing found"))
}

@MainActor @Test func aListThatCouldNotBeReadSaysSo() {
    let page = AllArtifacts()
    let failure = ReadFailure.notLinked
    #expect(allArtifactsState(.loading, page, now: now, zone: utc) == .reading)
    #expect(allArtifactsState(.failed(failure), page, now: now, zone: utc) == .couldNotRead)
    guard case .cards(let rows, let isCut) = state([[made("a")]], more: .failed(failure)) else {
        Issue.record("no cards")
        return
    }
    #expect(rows.count == 1 && isCut)
}

@MainActor @Test func newWordsWaitForAPauseAndATypeDoesNot() async {
    let page = AllArtifacts()
    page.type = .page
    await page.ask(after: .seconds(3_600))
    #expect(page.read == ArtifactAllParams(type: .page))
    page.search = "  the  Boiler "
    // The owner typed on, so this one is given up.
    let typing = Task { await page.ask(after: .seconds(3_600)) }
    typing.cancel()
    await typing.value
    #expect(page.read.words == nil)
    await page.ask(after: .zero)
    #expect(page.read == ArtifactAllParams(type: .page, words: "the boiler"))
}
