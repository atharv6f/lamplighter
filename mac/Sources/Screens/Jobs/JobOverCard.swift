// The card on the page of a job that says it is finished: "End it" or "Keep it
// going". One that was ended can be started again from its page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Is this job finished?"
struct JobOverCard: View {
    let job: JobId
    let entry: AttentionEntry
    let context: ScreenContext
    @State private var acts: JobOverActs

    init(job: JobId, entry: AttentionEntry, context: ScreenContext) {
        self.job = job
        self.entry = entry
        self.context = context
        _acts = State(initialValue: JobOverActs(job: job, acts: context.acts))
    }

    var body: some View {
        AskCard(NeedsYouWords.needsYou) {
            Phrase(JobOverWords.isItFinished, .askTitle)
        } exact: {
            EmptyView()
        } why: {
            if let endsBy { JobsLineView(JobOverWords.because(endsBy), role: .askWhy) }
        } actions: {
            presses
            if let ending = acts.ending {
                PageActAfter(control: ending, zone: context.zone, pressAgain: nil)
            }
            if let keeping = acts.keeping {
                PageActAfter(control: keeping, zone: context.zone, pressAgain: nil)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .onDisappear { acts.closed() }
    }

    /// What the owner said ends the job, once the job is read.
    private var endsBy: String? {
        guard
            case .loaded(let answer) = context.source.loader.state(
                Calls.jobGet, JobGetParams(job: job))
        else { return nil }
        return answer.job.until?.words
    }

    private var presses: some View {
        FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            LaterPress(entry: entry, context: context)
            Button(JobOverWords.keepItGoing.text, action: keepGoing)
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!maySend || endsBy == nil)
            Button(JobOverWords.endIt.text, action: end)
                .buttonStyle(.canvas(.ink, height: .small))
                .disabled(!maySend)
        }
    }

    /// One answer at a time, and none on the reader.
    private var maySend: Bool {
        acts.ending?.state.isAtAnEnd == true && acts.keeping?.state.isAtAnEnd == true
    }

    private func end() { Task { await acts.end() } }

    private func keepGoing() {
        guard let endsBy else { return }
        Task { await acts.keepGoing(past: endsBy) }
    }
}
