// A chat that a page beside it draws from, as a job's page does: the page and
// the chat share one read and one copy in the store, in whichever order they
// open.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")

/// Holds the chat on the rig as a job's page does, answering its read.
@MainActor private func openBeside(_ rig: LoaderRig, _ farEnd: PipeFarEnd) async -> Task<
    Void, Never
> {
    let page = Task { @MainActor in await rig.loader.holdChatUntilCancelled(chat) }
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("session.timeline"))
    #expect(rig.loader.chatSoFar(chat) == .loading)
    await farEnd.write(
        resultLine(
            callNumber(read),
            MadeUp.timelinePage(
                [MadeUp.messageItem("m1", second: 1)],
                runs: [MadeUp.run("r2", session: "s1"), MadeUp.run("other", session: "s2")],
                at: 10)))
    while rig.store.timelines[chat]?.loaded != true && !Task.isCancelled { await Task.yield() }
    return page
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatOpenedFromAPageThatDrawsItIsThereAtOnce()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let page = await openBeside(rig, farEnd)
    let timeline = ChatTimeline(session: chat, loader: rig.loader)
    let opened = Task { @MainActor in await timeline.open() }
    // The chat draws from the store, and waits for no other answer.
    #expect(rig.store.timelines[chat]?.items.count == 1)
    #expect(timeline.newest == .loaded(InTheStore()))
    page.cancel()
    await page.value
    #expect(timeline.newest == .loaded(InTheStore()))
    opened.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPageDrawsAChatThatWasOpenBeforeAndReadsNothing()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let before = await openBeside(rig, farEnd)
    before.cancel()
    await before.value
    let page = Task { @MainActor in await rig.loader.holdChatUntilCancelled(chat) }
    guard case .loaded(let held) = rig.loader.chatSoFar(chat) else {
        Issue.record("the chat is not drawn: \(rig.loader.chatSoFar(chat))")
        return
    }
    #expect(held.items.count == 1)
    // Only this chat's runs.
    #expect(held.runs.map(\.id.rawValue) == ["r2"])
    #expect(await rig.nextIsOnlyARead(farEnd))
    page.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPageFollowsTheChatAsItIsWritten() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let page = await openBeside(rig, farEnd)
    rig.store.applyChanges(
        WatchChangesParams(
            pos: 11, at: Time(Date(timeIntervalSince1970: 0)),
            changes: [
                .item(ItemChange(session: chat, item: MadeUp.messageItem("m2", second: 2)))
            ]))
    #expect(rig.loader.chatSoFar(chat).items == ["m1", "m2"])
    page.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatThatCouldNotBeReadSaysSoAndIsReadAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let page = Task { @MainActor in await rig.loader.holdChatUntilCancelled(chat) }
    await farEnd.write(
        refusalLine(callNumber(await sentCall(farEnd)), kind: "not_found", reason: "no_session"))
    while rig.loader.chatSoFar(chat) == .loading && !Task.isCancelled { await Task.yield() }
    guard case .failed = rig.loader.chatSoFar(chat) else {
        Issue.record("the refusal is not shown: \(rig.loader.chatSoFar(chat))")
        return
    }
    async let again: Void = rig.loader.readChatAgain(chat)
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            MadeUp.timelinePage([MadeUp.messageItem("m1", second: 1)], at: 10)))
    await again
    #expect(rig.loader.chatSoFar(chat).items == ["m1"])
    page.cancel()
}

extension ReadState<ChatSoFar> {
    /// The ids of the items drawn, or nil when there is nothing to draw.
    fileprivate var items: [String]? {
        guard case .loaded(let chat) = self else { return nil }
        return chat.items.compactMap(\.idText)
    }
}
