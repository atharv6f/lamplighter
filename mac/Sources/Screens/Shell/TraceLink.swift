// The control that opens a trace viewer's page in the owner's browser. It is
// drawn as a link only for an address that passed its check; any other
// address is shown as text and opens nothing. The trial app, which has no
// way out to the browser, shows the address to open by hand, and an open the
// Mac refused says so.

import Core
import Design
import SwiftUI
import Words

/// A run's trace or the viewer's page: a link to open it, or its address as
/// text.
struct TraceLink: View {
    let state: TraceLinkState
    let words: AppWords
    let context: ScreenContext
    /// Whether the last press was refused by the Mac.
    @State private var notOpened = false

    /// The link for the address, with its words, drawn in the context.
    init(state: TraceLinkState, words: AppWords = TraceWords.openTrace, context: ScreenContext) {
        self.state = state
        self.words = words
        self.context = context
    }

    var body: some View {
        if state.checked == nil {
            RecordTextView(state.shown, role: .detailValue)
        } else if context.stepSource == .trial {
            // The trial app has no way out to the browser, by design.
            VStack(alignment: .trailing, spacing: Space.inControl) {
                Phrase(TraceWords.openByHand, .note)
                RecordTextView(state.shown, role: .detailValue).textSelection(.enabled)
            }
        } else {
            VStack(alignment: .trailing, spacing: Space.inControl) {
                // A picture has no opener: there the link opens nothing.
                OutLink(words) {
                    guard let opener = context.opener else { return }
                    Task { notOpened = await !state.opened(by: opener) }
                }
                if notOpened {
                    Phrase(TraceWords.notOpened, .note)
                }
            }
        }
    }
}

/// The trace link's words.
enum TraceWords {
    static let openTrace: AppWords = "Open the trace"
    static let notOpened: AppWords = "The Mac did not open it in a browser."
    static let openByHand: AppWords = "This app cannot open your browser. Open this there:"
}
