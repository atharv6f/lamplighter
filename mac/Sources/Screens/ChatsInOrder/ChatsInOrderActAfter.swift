// Under a control of this area on the chat page: the service's card when it
// asks for a press first, then the lines after an act that did not end well,
// with the presses the core offers. "Try again" after a refusal presses
// again as the control's own page would.

import Core
import Design
import SwiftUI

/// The card and the lines after one act.
struct ChatsInOrderActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    let pressAgain: @MainActor () async -> Void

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
                case .pressAgain: Task { await pressAgain() }
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}
