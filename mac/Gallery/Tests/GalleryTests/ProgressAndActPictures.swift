// Pictures of the bar and of the button for an act, at rest, while its act is
// sent, and beside the line a screen draws when no answer came. Every word
// is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theProgressBar() {
    let view = whitePage {
        ProgressBar(0)
        ProgressBar(0.38)
        ProgressBar(1)
        ProgressBar(0.62) {
            Button("Stop") {}.buttonStyle(.canvas(.line, height: .small))
        }
    }
    expectPicture(of: view, named: "Progress bar", in: "blocks")
}

@Test @MainActor func theActButton() {
    let view = whitePage {
        HStack(spacing: 12) {
            ActButton("Run it now", kind: .ink, state: .ready) {}
            ActButton("Run it now", kind: .ink, state: .sending) {}
            ActButton("Pause", kind: .line, height: .small, state: .ready) {}
            ActButton("Pause", kind: .line, height: .small, state: .sending) {}
        }
        HStack(spacing: 12) {
            Outcome(.unknown, "Not confirmed")
            Button("Try again") {}.buttonStyle(.canvas(.line, height: .small))
            Button("See what was saved") {}.buttonStyle(.canvas(.line, height: .small))
        }
    }
    expectPicture(of: view, named: "Act button", in: "blocks")
}
