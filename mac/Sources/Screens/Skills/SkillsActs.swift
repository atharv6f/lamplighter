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
    /// What confirming and trying again do, where the page does more than
    /// the control: a start that opens its chat once saved.
    var confirm: (@MainActor () async -> Void)?
    var tryAgain: (@MainActor () async -> Void)?

    init(
        control: ActControl<Params, Returns>, zone: DrawingZone,
        confirm: (@MainActor () async -> Void)? = nil,
        tryAgain: (@MainActor () async -> Void)? = nil,
        pressAgain: @escaping @MainActor () -> Void
    ) {
        self.control = control
        self.zone = zone
        self.confirm = confirm
        self.tryAgain = tryAgain
        self.pressAgain = pressAgain
    }

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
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
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: pressAgain()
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
}

extension View {
    /// Reads the page's reads again when one of its acts ends in a way that
    /// says to, so the owner sees what is true. A forgotten act draws no
    /// lines under its control, so the page watches its acts itself.
    func readingAgain(after states: [ActState?], read: @escaping @MainActor () -> Void)
        -> some View
    {
        onChange(of: states) { was, now in
            if skillsReadAgain(was: was, now: now) { read() }
        }
    }
}

/// Whether a control's act is on its way, as its button draws it.
@MainActor func skillsButtonState<Params, Returns>(_ control: ActControl<Params, Returns>?)
    -> ActButtonState
{
    control?.state.isAtAnEnd == false ? .sending : .ready
}
