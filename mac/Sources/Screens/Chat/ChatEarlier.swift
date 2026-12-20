// Above a chat's first row while the service holds older items: the page
// asks for them as this line comes into view, and says so. A read that
// failed offers "Try again", and scrolling to it again tries again too.

import Core
import Design
import SwiftUI
import Words

/// The line above the first row while older items can be read.
struct ChatEarlier: View {
    let older: OlderPage
    /// Reads the page before the first row.
    let read: () -> Void

    /// Any of the line in view counts, so a short line at the very top is
    /// never missed.
    private static let anyOfIt = 0.01

    var body: some View {
        Group {
            if case .failed = older {
                VStack(spacing: Space.blocks) {
                    Phrase(ReadWords.couldNotRead, .lead)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain, action: read)
                }
            } else {
                Phrase(ChatWords.readingOlder, .lead)
            }
        }
        .frame(maxWidth: .infinity)
        .onScrollVisibilityChange(threshold: Self.anyOfIt) { shown in
            if shown, older != .reading { read() }
        }
    }
}
