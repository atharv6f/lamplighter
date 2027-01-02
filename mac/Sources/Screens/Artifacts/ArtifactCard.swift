// The card of an artifact in a chat, which opens it beside the chat. Under the
// answer that made it: a picture of it, its title and what it is. Under an
// answer that only changed it: a low card like that of any other change.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The card of an artifact in a chat.
struct ArtifactCard: View {
    let row: ArtifactRow
    let session: SessionId
    let context: ScreenContext
    @State private var open: OpenArtifact
    @State private var picture: NSImage?

    init(row: ArtifactRow, session: SessionId, context: ScreenContext) {
        self.row = row
        self.session = session
        self.context = context
        _open = State(initialValue: OpenArtifact(row.id, loader: context.source.loader))
    }

    /// Every type's picture has the same place.
    private static let size = PictureSize.inChat(.document)

    var body: some View {
        content
            .frame(
                maxWidth: row.changedBy == nil ? Self.size.width : .infinity,
                alignment: .leading
            )
            .frame(maxWidth: .infinity, alignment: .leading)
            .holdingRead(Calls.artifactGet, open.read, in: context.source.loader)
            .task(id: open.moment) { await open.follow() }
    }

    @ViewBuilder private var content: some View {
        switch open.state {
        case .reading:
            // As high as the low card or the last line of the other, so the
            // chat moves little.
            Color.clear.frame(height: row.changedBy == nil ? 44 : 72)
        case .gone where row.changedBy != nil:
            // The answer that made it says so, once and by name. Nothing here
            // names one that another chat made.
            EmptyView()
        case .gone:
            VStack(alignment: .leading, spacing: Space.inControl) {
                if let title = row.madeAs {
                    MarkedTextView(
                        inRow: title, role: .chatStepAside, outsideLabel: ShellWords.fromOutside)
                }
                Phrase(ArtifactWords.gone, .chatStepAside)
            }
        case .couldNotRead:
            HStack(spacing: Space.related) {
                Phrase(ArtifactWords.couldNotRead, .chatStepAside)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await open.tryAgain() } }
            }
        case .shown(let shown):
            if row.changedBy == nil { card(shown) } else { lowCard(shown.artifact) }
        }
    }

    private func lowCard(_ artifact: Artifact) -> some View {
        AnswerCard {
            TileRow {
                Tile(artifact.type == .sheet ? .table : .page, .own)
            } title: {
                RecordTextView(RecordText(artifact.title), role: .chatCardTitle)
            } detail: {
                Phrase(ArtifactWords.changed(artifact.type), .itemDetail)
            } trailing: {
                let route = Route.artifact(session, artifact.id)
                Button(ArtifactWords.open.text) { context.navigation.openChatPanel(route) }
                    .buttonStyle(.canvas(.soft))
                    .disabled(!context.opens(route))
            }
        }
    }

    private func card(_ shown: ShownArtifact) -> some View {
        let route = Route.artifact(session, shown.artifact.id)
        let hasPicture = ArtifactPages.looksRightStill(shown)
        return Button {
            context.navigation.openChatPanel(route)
        } label: {
            AnswerCard {
                VStack(spacing: 0) {
                    if hasPicture { top }
                    ArtifactCaption(
                        title: shown.artifact.title,
                        type: shown.namedTab == nil
                            ? ArtifactWords.type(shown.type) : TabWords.count(shown.tabs.count))
                }
                .clipShape(RoundedRectangle(cornerRadius: Radius.large))
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.large)))
        .disabled(!context.opens(route))
        .task(id: hasPicture ? shown : nil) {
            guard hasPicture, let html = await ArtifactPages.still(of: shown) else {
                return picture = nil
            }
            let taken = await PagePictures.shared.picture(
                of: PageFonts.added(to: html, look: shown.look), .inChat(shown.type))
            if !Task.isCancelled { picture = taken }
        }
    }

    /// The start of the page as it looks. Its room is there before the
    /// picture is, and stays when none could be taken.
    private var top: some View {
        ZStack(alignment: .topLeading) {
            Palette.fill
            // Beside an open artifact the card is a little narrower than the
            // picture, whose right edge is then cut off.
            if let picture { Image(nsImage: picture).fixedSize() }
        }
        .frame(
            minWidth: 0, maxWidth: .infinity, minHeight: Self.size.height,
            maxHeight: Self.size.height, alignment: .topLeading
        )
        .clipped()
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
        .accessibilityHidden(true)
    }
}

/// The last line of an artifact's card: its title and what it is.
struct ArtifactCaption: View {
    /// How much of a title must show beside what the artifact is.
    private static let leastTitle: CGFloat = 80

    let title: String
    let type: AppWords?

    var body: some View {
        // Beside an open artifact in a narrow window the card has no room for
        // both, and the title is what tells one card from another.
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
                cutTitle
                if let type { Phrase(type, .artifactType) }
            }
            cutTitle
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inCard)
    }

    /// The title, as wide as there is room for. The width it likes is only the
    /// least it needs, so that a long title doesn't leave out what it is.
    private var cutTitle: some View {
        RecordTextView(RecordText(title), role: .artifactTitle)
            .lineLimit(1)
            .frame(
                minWidth: 0, idealWidth: Self.leastTitle, maxWidth: .infinity,
                alignment: .leading)
    }
}
