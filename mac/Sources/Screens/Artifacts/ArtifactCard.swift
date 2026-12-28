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

    var body: some View {
        content
            .frame(
                maxWidth: row.changedIn == nil ? PagePictures.size.width : .infinity,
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
            Color.clear.frame(height: row.changedIn == nil ? 44 : 72)
        case .gone where row.changedIn != nil:
            // The card of the answer that made it says so, once and by name.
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
            if row.changedIn == nil { card(shown) } else { lowCard(shown.artifact) }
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
        let page = ArtifactPages.text(of: shown).map { PageFonts.added(to: $0, look: shown.look) }
        return Button {
            context.navigation.openChatPanel(route)
        } label: {
            AnswerCard {
                VStack(spacing: 0) {
                    if page != nil { top }
                    caption(shown.artifact)
                }
                .clipShape(RoundedRectangle(cornerRadius: Radius.large))
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.large)))
        .disabled(!context.opens(route))
        .task(id: page) {
            guard let page else { return picture = nil }
            let taken = await PagePictures.shared.picture(
                of: page, pageWidth: PagePictures.pageWidth(of: shown.artifact.type))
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
            minWidth: 0, maxWidth: .infinity, minHeight: PagePictures.size.height,
            maxHeight: PagePictures.size.height, alignment: .topLeading
        )
        .clipped()
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
        .accessibilityHidden(true)
    }

    private func caption(_ artifact: Artifact) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            RecordTextView(RecordText(artifact.title), role: .artifactTitle)
            Spacer(minLength: 0)
            if let type = ArtifactWords.type(artifact.type) {
                Phrase(type, .artifactType).fixedSize()
            }
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inCard)
    }
}
