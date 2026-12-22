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
    let press: @MainActor (ActOffer) -> Void
    /// The ground, which is night above a private chat's composer.
    @Environment(\.ground) private var ground

    /// The lines, with the presses the screen draws among those offered.
    init(
        _ after: ActAfter, drawing offers: Set<ActOffer>,
        press: @escaping @MainActor (ActOffer) -> Void
    ) {
        self.after = after
        self.offers = after.offers.filter(offers.contains)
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
