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
        VStack(alignment: .leading, spacing: 8) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain) { tryAgain() }
        }
    }
}

/// Under the control that pressed an act: the card of the service's
/// challenge, then the lines after the act with the presses they offer.
struct SettingsActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    /// The card's confirming press, through the page's presses.
    let confirm: @MainActor () async -> Void
    /// "Try again" after a refusal: the page's own press again. Nil where
    /// the owner presses again by changing what they typed.
    var pressAgain: (@MainActor () async -> Void)? = nil

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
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

/// A value of a list: the app's words for it, or its own text in mono.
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
        case .notKnown(let text): RecordTextView(text, role: role)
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

/// A choice drawn as the canvas's chip with a chevron, which opens the
/// choices in a menu under it: the decision of a rule, the mode a new chat
/// starts in, what does the work.
struct SettingsPicker<Value: Hashable>: View {
    /// The words on the chip: the choice as it stands.
    let shown: ShownValue
    /// The choices, in the menu's order, with their words.
    let choices: [(value: Value, words: AppWords)]
    /// The one chosen now, ticked in the menu.
    let chosen: Value?
    /// What picking one does.
    let pick: (Value) -> Void
    @State private var open = false

    var body: some View {
        Button {
            open.toggle()
        } label: {
            SettingsShown(shown, role: .said)
        }
        .buttonStyle(.chip)
        .overlay(alignment: .topTrailing) {
            if open {
                PageMenu(close: { open = false }) {
                    ForEach(choices.indices, id: \.self) { index in
                        let choice = choices[index]
                        MenuEntry(choice.words, mark: choice.value == chosen ? .chosen : .none) {
                            open = false
                            pick(choice.value)
                        }
                    }
                }
                .fixedSize()
                .offset(y: 40)
            }
        }
        .zIndex(open ? 1 : 0)
    }
}
