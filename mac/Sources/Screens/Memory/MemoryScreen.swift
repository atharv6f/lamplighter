// The memory page: a card for each fact that waits for the owner's OK, the
// form that adds a fact, and the facts in use. It draws the state its builder
// made from the read it holds, and its presses go through the page's own acts.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The memory page.
struct MemoryScreen: View {
    let context: ScreenContext
    @State private var page: MemoryPage

    init(context: ScreenContext) {
        self.context = context
        let page = MemoryPage(loader: context.source.loader, acts: context.acts)
        // A picture of the form open takes the typed words from its fixture.
        if case .string(let typed) = context.local["memory.adding"] {
            page.adding.open()
            page.adding.text = typed
        }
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
            loader.list(Calls.memoryList, MemoryPage.list), by: byDate ? .date : .subject,
            store: context.source.store, now: context.now(), zone: context.zone)
        PlacePage(MemoryWords.title) {
            EmptyView()
        } action: {
            controls
        } lead: {
            Phrase(MemoryWords.lead, .lead)
        } foot: {
            ListPageChatBox(MemoryWords.sayAFact, context: context)
        } content: {
            if page.adding.isOpen {
                MemoryAddForm(adding: page.adding, context: context)
            }
            VStack(alignment: .leading, spacing: Space.cards) {
                ForEach(state.held) { card in
                    MemoryHeldCardView(card: card, page: page, context: context)
                }
                MemoryListView(state: state, page: page, context: context)
            }
            if !state.unreadable.isEmpty {
                MemoryUnreadable(files: state.unreadable)
            }
        }
        // Every page of it: a heading's facts may be on any of them.
        .holdingWholeList(Calls.memoryList, MemoryPage.list, in: loader)
        .holdingModels(in: loader)
        .onDisappear { page.closed() }
    }

    private var controls: some View {
        HStack(spacing: Space.blocks) {
            DashboardLink(view: .memory, context: context)
            Segments(
                MemoryWords.order,
                choices: [(false, MemoryWords.bySubject), (true, MemoryWords.byDate)],
                picked: byDate
            ) {
                context.services.switches.set(.memoryByDate, to: $0)
            }
            .fixedSize()
            MemoryActButton(
                MemoryWords.addFact, maySend: context.memoryMaySend(Calls.memoryAdd),
                state: page.adding.control?.state
            ) { page.adding.open() }
        }
    }
}

/// A fact that waits for the owner's OK, with "Keep" and "Discard" as plain
/// presses.
private struct MemoryHeldCardView: View {
    let card: MemoryHeldCard
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        let control = page.decisions[card.id]
        let maySend = context.memoryMaySend(Calls.memoryDecide)
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(alignment: .center, spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    MarkedTextView(
                        card.text, role: .memoryAsked, outsideLabel: ShellWords.fromOutside)
                    Phrase(card.line, .note)
                    TextLink(MemoryWords.seeWhereItCameFrom) {
                        context.navigation.open(.memoryFact(card.id))
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                // Discard first: the fact came after outside text, which may
                // have been written to mislead.
                HStack(spacing: Space.related) {
                    MemoryActButton(
                        MemoryWords.discard, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: false) } }
                    MemoryActButton(
                        MemoryWords.keep, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: true) } }
                }
            }
            if let control,
                let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                    switch offer {
                    case .tryAgain: Task { await control.tryAgain() }
                    case .seeWhatWasSaved: control.seeWhatWasSaved()
                    case .pressAgain, .openWorkingChat: break
                    }
                }
            }
        }
        .onWhiteSheet(padding: Space.cards)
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
