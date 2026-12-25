// The tests of a chat's stretch read around a search hit: it draws the
// stretch's items and not the newest ones, it finds the hit's row, and
// closing a panel opened from it comes back to it.

import Core
import Foundation
import LinkRecords
import Testing

private let found = ItemId(rawValue: "i3")

/// The stretch's answer: two runs' items around `i3`, made up.
private func stretchAnswer(earlier: Cursor? = nil) throws -> SessionTimelineReturns {
    SessionTimelineReturns(
        items: try [
            messageJSON("i1", "made-up first ask"), replyJSON("i2"),
            messageJSON("i3", "made-up second ask", run: "r2"),
            stepJSON("st4", step: 1, label: "read_file", run: "r2"),
            replyJSON("i5", run: "r2"),
        ].map { try chatRecord($0) },
        runs: try [runJSON(fields: endedDone), runJSON("r2", fields: endedDone)].map {
            try chatRecord($0)
        },
        earlier: earlier, atPos: 90)
}

@MainActor private func stretch(
    around item: ItemId = found, read: ReadState<SessionTimelineReturns>, store: Store
) -> ChatPage {
    chatStretchPage(
        ChatInputs(
            session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        around: item, read: read, store: store)
}

@MainActor @Test func aStretchDrawsItsOwnItemsAndFindsTheHitsRow() throws {
    // The newest stretch holds another item; the stretch read around the
    // hit shows only its own.
    let store = try chatStore(
        session: sessionJSON(run: "r9"), items: [messageJSON("i9", "made-up newest", run: nil)],
        runs: [])
    guard case .shown(let state) = stretch(read: .loaded(try stretchAnswer()), store: store) else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(
        state.rows.map(\.id) == [
            "message:i1", "reply:i2", "run:r1", "message:i3", "work:st4", "reply:i5", "run:r2",
        ])
    #expect(state.stretch?.found == "message:i3")
    #expect(state.earlier == false)
    // The newest stretch is the chat's page as before, with no stretch.
    guard case .shown(let newest) = chatPageOf(store) else {
        Issue.record("The newest stretch is not shown")
        return
    }
    #expect(newest.stretch == nil)
}

@MainActor @Test func aStepFoundIsTheRowOfStepsThatHoldsIt() throws {
    let store = try chatStore(session: sessionJSON(), items: [], runs: [])
    let page = stretch(
        around: ItemId(rawValue: "st4"), read: .loaded(try stretchAnswer()), store: store)
    guard case .shown(let state) = page else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(state.stretch?.found == "work:st4")
}

@MainActor @Test func aReviewsStretchHandsOnItsFirstMessageOnlyFromTheStart() throws {
    let review = sessionJSON().replacingOccurrences(
        of: #""session_kind": "chat""#, with: #""session_kind": "review""#)
    let store = try chatStore(session: review, items: [], runs: [])
    guard case .shown(let start) = stretch(read: .loaded(try stretchAnswer()), store: store)
    else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(start.rows.first?.id == "item:i1")
    // A stretch with more before it starts partway, so its first message
    // is the owner's.
    let partway = stretch(
        read: .loaded(try stretchAnswer(earlier: Cursor(rawValue: "made-up-cursor"))),
        store: store)
    guard case .shown(let later) = partway else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(later.rows.first?.id == "message:i1")
}

@MainActor @Test func aStretchNotYetReadIsReadingAndOneRefusedSaysSo() throws {
    let store = try chatStore(session: sessionJSON(), items: [], runs: [])
    #expect(stretch(read: .loading, store: store) == .reading)
    let refused = ReadFailure.notReadable
    #expect(stretch(read: .failed(refused), store: store) == .failed(refused))
}

@MainActor @Test func closingAPanelOpenedFromAStretchComesBackToIt() {
    let chat = SessionId(rawValue: "s1")
    let navigation = Navigation(top: .search)
    navigation.open(.chatAround(chat, found))
    navigation.openChatPanel(.runDetails(chat, RunId(rawValue: "r2")))
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.search, .chatAround(chat, found)])
}

/// The chat's newest page, as the store holds it.
@MainActor private func chatPageOf(_ store: Store) -> ChatPage {
    chatPage(
        ChatInputs(
            session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        store: store)
}

@MainActor @Test func aStretchShowsThePartOfTheFoundReplyThatHoldsTheWord() throws {
    let store = try chatStore(session: sessionJSON(run: "r9"), items: [], runs: [])
    let read = ReadState<SessionTimelineReturns>.loaded(try stretchAnswer())
    let forms = ReplyForms()
    func place(around item: String, word: String?) -> ChatFoundPlace? {
        guard
            case .shown(let state) = stretch(
                around: ItemId(rawValue: item), read: read, store: store)
        else { return nil }
        return chatFoundPlace(state, word: word, forms: forms)
    }
    #expect(place(around: "i5", word: "REPLY") == .word(row: "reply:i5"))
    // A word no block holds, no word, and a message, never drawn in forms,
    // show the found row from its top.
    #expect(place(around: "i5", word: "absent") == .row("reply:i5"))
    #expect(place(around: "i5", word: nil) == .row("reply:i5"))
    #expect(place(around: "i3", word: "second") == .row("message:i3"))
    guard case .shown(let newest) = chatPageOf(store) else {
        Issue.record("The newest stretch is not shown")
        return
    }
    #expect(chatFoundPlace(newest, word: "reply", forms: forms) == nil)
}

@MainActor @Test func aHitInAnEarlierVersionIsShownInThatVersion() throws {
    let store = try chatStore(session: sessionJSON(), items: [], runs: [])
    let page = SessionTimelineReturns(
        items: try [
            messageJSON("i1", "made-up first ask"), replyJSON("i2"),
            messageJSON("i3", "made-up changed ask", run: "r2", replaces: "i1"),
        ].map { try chatRecord($0) }, runs: [], earlier: nil, atPos: 90)
    for (item, rows, isEarlier) in [
        ("i2", ["message:i1", "reply:i2"], true), ("i3", ["message:i3"], false),
    ] {
        let shown = stretch(around: ItemId(rawValue: item), read: .loaded(page), store: store)
        guard case .shown(let state) = shown else {
            Issue.record("The stretch is not shown")
            return
        }
        #expect(state.rows.map(\.id) == rows && state.isEarlierVersion == isEarlier)
        #expect(state.stretch?.found == rows.last)
    }
}
