// Where the parts of a job's page stand: as every page starts, as the owner moves
// them by a press or a drag, what a part may not do, and which parts are drawn.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

#if canImport(CoreGraphics)
    import CoreGraphics
#endif

private let start = jobPageLayout(nil, waitsForYou: false, shown: nil)
private let every = Set(JobPart.known)

/// The sides of a layout, each as the names of its parts.
private func sides(_ layout: JobLayout) -> [[String]] {
    [layout.top, layout.left, layout.right, layout.off].map { $0.map(\.rawValue) }
}

@Test func aPageStartsWithWhatNeedsYouFirst() {
    #expect(
        sides(start) == [
            ["headline"], ["needs_you", "page", "result"],
            ["done_lately", "coming_up", "what_it_may_do"], [],
        ])
    #expect(
        sides(jobPageLayout(nil, waitsForYou: true, shown: nil)) == [
            ["headline"], ["needs_you", "done_lately", "what_it_may_do"],
            ["page", "result", "coming_up"], [],
        ])
    // The owner's own stays as it is, whatever waits.
    let own = start.takingOff(.comingUp)
    #expect(jobPageLayout(own, waitsForYou: true, shown: nil) == own)
}

@Test func aJobThatHasNotRunYetLeavesNoHalfOfItsPageEmpty() {
    let notRun: Set<JobPart> = [.headline, .comingUp, .whatItMayDo]
    let page = jobPageLayout(nil, waitsForYou: false, shown: notRun)
    #expect(page.left.filter(notRun.contains) == [.comingUp])
    #expect(page.right.filter(notRun.contains) == [.whatItMayDo])
    // One that is paused has nothing coming up.
    let paused = jobPageLayout(nil, waitsForYou: false, shown: [.headline, .whatItMayDo])
    #expect(paused.left.last == .whatItMayDo)
    // With a result it is every job's page again, and while that is read too.
    #expect(jobPageLayout(nil, waitsForYou: false, shown: notRun.union([.result])) == start)
    let own = start.moving(.comingUp, to: JobPartPlace(.top, before: nil))
    #expect(jobPageLayout(own, waitsForYou: false, shown: notRun) == own)
}

@Test func aPartMovesBeforeAnotherAndKeepsEveryOther() {
    let moved = start.moving(.comingUp, to: JobPartPlace(.left, before: .page))
    #expect(
        sides(moved) == [
            ["headline"], ["needs_you", "coming_up", "page", "result"],
            ["done_lately", "what_it_may_do"], [],
        ])
    #expect(start.moving(.comingUp, to: JobPartPlace(.right, before: .comingUp)) == start)
    // A part this app doesn't know keeps its place.
    let later = JobPart(rawValue: "made_up_part")
    let withLater = JobLayout(
        top: [.headline], left: [later, .page], right: [.result], off: [], names: [])
    #expect(withLater.moving(.result, to: JobPartPlace(.left, before: nil)).left.first == later)
}

@Test func aPartTakenOffComesBackLastOnTheRight() {
    let off = start.takingOff(.doneLately)
    #expect(off.off == [.doneLately] && off.side(of: .doneLately) == nil)
    let back = off.puttingBack(.doneLately)
    #expect(back.right == [.comingUp, .whatItMayDo, .doneLately] && back.off.isEmpty)
}

@Test func aHeadingTakesTheOwnersNameAndAnEmptyOneGivesItsFirstBack() {
    let named = start.naming(.comingUp, "  What's next ")
    #expect(named.givenName(of: .comingUp) == "What's next")
    #expect(jobsLineText(named.name(of: .comingUp)) == "What's next")
    // The same name again changes nothing, in whatever order the two were given.
    let both = named.naming(.doneLately, "Past news")
    #expect(both.naming(.comingUp, "What's next") == both)
    let again = named.naming(.comingUp, " ")
    #expect(again.names.isEmpty && jobsLineText(again.name(of: .comingUp)) == "Coming up")
    // The field opens with the name there is, and left so it gives none.
    #expect(named.nameToChange(of: .comingUp) == "What's next")
    #expect(start.nameToChange(of: .comingUp) == "Coming up")
    #expect(start.naming(.comingUp, "Coming up") == start)
    let long = start.naming(.comingUp, String(repeating: "a", count: 90))
    #expect(long.givenName(of: .comingUp)?.count == mostPartNameCharacters)
}

@Test func theMenuMovesAPartAmongThoseThatAreDrawn() {
    // "needs_you" says nothing now, so the page's part is the first of its side.
    let shown = every.subtracting([.needsYou])
    func moved(_ part: JobPart, _ words: AppWords) -> [[String]]? {
        jobPartMenu(part, in: start, shown: shown).moves.first { $0.words == words }
            .map { sides(start.moving(part, to: $0.to)) }
    }
    #expect(moved(.result, "Move up")?[1] == ["needs_you", "result", "page"])
    #expect(moved(.page, "Move down")?[1] == ["needs_you", "result", "page"])
    #expect(moved(.page, "Move up")?[0] == ["headline", "page"])
    #expect(moved(.headline, "Move down")?[1] == ["needs_you", "headline", "page", "result"])
    #expect(
        moved(.comingUp, "Move to the left")?[1] == ["needs_you", "page", "result", "coming_up"])
    #expect(moved(.result, "Move to the right")?[2].last == "result")
    #expect(moved(.whatItMayDo, "Move down") == nil && moved(.headline, "Move up") == nil)
}

@Test func whereTheJobStandsAndWhatNeedsYouCantLeaveThePage() {
    func menu(_ part: JobPart) -> JobPartMenu { jobPartMenu(part, in: start, shown: every) }
    #expect(!menu(.headline).mayGo && !menu(.needsYou).mayGo)
    #expect(
        [JobPart.page, .result, .doneLately, .comingUp, .whatItMayDo].allSatisfy {
            menu($0).mayGo
        })
    #expect(Set(every.filter { menu($0).mayBeNamed }) == [.doneLately, .comingUp])
}

/// A page drawn with its left column from 0 to 300 and its right from 340 to 640,
/// both from 100 down, each part 100 tall.
private var frames: JobPageFrames {
    var frames = JobPageFrames()
    frames.columns = [
        .left: CGRect(x: 0, y: 100, width: 300, height: 200),
        .right: CGRect(x: 340, y: 100, width: 300, height: 300),
    ]
    frames.parts = [.headline: CGRect(x: 0, y: 0, width: 640, height: 80)]
    for (at, part) in [JobPart.page, .result].enumerated() {
        frames.parts[part] = CGRect(x: 0, y: 100 + 100 * at, width: 300, height: 100)
    }
    for (at, part) in [JobPart.doneLately, .comingUp, .whatItMayDo].enumerated() {
        frames.parts[part] = CGRect(x: 340, y: 100 + 100 * at, width: 300, height: 100)
    }
    return frames
}

@Test(
    arguments: [
        // Over the middle of a part it goes before it, and under it after.
        (400, 120, JobPartPlace(.right, before: .doneLately)),
        (400, 180, JobPartPlace(.right, before: .whatItMayDo)),
        (400, 900, JobPartPlace(.right, before: nil)),
        (20, 120, JobPartPlace(.left, before: .page)),
        (20, 290, JobPartPlace(.left, before: nil)),
        (400, 20, JobPartPlace(.top, before: .headline)),
        (400, 90, JobPartPlace(.top, before: nil)),
    ])
func aDraggedPartLandsUnderThePointer(_ x: Int, _ y: Int, _ place: JobPartPlace) {
    #expect(
        jobPartPlace(of: .comingUp, at: CGPoint(x: x, y: y), in: start, frames: frames) == place)
}

@Test func inANarrowWindowTheColumnUnderThePointerTakesThePart() {
    var narrow = frames
    narrow.columns[.right] = CGRect(x: 0, y: 320, width: 300, height: 300)
    narrow.parts[.doneLately] = CGRect(x: 0, y: 320, width: 300, height: 100)
    let at = { (y: Int) in
        jobPartPlace(of: .comingUp, at: CGPoint(x: 20, y: y), in: start, frames: narrow)
    }
    #expect(at(310) == JobPartPlace(.left, before: nil))
    #expect(at(330) == JobPartPlace(.right, before: .doneLately))
    #expect(jobPartPlace(of: .page, at: .zero, in: start, frames: JobPageFrames()) == nil)
}

private func facts(_ fields: [String: Json] = [:], kept: ListedArtifact? = nil) -> JobFacts {
    jobFacts(
        JobGetReturns(job: JobsMadeUp.job("post", fields), upcoming: [], kept: kept, atPos: 1),
        stands: .notRunYet, accounts: [], sessions: [:], now: Date(timeIntervalSince1970: 0),
        zone: DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC"))
}

@Test func aPartThatSaysNothingIsNotDrawn() {
    let nothingYet = jobPartsShown(
        facts(["next_due": .null]), results: .loaded([], quietSince: nil, more: .end),
        needsYou: nil)
    #expect(nothingYet == [.headline, .whatItMayDo])
    let entry = JobsMadeUp.attention("a", kind: "question", job: "post")
    let more = jobPartsShown(
        facts(["keeps": .string("a-00000000000a")]),
        results: .loaded([], quietSince: "Looked once", more: .end), needsYou: .putOff(entry))
    #expect(more == [.headline, .needsYou, .page, .doneLately, .comingUp, .whatItMayDo])
    let failed = jobPartsShown(facts(), results: .failed(.noAnswer), needsYou: nil)
    #expect(failed.contains(.result) && !failed.contains(.doneLately))
}
