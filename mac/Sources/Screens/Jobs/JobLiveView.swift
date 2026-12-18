// On a job's page while one of its runs works: since when it runs, with Stop,
// each call it made in the app's own words, what it does now, its check still
// to come, and what it has used against the job's limits. The calls are read
// from the run's chat, whose timeline follows the run as it is saved; until
// they are, the box says since when, with Stop, and what it has used.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A job's run at work, followed.
struct JobLiveView: View {
    let context: ScreenContext
    let job: Job
    let working: Working
    @State private var stopping: ActControl<SessionStopParams, SessionStopReturns>?

    init(context: ScreenContext, job: Job, working: Working) {
        self.context = context
        self.job = job
        self.working = working
        _stopping = State(initialValue: context.acts?.control(for: Calls.sessionStop))
    }

    private var timeline: SessionTimelineParams { SessionTimelineParams(session: working.session) }

    var body: some View {
        let loader = context.source.loader
        Group {
            switch loader.state(Calls.sessionTimeline, timeline) {
            case .notAsked, .loading:
                drawn(unread)
            case .failed(let failure):
                drawn(unread)
                JobsReadFailedView(failure) {
                    Task { await loader.tryAgain(Calls.sessionTimeline, timeline) }
                }
            case .loaded(let answer):
                drawn(
                    jobLiveFacts(
                        working, job: job, items: answer.items, runs: answer.runs,
                        now: context.now(), zone: context.zone))
            }
        }
        .holdingRead(Calls.sessionTimeline, timeline, in: loader)
        // Nothing is sent again from a page the owner left.
        .onDisappear { stopping?.leave() }
    }

    /// The box while the run's calls are not read: since when, Stop, and
    /// what it has used.
    private var unread: JobLiveFacts {
        jobLiveFactsUnread(
            working, job: job, openRun: jobLiveOpenRun(working.session, in: context.source.store),
            now: context.now(), zone: context.zone)
    }

    private func drawn(_ facts: JobLiveFacts) -> some View {
        SideBox {
            HStack(spacing: 12) {
                Outcome(.work, facts.since)
                Spacer(minLength: 0)
                if let stopping, let run = facts.run {
                    Button {
                        Task {
                            await stopping.press(
                                SessionStopParams(session: working.session, run: run))
                        }
                    } label: {
                        HStack(spacing: 10) {
                            RoundedRectangle(cornerRadius: 2)
                                .fill(Palette.ink)
                                .frame(width: 9, height: 9)
                                .accessibilityHidden(true)
                            Text(JobsWords.stop.text)
                        }
                    }
                    .buttonStyle(.canvas(.line))
                    .disabled(!stopping.state.isAtAnEnd)
                }
            }
            if let stopping,
                let after = actAfter(
                    stopping.state, canTryAgain: stopping.canTryAgain,
                    proofNotPossible: stopping.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain]) { _ in
                    Task { await stopping.tryAgain() }
                }
            }
            if !facts.steps.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(facts.steps.enumerated()), id: \.offset) { _, step in
                        JobLiveStepView(step: step)
                    }
                }
                .padding(.top, 6)
            }
            Phrase(facts.used, .note)
        }
    }
}

/// One line of the live run: a done call quiet, the one at work marked and
/// strong, the check still to come quieter.
private struct JobLiveStepView: View {
    let step: JobLiveStep

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            switch step.state {
            case .done:
                Dot(.pass, size: .size6)
                JobsLineView(step.line, role: .jobsTryText)
            case .now:
                Dot(.now, size: .size6)
                JobsLineView(step.line, role: .jobsTryWho)
            case .next:
                Dot(.idle, size: .size6)
                JobsLineView(step.line, role: .jobsStepNext)
            }
        }
    }
}
