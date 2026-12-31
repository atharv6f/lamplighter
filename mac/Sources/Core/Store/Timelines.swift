// The timelines of the chats the owner opened: the open one and the four
// opened before it. A timeline is read when its chat opens, and items on the
// stream keep it current from then on.

import LinkRecords

/// One chat's timeline as the store holds it.
public struct Timeline: Sendable, Equatable {
    /// The items held, oldest first.
    public internal(set) var items: [Item] = []
    /// Where the page before the oldest held item starts, or nil when the
    /// oldest held item is the session's first.
    public internal(set) var earlier: Cursor?
    /// Whether the newest page has arrived.
    public internal(set) var loaded = false
    /// Items that came on the stream after the read was sent and before its
    /// page arrived, each with its place, to be laid over the page.
    var keptAside: [KeptItem] = []
}

/// An item kept aside with the place of the change that brought it.
struct KeptItem: Sendable, Equatable {
    let item: Item
    let place: Pos
}

extension Store {
    /// Holds the chat's timeline from now on, as its newest page is read, and
    /// says whether that read must be sent: a timeline already held is kept
    /// current by the stream. Holding a sixth drops the one opened longest ago.
    public func openTimeline(of session: SessionId) -> Bool {
        let wasHeld = timelines[session] != nil
        timelineOrder.removeAll { $0 == session }
        timelineOrder.append(session)
        if !wasHeld {
            timelines[session] = Timeline()
        }
        while timelineOrder.count > Limits.otherTimelinesHeld + 1 {
            timelines[timelineOrder.removeFirst()] = nil
        }
        return !wasHeld
    }

    /// Applies the newest page of a held timeline, then lays over it the items
    /// that came on the stream after the page's place. A page read again
    /// while the timeline is held whole keeps the items written after it,
    /// so an item the stream brought while the read was on its way is not
    /// lost.
    public func applyNewestPage(_ page: SessionTimelineReturns, of session: SessionId) {
        guard var timeline = timelines[session] else { return }
        applyRuns(page.runs, at: page.atPos)
        let newer =
            timeline.loaded ? itemsWritten(after: page.atPos, in: timeline, of: session) : []
        timeline.items = page.items
        timeline.earlier = page.earlier
        timeline.loaded = true
        let kept = timeline.keptAside.filter { $0.place > page.atPos } + newer
        timeline.keptAside = []
        for item in timeline.items {
            noteItemWritten(item, of: session, at: page.atPos)
        }
        timelines[session] = timeline
        for each in kept {
            placeItem(each.item, of: session, at: each.place)
        }
    }

    /// Applies an older page of a held timeline, read as the owner scrolled
    /// near its top.
    public func applyOlderPage(_ page: SessionTimelineReturns, of session: SessionId) {
        guard var timeline = timelines[session], timeline.loaded else { return }
        applyRuns(page.runs, at: page.atPos)
        let held = Set(timeline.items.compactMap(\.idText))
        let older = page.items.filter { item in
            guard let id = item.idText else { return false }
            return !held.contains(id)
        }
        timeline.items = older + timeline.items
        timeline.earlier = page.earlier
        for item in older {
            noteItemWritten(item, of: session, at: page.atPos)
        }
        timelines[session] = timeline
    }

    /// An item from the stream. One for a timeline not held is dropped:
    /// opening the chat reads it.
    func applyItem(_ item: Item, of session: SessionId, at place: Pos) {
        guard var timeline = timelines[session] else { return }
        guard timeline.loaded else {
            timeline.keptAside.append(KeptItem(item: item, place: place))
            timelines[session] = timeline
            return
        }
        placeItem(item, of: session, at: place)
    }

    /// Drops a timeline, as when its session was deleted.
    func dropTimeline(of session: SessionId) {
        timelines[session] = nil
        timelineOrder.removeAll { $0 == session }
    }

    /// Puts an item where it belongs: in the place of the row with its id, or
    /// of the reply with its `out_id`, or else by its time.
    private func placeItem(_ item: Item, of session: SessionId, at place: Pos) {
        guard var timeline = timelines[session], let id = item.idText, let at = item.at,
            mayWriteItem(item, of: session, at: place)
        else { return }
        noteItemWritten(item, of: session, at: place)
        if let index = timeline.items.firstIndex(where: { $0.idText == id }) {
            timeline.items[index] = item
        } else if let out = item.outId,
            let index = timeline.items.firstIndex(where: { $0.outId == out })
        {
            // The same reply drawn once, even when it comes again under a new id.
            timeline.items[index] = item
        } else if let index = timeline.items.firstIndex(where: { ($0.at ?? at) > at }) {
            guard index > 0 || timeline.earlier == nil else {
                // Older than everything held: the older page brings it.
                return
            }
            timeline.items.insert(item, at: index)
        } else {
            timeline.items.append(item)
        }
        timelines[session] = timeline
    }

    /// The held items written from a place after this one, each with its
    /// place.
    private func itemsWritten(after place: Pos, in timeline: Timeline, of session: SessionId)
        -> [KeptItem]
    {
        timeline.items.compactMap { item in
            guard let id = item.idText, let written = writtenAt[.item(session, id)],
                written > place
            else { return nil }
            return KeptItem(item: item, place: written)
        }
    }

    private func applyRuns(_ told: [Run], at place: Pos) {
        for run in told where mayWrite(.run(run.id), at: place) {
            runs[run.id] = run
            noteWritten(.run(run.id), at: place)
        }
    }

    private func mayWriteItem(_ item: Item, of session: SessionId, at place: Pos) -> Bool {
        guard let id = item.idText else { return false }
        return mayWrite(.item(session, id), at: place)
    }

    private func noteItemWritten(_ item: Item, of session: SessionId, at place: Pos) {
        guard let id = item.idText else { return }
        noteWritten(.item(session, id), at: place)
    }
}

extension Item {
    /// The item's id as written. An item of a kind this app does not know has
    /// none, and is never held.
    public var idText: String? {
        switch self {
        case .message(let item): item.id.rawValue
        case .step(let item): item.id.rawValue
        case .question(let item): item.id.rawValue
        case .reply(let item): item.id.rawValue
        case .undo(let item): item.id.rawValue
        case .copySaved(let item): item.id.rawValue
        case .fact(let item): item.id.rawValue
        case .marker(let item): item.id.rawValue
        case .choice(let item): item.id.rawValue
        case .handed(let item): item.id.rawValue
        case .use(let item): item.id.rawValue
        case .unknown: nil
        }
    }

    /// When the item was saved.
    var at: Time? {
        switch self {
        case .message(let item): item.at
        case .step(let item): item.at
        case .question(let item): item.at
        case .reply(let item): item.at
        case .undo(let item): item.at
        case .copySaved(let item): item.at
        case .fact(let item): item.at
        case .marker(let item): item.at
        case .choice(let item): item.at
        case .handed(let item): item.at
        case .use(let item): item.at
        case .unknown: nil
        }
    }

    /// The `out_id` of a reply.
    var outId: OutId? {
        guard case .reply(let reply) = self else { return nil }
        return reply.outId
    }
}
