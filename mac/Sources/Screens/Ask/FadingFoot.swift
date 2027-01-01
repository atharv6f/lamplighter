// The foot of a part that scrolls: a line it ends inside of fades out, so it
// reads as going on and not as cut off.

import SwiftUI

extension View {
    /// Fades the foot of it while more is below what it shows.
    func fadesAtFoot(hasMoreBelow: Bool) -> some View {
        mask {
            VStack(spacing: 0) {
                Rectangle()
                LinearGradient(
                    colors: [.black, .black.opacity(hasMoreBelow ? 0 : 1)],
                    startPoint: .top, endPoint: .bottom
                )
                // A line and a half of text.
                .frame(height: 28)
            }
        }
    }
}
