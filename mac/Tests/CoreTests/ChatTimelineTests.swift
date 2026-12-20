// The reads of an open chat's timeline: its newest page read once when the
// chat opens, not read again while the store holds it, read again on
// asking, and older pages read before the oldest item held.

import Core
import Foundation
import Observation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")

/// The params of a read the client sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// Opens the chat on the rig, answering its newest page's read with these
/// items.
@MainActor private func openChat(
    _ timeline: ChatTimeline, _ farEnd: PipeFarEnd, items: [Item], earlier: String? = nil
) async -> [String: Json] {
    async let opened: Void = timeline.open()
    let read = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(read), MadeUp.timelinePage(items, earlier: earlier, at: 10)))
    await opened
    return read
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatOpensByReadingItsNewestPageOnce() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    let read = await openChat(timeline, farEnd, items: [MadeUp.messageItem("m1", second: 1)])
    #expect(read["method"] == .string("session.timeline"))
    #expect(params(read)["session"] == .string("s1"))
    #expect(params(read)["before"] == nil)
    #expect(timeline.newest == .loaded(InTheStore()))
    #expect(rig.store.timelines[chat]?.items.count == 1)
    // Opened again while the store holds it, it reads nothing: the stream
    // keeps it current.
    timeline.close()
    let again = ChatTimeline(session: chat, loader: rig.loader)
    await again.open()
    #expect(again.newest == .loaded(InTheStore()))
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func readingAgainAsksForTheNewestPageAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    _ = await openChat(timeline, farEnd, items: [MadeUp.messageItem("m1", second: 1)])
    async let readAgain: Void = timeline.readAgain()
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("session.timeline"))
    await farEnd.write(
        resultLine(
            callNumber(read),
            MadeUp.timelinePage(
                [MadeUp.messageItem("m1", second: 1), MadeUp.messageItem("m2", second: 2)],
                at: 11)))
    await readAgain
    #expect(rig.store.timelines[chat]?.items.count == 2)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOlderPageIsReadBeforeTheOldestItemHeld() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    _ = await openChat(
        timeline, farEnd, items: [MadeUp.messageItem("m5", second: 5)], earlier: "page-two")
    async let older: Void = timeline.readOlder()
    let read = await sentCall(farEnd)
    #expect(timeline.older == .reading)
    #expect(params(read)["before"] == .string("page-two"))
    await farEnd.write(
        resultLine(
            callNumber(read), MadeUp.timelinePage([MadeUp.messageItem("m1", second: 1)], at: 12)))
    await older
    #expect(timeline.older == OlderPage.none)
    #expect(rig.store.timelines[chat]?.items.count == 2)
    #expect(rig.store.timelines[chat]?.earlier == nil)
    // With nothing older, nothing is read.
    await timeline.readOlder()
    #expect(await rig.nextIsOnlyARead(farEnd))
}

/// What the read of an older page was when its page went into the store.
@MainActor private final class OlderWhenHeld {
    var older: OlderPage?
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOlderPageIsNeverHeldWhileItsReadStillShows()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    _ = await openChat(
        timeline, farEnd, items: [MadeUp.messageItem("m5", second: 5)], earlier: "page-two")
    async let older: Void = timeline.readOlder()
    let read = await sentCall(farEnd)
    // The look is queued on the main actor in the very step the page goes
    // into the store, so it runs before the waiting read resumes: what it
    // sees is what a screen drawn then would see.
    let held = OlderWhenHeld()
    withObservationTracking {
        _ = rig.store.timelines[chat]
    } onChange: {
        Task { @MainActor in held.older = timeline.older }
    }
    await farEnd.write(
        resultLine(
            callNumber(read), MadeUp.timelinePage([MadeUp.messageItem("m1", second: 1)], at: 12)))
    await older
    #expect(rig.store.timelines[chat]?.items.count == 2)
    #expect(held.older == OlderPage.none)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOlderPageThatFailsSaysSo() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    _ = await openChat(
        timeline, farEnd, items: [MadeUp.messageItem("m5", second: 5)], earlier: "page-two")
    async let older: Void = timeline.readOlder()
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "bad_cursor"))
    await older
    guard case .failed = timeline.older else {
        Issue.record("the older page did not fail")
        return
    }
}
