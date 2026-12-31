// The memory test's page: the last run's counts with memory on and off, the
// run going now with its progress and "Stop", how the last run ended when it
// did not finish, and the control that runs the test.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The memory test's page.
struct MemoryTestScreen: View {
    let context: ScreenContext
    @State private var acts: MemoryTestActs

    init(context: ScreenContext) {
        self.context = context
        _acts = State(initialValue: MemoryTestActs(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let state = memoryTestState(
            last: loader.state(Calls.memoryTestLast, MemoryTestLastParams()),
            operations: context.source.store.operations,
            today: context.source.store.status?.today, now: context.now(), zone: context.zone)
        PlacePage(SetDeveloperWords.memoryTest) {
            BackLink(SetDeveloperWords.title) {
                context.navigation.openTop(.settings(.developer))
            }
        } lead: {
            Phrase(state.lead, .lead)
        } content: {
            MemoryTestLastView(last: state.last) {
                Task { await loader.tryAgain(Calls.memoryTestLast, MemoryTestLastParams()) }
            }
            if let running = state.running {
                MemoryTestRunningView(running: running, acts: acts, context: context)
            }
            if let unfinished = state.unfinished {
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(unfinished.words, .note)
                    if let message = unfinished.message {
                        MarkedTextView(message, role: .note, outsideLabel: ShellWords.fromOutside)
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.inCard) {
                Phrase(state.cost, .note)
                // The control stays drawn while a test runs, off, so the
                // page does not jump when the run ends.
                MemoryActButton(
                    state.run, maySend: context.memoryMaySend(Calls.memoryTest),
                    state: acts.run?.state
                ) { Task { await acts.runTest(state) } }
                .disabled(state.running != nil)
                MemoryAfter(control: acts.run, zone: context.zone)
            }
            Phrase(MemoryWords.testFoot, .note)
        }
        .holdingRead(Calls.memoryTestLast, MemoryTestLastParams(), in: loader)
        .onDisappear {
            acts.run?.leave()
            acts.stop?.leave()
        }
    }
}

/// The last run's counts, or why there are none.
private struct MemoryTestLastView: View {
    let last: MemoryTestLast
    let tryAgain: () -> Void

    var body: some View {
        switch last {
        case .loading:
            Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed(tryAgain: tryAgain)
        case .none:
            Phrase(MemoryWords.notRunYet, .note)
        case .madeUp(let heading):
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(heading, .label)
                Phrase(MemoryWords.madeUpRun, .note)
            }
        case .counts(let heading, let withMemory, let withoutMemory):
            RowGroup(heading) {
                ListRow {
                    Phrase(MemoryWords.withMemoryOn, .itemTitle)
                } trailing: {
                    Phrase(withMemory, .said)
                }
                ListRow {
                    Phrase(MemoryWords.withMemoryOff, .itemTitle)
                } trailing: {
                    Phrase(withoutMemory, .said)
                }
            }
        }
    }
}

/// The run going now: what it is doing, how far it is, and "Stop".
private struct MemoryTestRunningView: View {
    let running: MemoryTestRunning
    let acts: MemoryTestActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let line = running.line {
                MarkedTextView(line, role: .note, outsideLabel: ShellWords.fromOutside)
            }
            ProgressBar(running.part ?? 0) {
                MemoryActButton(
                    MemoryWords.stop, height: .small,
                    maySend: context.memoryMaySend(Calls.operationCancel),
                    state: acts.stop?.state
                ) { Task { await acts.stopTest(running) } }
            }
            MemoryAfter(control: acts.stop, zone: context.zone)
        }
    }
}
