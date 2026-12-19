// How a sign-in stands under the control that started it: the window is
// open and "Stop waiting", what a step that did not do its work said, and
// "Lamplighter has not been told yet" with a control to tell it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// How one sign-in stands.
struct SignInStageView<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let step: SignInStep<Params, Returns>

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch step.stage {
            case .idle, .ended(.done):
                EmptyView()
            case .waiting:
                HStack(spacing: Space.blocks) {
                    Phrase(ConnectionsWords.windowOpen, .note)
                    TextLink(ConnectionsWords.stopWaiting) {
                        Task { await step.stopWaiting() }
                    }
                }
            case .ended(let outcome):
                if let saying = outcome.saying {
                    StepSayingView(saying: saying)
                }
            }
            if let telling = step.telling, telling.notToldYet {
                HStack(spacing: Space.blocks) {
                    Phrase(ConnectionsWords.notToldYet, .note)
                    ActButton(
                        ConnectionsWords.tellItNow, kind: .line,
                        state: telling.act.state.isAtAnEnd ? .ready : .sending
                    ) { Task { await telling.tellNow() } }
                }
            }
        }
    }
}

/// What a step that did not do its work said: its own message, which the
/// app did not write, or the app's words.
struct StepSayingView: View {
    let saying: StepSaying

    var body: some View {
        switch saying {
        case .message(let message):
            RecordTextView(message, role: .note)
        case .words(let words):
            Phrase(words, .note)
        }
    }
}
