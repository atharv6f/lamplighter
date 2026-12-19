// The long work a developer's page started, and the lines under its act
// button once the act is past its press.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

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
            VStack(alignment: .leading, spacing: Space.related) {
                Outcome(.fail, DeveloperWorkWords.ended)
                if let failure {
                    MarkedTextView(
                        failure.message, role: .note, outsideLabel: ShellWords.fromOutside)
                }
            }
        case .resultNotReadable:
            Outcome(.unknown, DeveloperWorkWords.notReadable)
        case .stateNotKnown(let state):
            HStack(spacing: Space.related) {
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
        VStack(alignment: .leading, spacing: Space.related) {
            Outcome(.work, DeveloperWorkWords.going)
            if let line = operation.line {
                MarkedTextView(line, role: .note, outsideLabel: ShellWords.fromOutside)
            }
            if let done = operation.done, let of = operation.of, of > 0 {
                ProgressBar(Double(done) / Double(of)) {
                    Phrase("\(countWords(done)) of \(countWords(of))", .note)
                }
            }
        }
    }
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

/// The words of a page's long work.
private enum DeveloperWorkWords {
    static let going: AppWords = "Running"
    static let ended: AppWords = "It ended before it was done."
    static let notReadable: AppWords = "It is done, and this app could not read what it gave."
}
