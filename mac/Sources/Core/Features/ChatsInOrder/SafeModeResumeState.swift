// The page before leaving safe mode: every message that came while the
// service ran nothing, oldest first, so a stale request is a choice and not a
// surprise. "Run them" and "Set them aside" both send `service.resume` with
// the ids of exactly the messages the page drew as `seen`, so a message kept
// a moment after the page was drawn makes the service refuse, and the page
// draws the new list.

import Foundation
import LinkRecords
import Words

/// What the page before leaving safe mode draws.
public struct SafeModeResumeState: Sendable, Equatable {
    /// "3 messages are waiting", or that none is.
    public let heading: AppWords
    /// The messages, oldest first, in the service's order.
    public let messages: [SafeModeResumeRow]
    /// Whether the service is in safe mode now. When it is not, nothing is
    /// offered.
    public let inSafeMode: Bool
    /// What leaving runs: every message drawn, none set aside.
    public let runThem: ServiceResumeParams
    /// What leaving sets aside: every message drawn.
    public let setThemAside: ServiceResumeParams
}

/// A waiting message as the page draws it.
public struct SafeModeResumeRow: Sendable, Equatable {
    /// The message.
    public let id: ItemId
    /// When it was saved, as "13:42".
    public let time: AppWords
    /// Its chat.
    public let chat: SafeModeResumeChat
    /// The message's words.
    public let text: MarkedText
}

/// The chat a waiting message is in, as its row names it.
public enum SafeModeResumeChat: Sendable, Equatable {
    /// By the name the side menu shows.
    case chat(SideChatName)
    /// A chat with no name, typed on the phone: "From your phone".
    case fromPhone
}

/// The page, from the waiting messages the store holds. `session.waiting`
/// fills them when the page opens, and the stream keeps them.
@MainActor public func safeModeResumeState(store: Store, zone: DrawingZone) -> SafeModeResumeState {
    let rows = store.waiting.map { waiting in
        SafeModeResumeRow(
            id: waiting.message.id, time: clockTime(waiting.message.at.date, in: zone),
            chat: waitingChat(waiting), text: waiting.message.text)
    }
    let drawn = rows.map(\.id)
    return SafeModeResumeState(
        heading: heading(count: rows.count), messages: rows,
        inSafeMode: store.status?.state == .safeMode,
        runThem: ServiceResumeParams(setAside: [], seen: drawn),
        setThemAside: ServiceResumeParams(setAside: drawn, seen: drawn))
}

private func waitingChat(_ waiting: WaitingMessage) -> SafeModeResumeChat {
    if waiting.session.name == nil, waiting.message.sentFrom == .phone { return .fromPhone }
    return .chat(ChatsInOrderWords.name(of: waiting.session))
}

/// "3 messages are waiting", "1 message is waiting", or "No messages are
/// waiting", in figures as the canvas writes it.
private func heading(count: Int) -> AppWords {
    switch count {
    case 0: "No messages are waiting"
    case 1: "1 message is waiting"
    default: "\(count) messages are waiting"
    }
}
