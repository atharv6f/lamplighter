// A chat as a page beside it draws from it: a job's page shows the reply, the
// tries or the steps of a run. The page holds the chat's timeline the way the
// chat itself does, so the two share one read and one copy in the store, and
// the stream keeps both current.

import LinkRecords

/// What the store holds of a chat.
public struct ChatSoFar: Sendable, Equatable {
    /// Its items held, oldest first.
    public let items: [Item]
    /// Its runs held, the one started first at the front.
    public let runs: [Run]
}

extension ReadLoader {
    /// Holds the chat's timeline until the task that asked is cancelled. A
    /// plain `open` of the same read would keep the answer out of the store,
    /// and the chat, opened next, would wait for it for ever.
    public func holdChatUntilCancelled(_ session: SessionId) async {
        await holdTimeline(of: session)
        await untilCancelled()
        close(Calls.sessionTimeline, SessionTimelineParams(session: session))
    }

    /// What there is of the chat. A timeline held whole is drawn even when a
    /// later read of it failed.
    public func chatSoFar(_ session: SessionId) -> ReadState<ChatSoFar> {
        if let timeline = store.timelines[session], timeline.loaded {
            let runs = store.runs.values.filter { $0.session == session }
            return .loaded(
                ChatSoFar(
                    items: timeline.items,
                    runs: runs.sorted { $0.startedAt.date < $1.startedAt.date }))
        }
        return switch timelineState(of: session) {
        case .notAsked: .notAsked
        case .failed(let failure): .failed(failure)
        // Its answer goes into the store, where nothing is held any more.
        case .loading, .loaded: .loading
        }
    }

    /// The owner pressed "Try again" on a chat that couldn't be read.
    public func readChatAgain(_ session: SessionId) async {
        await tryAgain(Calls.sessionTimeline, SessionTimelineParams(session: session))
    }
}
