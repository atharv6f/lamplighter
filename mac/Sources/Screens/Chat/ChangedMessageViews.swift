// The owner's message changed after it was sent: the controls under it, the
// box it is changed in, where it stands, and the bar in place of the
// composer while an earlier version of the chat is read.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Under a message of the owner's: copy and the pencil, then the arrows
/// between its versions, once it has some, which stay at the edge.
struct MessageTools: View {
    let message: MessageRow
    let chat: OpenChat
    /// Whether the pointer is on the message.
    let pointed: Bool
    @FocusState private var focused: Tool?
    @Environment(\.ground) private var ground

    /// The controls that show only while they are needed.
    private enum Tool {
        case copy, change
    }

    /// The room between a message and the next row, which the controls fill.
    static let height = Space.cards

    var body: some View {
        HStack(spacing: Space.inControl) {
            Group {
                if message.hasWords, case .saved(let text) = message.text {
                    CopyButton(text: { MarkedTextView.copy(of: text) }) { icon, words in
                        IconView(icon, size: .size15)
                            .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
                            .padding(Space.inControl)
                            .contentShape(Rectangle())
                            .help(Text(verbatim: words.text))
                    }
                    .buttonStyle(.press(.mark(radius: Radius.small)))
                    .focused($focused, equals: .copy)
                }
                if message.canChange, chat.sends != nil {
                    IconButton(.edit, ChatWords.change, size: .small) {
                        chat.change(ItemId(rawValue: message.id))
                    }
                    .focused($focused, equals: .change)
                }
            }
            .opacity(pointed || focused != nil ? 1 : 0)
            if let versions = message.versions {
                arrow(.back, ChatWords.earlierVersion, to: versions.earlier)
                Phrase(ChatWords.version(versions), TextRole.chatLine.on(ground))
                arrow(.chev, ChatWords.laterVersion, to: versions.later)
            }
        }
        .frame(height: Self.height)
    }

    private func arrow(_ icon: Icon, _ words: AppWords, to version: ItemId?) -> some View {
        IconButton(icon, words, size: .small) {
            if let version { chat.show(version: version) }
        }
        .disabled(version == nil)
    }
}

/// The box a message is changed in: its links, images and files, its words, and under them
/// why the service did not take it, when it did not.
struct MessageEditBox: View {
    @Bindable var edit: MessageEdit
    let chat: OpenChat
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        MessageBox(ChatWords.yourMessage, text: $edit.text, onReturn: send) {
            if !edit.links.isEmpty {
                LinkChipsRow(
                    links: edit.links, loader: context.source.loader,
                    remove: edit.remove(link:))
            }
            if !edit.attachments.isEmpty {
                AttachmentsView(
                    attachments: edit.attachments, files: context.source.imageFiles,
                    remove: edit.remove(_:))
            }
        } note: {
            SentOutLine(line: chat.changeSendsOut)
            if let since = edit.since {
                ChangesSinceView(since: since, isSending: edit.isSending, context: context)
            }
            if let refusal = edit.refusal {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                    MarkedTextView(
                        refusal, role: TextRole.notice.on(ground),
                        outsideLabel: ShellWords.fromOutside)
                }
            }
        } buttons: {
            Button(ChallengeWords.cancel.text) { chat.cancelChange() }
                .buttonStyle(.canvas(.line, height: .small))
                .keyboardShortcut(.cancelAction)
            Button(ChatWords.send.text, action: send)
                .buttonStyle(.canvas(.ink, height: .small))
                .disabled(!edit.canSend)
        }
        .holdingChanges(since: edit.since, of: chat.session, in: context.source)
        .composerTakesTheKeyboard()
        // A file pasted on the page goes with the composer's message, and
        // this one keeps its own.
        .environment(\.composerFilePaste, nil)
    }

    private func send() {
        Task { await chat.sendChange() }
    }
}

/// In place of the composer while the owner reads an earlier version.
struct EarlierVersionBar: View {
    let toLatest: () -> Void
    @Environment(\.ground) private var ground

    var body: some View {
        HStack(spacing: Space.inCard) {
            Phrase(ChatWords.earlierVersion, TextRole.note.on(ground))
            Spacer(minLength: 0)
            Button(ChatWords.backToLatest.text, action: toLatest)
                .buttonStyle(.canvas(.line, height: .small))
        }
        .padding(Space.blocks)
        .padding(.leading, Space.inControl)
        .overlay(
            RoundedRectangle(cornerRadius: Radius.large)
                .strokeBorder(ground == .night ? Palette.nline : Palette.line)
        )
    }
}
