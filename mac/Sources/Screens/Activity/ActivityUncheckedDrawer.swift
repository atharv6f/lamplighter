// The drawer of a run that failed or could not be checked, over the board's
// right side: how it went and why, and what moves it out of Needs you.
// Opening it alone moves nothing.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The drawer of a failed or unchecked run in Needs you.
struct ActivityUncheckedDrawer: View {
    let entry: AttentionEntry
    let run: RunId
    /// The jobs in force, once `job.list` has answered.
    let jobsInForce: Set<JobId>?
    let context: ScreenContext
    let close: @MainActor () -> Void

    var body: some View {
        let params = RunGetParams(run: run)
        let loader = context.source.loader
        let state = activityUncheckedState(
            entry, run: loader.state(Calls.runGet, params), store: context.source.store,
            now: context.now(), zone: context.zone, jobsInForce: jobsInForce)
        Drawer(
            closeWords: ActivityWords.closeDrawer, closeTip: ActivityWords.closeDrawerTip,
            close: close
        ) {
            // The time goes under the name: a name of two lines would leave
            // it beside the first, halfway down.
            VStack(alignment: .leading, spacing: Space.inControl) {
                ActivityNameView(name: state.title, role: .activityDrawerTitle)
                Phrase(state.when, .note)
            }
        } content: {
            switch state.run {
            case .loading:
                EmptyView()
            case .failed:
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(ReadWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                        Task { await loader.tryAgain(Calls.runGet, params) }
                    }
                }
            case .read(let facts):
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Outcome(activityDot(facts.mark), facts.check)
                    if let detail = facts.detail {
                        MarkedTextView(detail, role: .note, outsideLabel: ShellWords.fromOutside)
                    }
                }
                if let acts = context.acts {
                    ActivityUncheckedActs(facts: facts, run: run, zone: context.zone, acts: acts)
                }
            }
            if let link = state.opens, context.opens(link.route) {
                TextLink(link.words) { context.navigation.open(link.route) }
            }
        }
        .holdingRead(Calls.runGet, params, in: loader)
    }
}

/// A press on an unchecked run.
private enum ActivityUncheckedPress: Hashable {
    case markSeen, runAgain, right, wrong
}

/// The drawer's acts on the run, the question whether it was right, and
/// under them the card or the lines of the press made last. While one is on
/// its way the others wait.
private struct ActivityUncheckedActs: View {
    let facts: ActivityUncheckedFacts
    let run: RunId
    let zone: DrawingZone
    @State private var markSeen: ActControl<RunMarkSeenParams, RunMarkSeenReturns>
    @State private var again: ActControl<RunAgainParams, RunAgainReturns>
    @State private var label: ActControl<AuditLabelParams, AuditLabelReturns>
    @State private var pressed: ActivityUncheckedPress?

    init(facts: ActivityUncheckedFacts, run: RunId, zone: DrawingZone, acts: ActRunner) {
        self.facts = facts
        self.run = run
        self.zone = zone
        // Made here, as the home page makes its composer's control, so the
        // first frame already has them.
        _markSeen = State(initialValue: acts.control(for: Calls.runMarkSeen))
        _again = State(initialValue: acts.control(for: Calls.runAgain))
        _label = State(initialValue: acts.control(for: Calls.auditLabel))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                FlowRow(spacing: Space.blocks) {
                    ForEach(facts.acts, id: \.self) { act in
                        let press: ActivityUncheckedPress = act == .markSeen ? .markSeen : .runAgain
                        ActButton(
                            act == .markSeen ? ActivityWords.markSeen : ActivityWords.runAgain,
                            kind: act == facts.acts.first ? .ink : .line,
                            state: state(of: press)
                        ) { self.press(press) }
                    }
                }
                if facts.labels {
                    HStack(spacing: Space.related) {
                        Phrase(ActivityWords.wasItRight, .askedTitle)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        ActButton(
                            ActivityWords.right, kind: .line, height: .small,
                            state: state(of: .right)
                        ) { press(.right) }
                        ActButton(
                            ActivityWords.wrong, kind: .line, height: .small,
                            state: state(of: .wrong)
                        ) { press(.wrong) }
                    }
                }
            }
            .disabled(!(markSeen.state.isAtAnEnd && again.state.isAtAnEnd && label.state.isAtAnEnd))
            switch pressed {
            case .markSeen: ActivityActLines(control: markSeen, zone: zone) { press(.markSeen) }
            case .runAgain: ActivityActLines(control: again, zone: zone) { press(.runAgain) }
            case .right: ActivityActLines(control: label, zone: zone) { press(.right) }
            case .wrong: ActivityActLines(control: label, zone: zone) { press(.wrong) }
            case nil: EmptyView()
            }
            Phrase(facts.note, .note)
        }
        // Nothing is confirmed, or sent again, from a drawer the owner closed.
        .onDisappear {
            markSeen.leave()
            again.leave()
            label.leave()
        }
    }

    private func state(of press: ActivityUncheckedPress) -> ActButtonState {
        let atAnEnd =
            switch press {
            case .markSeen: markSeen.state.isAtAnEnd
            case .runAgain: again.state.isAtAnEnd
            case .right, .wrong: label.state.isAtAnEnd
            }
        return pressed == press && !atAnEnd ? .sending : .ready
    }

    private func press(_ press: ActivityUncheckedPress) {
        pressed = press
        Task {
            switch press {
            case .markSeen: await markSeen.press(RunMarkSeenParams(runs: [run]))
            case .runAgain: await again.press(RunAgainParams(run: run))
            case .right: await label.press(AuditLabelParams(run: run, label: "right"))
            case .wrong: await label.press(AuditLabelParams(run: run, label: "wrong"))
            }
        }
    }
}
