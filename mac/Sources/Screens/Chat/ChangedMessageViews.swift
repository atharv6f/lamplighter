// The owner's message changed after it was sent: the controls under it, the
// box it is changed in, where it stands, and the bar in place of the
// composer while an earlier version of the chat is read.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Under a message of the owner's: the arrows between its versions, once it
/// has some, then "Edit" and "Copy".
struct MessageTools: View {
    let message: MessageRow
    let chat: OpenChat
    @Environment(\.ground) private var ground

    var body: some View {
        HStack(spacing: Space.inCard) {
            if let versions = message.versions {
                HStack(spacing: Space.inControl) {
                    arrow(.back, ChatWords.earlierVersion, to: versions.earlier)
                    Phrase(ChatWords.version(versions), TextRole.chatPress.on(ground))
                        .monospacedDigit()
                    arrow(.chev, ChatWords.laterVersion, to: versions.later)
                }
            }
            if message.canChange, chat.sends != nil {
                Button {
                    chat.change(ItemId(rawValue: message.id))
                } label: {
                    PressWords(ChatWords.change, icon: .edit)
                }
                .buttonStyle(.press(.link))
            }
            if message.hasWords {
                CopyButton(text: { copied }) { icon, words in
                    PressWords(words, icon: icon)
                }
                .buttonStyle(.press(.link))
            }
        }
        // In from the bubble's corner, which is round.
        .padding(.trailing, Space.blocks)
    }

    /// A line for each thing the owner said.
    private var copied: String {
        message.said.compactMap { words in
            if case .saved(let text) = words { MarkedTextView.copy(of: text) } else { nil }
        }.joined(separator: "\n")
    }

    private func arrow(_ icon: Icon, _ words: AppWords, to version: ItemId?) -> some View {
        IconButton(icon, words, size: .small) {
            if let version { chat.show(version: version) }
        }
        .disabled(version == nil)
    }
}

/// The words of a quiet press in the talk, such as "Copy" under an answer, with
/// room around them to hit.
struct PressWords: View {
    let words: AppWords
    let icon: Icon?
    @Environment(\.ground) private var ground

    init(_ words: AppWords, icon: Icon? = nil) {
        self.words = words
        self.icon = icon
    }

    var body: some View {
        Phrase(words, TextRole.chatPress.on(ground), icon: icon)
            .frame(minHeight: StepLayout.lineHeight)
            .contentShape(Rectangle())
    }
}

/// The box a message is changed in: its links, images and files, its words, and under them
/// why the service did not take it, when it did not.
struct MessageEditBox: View {
    @Bindable var edit: MessageEdit
    let chat: OpenChat
    let context: ScreenContext
    /// Whether the owner opened the list of what was changed since, or put it
    /// away. Nil until they do.
    @State private var opened: Bool?
    @Environment(\.ground) private var ground

    /// The box. A picture's fixture may hold the list of the changes open.
    init(edit: MessageEdit, chat: OpenChat, context: ScreenContext) {
        self.edit = edit
        self.chat = chat
        self.context = context
        _opened = State(
            initialValue: context.local["chat.changes_open"] == .bool(true) ? true : nil)
    }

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
            if let since = edit.since { ChangesSinceList(since: since, isOpen: opened) }
            if let refusal = edit.refusal {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                    MarkedTextView(
                        refusal, role: TextRole.notice.on(ground),
                        outsideLabel: ShellWords.fromOutside)
                }
            }
        } choice: {
            if let since = edit.since {
                ChangesSinceTick(since: since, isSending: edit.isSending, opened: $opened)
            }
        } buttons: {
            Button(ChallengeWords.cancel.text) { chat.cancelChange() }
                .buttonStyle(.canvas(.soft))
                .keyboardShortcut(.cancelAction)
            Button(ChatWords.send.text, action: send)
                .buttonStyle(.canvas(.ink))
                .disabled(!edit.canSend)
        }
        .environment(\.composerAddedWords, edit.added)
        .holdingChanges(since: edit.since, of: chat.session, in: context.source)
        .holdingSkills(in: context.source.loader)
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
