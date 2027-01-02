// What stands under a control of the memory pages, and of the pages that share
// it, once its act is past its press.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Under a control once its act is past its press: the card of the
/// service's challenge, where it asks the owner to confirm, then the lines
/// after the act.
struct MemoryAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>?
    /// The card's confirming press, where the page does more once it is
    /// confirmed; else the control's own.
    var confirm: (@MainActor () async -> Void)? = nil
    /// Sends the same act again, where the page does more once it is saved;
    /// else the control's own.
    var tryAgain: (@MainActor () async -> Void)? = nil

    var body: some View {
        if let control, let card = control.card {
            ChallengeCardView(
                card: card, state: control.state,
                confirm: {
                    Task {
                        if let confirm { await confirm() } else { await control.pressConfirming() }
                    }
                },
                cancel: { control.cancel() }
            )
            // It opens under what was pressed, often at the page's end.
            .comesClearOfTheFoot()
        }
        if let control,
            let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain:
                    Task { if let tryAgain { await tryAgain() } else { await control.tryAgain() } }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
            .comesClearOfTheFoot()
        }
    }
}
