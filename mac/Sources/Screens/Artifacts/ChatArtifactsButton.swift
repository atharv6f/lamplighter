// "3 artifacts" at a chat's head, which lists what was made in the chat and
// opens any of it beside the chat. In a long chat its card may be far up.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The button and its list. It is drawn once the chat made something, and
/// holds the read of the list while the chat is open.
struct ChatArtifactsButton: View {
    let session: SessionId
    /// The artifact open beside the chat, if any.
    let shown: ArtifactId?
    let context: ScreenContext
    @State private var isOpen: Bool

    /// How tall the names stand before they scroll.
    private let tallest: CGFloat = 360

    /// A picture's fixture may hold the list open.
    init(session: SessionId, shown: ArtifactId?, context: ScreenContext) {
        self.session = session
        self.shown = shown
        self.context = context
        _isOpen = State(initialValue: context.local["chat.artifacts_open"] == .bool(true))
    }

    private var read: ArtifactOfChatParams { ArtifactOfChatParams(session: session) }

    var body: some View {
        let loader = context.source.loader
        let made = chatArtifacts(loader.state(Calls.artifactOfChat, read))
        // A stack holds the read, since a button that isn't there is no view.
        HStack(spacing: 0) {
            if !made.isEmpty {
                CountButton(
                    icon: .artifacts, words: ArtifactWords.count(made.count), isOpen: $isOpen,
                    opensToward: .topTrailing
                ) { list(made) }
            }
        }
        .holdingRead(Calls.artifactOfChat, read, in: loader)
    }

    private func list(_ made: [ChatArtifact]) -> some View {
        PageMenu(close: { isOpen = false }) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(made) { entry($0) }
                }
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(maxHeight: tallest)
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func entry(_ artifact: ChatArtifact) -> some View {
        MenuEntry(
            label: Text(
                MarkedTextView.leadingOutside(
                    RecordTextView.drawn(artifact.title),
                    source: artifact.isOutside ? .outside : .model,
                    outsideLabel: ShellWords.fromOutside)),
            detail: ArtifactWords.type(artifact.type), icon: .of(artifact.type),
            mark: artifact.id == shown ? .chosen : .none
        ) {
            isOpen = false
            context.navigation.openChatPanel(artifact.page)
        }
        .lineLimit(1)
        .disabled(!context.opens(artifact.page))
    }
}

extension Icon {
    /// The icon of a type of artifact. One this app doesn't know yet has that
    /// of artifacts in general.
    static func of(_ type: ArtifactType) -> Icon {
        switch type {
        case .document: .document
        case .sheet: .sheet
        case .slides: .slides
        case .page: .webPage
        case .whiteboard: .whiteboard
        default: .artifacts
        }
    }
}
