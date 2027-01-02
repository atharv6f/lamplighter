// The first page anyone sees: the man walks in, lights a lamp and says who he
// is. "Get started" writes the first settings and installs the service.

import Core
import Design
import SwiftUI
import Words

/// The welcome. A picture has no flow, so its press does nothing.
struct WelcomeStep: View {
    let flow: SetUpFlow?
    let state: WatcherState

    var body: some View {
        StreetStep(scene: .welcome) {
            SpeechOnStreet(at: CGPoint(x: 452, y: 181), width: 480) {
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(SetUpWords.hello, .streetHello)
                    Phrase(SetUpWords.whatIDo, .streetHelloAfter)
                }
                if let failure = flow?.failure { FailedStep(failure: failure) }
            } buttons: {
                StreetPress(SetUpWords.getStarted, .main) { Task { await flow?.getStarted() } }
                    // Until the watcher says this Mac is not set up, the press would
                    // be refused.
                    .disabled(flow?.working == true || state == .connecting)
            }
            .comesUpAfterTheLamp()
        }
    }
}

/// The lines for a step that did not end well: the app's own line, then
/// why: the program's message, or the app's words where it gave none.
private struct FailedStep: View {
    let failure: StepOutcome

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Outcome(.fail, SetUpWords.stepFailed)
            switch failure.saying {
            case .message(let text): RecordTextView(text, role: .note)
            case .words(let words): Phrase(words, .note)
            case nil: EmptyView()
            }
        }
    }
}

extension View {
    /// Brings the words up once the lamp has caught. With motion reduced, and
    /// in a picture, they are there from the start.
    fileprivate func comesUpAfterTheLamp() -> some View { modifier(ComesUp()) }
}

private struct ComesUp: ViewModifier {
    @State private var isUp = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.streetStandsStill) private var standsStill

    func body(content: Content) -> some View {
        let shows = isUp || reduceMotion || standsStill
        content
            .opacity(shows ? 1 : 0)
            .offset(y: shows ? 0 : 12)
            .task {
                guard
                    (try? await Task.sleep(for: .seconds(StreetMotion.wordsRise))) != nil
                else { return }
                withAnimation(.easeOut(duration: 0.5)) { isUp = true }
            }
    }
}

extension TextRole {
    /// The first words the app ever says.
    static let streetHello = TextRole(.hello, StreetPalette.ink, heading: true)
    /// The line after them.
    static let streetHelloAfter = TextRole(.spokenAfter, StreetPalette.ink)
}
