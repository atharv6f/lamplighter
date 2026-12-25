// The facts in use on the memory page: one sheet, each heading on the left and
// its facts on the right, one line each. A press opens a fact in its place,
// with where it came from and what the owner can do. A row's menu deletes it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The facts in use, or where their read stands.
struct MemoryListView: View {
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
        case .groups(let groups, let more):
            if groups.isEmpty {
                if state.held.isEmpty { Phrase(MemoryWords.noFacts, .lead) }
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(groups) { group in
                        MemoryGroupView(group: group, page: page, context: context)
                        if group.id != groups.last?.id { MemoryRule() }
                    }
                }
                .rowsOnWhiteSheet()
            }
            if case .failed = more {
                MemoryReadFailed {
                    Task {
                        await context.source.loader.readMore(Calls.memoryList, MemoryPage.list)
                    }
                }
            }
        }
    }
}

/// One heading and its facts, the first few until the owner asks for the rest.
private struct MemoryGroupView: View {
    let group: MemoryGroup
    let page: MemoryPage
    let context: ScreenContext
    @State private var showsAll = false

    /// How many facts a heading shows before the rest are folded.
    private static let first = 6

    var body: some View {
        let shown = showsAll ? group.rows : Array(group.rows.prefix(Self.first))
        HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
            Group {
                switch group.heading {
                case .words(let words): Phrase(words, .memoryHeading)
                case .folder(let folder, let name):
                    Button {
                        context.navigation.open(.folder(folder))
                    } label: {
                        RecordTextView(name, role: .memoryHeading)
                    }
                    .buttonStyle(.press(.link))
                }
            }
            .frame(width: 168, alignment: .leading)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(shown) { row in
                    MemoryRowView(row: row, page: page, context: context)
                }
                if shown.count < group.rows.count {
                    TextLink(MemoryWords.showMore(group.rows.count - shown.count)) {
                        showsAll = true
                    }
                    .padding(.vertical, Space.inControl)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.vertical, Space.inCard)
    }
}

/// One fact: its words, a word on it when there is one, and its day. Open, it
/// has its details under it.
private struct MemoryRowView: View {
    let row: MemoryRow
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        let isOpen = page.open == row.id
        VStack(alignment: .leading, spacing: 0) {
            Button {
                page.open = isOpen ? nil : row.id
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                    MarkedTextView(
                        inRow: row.text, role: .memoryFact, outsideLabel: ShellWords.fromOutside
                    )
                    .frame(maxWidth: .infinity, alignment: .leading)
                    if let note = row.note { Phrase(note, .memoryDay) }
                    Phrase(row.day, .memoryDay).givesWayToRowDots()
                }
                .padding(.vertical, Space.inControl)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .accessibilityAddTraits(isOpen ? .isSelected : [])
            .deletable(context.canDelete(by: Calls.memoryForget)) {
                context.askToDelete(fact: row.id, saying: row.text)
            }
            if isOpen {
                MemoryOpenFact(fact: row.id, context: context)
                    .padding(.top, Space.inControl)
                    .padding(.bottom, Space.blocks)
            }
        }
    }
}

/// A fact open in its place. It is a page of its own as far as its read and
/// its acts go: both end when it closes.
private struct MemoryOpenFact: View {
    let context: ScreenContext
    @State private var acts: MemoryFactActs

    init(fact: MemoryId, context: ScreenContext) {
        self.context = context
        _acts = State(
            initialValue: MemoryFactActs(
                fact: fact, loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        // A stack holds the read, since a fact still loading is no view.
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch memoryFactState(
                acts.read, sessions: context.source.store.sessions, now: context.now(),
                zone: context.zone)
            {
            // A held fact is a card of the page, never a row.
            case .loading, .held: EmptyView()
            case .failed:
                MemoryReadFailed {
                    Task { await context.source.loader.tryAgain(Calls.memoryGet, acts.params) }
                }
            case .fact(let page):
                MemoryFactDetails(page: page, acts: acts, context: context)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Space.inCard)
        .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.side))
        .holdingRead(Calls.memoryGet, acts.params, in: context.source.loader)
        .onDisappear { acts.closed() }
    }
}

/// The line between two headings' facts.
struct MemoryRule: View {
    var body: some View {
        Rectangle().fill(Palette.line).frame(height: 1)
    }
}
