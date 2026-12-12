// Under a control of the area once its act is past its press: the card of
// the service's challenge, and the lines after the act with the presses they
// offer. A page of the area knows no chat at work, so that press is not drawn.

import Core
import Design
import SwiftUI

/// The card and the lines after one act of a page.
struct SkillsActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    /// Presses the control again, with the params the page shows now.
    let pressAgain: @MainActor () -> Void

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await control.pressConfirming() } },
                cancel: { control.cancel() })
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

/// Whether a control's act is on its way, as its button draws it.
@MainActor func skillsButtonState<Params, Returns>(_ control: ActControl<Params, Returns>?)
    -> ActButtonState
{
    control?.state.isAtAnEnd == false ? .sending : .ready
}
