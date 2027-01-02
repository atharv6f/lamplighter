// What every settings page draws the same way: a read that could not be
// read, with its "Try again"; the card of an act's challenge with the lines
// after the act; and a value the app may not know.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// In place of what could not be read: the words, and "Try again".
struct SettingsNotRead: View {
    let tryAgain: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain) { tryAgain() }
        }
    }
}

/// Under the control that pressed an act: the card of the service's
/// challenge, then the lines after the act with the presses they offer.
struct SettingsActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    /// The card's confirming press, through the page's presses.
    let confirm: @MainActor () async -> Void
    /// "Try again" after a refusal: the page's own press again. Nil where
    /// the owner presses again by changing what they typed.
    var pressAgain: (@MainActor () async -> Void)? = nil

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state,
                confirm: { Task { await confirm() } }, cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: drawn) { offer in
                switch offer {
                case .pressAgain: Task { await pressAgain?() }
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}

extension SettingsActAfter {
    /// The presses after an act this page draws.
    fileprivate var drawn: Set<ActOffer> {
        pressAgain == nil
            ? [.tryAgain, .seeWhatWasSaved] : [.pressAgain, .tryAgain, .seeWhatWasSaved]
    }
}

/// A record's text in a settings row, in the typeface of the words beside it.
/// Elsewhere a command, a host or an id is set in mono. A settings page is one
/// column of short rows, where a second typeface reads as a mistake.
struct SettingsRecord: View {
    let text: RecordText
    let role: TextRole

    init(_ text: RecordText, role: TextRole) {
        self.text = text
        self.role = role
    }

    var body: some View {
        // Drawn as everywhere, so an unseen character or a letter that only
        // looks like another still shows its mark.
        Text(RecordTextView.drawn(text)).role(role)
    }
}

/// A value of a list: the app's words for it, or its own text.
struct SettingsShown: View {
    let value: ShownValue
    let role: TextRole

    init(_ value: ShownValue, role: TextRole) {
        self.value = value
        self.role = role
    }

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): SettingsRecord(text, role: role)
        }
    }
}

extension MaySend {
    /// Whether the control is drawn at all.
    var drawn: Bool { self != .leftOut }
}

extension ActState {
    /// The button's look for an act in this state.
    var button: ActButtonState { self == .sending ? .sending : .ready }
}

/// A row with a switch at its right.
struct SettingsSwitchRow: View {
    let name: AppWords
    var detail: AppWords?
    let isOn: Bool
    /// What flipping it does. The switch moves once `isOn` does.
    let flip: @MainActor (Bool) -> Void

    var body: some View {
        SettingsRow(name, detail: detail) {
            Toggle(isOn: Binding(get: { isOn }, set: { flip($0) })) {
                Text(verbatim: name.text)
            }
            .toggleStyle(.canvasSwitch)
            .labelsHidden()
        }
    }
}

/// A choice at the right of its row: what is chosen, with a mark that opens
/// the choices in a menu under it.
struct SettingsPicker<Value: Hashable>: View {
    /// The words at the right: the choice as it stands.
    let shown: ShownValue
    /// The choices, in the menu's order, with their words.
    let choices: [(value: Value, words: AppWords)]
    /// The one chosen now, ticked in the menu.
    let chosen: Value?
    /// What VoiceOver calls the choice. Else it reads the words of it.
    var spoken: AttributedString?
    /// What picking one does.
    let pick: (Value) -> Void
    @State private var open = false

    var body: some View {
        Button {
            open.toggle()
        } label: {
            SettingsShown(shown, role: .settingValue)
        }
        .buttonStyle(.settingChoice)
        .accessibilityLabel(Text(spoken ?? AttributedString()), isEnabled: spoken != nil)
        .menuOverPage(isOpen: open) {
            PageMenu(close: { open = false }) {
                ForEach(choices.indices, id: \.self) { index in
                    let choice = choices[index]
                    MenuEntry(choice.words, mark: choice.value == chosen ? .chosen : .none) {
                        open = false
                        pick(choice.value)
                    }
                }
            }
        }
    }
}

/// What a settings control that runs a Mac step says at each stage.
struct SettingsStepWords {
    /// The card's words, asked before the step runs.
    let card: AppWords
    /// The card's control that runs the step.
    let confirm: AppWords
    /// While it runs.
    let running: AppWords
    /// When it ended well.
    let done: AppWords
}

extension SettingsStepWords {
    /// What the update of Lamplighter says, on each page that runs it.
    static func update(_ stage: SettingsStepStage) -> SettingsStepWords {
        SettingsStepWords(
            card: SetGeneralWords.updateCard, confirm: SetGeneralWords.updateConfirm,
            running: SetGeneralWords.updating, done: SetGeneralWords.updated(stage))
    }
}

/// Under an update that put a new app in place: the control that opens it.
struct UpdateReopen: View {
    let context: ScreenContext
    @State private var refused = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if context.acts?.holdsUnsent == true {
                Phrase(SetGeneralWords.losesUnsent, .note)
            }
            Button(SetGeneralWords.reopen.text) {
                Task { refused = await !context.services.reopenApp() }
            }
            .buttonStyle(.canvas(.ink, height: .small))
            if refused {
                Phrase(SetGeneralWords.notReopened, .note)
            }
        }
    }
}

extension View {
    /// Opens the new app as soon as an update has put it in place, while the
    /// owner waits on the page that runs the update. A message they have not
    /// sent would be lost, and on another page they may be writing one, so
    /// then it waits for `UpdateReopen`.
    func reopens(onNewAppOf update: SettingsStepControl, _ context: ScreenContext?) -> some View {
        onChange(of: update.newAppIsIn) { _, isIn in
            guard isIn, let context, context.acts?.holdsUnsent != true else { return }
            Task { _ = await context.services.reopenApp() }
        }
    }
}

/// A control that runs a Mac step behind a card: the first press shows the
/// card, and only the card's own control runs the step.
struct SettingsStepButton: View {
    let words: AppWords
    /// `.remove` for a step that takes away what cannot be had back.
    let kind: ButtonKind
    let stage: SettingsStepStage
    /// The first press: the card asks for the second.
    let ask: @MainActor () -> Void

    var body: some View {
        Button(words.text) { ask() }
            .buttonStyle(.canvas(kind, height: .small))
            .disabled(stage == .asking || stage == .running)
    }
}

/// A choice in a step's card, off or on.
struct SettingsTick {
    let words: AppWords
    let isOn: Binding<Bool>
}

/// Under a step's row: its card while it asks, then the step while it runs
/// and how it ended.
struct SettingsStepAfter: View {
    let stage: SettingsStepStage
    let words: SettingsStepWords
    /// The card's control: the step runs.
    let confirm: @MainActor () async -> Void
    /// The card's other control: nothing runs.
    let cancel: @MainActor () -> Void
    /// Whether the card's control can't be pressed now, as when the step
    /// would cut off work that started after the card opened.
    var confirmShut = false
    /// A choice in the card, which the step follows.
    var tick: SettingsTick?

    var body: some View {
        switch stage {
        case .atRest: EmptyView()
        case .asking:
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(words.card, .note)
                if let tick {
                    Toggle(isOn: tick.isOn) { Phrase(tick.words, .note) }
                        .toggleStyle(.checkbox)
                }
                HStack(spacing: Space.blocks) {
                    Button(words.confirm.text) { Task { await confirm() } }
                        .buttonStyle(.canvas(.ink, height: .small))
                        .disabled(confirmShut)
                    TextLink(SettingsWords.cancel) { cancel() }
                }
            }
            .padding(
                EdgeInsets(
                    top: Space.inCard, leading: Space.inCard, bottom: Space.inCard,
                    trailing: Space.inCard)
            )
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
        case .running:
            Phrase(words.running, .note)
        case .ended(let outcome):
            switch outcome.saying {
            case nil: Outcome(.pass, words.done)
            case .words(let said)?: Outcome(.fail, said)
            case .message(let message)?:
                HStack(spacing: Space.related) {
                    Dot(.fail, size: .size8)
                    SettingsRecord(message, role: .note)
                }
            }
        }
    }
}

/// The values a picker offers, each with the app's words for it. A value
/// the table has no words for is not offered.
func pickerChoices<Value>(_ values: [Value], _ table: WordTable<Value>)
    -> [(value: Value, words: AppWords)]
{
    values.compactMap { value -> (value: Value, words: AppWords)? in
        guard case .words(let words) = table.shown(value) else { return nil }
        return (value, words)
    }
}
