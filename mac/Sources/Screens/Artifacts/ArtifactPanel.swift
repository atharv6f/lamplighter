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
    private let loader: ReadLoader
    private let acts: ActRunner?

    init(artifact: ArtifactId, context: ScreenContext, close: @escaping () -> Void) {
        self.close = close
        loader = context.source.loader
        acts = context.acts
        _open = State(initialValue: OpenArtifact(artifact, loader: context.source.loader))
    }

    var body: some View {
        VStack(spacing: 0) {
            // Its menu opens over the page.
            head.zIndex(1)
            content.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .background(Palette.bg)
        .overlay(alignment: .leading) { Rectangle().fill(Palette.line).frame(width: 1) }
        .accessibilityElement(children: .contain)
        .holdingRead(Calls.artifactGet, open.read, in: loader)
        .task(id: open.moment) { await open.follow() }
    }

    private var head: some View {
        HStack(spacing: Space.inCard) {
            if case .shown(let shown) = open.state {
                RecordTextView(RecordText(shown.artifact.title), role: .artifactTitle)
            }
            Spacer(minLength: 0)
            if case .shown(let shown) = open.state {
                SaveAsMenu(files: files(of: shown))
            }
            IconButton(.close, ChatWords.closePanel, tip: ChatWords.closePanelTip, action: close)
        }
        .frame(height: 56)
        .padding(.leading, Space.parts)
        .padding(.trailing, Space.cards)
        .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }

    private func files(of shown: ShownArtifact) -> [ArtifactFileKind] {
        let fromService = ArtifactFileKind.fromService(shown, loader: loader)
        guard shown.artifact.type == .document else { return fromService }
        let paper = ArtifactFileKind("PDF", of: shown.artifact, ending: "pdf") {
            let html = DocumentPage.text(
                of: shown.parts, look: shown.look, version: shown.version)
            return await PaperFile.pdf(
                of: PageFonts.added(to: html, look: shown.look), on: shown.look.pageColor)
        }
        return fromService + [paper]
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
            if shown.artifact.type == .sheet {
                ScriptedPageView(
                    shown: shown,
                    onPage: SheetOnPage(shown, loader: loader, acts: acts) { [open] in
                        await open.tryAgain()
                    })
            } else if shown.artifact.type == .document, let acts {
                ScriptedPageView(
                    shown: shown,
                    onPage: DocumentOnPage(shown, acts: acts) { [open] in
                        await open.tryAgain()
                        return if case .shown(let now) = open.state { now } else { nil }
                    })
            } else if let html = ArtifactPages.text(of: shown) {
                WalledPageView(html: PageFonts.added(to: html, look: shown.look))
            } else {
                Phrase(ArtifactWords.cannotShowYet, .chatDetailText)
            }
        }
    }
}
