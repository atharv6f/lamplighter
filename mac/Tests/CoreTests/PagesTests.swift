// Lists read a page at a time: the first page at the service's limit, the
// next page from its cursor, the end, half a page after `too_large`, and a
// first page that starts the list again.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let experiments = ExperimentListParams()

private func page(_ id: Int, next: String?, at place: Pos = 1) -> [UInt8] {
    resultLine(
        id, ExperimentListReturns(experiments: [], next: next.map(Cursor.init), atPos: place))
}

private func pageParams(_ cursor: String?, _ limit: Int) -> Json {
    var fields: [String: Json] = ["limit": .int(limit)]
    fields["cursor"] = cursor.map { .string($0) }
    return .object(fields)
}

/// Opens the experiments' list and answers its first page.
@MainActor private func openFirstPage(_ rig: LoaderRig, _ farEnd: PipeFarEnd, next: String?)
    async
{
    async let opened: Void = rig.loader.openList(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    #expect(call["params"] == pageParams(nil, 200))
    await farEnd.write(page(callNumber(call), next: next))
    await opened
}

@MainActor private func held(_ rig: LoaderRig) -> (pages: Int, more: MorePages)? {
    guard case .loaded(let list) = rig.loader.list(Calls.experimentList, experiments) else {
        return nil
    }
    return (list.pages.count, list.more)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListReadsPageByPageToItsEnd() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    #expect(held(rig)?.pages == 1)
    #expect(held(rig)?.more == .ready)
    async let more: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    #expect(call["params"] == pageParams("c1", 200))
    #expect(held(rig)?.more == .loading)
    await farEnd.write(page(callNumber(call), next: nil))
    await more
    #expect(held(rig)?.pages == 2)
    #expect(held(rig)?.more == .end)
    // At the end, scrolling reads nothing.
    await rig.loader.readMore(Calls.experimentList, experiments)
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func tooLargeAsksOnceMoreWithHalfThePage() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.openList(Calls.experimentList, experiments)
    let first = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(first), kind: "too_large", reason: "too_large"))
    let half = await sentCall(farEnd)
    #expect(half["params"] == pageParams(nil, 100))
    await farEnd.write(refusalLine(callNumber(half), kind: "too_large", reason: "too_large"))
    await opened
    guard case .failed(.refused(let error)) = rig.loader.list(Calls.experimentList, experiments)
    else {
        Issue.record("not failed")
        return
    }
    #expect(error.reason == "too_large")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLaterPageThatIsTooLargeIsAskedForWithHalf() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let more: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "too_large", reason: "too_large"))
    let half = await sentCall(farEnd)
    #expect(half["params"] == pageParams("c1", 100))
    await farEnd.write(page(callNumber(half), next: "c2"))
    await more
    #expect(held(rig)?.pages == 2)
    #expect(held(rig)?.more == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLaterPageThatFailsIsAskedForAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let failing: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "unavailable", reason: "made_up"))
    await failing
    guard case .failed(.refused) = held(rig)?.more else {
        Issue.record("more did not fail")
        return
    }
    #expect(held(rig)?.pages == 1)
    async let more: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let again = await sentCall(farEnd)
    #expect(again["params"] == pageParams("c1", 200))
    await farEnd.write(page(callNumber(again), next: nil))
    await more
    #expect(held(rig)?.more == .end)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFirstPageStartsTheListAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let more: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let later = await sentCall(farEnd)
    async let again: Void = rig.loader.tryAgain(Calls.experimentList, experiments)
    let first = await sentCall(farEnd)
    #expect(first["params"] == pageParams(nil, 200))
    #expect(held(rig)?.pages == 1)
    // The new first page ends where the old one did, so only the place it
    // was asked from tells the two lists apart.
    await farEnd.write(page(callNumber(first), next: "c1", at: 5))
    // The page asked for before belongs to the old list, and is dropped.
    await farEnd.write(page(callNumber(later), next: "c2"))
    await again
    await more
    #expect(held(rig)?.pages == 1)
    #expect(held(rig)?.more == .ready)
    async let next: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let fromNewList = await sentCall(farEnd)
    #expect(fromNewList["params"] == pageParams("c1", 200))
    await farEnd.write(page(callNumber(fromNewList), next: nil))
    await next
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListThatFillsTheStoreHoldsItsRecordsThere() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let notices = NoticeListParams()
    async let opened: Void = rig.loader.openList(Calls.noticeList, notices)
    let first = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(first),
            NoticeListReturns(
                notices: [MadeUp.notice("n1")], next: Cursor(rawValue: "c1"), atPos: 3)))
    await opened
    async let more: Void = rig.loader.readMore(Calls.noticeList, notices)
    let second = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(second), NoticeListReturns(notices: [MadeUp.notice("n2")], atPos: 3)))
    await more
    #expect(
        rig.loader.list(Calls.noticeList, notices)
            == .loaded(PagedList(pages: [InTheStore(), InTheStore()], more: .end)))
    #expect(Set(rig.store.notices.keys.map(\.rawValue)) == ["n1", "n2"])
}

@Test func everyReadWithACursorReadsPageByPage() throws {
    let records = try source(of: "LinkRecords/CallRecords.swift")
    let paged = try source(of: "Core/Reads/PagedReads.swift")
    let withCursor = records.matches(
        of: /public struct (\w+Params): [^{]*\{[^}]*?public let cursor: Cursor\?/
    ).map { String($0.1) }
    let withNext = records.matches(
        of: /public struct (\w+Returns): [^{]*\{[^}]*?public let next: Cursor\?/
    ).map { String($0.1) }
    #expect(withCursor.count == 10)
    #expect(
        Set(withCursor)
            == Set(paged.matches(of: /extension (\w+Params): PagedParams/).map { String($0.1) }))
    #expect(
        Set(withNext)
            == Set(paged.matches(of: /extension (\w+Returns): PagedReturns/).map { String($0.1) }))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNextPageOnItsWayIsNotAskedForTwice() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let more: Void = rig.loader.readMore(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    await rig.loader.readMore(Calls.experimentList, experiments)
    #expect(await rig.nextIsOnlyARead(farEnd))
    await farEnd.write(page(callNumber(call), next: nil))
    await more
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListIsReadToItsEndInOneGo() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let whole: Void = rig.loader.readToTheEnd(Calls.experimentList, experiments)
    let second = await sentCall(farEnd)
    #expect(second["params"] == pageParams("c1", 200))
    await farEnd.write(page(callNumber(second), next: "c2"))
    let third = await sentCall(farEnd)
    #expect(third["params"] == pageParams("c2", 200))
    await farEnd.write(page(callNumber(third), next: nil))
    await whole
    #expect(held(rig)?.pages == 3)
    #expect(held(rig)?.more == .end)
}

@MainActor @Test(.timeLimit(.minutes(1))) func readingToTheEndStopsAtAPageThatFails() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openFirstPage(rig, farEnd, next: "c1")
    async let whole: Void = rig.loader.readToTheEnd(Calls.experimentList, experiments)
    let second = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(second), kind: "unavailable", reason: "made_up"))
    await whole
    guard case .failed(.refused) = held(rig)?.more else {
        Issue.record("more did not fail")
        return
    }
}
