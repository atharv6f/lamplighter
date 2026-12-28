// A note over a message box, with what the owner can press at its right.

import Design
import SwiftUI

/// A note over the message box: what it says, and at its right what the
/// owner can press.
struct ComposerNote<Words: View, Actions: View>: View {
    @ViewBuilder let words: Words
    @ViewBuilder let actions: Actions

    var body: some View {
        HStack(spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) { words }
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: Space.related) { actions }
        }
        .padding(Space.inCard)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
    }
}
