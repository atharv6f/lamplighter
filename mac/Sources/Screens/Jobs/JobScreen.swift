// One job: what it needs the owner for, its name with the switch that turns it
// on or off, Edit and Delete, what it does, when and in which mode, its skill
// and the chat it was set up in, "Run now" while no run works, its run with
// Stop while one does, its results, one at a time, and the box that asks about
// the one shown or about the job. Turning it back on takes the service's
// stronger confirmation, whose card is drawn under the head; a job that changes
// while that card is up takes the prompt back.

import Core
import Design
import LinkRecords
import SwiftUI

/// The page of one job.
struct JobScreen: View {
    let context: ScreenContext
    let job: JobId
    /// The parts the gate let in on this page.
    let plugged: [PartLine]
    @State private var controls: JobControls
    @State private var chat: JobPageChat
    @State private var needsYou: NeedsYouPresses
    /// The result picked, by its time's key, or nil for the newest.
    @State private var picked: OccurrenceKey?

    /// The route's view line. Another job, or another result of the same one,
    /// gets a page of its own, or its page would keep the controls, the box
    /// and the pick of the one before it.
    static let line = ViewLine(route: .job) { route, parts, context in
        guard case .job(let job, let result) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobScreen(context: context, job: job, result: result, plugged: parts)
                .id(JobPageId(job: job, result: result, source: ObjectIdentifier(context.source))))
    }

    init(context: ScreenContext, job: JobId, result: OccurrenceKey?, plugged: [PartLine]) {
        self.context = context
        self.job = job
        self.plugged = plugged
        _picked = State(initialValue: result)
        // Made here so the first frame has its controls; SwiftUI keeps the
        // first one.
        _controls = State(initialValue: JobControls(job: job, acts: context.acts))
        _chat = State(
            initialValue: JobPageChat(
                job: job, acts: context.acts, navigation: context.navigation))
        _needsYou = State(initialValue: NeedsYouPresses(acts: context.acts))
    }

    private var runs: JobRunsParams { JobRunsParams(job: job) }

    var body: some View {
        let loader = context.source.loader
        let state = jobState(
            job: loader.state(Calls.jobGet, JobGetParams(job: job)),
            runs: loader.list(Calls.jobRuns, runs), sessions: context.source.store.sessions,
            now: context.now(), zone: context.zone)
        Group {
            switch state {
            case .loading:
                PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    // A job deleted since still says what its last run left.
                    JobNeedsYou(job: job, plugged: plugged, context: context)
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.jobGet, JobGetParams(job: job)) }
                    }
                }
            case .loaded(let facts, let results):
                page(facts, results: results)
            }
        }
        .environment(\.needsYouPresses, needsYou)
        .holdingRead(Calls.jobGet, JobGetParams(job: job), in: loader)
        .holdingList(Calls.jobRuns, runs, in: loader)
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            controls.resuming?.leave()
            controls.pausing?.leave()
            controls.runningNow?.leave()
            chat.leave()
            needsYou.leave()
        }
    }

    private var isAtWork: Bool {
        jobWorking(job, in: context.source.store.status) != nil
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

    private func page(_ facts: JobFacts, results: JobResultsList) -> some View {
        PlacePage(
            title: { RecordTextView(facts.name, role: .pageTitle) },
            back: { BackLink(JobsWords.jobs) { context.navigation.back() } },
            action: { head(facts) },
            foot: {
                JobPageChatBox(
                    chat: chat, result: results.shown(picked)?.chat, context: context)
            }
        ) {
            JobNeedsYou(job: job, plugged: plugged, context: context)
            VStack(alignment: .leading, spacing: Space.blocks) {
                WrittenText(
                    facts.brief, roles: .written(body: .jobsBrief),
                    outsideLabel: JobsWords.fromOutside)
                FlowRow(spacing: Space.inCard) {
                    JobsLineView(facts.when, role: .itemDetail)
                    JobsLineView(facts.mode, role: .itemDetail)
                    // While a run works its Stop is in the box under this
                    // line, as on the board, and a second run is not offered.
                    if controls.runningNow != nil, !isAtWork {
                        if controls.isStarting(context.source.loader.list(Calls.jobRuns, runs)) {
                            Phrase(JobsWords.starting, .itemDetail)
                        } else {
                            TextLink(JobsWords.runNow) { Task { await controls.runNow() } }
                        }
                    }
                }
            }
            JobTiesView(facts: facts, context: context)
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
            JobResultsView(
                results: results, context: context, job: job, picked: $picked,
                readMore: {
                    Task { await context.source.loader.readMore(Calls.jobRuns, self.runs) }
                },
                tryAgain: {
                    Task { await context.source.loader.tryAgain(Calls.jobRuns, self.runs) }
                })
        }
        .onChange(of: facts.jobHash) { controls.resuming?.recordChanged() }
        .onChange(of: isAtWork) { _, atWork in
            if atWork { controls.runIsAtWork() }
        }
    }

    /// The head's right side: whether it is on, its switch, and Edit and
    /// Delete when the service offers them.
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
            if context.canDelete(by: Calls.jobRemove) {
                Button {
                    context.askToDelete(job: job)
                } label: {
                    IconWords(icon: .delete, words: DeletingWords.delete)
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

/// What the job is tied to, for one that is: the skill it works by, and the
/// chat it was set up in. Each name opens its page.
private struct JobTiesView: View {
    let facts: JobFacts
    let context: ScreenContext

    var body: some View {
        if facts.skill != nil || facts.setUpIn != nil {
            VStack(alignment: .leading, spacing: Space.blocks) {
                if let skill = facts.skill {
                    NameValue(JobsWords.skill) {
                        JobsRecordLink(name: skill.name, opens: skill.opens, context: context)
                    }
                }
                if let chat = facts.setUpIn {
                    NameValue(JobsWords.setUpIn) {
                        Button {
                            context.navigation.open(chat.opens)
                        } label: {
                            ChatsInOrderChatName(name: chat.name, role: .rowLink)
                        }
                        .buttonStyle(.press(.link))
                        .disabled(!context.opens(chat.opens))
                    }
                }
            }
        }
    }
}

/// What makes a job's page another one.
private struct JobPageId: Hashable {
    let job: JobId
    let result: OccurrenceKey?
    let source: ObjectIdentifier
}

/// The box at the foot: it asks in the chat of the result shown, or in a new
/// one about the job when there is no such chat.
private struct JobPageChatBox: View {
    let chat: JobPageChat
    /// The chat of the result shown.
    let result: SessionId?
    let context: ScreenContext

    var body: some View {
        @Bindable var start = chat.start
        PageChatBox(
            prompt: result == nil ? JobsWords.askAboutTheJob : JobsWords.askAboutTheResult,
            draft: $start.draft, maySend: chat.maySend, send: send,
            sendsOut: sendsOut
        ) {
            after
        } controls: {
            EmptyView()
        }
        .off(context.acts == nil ? ActWords.notRunning : nil)
        .holdingModels(in: context.source.loader)
    }

    /// Only a new chat about the job sends it: the result's own chat goes on
    /// with the model it has.
    private var sendsOut: AccountLine? {
        result == nil ? context.source.loader.sendsOut(chat.start.thing) : nil
    }

    /// How the last message went, when it did not open its chat.
    @ViewBuilder private var after: some View {
        switch chat.sentTo {
        case nil: EmptyView()
        case .new:
            PageChatStartAfter(start: chat.start, zone: context.zone, sendAgain: send)
        case .result:
            if let reply = chat.reply {
                PageActAfter(
                    control: reply, zone: context.zone,
                    tryAgain: { await chat.tryReplyAgain() }, pressAgain: send)
            }
        }
    }

    private func send() {
        let sendOut = sendsOut != nil
        Task { await chat.send(to: result.map { .result($0) } ?? .new, sendOut: sendOut) }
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
