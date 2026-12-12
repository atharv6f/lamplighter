// The control that opens a run's trace in the owner's browser. It is drawn
// as a link only for an address that passed its check; any other address is
// shown as text and opens nothing.

import Core
import Design
import SwiftUI
import Words

/// A run's trace: a link to open it, or its address as text.
struct TraceLink: View {
    let state: TraceLinkState
    /// Hands the state's checked address to the opener.
    let open: @MainActor () -> Void

    var body: some View {
        if state.checked != nil {
            OutLink(TraceWords.openTrace) { open() }
        } else {
            RecordTextView(state.shown, role: .detailValue)
        }
    }
}

/// The trace link's words.
enum TraceWords {
    static let openTrace: AppWords = "Open the trace"
}
