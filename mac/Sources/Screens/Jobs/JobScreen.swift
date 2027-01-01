// One job: where it stands as the page's title, then two columns. What it needs
// the owner for is first, else what it last came to; beside that is what it did
// lately, what comes next, and what it reads and asks. Every way to change it is
// in the menu at the top: Change, Undo the last change, Run now, Pause or Resume,
// and Delete. Turning a job back on takes the service's stronger confirmation, and
// undoing its last change a yes to what comes back. The card of either is drawn
// under the head; a job that changes while one is up takes the prompt back.
//
// What a job makes, such as a table it keeps, will stand where the result does.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of one job.
struct JobScreen: View {
    let context: ScreenContext
    let job: JobId
    /// The parts the gate let in on this page.
    let plugged: [PartLine]
    @State private var controls: JobControls
    @State private var model: JobModelChange
    @State private var chat: JobPageChat
    @State private var needsYou: NeedsYouPresses
    /// The result picked, by its time's key, or nil for the newest.
    @State private var picked: OccurrenceKey?
    @State private var menuOpen = false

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
        _model = State(initialValue: JobModelChange(job: job, acts: context.acts))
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
            runs: loader.list(Calls.jobRuns, runs), accounts: loader.ownersAccounts,
            sessions: context.source.store.sessions, now: context.now(), zone: context.zone)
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
            case .check(let name, let chat):
                PlacePage {
                    RecordTextView(name, role: .pageTitle)
                } back: {
                    BackLink(JobsWords.jobs) { context.navigation.back() }
                } lead: {
                    Phrase(CheckWords.livesInAChat, .lead)
                } content: {
                    Button(CheckWords.openItsChat.text) { context.navigation.open(.chat(chat)) }
                        .buttonStyle(.canvas(.line))
                        .disabled(!context.opens(.chat(chat)))
                }
            case .loaded(let facts, let results):
                page(facts, results: results)
            }
        }
        .environment(\.needsYouPresses, needsYou)
        .holdingRead(Calls.jobGet, JobGetParams(job: job), in: loader)
        .holdingList(Calls.jobRuns, runs, in: loader)
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        .holdingAccounts(in: loader)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            controls.leave()
            model.leave()
            chat.leave()
            needsYou.leave()
        }
    }

    private var isAtWork: Bool {
        jobWorking(job, in: context.source.store.status) != nil
    }

    /// Whether something about the job waits for the owner now.
    private var waitsForYou: Bool {
        let here = needsYouHere(.job(job), store: context.source.store, now: context.now())
        if case .waits = here { return true }
        return false
    }

    /// Whether a change to the job was drafted and not saved. It is saved
    /// from Change, so nothing is said where Change can't be opened.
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
            title: {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(facts.name, role: .jobsName)
                    if let headline = facts.headline {
                        JobsLineView(headline, role: .pageTitle)
                    }
                }
            },
            width: .wide,
            back: {
                HStack(spacing: 0) {
                    BackLink(JobsWords.jobs) { context.navigation.back() }
                    Spacer(minLength: Space.inCard)
                    menuDots(facts)
                }
            },
            lead: { underTheTitle(facts) },
            foot: {
                JobPageChatBox(
                    chat: chat, result: results.shown(picked)?.chat, context: context)
            }
        ) {
            now
            columns(facts, results: results)
        }
        .onChange(of: facts.jobHash) { controls.jobChanged() }
        .onChange(of: isAtWork) { _, atWork in
            if atWork { controls.runIsAtWork() }
        }
        .onChange(of: results.news(picked), initial: true) { _, news in
            if let news { Task { await controls.saw(news) } }
        }
    }

    /// The line under the title and, for a job that does not go on, the button
    /// that lets it.
    @ViewBuilder private func underTheTitle(_ facts: JobFacts) -> some View {
        if let lead = facts.lead { JobsLineView(lead, role: .lead) }
        if let words = facts.goesOnBy, controls.resuming != nil {
            Button(words.text) { turn(on: true, facts) }
                .buttonStyle(.canvas(.ink))
                .disabled(controls.resuming?.state.isAtAnEnd != true)
        }
        if isStarting { Phrase(JobsWords.starting, .note) }
    }

    /// What is so at this moment: a change that waits, how the last press
    /// went, and the run at work.
    @ViewBuilder private var now: some View {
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
    }

    /// What needs the owner takes the first place, and the result then stands
    /// beside it.
    private func columns(_ facts: JobFacts, results: JobResultsList) -> some View {
        JobColumns {
            JobNeedsYou(job: job, plugged: plugged, context: context)
            if waitsForYou {
                lately(results)
                reach(facts)
            } else {
                shown(results, under: facts)
            }
        } side: {
            if waitsForYou {
                shown(results, under: facts)
                JobComingView(coming: facts.coming)
            } else {
                lately(results)
                JobComingView(coming: facts.coming)
                reach(facts)
            }
        }
    }

    /// What it reads and asks, and under that the model it runs on.
    private func reach(_ facts: JobFacts) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            JobReachView(facts: facts, job: job, context: context)
            if case .loaded(let answer) = context.source.loader.state(
                Calls.jobGet, JobGetParams(job: job))
            {
                JobModelRow(
                    change: model, job: answer.job, isAtWork: isAtWork,
                    runNow: offersRunNow ? { Task { await controls.runNow() } } : nil,
                    context: context)
            }
        }
    }

    private func shown(_ results: JobResultsList, under facts: JobFacts) -> some View {
        JobResultView(
            results: results, picked: picked, title: facts.headline, job: job, context: context
        ) {
            Task { await context.source.loader.tryAgain(Calls.jobRuns, runs) }
        }
    }

    private func lately(_ results: JobResultsList) -> some View {
        JobLatelyView(results: results, picked: $picked) {
            Task { await context.source.loader.readMore(Calls.jobRuns, runs) }
        }
    }

    private var isStarting: Bool {
        !isAtWork && controls.isStarting(context.source.loader.list(Calls.jobRuns, runs))
    }

    /// While a run works its Stop is on the page, and a second run is not
    /// offered.
    private var offersRunNow: Bool {
        controls.runningNow != nil && !isAtWork && !isStarting
    }

    /// The menu of what can be done with the job.
    private func menuDots(_ facts: JobFacts) -> some View {
        IconButton(.more, JobsWords.moreAboutJob) { menuOpen.toggle() }
            .menuOverPage(isOpen: menuOpen) {
                PageMenu(close: { menuOpen = false }) { entries(facts) }
            }
    }

    @ViewBuilder private func entries(_ facts: JobFacts) -> some View {
        if context.opens(.jobEdit(job)) {
            entry(JobsWords.change) { context.navigation.open(.jobEdit(job)) }
        }
        if facts.canUndo, controls.puttingBack != nil {
            entry(JobsWords.undoTheLastChange) { putBack(facts) }
        }
        if offersRunNow {
            entry(JobsWords.runNow) { Task { await controls.runNow() } }
        }
        if facts.going == .on, controls.pausing != nil {
            entry(JobsWords.pause) { turn(on: false, facts) }
        } else if let words = facts.goesOnBy, controls.resuming != nil {
            entry(words) { turn(on: true, facts) }
        }
        if let chat = facts.setUpIn, context.opens(chat) {
            entry(JobsWords.openFirstChat) { context.navigation.open(chat) }
        }
        if context.canDelete(by: Calls.jobRemove) {
            MenuRule()
            entry(DeletingWords.delete) { context.askToDelete(job: job) }
        }
    }

    private func entry(_ words: AppWords, action: @escaping () -> Void) -> some View {
        MenuEntry(words) {
            menuOpen = false
            action()
        }
    }

    /// Sends the act; the read that follows changes the page.
    private func turn(on: Bool, _ facts: JobFacts) {
        Task { await controls.turn(on: on, shown: facts.jobHash) { shownNow } }
    }

    private func putBack(_ facts: JobFacts) {
        Task { await controls.putBack(shown: facts.jobHash) { shownNow } }
    }

    /// The mark of the job as the page draws it by now.
    private var shownNow: Hash? {
        let read = context.source.loader.state(Calls.jobGet, JobGetParams(job: job))
        guard case .loaded(let answer) = read else { return nil }
        return answer.job.jobHash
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
            prompt: JobsWords.askOrTell, draft: $start.draft, maySend: chat.maySend, send: send,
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

/// Under the head: the card of the confirmation that turns the job back on or
/// undoes its last change, and the lines after each act with what they offer.
private struct JobAfterView: View {
    let controls: JobControls
    let zone: DrawingZone

    var body: some View {
        if let resuming = controls.resuming {
            PageActAfter(control: resuming, zone: zone, pressAgain: nil)
        }
        if let puttingBack = controls.puttingBack {
            PageActAfter(control: puttingBack, zone: zone, pressAgain: nil)
        }
        if let pausing = controls.pausing {
            PageActAfter(control: pausing, zone: zone, pressAgain: nil)
        }
        if let running = controls.runningNow {
            PageActAfter(control: running, zone: zone, pressAgain: nil)
        }
    }
}
