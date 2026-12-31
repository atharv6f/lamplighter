// The line over an artifact's place while the service works out the sums of a
// sheet, once that takes more than a moment.

import Core
import Design
import SwiftUI

/// Says that the sums are being worked out, when it takes long.
struct SumsBeingWorkedOut: View {
    /// Whether they are, now.
    let isOn: Bool
    @State private var isLong = false

    var body: some View {
        // The view stands there all the time, so its wait goes on.
        ZStack(alignment: .top) {
            Color.clear.allowsHitTesting(false)
            if isLong {
                Phrase(SheetWords.workingOut, .chatDetailText)
                    .padding(.vertical, Space.related)
                    .padding(.horizontal, Space.inCard)
                    .background(Palette.bg, in: Capsule())
                    .overlay(Capsule().strokeBorder(Palette.line))
                    .padding(.top, Space.inCard)
                    .allowsHitTesting(false)
            }
        }
        .task(id: isOn) {
            isLong = false
            guard isOn else { return }
            isLong = (try? await Task.sleep(for: .seconds(1))) != nil
        }
    }
}
