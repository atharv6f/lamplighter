// "Try again" under the newest answer, and its menu: more thinking, fewer
// words, the reasons, or another model. When the answer changed something, the
// menu holds the same tick as a message being changed, to undo that first.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The press under the answer, which opens the menu.
struct TryAgainPress: View {
    let line: RunLine
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        Button {
            chat.openAgain(line)
        } label: {
            PressWords(AnswerAgainWords.tryAgain, icon: .tryAgain)
        }
        .buttonStyle(.press(.link))
        // The words typed in a message being changed would be lost.
        .disabled(chat.edit != nil)
        .menuOverPage(isOpen: open != nil, edge: .leading) {
            if let open { TryAgainMenu(again: open, chat: chat, context: context) }
        }
    }

    private var open: AnswerAgain? {
        chat.again.flatMap { $0.run == line.run ? $0 : nil }
    }
}

/// The open menu: the ways, the models, or what waits for a yes.
private struct TryAgainMenu: View {
    let again: AnswerAgain
    let chat: OpenChat
    let context: ScreenContext
    /// Whether the owner opened the list of what was changed since, or put it
    /// away. Nil until they do.
    @State private var opened: Bool?

    var body: some View {
        PageMenu(width: .medium, close: chat.closeAgain) {
            Group {
                if let asked = again.asked {
                    SendsOutQuestion(
                        way: asked.way, sends: asked.sends, chat: chat, context: context)
                } else if again.picksModel, let models = again.models {
                    MenuBack(AnswerAgainWords.anotherModel) { again.picksModel = false }
                    ModelPickRows(list: models, typed: .constant("")) { pick in
                        if case .named(let name) = pick { go(.by(name)) }
                    }
                } else {
                    ways
                }
                if let since = again.since { changes(since) }
            }
            .disabled(again.isSending)
            if let refusal = again.refusal {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                    MarkedTextView(refusal, role: .notice, outsideLabel: ShellWords.fromOutside)
                }
                .padding(Space.blocks)
            }
        }
        .holdingChanges(since: again.since, of: chat.session, in: context.source)
        .holdingSkills(in: context.source.loader)
    }

    @ViewBuilder private var ways: some View {
        ForEach(again.ways, id: \.self) { way in
            MenuEntry(AnswerAgainWords.way(way)) { go(way) }
        }
        if again.models != nil {
            MenuEntry(AnswerAgainWords.anotherModel, mark: .opens) { again.picksModel = true }
        }
    }

    private func changes(_ since: ChangesSince) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ChangesSinceTick(since: since, isSending: again.isSending, opened: $opened)
            ChangesSinceList(since: since, isOpen: opened)
        }
        .padding(.horizontal, Space.blocks)
        .padding(.bottom, Space.related)
    }

    private func go(_ way: AnswerWay) {
        Task { await chat.tryAgain(way) }
    }
}

/// Before more is sent to a paid model than was: whom it is sent to.
private struct SendsOutQuestion: View {
    let way: AnswerWay
    let sends: AnswerSendsOut
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                if sends.isWholeChat {
                    AccountLineView(SendingWords.wholeChat(to: sends.paid), role: .itemTitle)
                    if let also = keptThingsRead(context.links(of: chat.session)) {
                        JobsLineView(also, role: .note)
                    }
                }
                if let linked = sends.linked { JobsLineView(linked, role: .note) }
            }
            HStack(spacing: Space.related) {
                Button(SendingWords.cancel.text) { chat.again?.takeBack() }
                    .buttonStyle(.canvas(.line, height: .small))
                Button {
                    Task { await chat.sendOutAgain() }
                } label: {
                    yes.lineLimit(1)
                }
                .buttonStyle(.canvas(.ink, height: .small))
            }
        }
        .padding(Space.blocks)
    }

    private var yes: Text {
        guard case .by = way else { return Text(verbatim: ChatWords.send.text) }
        // One plain text, which takes the button's own colour.
        return Text(
            AttributedString(NoAnswerWords.use.text) + RecordTextView.drawn(sends.paid.model))
    }
}
