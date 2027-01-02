// What a chat or one answer read from and took, in the panel beside the chat:
// a whole chat's own panel, and the parts an answer's panel shares with it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A whole chat's details. Pressing a message opens that answer's.
struct WholeChatPanel: View {
    let use: ChatUse
    let session: SessionId
    let context: ScreenContext
    let close: () -> Void

    var body: some View {
        SidePanel(
            ChatWords.details, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
            width: .narrow, close: close
        ) {
            ChatCreatedPart(created: use.created, session: session, context: context)
            ChatSourcesPart(sources: use.sources)
            LabelledPart(ChatWords.usage) {
                ChatFiguresView(use: use)
                if !use.answers.isEmpty {
                    AnswersView(use: use, session: session, context: context)
                }
            }
            if context.showsDeveloper {
                PhoenixLink(
                    port: tracePort(context.source.loader), context: context, page: .chat(session)
                )
                // What a press on another chat came to is not said of this one.
                .id(session)
            }
        }
    }
}

/// What each answer of a chat took, under a row that opens them.
private struct AnswersView: View {
    let use: ChatUse
    let session: SessionId
    let context: ScreenContext
    @State private var open: Bool

    init(use: ChatUse, session: SessionId, context: ScreenContext) {
        self.use = use
        self.session = session
        self.context = context
        // A picture's fixture may hold them open.
        _open = State(initialValue: context.local["chat.answers_open"] == .bool(true))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                open.toggle()
            } label: {
                HStack(spacing: Space.related) {
                    Phrase(title, .chatClosedTitle)
                    Spacer(minLength: 0)
                    IconView(.down, size: .size13).foregroundStyle(Palette.ink3)
                        .rotationEffect(.degrees(open ? 180 : 0))
                }
                .padding(.vertical, Space.related)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .accessibilityValue(Text(verbatim: open ? ChatWords.shown.text : ChatWords.closed.text))
            if open {
                ForEach(use.answers, id: \.run) { answer in row(answer) }
                if use.olderAnswers > 0 {
                    Phrase(UseWords.more(use.olderAnswers), .chatQuiet)
                }
            }
        }
    }

    private var title: AppWords {
        use.answersCost ? ChatWords.costByMessage : ChatWords.timeByMessage
    }

    private func row(_ answer: ChatUseAnswer) -> some View {
        Button {
            context.navigation.openChatPanel(.runDetails(session, answer.run))
        } label: {
            FigureLine(value: answer.took) {
                if let said = answer.said {
                    MarkedTextView(
                        inRow: said, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                } else {
                    Phrase(ChatWords.noMessage, .chatDetailText)
                }
            }
            .padding(.vertical, Space.related)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .disabled(!context.opens(.runDetails(session, answer.run)))
    }
}

/// What it made. Pressing one opens it beside the chat.
struct ChatCreatedPart: View {
    let created: [ChatCreated]
    let session: SessionId
    let context: ScreenContext

    var body: some View {
        if !created.isEmpty {
            LabelledPart(ChatWords.created) {
                VStack(alignment: .leading, spacing: Space.related) {
                    ForEach(created, id: \.artifact) { made in row(made) }
                }
            }
        }
    }

    private func row(_ made: ChatCreated) -> some View {
        let page = Route.artifact(session, made.artifact)
        return Button {
            context.navigation.openChatPanel(page)
        } label: {
            DetailRow(icon: .artifacts) {
                MarkedTextView(
                    inRow: made.title, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .disabled(!context.opens(page))
    }
}

/// Where it read from: the first three, and the rest once asked for.
struct ChatSourcesPart: View {
    let sources: [ChatSource]
    @State private var all = false
    private let firstShown = 3

    var body: some View {
        if !sources.isEmpty {
            LabelledPart(ChatWords.sources) {
                let shown = all ? sources : Array(sources.prefix(firstShown))
                VStack(alignment: .leading, spacing: Space.related) {
                    ForEach(Array(shown.enumerated()), id: \.offset) { _, source in
                        DetailRow(icon: source.kind.icon) { SourceName(source: source) }
                    }
                    if shown.count < sources.count {
                        TextLink(UseWords.more(sources.count - shown.count)) { all = true }
                    }
                }
            }
        }
    }
}

/// "4 emails, Gmail: Personal".
private struct SourceName: View {
    let source: ChatSource

    var body: some View {
        HStack(spacing: 0) {
            if let before = source.before {
                Phrase(before + ", ", .chatDetailText).fixedSize()
            }
            MarkedTextView(
                inRow: source.name, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
            if let after = source.after {
                Phrase(", " + after, .chatDetailText).fixedSize()
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// The cost, the time and the wait, then the models that worked, and how much
/// they thought.
struct ChatFiguresView: View {
    let use: ChatUse

    var body: some View {
        ForEach(use.figures, id: \.name) { figure in
            FigureLine(value: figure.value) { Phrase(figure.name, .chatDetailText) }
        }
        ForEach(Array(use.models.enumerated()), id: \.offset) { place, model in
            HStack(spacing: Space.related) {
                // Only the first line says what the names are.
                if place == 0 { Phrase(ChatWords.model, .chatDetailText).fixedSize() }
                Spacer(minLength: 0)
                RecordTextView(model.name, role: .detailCount)
            }
            .accessibilityElement(children: .combine)
        }
        if let thinking = use.thinking {
            FigureLine(value: thinking) { Phrase(AnswerMenuWords.thinking, .chatDetailText) }
        }
    }
}

/// A name with its number at the end of the line.
struct FigureLine<Name: View>: View {
    let value: AppWords
    @ViewBuilder let name: Name

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            name.lineLimit(1).frame(maxWidth: .infinity, alignment: .leading)
            Phrase(value, .detailCount).monospacedDigit().fixedSize()
        }
        .accessibilityElement(children: .combine)
    }
}

extension ChatViews {
    /// The chat's details, from its menu.
    @MainActor static let detailsMenu = PartViewLine(line: ChatRoutes.detailsMenu) { context in
        AnyView(ChatMenuDetails(context: context))
    }
}

/// "Details" in the chat's menu.
private struct ChatMenuDetails: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part, context.opens(.chatDetails(part.session)),
            !ChatsInOrderWindow.of(context.navigation, local: context.local).movingChat
        {
            MenuEntry(ChatWords.details) {
                part.closeMenu()
                context.navigation.openChatPanel(.chatDetails(part.session))
            }
        }
    }
}

extension ScreenContext {
    /// Whether the app shows what only a developer needs. A picture's fixture
    /// may ask for it.
    @MainActor var showsDeveloper: Bool {
        services.switches.value(of: .showDeveloper)
            || local["shell.shows_developer"] == .bool(true)
    }
}
