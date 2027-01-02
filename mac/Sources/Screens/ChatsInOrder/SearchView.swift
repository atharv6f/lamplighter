// The search, over the page it was opened on: one field, then the app's own
// pages whose names hold the words, then what the saved things hold, in groups.
// It asks the service as the owner types, and lets go of the last read when
// the words change. Nothing about a search leaves the Mac. The arrows move
// along the rows and Return opens one. Escape, the cross or a press outside
// closes the search, and the page under it is as it was.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The search.
struct SearchView: View {
    /// How long the owner stops typing before the service is asked, so a word
    /// typed quickly is one search and not one for each letter.
    static let pause: Duration = .milliseconds(150)

    let context: ScreenContext
    @State private var typed: String
    /// The row Return opens, counted from the top.
    @State private var chosen = 0

    /// The route's view line.
    static let line = ViewLine(route: .search) { _, _, context in
        AnyView(SearchView(context: context))
    }

    /// The search, empty, or in a picture with the words its fixture typed.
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
        let answer = self.answer
        let state = self.state
        SearchSheet(close: close) {
            SearchField(
                text: $typed, close: close, step: step, open: openChosen)
            SearchRows(
                state: state, words: searchWords(typed), chosen: chosen, open: open,
                tryAgain: {
                    guard let params else { return }
                    Task { await context.source.loader.tryAgain(Calls.searchFind, params) }
                })
        }
        .onChange(of: typed) { chosen = 0 }
        // Held while there are words to search for: new words let go of the
        // old read, and no words hold none.
        .task(id: params) {
            guard let params, (try? await Task.sleep(for: Self.pause)) != nil else { return }
            await context.source.loader.holdUntilCancelled(Calls.searchFind, params)
        }
        // Each chat found that the store does not hold is read, so its hit
        // is named as everywhere else, not "Chat with no name".
        .task(id: searchChatsToRead(answer, store: context.source.store)) {
            let missing = searchChatsToRead(answer, store: context.source.store)
            await context.source.loader.holdEachUntilCancelled(
                Calls.sessionGet, missing.map { SessionGetParams(session: $0) })
        }
    }

    /// Where the read for the words typed stands.
    private var answer: ReadState<SearchFindReturns> {
        searchParams(typed).map { context.source.loader.state(Calls.searchFind, $0) } ?? .notAsked
    }

    private var state: SearchState {
        searchState(
            words: typed, answer: answer, store: context.source.store, now: context.now(),
            zone: context.zone, opens: context.opens)
    }

    // The rows are worked out as a key is pressed. The field can keep what it
    // was given as the words last changed, and the answer comes after that:
    // Return would find no row in it.
    private func step(by rows: Int) {
        chosen = max(0, min(chosen + rows, state.openings.count - 1))
    }

    private func openChosen() {
        let openings = state.openings
        if chosen < openings.count { open(openings[chosen]) }
    }

    private func open(_ route: Route) { context.navigation.open(route) }

    private func close() { context.navigation.closeSearch() }
}

/// The card near the window's top, over a shade on everything else. A press
/// on the shade closes it: nothing typed here is lost work.
private struct SearchSheet<Content: View>: View {
    let close: () -> Void
    @ViewBuilder let content: Content

    var body: some View {
        ZStack(alignment: .top) {
            Palette.scrim
                .contentShape(Rectangle())
                .onTapGesture(perform: close)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Space.related) { content }
                .padding(Space.blocks)
                .frame(width: 644)
                .background(
                    RoundedRectangle(cornerRadius: Radius.large).fill(Palette.sheet)
                        .dropShadow(.menu)
                )
                .padding(.vertical, Space.page)
        }
        .ignoresSafeArea()
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(.isModal)
    }
}

/// The field at the top, with the search mark before the words and the cross
/// that closes the search after them.
private struct SearchField: View {
    @Binding var text: String
    let close: () -> Void
    let step: (Int) -> Void
    let open: () -> Void

    var body: some View {
        HStack(spacing: Space.blocks) {
            IconView(.search, size: .size17).foregroundStyle(Palette.ink3)
            TextField(text: $text, prompt: Text(verbatim: ChatsInOrderWords.searchPrompt.text)) {
                Text(verbatim: ChatsInOrderWords.searchField.text)
            }
            .textFieldStyle(.plain)
            .textStyle(.reading)
            .foregroundStyle(Palette.ink)
            .onKeyPress(.upArrow) { move(-1) }
            .onKeyPress(.downArrow) { move(1) }
            .onSubmit(open)
            .onExitCommand(perform: close)
            // The field takes the keys as the search opens, so the owner can
            // type at once, whichever page is under it.
            .takesTheKeysAsItOpens()
            .takesTheKeyboardFromTheComposer()
            IconButton(.close, ChatsInOrderWords.closeSearch, action: close)
        }
        .padding(.leading, Space.inCard)
        .padding(.trailing, Space.related)
        .frame(minHeight: 48)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
    }

    private func move(_ rows: Int) -> KeyPress.Result {
        step(rows)
        return .handled
    }
}

/// The rows under the field, as tall as they are until they fill the window,
/// and scrolled from then on.
private struct SearchRows: View {
    let state: SearchState
    let words: [String]
    let chosen: Int
    let open: (Route) -> Void
    let tryAgain: () -> Void

    var body: some View {
        ViewThatFits(in: .vertical) {
            rows
            ScrollViewReader { scroller in
                ScrollView { rows }
                    .onChange(of: chosen) { _, row in scroller.scrollTo(row) }
            }
        }
    }

    private var rows: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if !state.goTo.isEmpty {
                group(ChatsInOrderWords.goTo) {
                    ForEach(state.goTo.indices, id: \.self) { index in
                        pageRow(state.goTo[index], at: index)
                    }
                }
            }
            switch state.found {
            case .nothingAsked: EmptyView()
            case .searching: note(ChatsInOrderWords.searching)
            case .failed:
                note(ReadWords.couldNotRead)
                TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
                    .padding(.horizontal, Space.blocks)
            case .groups(let groups):
                if groups.isEmpty, state.goTo.isEmpty { note(ChatsInOrderWords.nothingFound) }
                ForEach(groups.indices, id: \.self) { index in
                    hits(groups[index], after: above(index, in: groups))
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// How many rows stand above a group.
    private func above(_ index: Int, in groups: [SearchGroup]) -> Int {
        state.goTo.count + groups[..<index].map(\.hits.count).reduce(0, +)
    }

    private func note(_ said: AppWords) -> some View {
        Phrase(said, .note).padding(.horizontal, Space.blocks).padding(.vertical, Space.related)
    }

    private func group(_ label: AppWords, @ViewBuilder rows: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(label, .label).padding(.horizontal, Space.blocks)
            rows()
        }
    }

    private func hits(_ group: SearchGroup, after above: Int) -> some View {
        self.group(ChatsInOrderWords.searchGroup(group.kind)) {
            ForEach(group.hits.indices, id: \.self) { index in
                let hit = group.hits[index]
                SearchRow(icon: icon(of: group.kind), isChosen: chosen == above + index) {
                    open(hit.opens)
                } words: {
                    Text(searchHitTitle(hit.title, words: words)).role(.searchTitle)
                    let detail = searchHitDetail(about: hit.about, found: hit.line, words: words)
                    if !detail.characters.isEmpty { Text(detail).role(.itemDetail) }
                } trailing: {
                    Phrase(hit.day, .said)
                }
                .id(above + index)
            }
        }
    }

    private func pageRow(_ page: SearchPage, at row: Int) -> some View {
        SearchRow(icon: icon(of: page), isChosen: chosen == row) {
            open(page.route)
        } words: {
            Phrase(page.name, .searchTitle)
        } trailing: {
            if let place = page.place { Phrase(place, .said) }
        }
        .id(row)
    }
}

private func icon(of kind: FoundKind) -> Icon {
    switch kind {
    case .artifact: .artifacts
    case .fact: .memory
    case .job: .jobs
    case .skill: .skills
    default: .talk
    }
}

/// A page's icon, as the side menu draws it for a place.
private func icon(of page: SearchPage) -> Icon {
    switch page.route {
    case .jobs: .jobs
    case .artifacts: .artifacts
    case .memory: .memory
    case .skills: .skills
    case .connections: .connections
    case .notices: .messages
    default: .settings
    }
}

/// One row: its icon, its words, and what stands at the right. Its words are
/// cut to a line each, so every row can be taken in at a glance.
private struct SearchRow<Words: View, Trailing: View>: View {
    let icon: Icon
    let isChosen: Bool
    let open: () -> Void
    @ViewBuilder let words: Words
    @ViewBuilder let trailing: Trailing

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.control)
        Button(action: open) {
            HStack(spacing: Space.blocks) {
                IconView(icon, size: .size16).foregroundStyle(Palette.ink3).frame(width: 20)
                VStack(alignment: .leading, spacing: 0) { words }
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .frame(maxWidth: .infinity, alignment: .leading)
                HStack(spacing: Space.related) { trailing }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .background(shape.fill(isChosen ? Palette.fill : .clear))
            .contentShape(shape)
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .accessibilityAddTraits(isChosen ? .isSelected : [])
    }
}

extension TextRole {
    /// The first line of a row a search found, whose words looked for are
    /// bold in it.
    fileprivate static let searchTitle = TextRole(.body, Palette.ink)
}

/// The first line of a hit, with the words looked for in bold.
@MainActor func searchHitTitle(_ title: SearchTitle, words: [String]) -> AttributedString {
    switch title {
    case .chat(let name): settingApart(words, in: drawn(name))
    case .name(let name): settingApart(words, in: RecordTextView.drawn(name))
    case .text(let text): searchFoundText(text, words: words)
    }
}

/// What a hit says of the thing, then the words found, as one text: pieces
/// set side by side would each be cut on their own.
@MainActor func searchHitDetail(about: SearchAbout?, found: MarkedText?, words: [String])
    -> AttributedString
{
    var detail = AttributedString()
    switch about {
    case .words(let said): detail += AttributedString(said.text)
    case .from(let name):
        detail += AttributedString(ChatsInOrderWords.foundFrom.text + " ") + drawn(name)
    case nil: break
    }
    guard let found else { return detail }
    if !detail.characters.isEmpty { detail += AttributedString(" ") }
    return detail + searchFoundText(found, words: words)
}

/// Words the search found, on one line, led by where they came from when
/// they are from outside.
@MainActor private func searchFoundText(_ found: MarkedText, words: [String])
    -> AttributedString
{
    MarkedTextView.leadingOutside(
        settingApart(words, in: RecordTextView.drawn(searchFoundLine(found))),
        source: found.source, outsideLabel: ShellWords.fromOutside)
}

/// The text with each place that holds one of the words in bold.
private func settingApart(_ words: [String], in text: AttributedString) -> AttributedString {
    var marked = text
    for place in placesFound(words, in: String(text.characters)) {
        let start = marked.index(marked.startIndex, offsetByCharacters: place.lowerBound)
        let end = marked.index(marked.startIndex, offsetByCharacters: place.upperBound)
        marked[start..<end].inlinePresentationIntent = .stronglyEmphasized
    }
    return marked
}

/// A chat's name as text, as `ChatsInOrderChatName` draws it.
@MainActor private func drawn(_ name: SideChatName) -> AttributedString {
    switch name {
    case .named(let words): RecordTextView.drawn(words)
    case .firstWords(let words):
        MarkedTextView.rowLine(words, outsideLabel: ShellWords.fromOutside)
    case .unnamed: AttributedString(ShellWords.unnamedChat.text)
    }
}
