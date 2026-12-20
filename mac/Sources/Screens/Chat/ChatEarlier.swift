// Above a chat's first row while the service holds older items: the page
// asks for them while this line is in view, and says so. A read that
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
        // Whether any of the line is in the talk's view, worked out from
        // where it lies, so a line made already in view asks too: a scroll
        // visibility action is told only of later changes, and a page that
        // lands with its new line in view would wait for a scroll that
        // never comes.
        .onGeometryChange(for: Bool.self) { proxy in
            let view = CGRect(origin: .zero, size: proxy.bounds(of: .scrollView)?.size ?? .zero)
            return proxy.frame(in: .scrollView).intersects(view)
        } action: { shown in
            if shown, older != .reading { read() }
        }
    }
}
