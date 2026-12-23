// The memory page: a card for each fact that waits for the owner's OK, the
// form that adds a fact, the search field, the facts in use, and the row
// that opens the memory test. It draws the state its builder made from the
// reads it holds, and its presses go through the page's own acts.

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
        _page = State(initialValue: page)
    }

    var body: some View {
        let state = memoryState(
            page.reads, showsAll: page.showsAll, offered: context.memoryOffered,
            now: context.now(), zone: context.zone)
        PlacePage(MemoryWords.title) {
            EmptyView()
        } action: {
            MemoryActButton(
                MemoryWords.addFact, maySend: context.memoryMaySend(Calls.memoryAdd),
                state: page.adding.control?.state
            ) { page.adding.open() }
        } lead: {
            Phrase(MemoryWords.lead, .lead)
        } content: {
            if page.adding.isOpen {
                MemoryAddForm(adding: page.adding, context: context)
            }
            ForEach(state.held) { card in
                MemoryHeldCardView(card: card, page: page, context: context)
            }
            VStack(alignment: .leading, spacing: Space.blocks) {
                if state.searches {
                    TextField(
                        text: $page.searchWords,
                        prompt: Text(verbatim: "")
                    ) {
                        Text(verbatim: MemoryWords.searchPrompt.text)
                    }
                    .accessibilityLabel(Text(verbatim: MemoryWords.searchPrompt.text))
                    .fieldLook()
                    .emptyWords(MemoryWords.searchPrompt, isEmpty: page.searchWords.isEmpty)
                    .onSubmit { Task { await page.searchForWords() } }
                }
                if let found = state.found {
                    MemoryFoundView(found: found, navigation: context.navigation)
                } else {
                    MemoryListView(state: state, page: page, context: context)
                }
            }
            if !state.unreadable.isEmpty {
                MemoryUnreadable(files: state.unreadable)
            }
            if let test = state.test {
                SettingsGroup {
                    SettingsLinkRow {
                        Phrase(MemoryWords.testTitle, .itemTitle)
                    } detail: {
                        Phrase(test, .itemDetail)
                    } action: {
                        context.navigation.open(.memoryTest)
                    }
                }
                // Drawn only when the service offers the test, so its last
                // result is read only then.
                .holdingRead(
                    Calls.memoryTestLast, MemoryTestLastParams(), in: context.source.loader)
            }
        }
        .holdingList(Calls.memoryList, MemoryPage.list, in: context.source.loader)
        .holdingModels(in: context.source.loader)
        .onDisappear { page.closed() }
    }
}

/// A fact that waits for the owner's OK, with "Keep" and "Discard" as plain
/// presses: the box is the card's block, not a question's card.
private struct MemoryHeldCardView: View {
    let card: MemoryHeldCard
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        let control = page.decisions[card.id]
        let maySend = context.memoryMaySend(Calls.memoryDecide)
        AskCard {
            Phrase(MemoryWords.rememberThis, .askTitle)
        } exact: {
            ExactBox {
                MarkedTextView(card.text, role: .pairValue, outsideLabel: ShellWords.fromOutside)
            }
        } why: {
            Phrase(card.line, .askWhy)
        } actions: {
            VStack(alignment: .leading, spacing: Space.blocks) {
                HStack(spacing: Space.blocks) {
                    Button {
                        context.navigation.open(.memoryFact(card.id))
                    } label: {
                        Text(verbatim: MemoryWords.seeWhereItCameFrom.text)
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                    Spacer(minLength: 0)
                    // Discard first: the fact came after outside text, which
                    // may have been written to mislead.
                    MemoryActButton(
                        MemoryWords.discard, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: false) } }
                    MemoryActButton(
                        MemoryWords.keep, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: true) } }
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
        }
    }
}

/// The facts in use, the first five until "Show all".
private struct MemoryListView: View {
    let state: MemoryState
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        switch state.list {
        case .loading:
            Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed {
                Task { await context.source.loader.tryAgain(Calls.memoryList, MemoryPage.list) }
            }
        case .rows(let rows, let under):
            if rows.isEmpty && state.held.isEmpty {
                Phrase(MemoryWords.noFacts, .note)
            }
            RowList {
                ForEach(rows) { row in
                    MemoryRowView(row: row, navigation: context.navigation)
                        .onAppear {
                            // Near the end of a list that has more: the next
                            // page is read, as the owner scrolls.
                            if row.id == rows.last?.id, under == .more(.ready) {
                                Task { await page.readMore() }
                            }
                        }
                }
            }
            MemoryListFootView(under: under, page: page)
        }
    }
}

/// What is under the list: "Show all", or how reading more stands.
private struct MemoryListFootView: View {
    let under: MemoryListFoot
    let page: MemoryPage

    var body: some View {
        switch under {
        case .nothing, .more(.end), .more(.ready):
            EmptyView()
        case .showAll(let words):
            TextLink(words) { page.showsAll = true }
        case .more(.loading):
            Phrase(MemoryWords.readingMore, .note)
        case .more(.failed):
            MemoryReadFailed { Task { await page.readMore() } }
        }
    }
}

/// One fact in use: its words, who said it and when, and the chevron that
/// opens it.
private struct MemoryRowView: View {
    let row: MemoryRow
    let navigation: Navigation

    var body: some View {
        Button {
            navigation.open(.memoryFact(row.id))
        } label: {
            ListRow {
                MarkedTextView(
                    inRow: row.text, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
            } detail: {
                Phrase(row.detail, .itemDetail)
            } trailing: {
                Chevron()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}

/// The facts a search found.
private struct MemoryFoundView: View {
    let found: MemoryFound
    let navigation: Navigation

    var body: some View {
        switch found {
        case .searching:
            Phrase(MemoryWords.searching, .note)
        case .failed:
            Phrase(ReadWords.couldNotRead, .note)
        case .facts(let hits) where hits.isEmpty:
            Phrase(MemoryWords.noHits, .note)
        case .facts(let hits):
            RowList {
                ForEach(hits) { hit in
                    Button {
                        navigation.open(.memoryFact(hit.id))
                    } label: {
                        ListRow {
                            MarkedTextView(
                                inRow: hit.line, role: .itemTitle,
                                outsideLabel: ShellWords.fromOutside)
                        } trailing: {
                            Chevron()
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.press(.row))
                }
            }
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
