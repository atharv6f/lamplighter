// A run that failed, didn't finish or could not be checked, on the Activity
// page: how it went, its reply as written, and what takes it off the list.
// Opening it alone changes nothing.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A run's result and the acts on it.
struct ActivityRunView<Later: View>: View {
    let entry: AttentionEntry
    let run: RunId
    let context: ScreenContext
    @ViewBuilder let later: Later

    /// The jobs in force, once `job.list` has answered.
    private var jobsInForce: Set<JobId>? {
        guard case .loaded(let list) = context.source.loader.state(Calls.jobList, JobListParams())
        else { return nil }
        return Set(list.jobs.map(\.id))
    }

    var body: some View {
        let params = RunGetParams(run: run)
        let loader = context.source.loader
        let state = activityUncheckedState(
            entry, run: loader.state(Calls.runGet, params), store: context.source.store,
            jobsInForce: jobsInForce)
        VStack(alignment: .leading, spacing: Space.cards) {
            switch state.run {
            case .loading: EmptyView()
            case .failed:
                ActivityCouldNotRead { Task { await loader.tryAgain(Calls.runGet, params) } }
            case .read(let facts):
                // What was missing is already under the title.
                if entry.said == nil {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Outcome(activityDot(facts.mark), facts.check)
                        if let detail = facts.detail {
                            MarkedTextView(
                                detail, role: .note, outsideLabel: ShellWords.fromOutside)
                        }
                    }
                }
                if let session = entry.session, context.opens(.chat(session)) {
                    JobReplyView(context: context, place: JobReplyPlace(session: session, run: run))
                }
                links(opens: state.opens)
                if let note = facts.note { Phrase(note, .note) }
                if let acts = context.acts {
                    ActivityRunActs(facts: facts, run: run, zone: context.zone, acts: acts) {
                        later
                    }
                }
            }
        }
        .holdingRead(Calls.runGet, params, in: loader)
        .background {
            if entry.job != nil {
                Color.clear.holdingRead(Calls.jobList, JobListParams(), in: loader)
            }
        }
    }

    /// The ways to the run's chat and to its job.
    private func links(opens: ActivityLink?) -> some View {
        HStack(spacing: Space.inCard) {
            if let session = entry.session { JobChatLink(context: context, session: session) }
            if case .job = opens?.route, let opens {
                TextLink(opens.words) { context.navigation.open(opens.route) }
            }
        }
    }
}

/// A press on a run.
private enum ActivityRunPress: Hashable {
    case done, runAgain, right, wrong
}

/// The acts on a run, the question whether it was right, and under them the
/// card or the lines of the press made last. While one is on its way the
/// others wait.
private struct ActivityRunActs<Later: View>: View {
    let facts: ActivityUncheckedFacts
    let run: RunId
    let zone: DrawingZone
    let later: Later
    @State private var done: ActControl<RunMarkSeenParams, RunMarkSeenReturns>
    @State private var again: ActControl<RunAgainParams, RunAgainReturns>
    @State private var label: ActControl<AuditLabelParams, AuditLabelReturns>
    @State private var pressed: ActivityRunPress?

    init(
        facts: ActivityUncheckedFacts, run: RunId, zone: DrawingZone, acts: ActRunner,
        @ViewBuilder later: () -> Later
    ) {
        self.facts = facts
        self.run = run
        self.zone = zone
        self.later = later()
        // Made here, so the first frame already has them.
        _done = State(initialValue: acts.control(for: Calls.runMarkSeen))
        _again = State(initialValue: acts.control(for: Calls.runAgain))
        _label = State(initialValue: acts.control(for: Calls.auditLabel))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Group {
                if facts.labels { wasItRight }
                HStack(spacing: Space.blocks) {
                    later
                    Spacer(minLength: 0)
                    if facts.acts.contains(.runAgain) {
                        ActButton(
                            ActivityWords.runAgain, kind: .line, state: state(of: .runAgain)
                        ) { press(.runAgain) }
                    }
                    if facts.acts.contains(.markSeen) {
                        ActButton(ActivityWords.done, kind: .ink, state: state(of: .done)) {
                            press(.done)
                        }
                    }
                }
            }
            .disabled(!(done.state.isAtAnEnd && again.state.isAtAnEnd && label.state.isAtAnEnd))
            switch pressed {
            case .done: ActivityActLines(control: done, zone: zone) { press(.done) }
            case .runAgain: ActivityActLines(control: again, zone: zone) { press(.runAgain) }
            case .right: ActivityActLines(control: label, zone: zone) { press(.right) }
            case .wrong: ActivityActLines(control: label, zone: zone) { press(.wrong) }
            case nil: EmptyView()
            }
        }
        // Nothing is confirmed, or sent again, from a row the owner left.
        .onDisappear {
            done.leave()
            again.leave()
            label.leave()
        }
    }

    private var wasItRight: some View {
        HStack(spacing: Space.related) {
            Phrase(ActivityWords.wasItRight, .askedTitle)
                .frame(maxWidth: .infinity, alignment: .leading)
            ActButton(ActivityWords.right, kind: .line, height: .small, state: state(of: .right)) {
                press(.right)
            }
            ActButton(ActivityWords.wrong, kind: .line, height: .small, state: state(of: .wrong)) {
                press(.wrong)
            }
        }
    }

    private func state(of press: ActivityRunPress) -> ActButtonState {
        let atAnEnd =
            switch press {
            case .done: done.state.isAtAnEnd
            case .runAgain: again.state.isAtAnEnd
            case .right, .wrong: label.state.isAtAnEnd
            }
        return pressed == press && !atAnEnd ? .sending : .ready
    }

    private func press(_ press: ActivityRunPress) {
        pressed = press
        Task {
            switch press {
            case .done: await done.press(RunMarkSeenParams(runs: [run]))
            case .runAgain: await again.press(RunAgainParams(run: run))
            case .right: await label.press(AuditLabelParams(run: run, label: "right"))
            case .wrong: await label.press(AuditLabelParams(run: run, label: "wrong"))
            }
        }
    }
}
