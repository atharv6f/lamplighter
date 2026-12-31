// "2 links" beside an artifact's title, which opens what it is linked with and
// what can be done with it in a new chat.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The button and its menu. It holds the read of the links while the artifact
/// is open, and is drawn once the service gave them.
struct ArtifactLinksButton: View {
    let artifact: ArtifactId
    let session: SessionId
    let context: ScreenContext
    @State private var isOpen: Bool

    /// A picture's fixture may hold the menu open.
    init(artifact: ArtifactId, session: SessionId, context: ScreenContext) {
        self.artifact = artifact
        self.session = session
        self.context = context
        _isOpen = State(initialValue: context.local["artifact.links_open"] == .bool(true))
    }

    private var read: ArtifactLinksParams { ArtifactLinksParams(artifact: artifact) }

    var body: some View {
        // A stack holds the read, since a button that isn't there is no view.
        HStack(spacing: 0) {
            if case .loaded(let links) = context.source.loader.state(Calls.artifactLinks, read) {
                let groups = artifactLinkGroups(
                    links, beside: session, now: context.now(), in: context.zone)
                CountButton(
                    icon: .link,
                    words: LinksWords.count(groups.reduce(0) { $0 + $1.entries.count }),
                    isOpen: $isOpen, opensToward: .topLeading
                ) { menu(groups) }
            }
        }
        .holdingRead(Calls.artifactLinks, read, in: context.source.loader)
    }

    private func menu(_ groups: [ArtifactLinkGroup]) -> some View {
        PageMenu(close: { isOpen = false }) {
            ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                MenuHeading(group.heading)
                ForEach(Array(group.entries.enumerated()), id: \.offset) { _, entry in
                    MenuEntry(
                        label: Text(RecordTextView.drawn(entry.title)), detail: entry.detail,
                        icon: icon(of: entry)
                    ) {
                        isOpen = false
                        context.navigation.open(entry.page)
                    }
                    .lineLimit(1)
                    .disabled(!context.opens(entry.page))
                }
            }
            if context.acts != nil {
                if !groups.isEmpty { MenuRule() }
                use(LinksWords.useInAChat, writing: nil)
                use(LinksWords.haveAJobUpdateIt, writing: LinksWords.aJobUpdatesIt)
                use(LinksWords.haveAJobReadIt, writing: LinksWords.aJobReadsIt)
            }
        }
    }

    private func use(_ words: AppWords, writing draft: AppWords?) -> some View {
        MenuEntry(words, icon: .plus) {
            isOpen = false
            context.use(inNewChat: artifact, writing: draft)
        }
    }

    private func icon(of entry: ArtifactLinkEntry) -> Icon {
        switch entry.type {
        case nil: .talk
        case .sheet?: .table
        default: .page
        }
    }
}

/// Before a sheet is deleted: the pages that won't work without it.
struct PagesStopWithoutLine: View {
    let sheet: ArtifactId
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let read = ArtifactLinksParams(artifact: sheet)
        // A stack holds the read, since a line with nothing to say is no view.
        VStack(alignment: .leading, spacing: 0) {
            if let stops = pagesStopWithout(sheet: loader.state(Calls.artifactLinks, read)) {
                JobsLineView(stops, role: .askWhy)
            }
        }
        .holdingRead(Calls.artifactLinks, read, in: loader)
    }
}
