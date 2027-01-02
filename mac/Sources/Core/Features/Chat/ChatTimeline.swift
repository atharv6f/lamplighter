// The reads of an open chat's timeline. Its newest page is read when the
// chat opens, unless the store holds the timeline already, and the stream
// keeps it current from then on. Older pages are read as the owner scrolls
// to the top. The read loader holds the newest page's read, so a reconnect
// sends it again like any open screen's read.

import LinkRecords
import Observation

/// The reads of one open chat's timeline.
@MainActor @Observable public final class ChatTimeline {
    /// The chat.
    public let session: SessionId
    /// Where the read of an older page is.
    public private(set) var older = OlderPage.none

    @ObservationIgnored fileprivate let loader: ReadLoader
    @ObservationIgnored private var isOpen = false

    /// Makes the reads of a chat, with the loader of the chat's source.
    public init(session: SessionId, loader: ReadLoader) {
        self.session = session
        self.loader = loader
    }

    /// The chat opened: its timeline is held, and its newest page is read
    /// unless the store holds it already.
    public func open() async {
        guard !isOpen else { return }
        isOpen = true
        await loader.holdTimeline(of: session)
    }

    /// The chat closed. The store goes on holding its timeline, as one of the
    /// chats opened last.
    public func close() {
        guard isOpen else { return }
        isOpen = false
        loader.close(Calls.sessionTimeline, SessionTimelineParams(session: session))
    }

    /// The newest page's read, as the screen draws it.
    public var newest: ReadState<InTheStore> {
        loader.timelineState(of: session)
    }

    /// Reads the newest page again: the owner pressed "Try again", or a send
    /// ended in a way that only the service's own record can settle.
    public func readAgain() async {
        await loader.tryAgain(Calls.sessionTimeline, SessionTimelineParams(session: session))
    }

    /// Reads the page before the oldest item held, once at a time.
    public func readOlder() async {
        guard older != .reading, let earlier = loader.store.timelines[session]?.earlier else {
            return
        }
        older = .reading
        let session = session
        let answer = await loader.client.read(
            Calls.sessionTimeline, SessionTimelineParams(session: session, before: earlier)
        ) { [weak self, weak store = loader.store] page in
            // The page's items and the end of its read come in one step. A
            // screen drawn between the two would show the line above the
            // new items as still reading, and the line asks for the next
            // page only as it comes into view: in view already, it would
            // never ask.
            store?.applyOlderPage(page, of: session)
            self?.older = .none
        }
        older = ReadFailure(answer).map { .failed($0) } ?? .none
    }
}

extension ChatTimeline {
    /// The oldest item held, which changes with each older page.
    public var oldest: String? { loader.store.timelines[session]?.items.first?.idText }
}

/// Where the read of an older page is.
public enum OlderPage: Sendable, Equatable {
    /// None is on its way, and the last one did not fail.
    case none
    /// One is on its way.
    case reading
    /// The last one failed. Scrolling to the top again tries again.
    case failed(ReadFailure)
}

extension ReadLoader {
    /// Holds a chat's timeline for one more open screen. A timeline the
    /// store already holds whole is kept current by the stream and is not
    /// read; one it does not hold is held from the moment its read is sent,
    /// so items that come on the stream before the page are kept aside. Every
    /// screen that draws from the newest page holds it here: one read has one
    /// place for its answer.
    func holdTimeline(of session: SessionId) async {
        let params = SessionTimelineParams(session: session)
        let key = ReadKey(Calls.sessionTimeline.row.name, params)
        let mustRead = store.openTimeline(of: session)
        if !mustRead, store.timelines[session]?.loaded == true, entries[key] == nil {
            let entry = ReadEntry(key) { [weak self] entry in
                await self?.sendNewestPage(of: session, entry)
            }
            entry.state = .loaded(InTheStore())
            entry.screens = 1
            entries[key] = entry
            return
        }
        await hold(key) { [weak self] entry in
            await self?.sendNewestPage(of: session, entry)
        }
    }

    /// Where the read of a chat's newest page is. Its answer is in the store.
    func timelineState(of session: SessionId) -> ReadState<InTheStore> {
        let key = ReadKey(Calls.sessionTimeline.row.name, SessionTimelineParams(session: session))
        switch entries[key]?.state {
        case nil, .notAsked: return .notAsked
        case .loading: return .loading
        case .failed(let failure): return .failed(failure)
        case .loaded: return .loaded(InTheStore())
        }
    }

    /// Sends the read of the newest page, and applies its answer to the
    /// store's timeline. A send after the store dropped the timeline, as a
    /// start-over does, holds it again first.
    private func sendNewestPage(of session: SessionId, _ entry: ReadEntry) async {
        _ = store.openTimeline(of: session)
        let number = entry.begin(at: clock.elapsed(), told: entry.toldMark(in: store))
        let answer = await client.read(
            Calls.sessionTimeline, SessionTimelineParams(session: session)
        ) {
            [weak self, weak entry] page in
            self?.store.applyNewestPage(page, of: session)
            guard let entry, number > entry.applied else { return }
            entry.applied = number
            entry.triedAgainBySelf = false
            entry.state = .loaded(InTheStore())
        }
        await settle(answer, number, entry)
    }
}
