// The kill tests' page: when the long form runs, what is checked after
// every kill, and a short run on the trial copy started from here, followed
// as long work. The newest short run is shown, wherever it was started.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The kill tests.
struct KillTestsPage: View {
    let context: ScreenContext

    var body: some View {
        PlacePage(
            KillTestsWords.title,
            back: { DeveloperBack(navigation: context.navigation) },
            lead: { Phrase(KillTestsWords.lead, .lead) }
        ) {
            RowGroup(KillTestsWords.onEveryChange) {
                ListRow {
                    Text(verbatim: KillTestsWords.longForm.text)
                } detail: {
                    Text(verbatim: KillTestsWords.longFormDetail.text)
                }
            }
            RowGroup(KillTestsWords.checked) {
                ForEach(KillTestsWords.checks, id: \.text) { check in
                    ListRow { Text(verbatim: check.text) }
                }
            }
            RowGroup(KillTestsWords.onThisMac) {
                KillTestsRun(acts: context.acts, context: context)
            }
        }
    }
}

/// The short run: the press, then how it goes and what it showed.
private struct KillTestsRun: View {
    /// The page's one control, kept while the page is on screen. A source
    /// with no runner, such as the reader, has none, and the press is off.
    @State private var control: ActControl<SelftestKillParams, SelftestKillReturns>?
    let context: ScreenContext

    init(acts: ActRunner?, context: ScreenContext) {
        _control = State(initialValue: acts?.control(for: Calls.selftestKill))
        self.context = context
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ListRow {
                Text(verbatim: KillTestsWords.shortRun.text)
            } detail: {
                Text(verbatim: KillTestsWords.shortRunDetail.text)
            } trailing: {
                ActButton(
                    KillTestsWords.run, kind: .line, height: .small,
                    state: control?.state.developerButton ?? .ready, action: press
                )
                .disabled(control == nil)
            }
            if let control {
                DeveloperActLines(control: control, zone: context.zone, pressAgain: press)
            }
            Held({
                killTestsState(started: control?.result?.operation, store: context.source.store)
            }) { state in
                DeveloperWorkLine(work: state.run)
                if case .done(let result) = state.run {
                    DeveloperTestRunView(run: result)
                }
            }
        }
    }

    private func press() {
        Task { await control?.press(SelftestKillParams()) }
    }
}

/// What a run of tests showed: how many passed, and the first that failed.
struct DeveloperTestRunView: View {
    let run: DeveloperTestRun

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.inCard) {
                Outcome(run.allPassed ? .pass : .fail, run.passed)
                Phrase(run.took, .note)
            }
            if let failure = run.firstFailure {
                WholeCode(text: failure, outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// The kill tests' words.
private enum KillTestsWords {
    static let title = SetDeveloperWords.crashTests
    static let lead: AppWords =
        "A test kills the real chat and the running service at each write they make. After every"
        + " kill the saved state must be whole, with no action done twice."
    static let onEveryChange: AppWords = "On every change"
    static let longForm: AppWords = "The long form"
    // The app holds no result of the long form, so it says when the form
    // runs and what a change needs from it, and claims no outcome.
    static let longFormDetail: AppWords =
        "The real chat and the running service, killed at every write of their tables. It runs"
        + " on GitHub for each change to their code, and a change is merged only once it passes."
    static let checked: AppWords = "What is checked after every kill"
    static let checks: [AppWords] = [
        "Each run has ended, once",
        "Each tool call has one result, and no tool ran twice",
        "Each message is in the log once, and each reply was shown once, in order",
        "Each action's row in the record says what really happened, and each file holds what the"
            + " record says",
    ]
    static let onThisMac: AppWords = "On this Mac"
    static let shortRun: AppWords = "Run a short form now, on the trial copy"
    static let shortRunDetail: AppWords = "It takes a few minutes and touches nothing of yours."
    static let run: AppWords = "Run"
}
