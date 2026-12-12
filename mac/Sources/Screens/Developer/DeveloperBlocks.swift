// What the developer's pages share: the way back to Developer, a read's
// answer or the line that it could not be read, a run's name, a value the
// app may not know, the long work a page started, and a pick button whose
// list may hold a record's text.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The link back to Developer over a developer's page.
struct DeveloperBack: View {
    let navigation: Navigation

    var body: some View {
        BackLink(DeveloperWords.Page.title) {
            // The page it came from, or Developer anew when this page was
            // opened some other way.
            if navigation.canGoBack {
                navigation.back()
            } else {
                navigation.openTop(.developer)
            }
        }
    }
}

/// A read's answer drawn by the page, nothing while it loads, and the line
/// that it could not be read with "Try again" when it failed.
struct DeveloperReadView<Value, Content: View>: View {
    let state: ReadState<Value>
    let tryAgain: @MainActor () -> Void
    let content: (Value) -> Content

    init(
        _ state: ReadState<Value>, tryAgain: @escaping @MainActor () -> Void,
        @ViewBuilder content: @escaping (Value) -> Content
    ) {
        self.state = state
        self.tryAgain = tryAgain
        self.content = content
    }

    var body: some View {
        switch state {
        case .notAsked, .loading:
            EmptyView()
        case .loaded(let value):
            content(value)
        case .failed:
            DeveloperCouldNotRead(tryAgain: tryAgain)
        }
    }
}

/// The line in place of what could not be read, with the press that reads
/// it again.
struct DeveloperCouldNotRead: View {
    let tryAgain: @MainActor () -> Void

    var body: some View {
        HStack(spacing: 16) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain) { tryAgain() }
        }
    }
}

/// A run's name: who ran it, then when it began.
struct DeveloperRunNameView: View {
    let name: DeveloperRunName
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            if let who = name.who {
                RecordTextView(who, role: role)
            } else {
                Phrase(DeveloperBlockWords.unnamedChat, role)
            }
            Phrase(", " + name.when, role)
        }
        .fixedSize()
    }
}

/// A value in the app's words, or as its own text when the app does not
/// know it.
struct DeveloperShownValueView: View {
    let value: ShownValue
    let role: TextRole

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): RecordTextView(text, role: role)
        }
    }
}

/// Long work a page started, while it is not done: how far it has come, or
/// why it ended. A done result is the page's to draw.
struct DeveloperWorkLine<Result: Sendable & Equatable>: View {
    let work: DeveloperWork<Result>

    var body: some View {
        switch work {
        case .notStarted, .done:
            EmptyView()
        case .going(let operation):
            DeveloperGoing(operation: operation)
        case .ended(let failure):
            VStack(alignment: .leading, spacing: 6) {
                Outcome(.fail, DeveloperBlockWords.ended)
                if let failure {
                    MarkedTextView(
                        failure.message, role: .note, outsideLabel: DeveloperBlockWords.outside)
                }
            }
        case .resultNotReadable:
            Outcome(.unknown, DeveloperBlockWords.notReadable)
        case .stateNotKnown(let state):
            HStack(spacing: 8) {
                Dot(.unknown)
                RecordTextView(state, role: .result)
            }
        }
    }
}

/// Work that is going: its own line when it gave one, and how much is done
/// when it counts.
private struct DeveloperGoing: View {
    let operation: LinkOperation

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Outcome(.work, DeveloperBlockWords.going)
            if let line = operation.line {
                MarkedTextView(line, role: .note, outsideLabel: DeveloperBlockWords.outside)
            }
            if let done = operation.done, let of = operation.of, of > 0 {
                ProgressBar(Double(done) / Double(of)) {
                    Phrase("\(countWords(done)) of \(countWords(of))", .note)
                }
            }
        }
    }
}

/// A pick button that opens its list in the window, under the button.
struct DeveloperPicker<Label: View, Entries: View>: View {
    let label: Label
    let entries: (@escaping () -> Void) -> Entries
    @State private var open = false

    /// The button with its label, and the list's entries, each handed the
    /// close of the list.
    init(
        @ViewBuilder label: () -> Label,
        @ViewBuilder entries: @escaping (@escaping () -> Void) -> Entries
    ) {
        self.label = label()
        self.entries = entries
    }

    var body: some View {
        Button {
            open.toggle()
        } label: {
            label
        }
        .buttonStyle(.pick)
        .overlay(alignment: .topLeading) {
            if open {
                PageMenu(close: { open = false }) {
                    ScrollView {
                        VStack(alignment: .leading, spacing: 2) { entries { open = false } }
                    }
                    .frame(maxHeight: 320)
                }
                .fixedSize()
                .offset(y: 42)
            }
        }
        .zIndex(open ? 1 : 0)
    }
}

/// An entry of a developer's pick list, whose words may be a record's text.
struct DeveloperPickEntry<Words: View>: View {
    let chosen: Bool
    let action: () -> Void
    let words: Words

    init(chosen: Bool, action: @escaping () -> Void, @ViewBuilder words: () -> Words) {
        self.chosen = chosen
        self.action = action
        self.words = words()
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                words.frame(maxWidth: .infinity, alignment: .leading)
                if chosen {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, 8)
            .padding(.horizontal, 12)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}

/// The shared blocks' words.
enum DeveloperBlockWords {
    static let unnamedChat: AppWords = "A chat with no name yet"
    static let going: AppWords = "Running"
    static let ended: AppWords = "It ended before it was done."
    static let notReadable: AppWords = "It is done, and this app could not read what it gave."
    static let outside: AppWords = "From outside"
}

/// Under a developer's act button, once its act is past its press: the
/// service's challenge, when it asks, and the lines after the act with the
/// presses they offer.
struct DeveloperActLines<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    /// A new press, for "Try again" after a refusal.
    let pressAgain: @MainActor () -> Void

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await control.confirm() } }, cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: pressAgain()
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}

extension ActState {
    /// How an act's button draws the act.
    var developerButton: ActButtonState {
        isAtAnEnd ? .ready : .sending
    }
}
