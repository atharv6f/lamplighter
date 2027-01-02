// Under a control of a page once its act is past its press: the card of the
// service's challenge, and the lines after the act with the presses they
// offer. The page knows no chat at work, so that press is not drawn.

import Core
import Design
import SwiftUI

/// The card and the lines after one act of a page.
struct PageActAfter<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    /// Presses the control again, with the params the page shows now. None
    /// where the page's own button is right under these lines and does it, so
    /// there are never two for one press.
    let pressAgain: (@MainActor () -> Void)?
    /// What confirming and trying again do, where the page does more than
    /// the control: a start that opens its chat once saved.
    var confirm: (@MainActor () async -> Void)?
    var tryAgain: (@MainActor () async -> Void)?
    /// Opens the models, for an act that sends a message.
    let openModels: (@MainActor () -> Void)?

    init(
        control: ActControl<Params, Returns>,
        confirm: (@MainActor () async -> Void)? = nil,
        tryAgain: (@MainActor () async -> Void)? = nil,
        openModels: (@MainActor () -> Void)? = nil,
        pressAgain: (@MainActor () -> Void)?
    ) {
        self.control = control
        self.confirm = confirm
        self.tryAgain = tryAgain
        self.openModels = openModels
        self.pressAgain = pressAgain
    }

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state,
                confirm: {
                    Task {
                        if let confirm { await confirm() } else { await control.pressConfirming() }
                    }
                },
                cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: offers, openModels: openModels) { offer in
                switch offer {
                case .pressAgain: pressAgain?()
                case .tryAgain:
                    Task {
                        if let tryAgain { await tryAgain() } else { await control.tryAgain() }
                    }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }

    /// The presses drawn, of those the service's answer leaves open.
    var offers: Set<ActOffer> {
        let withoutAnswer: Set<ActOffer> = [.tryAgain, .seeWhatWasSaved]
        return pressAgain == nil ? withoutAnswer : withoutAnswer.union([.pressAgain])
    }
}
