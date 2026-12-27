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
    let session: SessionId
    let context: ScreenContext
    @State private var open: OpenArtifact
    @State private var picture: NSImage?

    init(artifact: ArtifactId, session: SessionId, context: ScreenContext) {
        self.session = session
        self.context = context
        _open = State(initialValue: OpenArtifact(artifact, loader: context.source.loader))
    }

    var body: some View {
        content
            .frame(maxWidth: PagePictures.size.width, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            .holdingRead(Calls.artifactGet, open.read, in: context.source.loader)
            .task(id: open.moment) { await open.follow() }
    }

    @ViewBuilder private var content: some View {
        switch open.state {
        case .reading:
            // As high as the card's last line, so the chat moves little.
            Color.clear.frame(height: 44)
        case .gone: Phrase(ArtifactWords.gone, .chatStepAside)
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
        let page = ArtifactPages.text(of: shown)
        return Button {
            context.navigation.openChatPanel(route)
        } label: {
            VStack(spacing: 0) {
                if page != nil { top }
                caption(shown.artifact)
            }
            .background(Palette.bg)
            .clipShape(RoundedRectangle(cornerRadius: Radius.card))
            .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.card)))
        .disabled(!context.opens(route))
        .task(id: page) {
            guard let page else { return picture = nil }
            let taken = await PagePictures.shared.picture(of: page)
            if !Task.isCancelled { picture = taken }
        }
    }

    /// The start of the page as it looks. Its room is there before the
    /// picture is, and stays when none could be taken.
    private var top: some View {
        ZStack {
            Palette.fill
            if let picture { Image(nsImage: picture).resizable() }
        }
        .frame(height: PagePictures.size.height)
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
