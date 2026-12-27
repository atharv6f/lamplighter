// The way from a chat's or an answer's details to its trace in Phoenix, which
// shows with Developer on, and why a press on it opened nothing.

import Core
import Design
import LinkRecords
import Ports
import SwiftUI
import Words

/// The link into Phoenix.
struct PhoenixLink: View {
    /// Phoenix's port, or nil when there is no page to open.
    let port: Int?
    let context: ScreenContext
    /// Asks for the page and opens it.
    let press: @MainActor (TracePress, Int, LinkClient, any Opener) async -> Void
    @State private var traces = TracePress()

    var body: some View {
        // The trial app has no way out to the browser, by design.
        if let port, context.stepSource != .trial {
            ChatLink(
                traces.opening ? TracePressWords.opening : TracePressWords.open,
                icon: .openOutside, role: .openTrace
            ) { open(port) }
            .disabled(traces.opening)
        }
        switch traces.problem {
        case .said(let why)?:
            MarkedTextView(why, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        case .words(let words)?:
            Phrase(words, .chatDetailText)
        case nil:
            EmptyView()
        }
    }

    private func open(_ port: Int) {
        // A picture has no opener: there a press opens nothing.
        guard let opener = context.opener else { return }
        Task { await press(traces, port, context.source.client, opener) }
    }
}
