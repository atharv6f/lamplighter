// The menu beside the send button: the model that answers, how much it thinks
// and how long its answers are. The button carries the model's name.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the presses in the menu do.
struct AnswerMenuActions {
    let pick: (ModelPick) -> Void
    let think: (Thinking) -> Void
    let answer: (AnswerStyle) -> Void
    let useForNewChats: (ForNewChats) -> Void
}

/// The menu of an open chat. It stands over the message box, which is at the
/// foot of the page.
struct ChatAnswerMenu: View {
    let menu: AnswerMenu
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        @Bindable var model = chat.model
        AnswerMenuButton(menu: menu, isOpen: $model.isMenuOpen)
            .overlay(alignment: .bottomTrailing) {
                if model.isMenuOpen {
                    AnswerMenuList(
                        menu: menu, typed: $model.typed, actions: actions,
                        close: { chat.model.isMenuOpen = false }
                    )
                    .fixedSize()
                    .offset(y: -Self.lift)
                }
            }
            .onChange(of: recorded) { _, how in
                if let how { chat.answering.recorded(how) }
            }
    }

    private var recorded: HowAnswered? {
        context.source.store.sessions[chat.session].map {
            HowAnswered(thinking: $0.thinking, answers: $0.answers)
        }
    }

    private var actions: AnswerMenuActions {
        AnswerMenuActions(
            pick: { pick in
                Task { await chat.model.pick(pick, standard: menu.standardName) }
            },
            think: { level in Task { await chat.answering.think(level) } },
            answer: { style in Task { await chat.answering.answer(style) } },
            useForNewChats: { new in
                chat.model.isMenuOpen = false
                Task { await chat.forNewChats.use(new) }
            })
    }

    /// The menu's foot stands this far over the button's.
    private static let lift: CGFloat = 38
}

/// The menu of a chat not yet started, whose message box is in the middle of
/// the page.
struct NewChatAnswerMenu: View {
    let menu: AnswerMenu
    @Bindable var answering: NewChatAnswering

    var body: some View {
        AnswerMenuButton(menu: menu, isOpen: $answering.isMenuOpen)
            .menuOverPage(isOpen: answering.isMenuOpen) {
                AnswerMenuList(
                    menu: menu, typed: $answering.typed, actions: actions,
                    close: { answering.isMenuOpen = false })
            }
    }

    private var actions: AnswerMenuActions {
        AnswerMenuActions(
            pick: { pick in Task { await answering.pick(pick, standard: menu.standardName) } },
            think: answering.think, answer: answering.answer,
            useForNewChats: { new in
                answering.isMenuOpen = false
                Task { await answering.forNewChats.use(new) }
            })
    }
}

/// The button: the model's name, and the mark that a menu opens.
private struct AnswerMenuButton: View {
    let menu: AnswerMenu
    @Binding var isOpen: Bool

    var body: some View {
        Button {
            isOpen.toggle()
        } label: {
            // A long name is cut, so the send button keeps its place.
            Group {
                if let model = menu.model {
                    RecordTextView(model, role: .switchLabel)
                } else {
                    Phrase(AnswerMenuWords.choose, .switchLabel)
                }
            }
            .frame(maxWidth: 180, alignment: .trailing)
        }
        .buttonStyle(.modeControl)
        .accessibilityHint(Text(verbatim: AnswerMenuWords.button.text))
    }
}

/// The open menu.
struct AnswerMenuList: View {
    let menu: AnswerMenu
    @Binding var typed: String
    let actions: AnswerMenuActions
    let close: () -> Void
    @Environment(\.heightForMenu) private var height

    var body: some View {
        PageMenu(width: .medium, close: close) {
            if let list = menu.list {
                ModelPickRows(list: list, typed: $typed, tallest: tallest, pick: actions.pick)
                    .disabled(!menu.canPick)
                MenuRule()
            }
            if !menu.levels.isEmpty {
                row(
                    AnswerMenuWords.thinking, AnswerMenuWords.thinkingLevel, menu.levels,
                    picked: menu.how.thinking, pick: actions.think)
            }
            row(
                AnswerMenuWords.answers, AnswerMenuWords.answerStyle, AnswerStyle.known,
                picked: menu.how.answers, pick: actions.answer)
            MenuRule()
            MenuEntry(AnswerMenuWords.useForNewChats) {
                if let new = menu.forNewChats { actions.useForNewChats(new) }
            }
            .disabled(menu.forNewChats == nil)
        }
    }

    private func row<Value: RawRepresentable & Hashable & Sendable>(
        _ name: AppWords, _ words: WordTable<Value>, _ values: [Value], picked: Value,
        pick: @escaping (Value) -> Void
    ) -> some View where Value.RawValue == String {
        VStack(alignment: .leading, spacing: 0) {
            MenuHeading(name)
            Segments(
                name,
                choices: values.compactMap { value in
                    words.words[value].map { (value, $0) }
                }, picked: picked,
                inset: Space.inControl
            ) { value in
                // One that is so already changes no record, which would let
                // the press go.
                if value != picked { pick(value) }
            }
            .padding(.horizontal, Space.inControl)
        }
    }

    /// The models scroll past this height, so the rest of the menu stays in a
    /// small window. They keep room for three.
    private var tallest: CGFloat {
        max(120, min(240, height - Self.besideTheModels))
    }

    /// How tall the menu is without its models: the search, the two rows of
    /// levels, the last entry, and what is between them.
    private static let besideTheModels: CGFloat = 284
}

/// What came of "Use for new chats".
struct NewChatsAfter: View {
    let presses: NewChatsPresses

    var body: some View {
        ModelUseAfter(presses: presses.main)
        if let how = presses.how {
            SettingsActAfter(control: how, confirm: { await how.pressConfirming() })
        }
    }
}
