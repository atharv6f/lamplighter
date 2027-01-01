// The page of everything Lamplighter made: a search and the types to pick
// from, a card with a picture for each artifact, and a box to ask for a new
// one.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of all artifacts.
struct AllArtifactsScreen: View {
    /// The route's view line.
    static let line = ViewLine(route: .artifacts) { _, _, context in
        AnyView(AllArtifactsScreen(context: context))
    }

    let context: ScreenContext
    @State private var page: AllArtifacts

    init(context: ScreenContext) {
        self.context = context
        // A picture takes what only the page holds from its fixture.
        let typed =
            if case .string(let words) = context.local["artifacts.search"] { words } else { "" }
        _page = State(initialValue: AllArtifacts(search: typed))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(AllArtifactsWords.title, width: .pictures) {
            EmptyView()
        } action: {
            controls
        } foot: {
            ListPageChatBox(AllArtifactsWords.askOrMake, context: context)
        } content: {
            content(
                allArtifactsState(
                    loader.list(Calls.artifactAll, page.read), page, now: context.now(),
                    zone: context.zone))
        }
        // Every page of it: a job's earlier ones may be on any of them.
        .holdingWholeList(Calls.artifactAll, page.read, in: loader)
        .task(id: page.wanted) { await page.ask(after: SearchView.pause) }
    }

    private var controls: some View {
        HStack(spacing: Space.blocks) {
            SmallSearch(
                AllArtifactsWords.searchField, empty: AllArtifactsWords.search,
                text: $page.search)
            Segments(
                AllArtifactsWords.types, choices: AllArtifactsWords.choices, picked: page.type
            ) {
                page.type = $0
            }
            .fixedSize()
        }
    }

    @ViewBuilder private func content(_ state: AllArtifactsState) -> some View {
        switch state {
        case .reading: EmptyView()
        case .couldNotRead:
            failed { await $0.tryAgain(Calls.artifactAll, page.read) }
        case .nothing(let words): Phrase(words, .lead)
        case .cards(let rows, let isCut):
            LazyVGrid(columns: Self.columns, alignment: .leading, spacing: Space.parts) {
                ForEach(rows) { row in
                    ArtifactTile(row: row, page: page, context: context)
                }
            }
            if isCut { failed { await $0.readMore(Calls.artifactAll, page.read) } }
        }
    }

    /// Three to a row in the page's full width, and fewer in a narrow window.
    private static let columns = [
        GridItem(.adaptive(minimum: 240), spacing: Space.cards, alignment: .top)
    ]

    private func failed(
        again: @escaping @MainActor (ReadLoader) async -> Void
    ) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                Task { await again(context.source.loader) }
            }
        }
    }
}
