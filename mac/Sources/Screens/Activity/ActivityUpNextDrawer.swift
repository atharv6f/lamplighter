// The drawer of a job that is due next, over the board's right side: when
// it is due, what the job is, and its three acts. Each act takes a press on
// its challenge card, as the contract asks of acts that take power away.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The drawer of a due time in Up next.
struct ActivityUpNextDrawer: View {
    let due: DueTime
    let context: ScreenContext
    let close: @MainActor () -> Void

    var body: some View {
        let params = JobGetParams(job: due.job.job)
        let loader = context.source.loader
        let state = activityUpNextState(
            due, job: loader.state(Calls.jobGet, params), now: context.now(), zone: context.zone)
        Drawer(
            closeWords: ActivityWords.closeDrawer, closeTip: ActivityWords.closeDrawerTip,
            close: close
        ) {
            RecordTextView(state.title, role: .activityDrawerTitle)
        } content: {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Outcome(.idle, state.due)
                if case .read(let facts) = state.job {
                    Phrase(facts.about, .note)
                }
            }
            switch state.job {
            case .loading:
                EmptyView()
            case .failed:
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(ReadWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                        Task { await loader.tryAgain(Calls.jobGet, params) }
                    }
                }
            case .read(let facts):
                VStack(alignment: .leading, spacing: Space.related) {
                    NameValue(ActivityWords.modeName, nameWidth: 112) {
                        ActivityShownValue(value: facts.mode, role: .pairValue)
                    }
                    NameValue(ActivityWords.repliesName, nameWidth: 112) {
                        ActivityShownValue(value: facts.replies, role: .pairValue)
                    }
                }
                if let acts = context.acts {
                    ActivityUpNextActs(facts: facts, due: due, zone: context.zone, acts: acts)
                }
            }
            if context.opens(state.opensJob) {
                TextLink(ActivityWords.openJob) { context.navigation.open(state.opensJob) }
            }
        }
        .holdingRead(Calls.jobGet, params, in: loader)
    }
}

/// A value in the app's words, or one this app does not know as its own
/// text in mono.
struct ActivityShownValue: View {
    let value: ShownValue
    let role: TextRole

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): RecordTextView(text, role: role)
        }
    }
}

/// The drawer's acts on the job, and under them the card or the lines of
/// the act pressed last. While one act is on its way the others wait.
private struct ActivityUpNextActs: View {
    let facts: ActivityUpNextFacts
    let due: DueTime
    let zone: DrawingZone
    @State private var runNow: ActControl<JobRunNowParams, JobRunNowReturns>
    @State private var skip: ActControl<JobSkipParams, JobSkipReturns>
    @State private var pause: ActControl<JobPauseParams, JobPauseReturns>
    @State private var pressed: ActivityUpNextAct?

    init(facts: ActivityUpNextFacts, due: DueTime, zone: DrawingZone, acts: ActRunner) {
        self.facts = facts
        self.due = due
        self.zone = zone
        // Made here, as the home page makes its composer's control, so the
        // first frame already has them.
        _runNow = State(initialValue: acts.control(for: Calls.jobRunNow))
        _skip = State(initialValue: acts.control(for: Calls.jobSkip))
        _pause = State(initialValue: acts.control(for: Calls.jobPause))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            FlowRow(spacing: Space.blocks) {
                ForEach(facts.acts, id: \.self) { act in
                    ActButton(
                        words(act), kind: act == .runNow ? .ink : .line,
                        state: pressed == act && !atAnEnd(act) ? .sending : .ready
                    ) { press(act) }
                }
            }
            .disabled(!(atAnEnd(.runNow) && atAnEnd(.skip) && atAnEnd(.pause)))
            switch pressed {
            case .runNow: ActivityActLines(control: runNow, zone: zone) { press(.runNow) }
            case .skip: ActivityActLines(control: skip, zone: zone) { press(.skip) }
            case .pause: ActivityActLines(control: pause, zone: zone) { press(.pause) }
            case nil: EmptyView()
            }
            Phrase(facts.actsNote, .note)
        }
        // Nothing is confirmed, or sent again, from a drawer the owner closed.
        .onDisappear {
            runNow.leave()
            skip.leave()
            pause.leave()
        }
    }

    private func words(_ act: ActivityUpNextAct) -> AppWords {
        switch act {
        case .runNow: ActivityWords.runNow
        case .skip: ActivityWords.skipThisOne
        case .pause: ActivityWords.pause
        }
    }

    private func atAnEnd(_ act: ActivityUpNextAct) -> Bool {
        switch act {
        case .runNow: runNow.state.isAtAnEnd
        case .skip: skip.state.isAtAnEnd
        case .pause: pause.state.isAtAnEnd
        }
    }

    private func press(_ act: ActivityUpNextAct) {
        pressed = act
        let job = due.job.job
        Task {
            switch act {
            case .runNow: await runNow.press(JobRunNowParams(job: job))
            case .skip: await skip.press(JobSkipParams(job: job, at: due.at))
            case .pause: await pause.press(JobPauseParams(job: job))
            }
        }
    }
}

/// Under the acts: the challenge's card while it waits for the owner, then
/// what came of the act when it did not simply work.
struct ActivityActLines<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>
    let zone: DrawingZone
    let pressAgain: @MainActor () -> Void

    var body: some View {
        if let card = control.card {
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await control.pressConfirming() } },
                cancel: { control.cancel() })
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: pressAgain()
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .openWorkingChat: break
                }
            }
        }
    }
}
