// An artifact beside its chat: its title, Close, and its page behind the
// walls, or the words in its place.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// An artifact beside its chat.
struct ArtifactPanel: View {
    /// The most the chat takes beside an artifact, which has the rest.
    static let chatWidth: CGFloat = 420

    let close: () -> Void
    @State private var open: OpenArtifact
    @State private var slides = SlidesShown()
    private let loader: ReadLoader

    init(artifact: ArtifactId, context: ScreenContext, close: @escaping () -> Void) {
        self.close = close
        loader = context.source.loader
        _open = State(initialValue: OpenArtifact(artifact, loader: context.source.loader))
    }

    var body: some View {
        VStack(spacing: 0) {
            head
            content.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(Palette.bg)
        .overlay(alignment: .leading) { Rectangle().fill(Palette.line).frame(width: 1) }
        .accessibilityElement(children: .contain)
        .holdingRead(Calls.artifactGet, open.read, in: loader)
        .task(id: open.firstPiece) { await open.readTheRest() }
    }

    /// The text of the page, when the artifact is slides.
    private var slidesText: String? {
        guard case .shown(let shown) = open.state, shown.artifact.type == .slides else {
            return nil
        }
        return ArtifactPages.text(of: shown)
    }

    private var head: some View {
        HStack(spacing: Space.inCard) {
            if case .shown(let shown) = open.state {
                RecordTextView(RecordText(shown.artifact.title), role: .artifactTitle)
            }
            Spacer(minLength: 0)
            if let html = slidesText { SlidesHead(html: html, shown: slides) }
            IconButton(.close, ChatWords.closePanel, tip: ChatWords.closePanelTip, action: close)
        }
        .frame(height: 56)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }

    @ViewBuilder private var content: some View {
        switch open.state {
        case .reading: Color.clear
        case .gone: Phrase(ArtifactWords.gone, .chatDetailText)
        case .couldNotRead:
            VStack(spacing: Space.related) {
                Phrase(ArtifactWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await open.tryAgain() } }
            }
        case .shown(let shown):
            if let html = slidesText {
                SlidesView(html: html, shown: slides)
            } else if let html = ArtifactPages.text(of: shown) {
                WalledPageView(html: html)
            } else {
                Phrase(ArtifactWords.cannotShowYet, .chatDetailText)
            }
        }
    }
}
