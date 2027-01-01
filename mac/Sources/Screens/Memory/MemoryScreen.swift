// The memory page: a card for each fact that waits for the owner's OK, then the
// facts in use, with a search over them and a box to ask or to add one. A press
// on a fact opens it in its place. It draws the state its builder made from the
// read it holds, and its presses go through the page's own acts.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The memory page.
struct MemoryScreen: View {
    let context: ScreenContext
    @State private var page: MemoryPage

    /// The page, with the fact it was opened at open and in view, if there is
    /// one.
    init(context: ScreenContext, openedAt: MemoryId? = nil) {
        self.context = context
        let page = MemoryPage(
            loader: context.source.loader, acts: context.acts, openedAt: openedAt)
        // A picture takes what only the page holds from its fixture.
        if case .string(let typed) = context.local["memory.search"] { page.search = typed }
        if case .string(let fact) = context.local["memory.open"] {
            page.open = MemoryId(rawValue: fact)
        }
        _page = State(initialValue: page)
    }

    /// Whether the facts are listed by date. It is kept, so the page opens as
    /// it was left.
    private var byDate: Bool { context.services.switches.value(of: .memoryByDate) }

    var body: some View {
        let loader = context.source.loader
        let state = memoryState(
            loader.list(Calls.memoryList, MemoryPage.list),
            page.shown(by: byDate ? .date : .subject), store: context.source.store,
            now: context.now(), zone: context.zone)
        PlacePage(MemoryWords.title) {
            EmptyView()
        } action: {
            controls
        } foot: {
            ListPageChatBox(
                MemoryWords.askOrRemember, page: .memory, about: page.asksAbout,
                context: context)
        } content: {
            VStack(alignment: .leading, spacing: Space.cards) {
                if let fact = state.outOfUse {
                    MemoryFactOutOfUse(fact: fact, context: context)
                }
                ForEach(state.held) { card in
                    MemoryHeldCardView(card: card, page: page, context: context)
                }
                MemoryListView(state: state, page: page, context: context)
            }
            .tourSpot(.page)
            if !state.unreadable.isEmpty {
                MemoryUnreadable(files: state.unreadable)
            }
        }
        // Every page of it: a heading's facts may be on any of them.
        .holdingWholeList(Calls.memoryList, MemoryPage.list, in: loader)
        .onDisappear { page.closed() }
    }

    private var controls: some View {
        HStack(spacing: Space.blocks) {
            SmallSearch(MemoryWords.searchField, empty: MemoryWords.search, text: $page.search)
            Segments(
                MemoryWords.order,
                choices: [(false, MemoryWords.bySubject), (true, MemoryWords.byDate)],
                picked: byDate
            ) {
                context.services.switches.set(.memoryByDate, to: $0)
            }
            .fixedSize()
        }
    }
}

/// The files of the memory folder the service could not read.
private struct MemoryUnreadable: View {
    let files: [RecordText]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(MemoryWords.unreadable, .note)
            ForEach(files, id: \.self) { file in
                RecordTextView(file, role: .note)
            }
        }
    }
}
