// The card of an artifact in a chat: a picture of it, its title and what it
// is. A press opens it beside the chat.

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
            .frame(maxWidth: Self.size.width, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            .holdingRead(Calls.artifactGet, open.read, in: context.source.loader)
            .task(id: open.moment) { await open.follow() }
    }

    @ViewBuilder private var content: some View {
        switch open.state {
        case .reading:
            // As high as the card's last line, so the chat moves little.
            Color.clear.frame(height: 44)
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
        case .shown(let shown): card(shown)
        }
    }

    private func card(_ shown: ShownArtifact) -> some View {
        let route = Route.artifact(session, shown.artifact.id)
        let hasPicture =
            row.mayShow(shown.artifact) && ArtifactWords.type(shown.artifact.type) != nil
        return Button {
            context.navigation.openChatPanel(route)
        } label: {
            VStack(spacing: 0) {
                if hasPicture { top }
                caption(shown.artifact)
            }
            .background(Palette.bg)
            .clipShape(RoundedRectangle(cornerRadius: Radius.card))
            .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.card)))
        .disabled(!context.opens(route))
        .task(id: hasPicture ? shown : nil) {
            guard hasPicture, let html = await ArtifactPages.still(of: shown) else {
                return picture = nil
            }
            let taken = await PagePictures.shared.picture(
                of: PageFonts.added(to: html, look: shown.look), .inChat(shown.artifact.type))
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

    private func caption(_ artifact: Artifact) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            if row.mayShow(artifact) {
                RecordTextView(RecordText(artifact.title), role: .artifactTitle)
            } else {
                Phrase(ArtifactWords.isPrivate, .artifactTitle)
            }
            Spacer(minLength: 0)
            if let type = ArtifactWords.type(artifact.type) {
                Phrase(type, .artifactType).fixedSize()
            }
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inCard)
    }
}
