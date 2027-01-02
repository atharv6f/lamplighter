// The lines under a control once its act is past its press: the app's lead
// words, the service's message as text the app did not write, the fault
// line, and the presses the table of answers offers. The screen says what
// each press does.

import Core
import Design
import SwiftUI

/// The lines under a control after its act.
struct ActAfterLines: View {
    let after: ActAfter
    /// The presses this screen draws, in the order the core gives them.
    let offers: [ActOffer]
    /// Opens the models, where no model is chosen yet. Nil on a screen that
    /// sends no message, or that can't open them.
    let openModels: (@MainActor () -> Void)?
    let press: @MainActor (ActOffer) -> Void
    /// The ground it is drawn on.
    @Environment(\.ground) private var ground

    /// The lines, with the presses the screen draws among those offered.
    init(
        _ after: ActAfter, drawing offers: Set<ActOffer>,
        openModels: (@MainActor () -> Void)? = nil,
        press: @escaping @MainActor (ActOffer) -> Void
    ) {
        self.after = after
        self.offers = after.offers.filter(offers.contains)
        self.openModels = after.needsModel ? openModels : nil
        self.press = press
    }

    private var note: TextRole { TextRole.note.on(ground) }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if let lead = after.lead {
                Phrase(lead, note)
            }
            if let message = after.message {
                MarkedTextView(message, role: note, outsideLabel: ShellWords.fromOutside)
            }
            if after.fault {
                Phrase(ActWords.fault, note)
            }
            if let openModels {
                TextLink(ActWords.chooseModel, action: openModels)
            }
            if !offers.isEmpty {
                FlowRow(spacing: Space.inCard) {
                    ForEach(offers, id: \.self) { offer in
                        TextLink(ActWords.offer(offer)) { press(offer) }
                    }
                }
            }
        }
    }
}
