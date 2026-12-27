// The facts in use on the memory page: each heading over its facts, one line
// each. A press opens a fact in its place, with where it came from and what the
// owner can do. A fact just forgotten leaves "Undo" in its place.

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
            if groups.isEmpty && state.held.isEmpty && more == .end {
                Phrase(page.isSearching ? MemoryWords.noneFound : MemoryWords.noFacts, .lead)
            }
            ForEach(groups) { group in
                MemoryGroupView(group: group, page: page, context: context)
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
        let shown = foldsNothing ? group.rows : Array(group.rows.prefix(Self.first))
        VStack(alignment: .leading, spacing: Space.inControl) {
            heading
            VStack(alignment: .leading, spacing: 0) {
                ForEach(shown) { row in
                    if row.id != shown.first?.id { MemoryRule() }
                    MemoryRowView(row: row, page: page, context: context)
                }
            }
            if shown.count < group.rows.count {
                TextLink(MemoryWords.showMore(group.rows.count - shown.count)) {
                    showsAll = true
                }
            }
        }
    }

    /// Whether every fact shows: the owner asked for them, looks for words, or
    /// opened or forgot one that would be folded.
    private var foldsNothing: Bool {
        showsAll || page.isSearching
            || group.rows.dropFirst(Self.first).contains { $0.id == page.open || $0.isForgotten }
    }

    @ViewBuilder private var heading: some View {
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
}

/// A fact in its place: its line, with its details under it while it is open,
/// or the way to undo its "Forget".
private struct MemoryRowView: View {
    let row: MemoryRow
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if row.isForgotten {
                MemoryForgottenRow(fact: row.id, page: page, context: context)
            } else {
                line
                if page.open == row.id {
                    MemoryOpenFact(fact: row.id, page: page, context: context)
                        .padding(.horizontal, Space.inControl)
                        .padding(.bottom, Space.blocks)
                }
            }
        }
        .comesIntoView(if: page.openedAt == row.id)
    }

    private var line: some View {
        let isOpen = page.open == row.id
        return Button {
            page.open = isOpen ? nil : row.id
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                MarkedTextView(
                    inRow: row.text, role: .memoryLine, outsideLabel: ShellWords.fromOutside
                )
                .frame(maxWidth: .infinity, alignment: .leading)
                if let note = row.note { Phrase(note, .memoryDay) }
            }
            .padding(.vertical, Space.blocks)
            .padding(.horizontal, Space.inControl)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(isOpen ? .isSelected : [])
    }
}

/// What stands in the place of a fact just forgotten.
private struct MemoryForgottenRow: View {
    let fact: MemoryId
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
                Phrase(MemoryWords.forgotten, .note)
                MemoryActLink(
                    MemoryWords.undo, maySend: context.memoryMaySend(Calls.memoryBringBack),
                    state: page.undos[fact]?.state
                ) { Task { await page.bringBack(fact) } }
            }
            MemoryAfter(
                control: page.undos[fact], zone: context.zone,
                tryAgain: { await page.tryBringBackAgain(fact) })
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inControl)
    }
}

extension View {
    /// Scrolls the page to this view as it appears, when the page was opened at
    /// what it shows.
    @ViewBuilder func comesIntoView(if openedHere: Bool) -> some View {
        if openedHere { comesIntoViewAsItOpens() } else { self }
    }
}

/// The line between two facts.
struct MemoryRule: View {
    var body: some View {
        Rectangle().fill(Palette.line).frame(height: 1)
    }
}
