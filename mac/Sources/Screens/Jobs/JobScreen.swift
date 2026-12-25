// One job: its name with the switch that turns it on or off and Edit, what it
// does, when and in which mode, "Run now" while no run works, its run with
// Stop while one does, what its last run tried when that run failed, and its
// runs. Turning it back on takes the service's stronger confirmation, whose
// card is drawn under the head; a job that changes while that card is up
// takes the prompt back.

import Core
import Design
import LinkRecords
import SwiftUI

/// The page of one job.
struct JobScreen: View {
    let context: ScreenContext
    let job: JobId
    @State private var controls: JobControls

    static let line = ViewLine(route: .job) { route, _, context in
        guard case .job(let job) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobScreen(context: context, job: job).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, job: JobId) {
        self.context = context
        self.job = job
        // Made here so the first frame has its controls; SwiftUI keeps the
        // first one.
        _controls = State(initialValue: JobControls(job: job, acts: context.acts))
    }

    private var runs: JobRunsParams { JobRunsParams(job: job) }

    var body: some View {
        let loader = context.source.loader
        let occurrences = loader.list(Calls.jobRuns, runs)
        let state = jobState(
            job: loader.state(Calls.jobGet, JobGetParams(job: job)),
            runs: occurrences, now: context.now(), zone: context.zone)
        Group {
            switch state {
            case .loading:
                PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.jobGet, JobGetParams(job: job)) }
                    }
                }
            case .loaded(let facts, let runs):
                page(facts, runs: runs, failed: lastFailed(occurrences))
            }
        }
        .holdingRead(Calls.jobGet, JobGetParams(job: job), in: loader)
        .holdingList(Calls.jobRuns, runs, in: loader)
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            controls.resuming?.leave()
            controls.pausing?.leave()
            controls.runningNow?.leave()
        }
    }

    /// The job's last run, when it failed, from the runs read so far. Its
    /// tries are read from its chat, so a service that offers no chats shows
    /// only the run's row.
    private func lastFailed(_ occurrences: ReadState<PagedList<JobRunsReturns>>) -> Occurrence? {
        guard case .loaded(let list) = occurrences,
            context.source.store.facts?.offers(Calls.sessionTimeline.row.capability) == true
        else { return nil }
        return jobLastFailed(list.pages.flatMap(\.occurrences))
    }

    /// Whether a change to the job was drafted and not saved. It is saved
    /// from Edit, so nothing is said where Edit can't be opened.
    private var changeWaits: Bool {
        let jobs = context.source.loader.state(Calls.jobList, JobListParams())
        return context.opens(.jobEdit(job)) && jobsChangeWaiting(on: job, in: jobs) != nil
    }

    /// The job and its run at work, when the service's status names one and
    /// offers its chat's timeline.
    private func liveRun() -> (job: Job, working: Working)? {
        let store = context.source.store
        guard store.facts?.offers(Calls.sessionTimeline.row.capability) == true,
            let working = jobWorking(job, in: store.status),
            case .loaded(let answer) = context.source.loader.state(
                Calls.jobGet, JobGetParams(job: job))
        else { return nil }
        return (answer.job, working)
    }

    private func page(_ facts: JobFacts, runs: JobRunsList, failed: Occurrence?) -> some View {
        PlacePage(
            title: { RecordTextView(facts.name, role: .pageTitle) },
            back: { BackLink(JobsWords.jobs) { context.navigation.back() } },
            action: { head(facts) }
        ) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                WrittenText(
                    facts.brief, roles: .written(body: .jobsBrief),
                    outsideLabel: JobsWords.fromOutside)
                FlowRow(spacing: Space.inCard) {
                    JobsLineView(facts.when, role: .itemDetail)
                    JobsLineView(facts.mode, role: .itemDetail)
                    // While a run works its Stop is in the box under this
                    // line, as on the board, and a second run is not offered.
                    if let running = controls.runningNow,
                        jobWorking(job, in: context.source.store.status) == nil
                    {
                        TextLink(JobsWords.runNow) { Task { await controls.runNow() } }
                            .disabled(running.state == .sending)
                    }
                }
            }
            if changeWaits {
                Notice(JobsWords.changeWaiting) {
                    TextLink(JobsWords.openTheChange) { context.navigation.open(.jobEdit(job)) }
                }
            }
            JobAfterView(controls: controls, zone: context.zone)
            if let live = liveRun() {
                JobLiveView(context: context, job: live.job, working: live.working)
                    .id(live.working.session)
            }
            if let failed, let session = failed.session {
                JobFailedView(context: context, job: job, occurrence: failed, session: session)
                    .id(failed.key)
            }
            JobRunsView(
                runs: runs, context: context,
                readMore: {
                    Task { await context.source.loader.readMore(Calls.jobRuns, self.runs) }
                },
                tryAgain: {
                    Task { await context.source.loader.tryAgain(Calls.jobRuns, self.runs) }
                })
        }
        .onChange(of: facts.jobHash) { controls.resuming?.recordChanged() }
    }

    /// The head's right side: whether it is on, its switch, and Edit when
    /// the service offers editing.
    private func head(_ facts: JobFacts) -> some View {
        HStack(spacing: Space.blocks) {
            Phrase(facts.onWords, .note)
                .accessibilityHidden(true)
            Toggle(isOn: switchBinding(facts)) {
                Text(JobsLineView.drawn(JobsLine([.record(facts.name)]) + JobsWords.runsOnSchedule))
            }
            .toggleStyle(.canvasSwitch)
            .disabled(controls.pausing == nil)
            if context.opens(.jobEdit(job)) {
                Button {
                    context.navigation.open(.jobEdit(job))
                } label: {
                    IconWords(icon: .edit, words: JobsWords.edit)
                }
                .buttonStyle(.canvas(.line))
            }
        }
    }

    /// The switch shows the job as the service has it; flipping it sends the
    /// act, and the read that follows moves it.
    private func switchBinding(_ facts: JobFacts) -> Binding<Bool> {
        Binding(
            get: { facts.on },
            set: { on in
                Task {
                    await controls.turn(on: on, shown: facts.jobHash) { [context, job] in
                        if case .loaded(let answer) = context.source.loader.state(
                            Calls.jobGet, JobGetParams(job: job))
                        {
                            return answer.job.jobHash
                        }
                        return nil
                    }
                }
            })
    }
}

/// Under the head: the card of the confirmation that turns the job back on,
/// and the lines after each act with what they offer.
private struct JobAfterView: View {
    let controls: JobControls
    let zone: DrawingZone

    var body: some View {
        if let resuming = controls.resuming {
            if let card = resuming.card {
                ChallengeCardView(
                    card: card, state: resuming.state, zone: zone,
                    confirm: { Task { await resuming.pressConfirming() } },
                    cancel: { resuming.cancel() })
            }
            after(resuming.state, resuming.canTryAgain, resuming.proofNotPossible) {
                Task { await resuming.tryAgain() }
            }
        }
        if let pausing = controls.pausing {
            after(pausing.state, pausing.canTryAgain, pausing.proofNotPossible) {
                Task { await pausing.tryAgain() }
            }
        }
        if let running = controls.runningNow {
            after(running.state, running.canTryAgain, running.proofNotPossible) {
                Task { await running.tryAgain() }
            }
        }
    }

    @ViewBuilder private func after(
        _ state: ActState, _ canTryAgain: Bool, _ proofNotPossible: Bool,
        tryAgain: @escaping @MainActor () -> Void
    ) -> some View {
        if let after = actAfter(
            state, canTryAgain: canTryAgain, proofNotPossible: proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain]) { _ in tryAgain() }
        }
    }
}

/// The job's runs, under their label, with "Earlier runs" while there are
/// more to read. A row with a run opens the run's chat, working or ended.
private struct JobRunsView: View {
    let runs: JobRunsList
    let context: ScreenContext
    let readMore: () -> Void
    let tryAgain: () -> Void

    var body: some View {
        switch runs {
        case .loading:
            EmptyView()
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: tryAgain)
        case .loaded(let rows, _) where rows.isEmpty:
            RowGroup(JobsWords.runs) {
                Phrase(JobsWords.noRunsYet, .itemDetail)
            }
        case .loaded(let rows, let more):
            RowGroup(JobsWords.runs) {
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                    if let chat = row.chat, context.opens(.chat(chat)) {
                        Button {
                            context.navigation.open(.chat(chat))
                        } label: {
                            HStack(spacing: Space.inCard) {
                                JobRunRowView(row: row)
                                Chevron()
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.press(.row))
                    } else {
                        JobRunRowView(row: row)
                    }
                }
            }
            JobsMoreView(more: more, readMore: readMore)
        }
    }
}

/// One row of runs: when, what happened, and how it went.
private struct JobRunRowView: View {
    let row: JobRunRow

    var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            When(row.when, width: 96)
            Group {
                switch row.text {
                case .run(let line):
                    WrittenText(
                        line, roles: .written(body: .jobsRunLine),
                        outsideLabel: JobsWords.fromOutside)
                case .words(let words):
                    Phrase(words, .itemDetail)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let outcome = row.outcome { JobsOutcomeView(outcome) }
        }
    }
}

/// "Earlier runs" while a list has more, or why its next page failed.
struct JobsMoreView: View {
    let more: MorePages
    let readMore: () -> Void

    var body: some View {
        switch more {
        case .end, .loading:
            EmptyView()
        case .ready:
            TextLink(JobsWords.earlierRuns, action: readMore)
        case .failed(let failure):
            JobsReadFailedView(failure, tryAgain: readMore)
        }
    }
}
