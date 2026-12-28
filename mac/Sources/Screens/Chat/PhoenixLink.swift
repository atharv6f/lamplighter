// The way from a chat's or an answer's details to its trace in Phoenix, which
// shows with Developer on, and why a press on it opened nothing.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The link into Phoenix.
struct PhoenixLink: View {
    /// Phoenix's port, or nil when there is no page to open.
    let port: Int?
    let context: ScreenContext
    let page: PhoenixPage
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
        let client = context.source.client
        Task {
            switch page {
            case .chat(let chat):
                await traces.open(chat: chat, port: port, client: client, opener: opener)
            case .answer(let run):
                await traces.open(.run, of: run, port: port, client: client, opener: opener)
            }
        }
    }
}

/// What the link opens.
enum PhoenixPage {
    case chat(SessionId)
    case answer(RunId)
}
