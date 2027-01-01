// Under a chat's answer once the owner said yes to a job: that it is in Jobs,
// with Undo while nothing came after it, and Open. After a yes to a change of a
// job: that it is changed, with Undo and Open. Each line goes when what it says
// is no longer so.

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

/// "AI news is changed."
struct ChangedJobView: View {
    let changed: ChangedJobRow
    let context: ScreenContext
    @State private var controls: JobControls

    init(changed: ChangedJobRow, context: ScreenContext) {
        self.changed = changed
        self.context = context
        _controls = State(initialValue: JobControls(job: changed.job, acts: context.acts))
    }

    private var read: JobGetParams { JobGetParams(job: changed.job) }

    var body: some View {
        // A stack holds the read, since a line not known yet is no view.
        VStack(alignment: .leading, spacing: Space.related) {
            if let job {
                HStack(spacing: Space.blocks) {
                    IconView(.check, size: .size14).foregroundStyle(Palette.teal)
                    Text(line).role(.jobsDone)
                    Spacer(minLength: 0)
                    if let undo = controls.puttingBack {
                        TextLink(KeptJobWords.undo) { putBack(job) }
                            .disabled(!undo.state.isAtAnEnd)
                    }
                    if context.opens(.job(changed.job)) {
                        TextLink(KeptJobWords.open) {
                            context.navigation.open(.job(changed.job))
                        }
                    }
                }
            }
            if let undo = controls.puttingBack {
                PageActAfter(control: undo, zone: context.zone, pressAgain: nil)
            }
        }
        .holdingRead(Calls.jobGet, read, in: context.source.loader)
        .onChange(of: job?.jobHash) { controls.jobChanged() }
        .onDisappear { controls.leave() }
    }

    /// The job, while the change this line tells of is its last one.
    private var job: Job? {
        guard case .loaded(let answer) = context.source.loader.state(Calls.jobGet, read),
            answer.lastChanged(by: changed)
        else { return nil }
        return answer.job
    }

    private var line: AttributedString {
        JobsLineView.drawn(JobsLine([.record(changed.name)]) + JobsLine(KeptJobWords.isChanged))
    }

    private func putBack(_ job: Job) {
        Task { await controls.putBack(shown: job.jobHash) { self.job?.jobHash } }
    }
}
