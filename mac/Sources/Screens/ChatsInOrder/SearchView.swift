// The search page: one field, then the app's own pages whose names hold the
// words, then what the saved record holds, in groups. It asks the service as
// the owner types, and lets go of the last read when the words change.
// Nothing about a search leaves the Mac. A row opens its page from here, so
// "Back" comes back to the search.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The search page.
struct SearchView: View {
    let context: ScreenContext
    @State private var typed: String

    /// The route's view line.
    static let line = ViewLine(route: .search) { _, _, context in
        AnyView(SearchView(context: context))
    }

    /// The page, empty, or in a picture with the words its fixture typed.
    init(context: ScreenContext) {
        self.context = context
        guard case .string(let words) = context.local["search.typed"] else {
            _typed = State(initialValue: "")
            return
        }
        _typed = State(initialValue: words)
    }

    var body: some View {
        let params = searchParams(typed)
        let answer =
            params.map { context.source.loader.state(Calls.searchFind, $0) } ?? .notAsked
        let state = searchState(
            words: typed, answer: answer, store: context.source.store, now: context.now(),
            zone: context.zone, opens: context.opens)
        PlainPage {
            SearchField(text: $typed)
            if !state.goTo.isEmpty {
                RowGroup(ChatsInOrderWords.goTo) {
                    ForEach(state.goTo.indices, id: \.self) { index in
                        pageRow(state.goTo[index])
                    }
                }
            }
            SearchFoundView(found: state.found, anyPage: !state.goTo.isEmpty, open: open) {
                guard let params else { return }
                Task { await context.source.loader.tryAgain(Calls.searchFind, params) }
            }
        }
        // Held while there are words to search for: new words let go of the
        // old read, and no words hold none.
        .task(id: params) {
            guard let params else { return }
            await context.source.loader.holdUntilCancelled(Calls.searchFind, params)
        }
    }

    private func pageRow(_ page: SearchPage) -> some View {
        Button {
            context.navigation.open(page.route)
        } label: {
            ListRow {
                Phrase(page.name, .itemTitle)
            } detail: {
                Phrase(page.line, .itemDetail)
            } trailing: {
                if let place = page.place { Phrase(place, .said) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func open(_ opening: SearchOpening) {
        // A chat opens at its newest until the chat's page can open a
        // stretch around one item; then `around` goes with it.
        context.navigation.open(opening.route)
    }
}

/// The field at the top of the search page, as the canvas draws it: wider
/// and taller than a form's field, with the search mark inside.
private struct SearchField: View {
    @Binding var text: String
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 12) {
            IconView(.search, size: .size17).foregroundStyle(Palette.ink3)
            TextField(text: $text, prompt: Text(verbatim: ChatsInOrderWords.searchPrompt.text)) {
                Text(verbatim: ChatsInOrderWords.searchField.text)
            }
            .textFieldStyle(.plain)
            .textStyle(.ui(.size16, line: .line26))
            .foregroundStyle(Palette.ink)
            .focused($focused)
        }
        .padding(.vertical, 10)
        .padding(.horizontal, 18)
        .frame(minHeight: 52)
        .background(RoundedRectangle(cornerRadius: Radius.r16).fill(Palette.bg))
        .overlay(RoundedRectangle(cornerRadius: Radius.r16).strokeBorder(Palette.line))
        .dropShadow(.card)
        .onAppear { focused = true }
    }
}

/// What the service found: its groups, or where its read stands.
private struct SearchFoundView: View {
    let found: SearchFound
    /// Whether a page of the app was found, so finding nothing in the
    /// record is not said as finding nothing at all.
    let anyPage: Bool
    let open: (SearchOpening) -> Void
    let tryAgain: () -> Void

    var body: some View {
        switch found {
        case .nothingAsked: EmptyView()
        case .searching: Phrase(ChatsInOrderWords.searching, .note)
        case .failed:
            VStack(alignment: .leading, spacing: 8) {
                Phrase(ReadWords.couldNotRead, .note)
                TextLink(ReadWords.tryAgain, action: tryAgain)
            }
        case .groups(let groups):
            if groups.isEmpty, !anyPage {
                Phrase(ChatsInOrderWords.nothingFound, .note)
            }
            ForEach(groups.indices, id: \.self) { index in
                RowGroup(ChatsInOrderWords.searchGroup(groups[index].kind)) {
                    ForEach(groups[index].hits.indices, id: \.self) { row in
                        SearchHitView(hit: groups[index].hits[row]) {
                            open(groups[index].hits[row].opens)
                        }
                    }
                }
            }
        }
    }
}

/// One hit: its name, the words found, and its day, with a lock for a
/// private one.
private struct SearchHitView: View {
    let hit: SearchHitRow
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            ListRow {
                title
            } detail: {
                if hit.before != nil || hit.line != nil {
                    HStack(spacing: 4) {
                        if let before = hit.before { Phrase(before, .itemDetail) }
                        if let line = hit.line { found(line) }
                    }
                }
            } trailing: {
                HStack(spacing: 8) {
                    if hit.isPrivate {
                        IconView(.lock, size: .size13)
                            .foregroundStyle(Palette.ink3)
                            .accessibilityElement()
                            .accessibilityLabel(Text(verbatim: ShellWords.privateChat.text))
                    }
                    if let day = hit.day { Phrase(day, .said) }
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    /// The words found. In a chat they are a message's own, so they stand in
    /// quotation marks, as the canvas draws them; a job's or a skill's line
    /// is its description.
    @ViewBuilder private func found(_ line: MarkedText) -> some View {
        let words = MarkedTextView(
            inRow: line, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
        if case .chat = hit.title {
            HStack(spacing: 0) {
                Phrase(ChatsInOrderWords.quoteOpens, .itemDetail)
                words
                Phrase(ChatsInOrderWords.quoteCloses, .itemDetail)
            }
        } else {
            words
        }
    }

    @ViewBuilder private var title: some View {
        switch hit.title {
        case .chat(let name): ChatsInOrderChatName(name: name, role: .itemTitle)
        case .name(let name): RecordTextView(name, role: .itemTitle)
        case .found(let words):
            MarkedTextView(inRow: words, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
        }
    }
}
