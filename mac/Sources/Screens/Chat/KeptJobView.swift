// Under a chat's answer once the owner said yes to a job: that it is in Jobs,
// with Undo while nothing came after it, and Open. The line goes when the job
// does, so what it says is always so.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "AI news is in Jobs."
struct KeptJobView: View {
    let kept: KeptJobRow
    let context: ScreenContext
    @State private var undo: ActControl<JobRemoveParams, JobRemoveReturns>?

    init(kept: KeptJobRow, context: ScreenContext) {
        self.kept = kept
        self.context = context
        _undo = State(initialValue: context.acts?.control(for: Calls.jobRemove))
    }

    var body: some View {
        // A stack holds the read, since a line not known yet is no view.
        VStack(alignment: .leading, spacing: Space.related) {
            if isThere {
                HStack(spacing: Space.blocks) {
                    IconView(.check, size: .size14).foregroundStyle(Palette.teal)
                    Text(line).role(.jobsDone)
                    Spacer(minLength: 0)
                    if kept.isLast, let undo, context.canDelete(by: Calls.jobRemove) {
                        TextLink(KeptJobWords.undo) { press(undo) }
                            .disabled(!undo.state.isAtAnEnd)
                    }
                    if context.opens(.job(kept.job)) {
                        TextLink(KeptJobWords.open) { context.navigation.open(.job(kept.job)) }
                    }
                }
            }
            if let undo {
                PageActAfter(control: undo, zone: context.zone) { press(undo) }
            }
        }
        .holdingRead(Calls.jobList, JobListParams(), in: context.source.loader)
        .onDisappear { undo?.leave() }
    }

    /// Whether the job is still in Jobs.
    private var isThere: Bool {
        guard
            case .loaded(let list) = context.source.loader.state(Calls.jobList, JobListParams())
        else { return false }
        return list.jobs.contains { $0.id == kept.job }
    }

    private var line: AttributedString {
        JobsLineView.drawn(JobsLine([.record(kept.name)]) + JobsLine(KeptJobWords.isInJobs))
    }

    private func press(_ undo: ActControl<JobRemoveParams, JobRemoveReturns>) {
        Task { await undo.press(JobRemoveParams(job: kept.job)) }
    }
}
