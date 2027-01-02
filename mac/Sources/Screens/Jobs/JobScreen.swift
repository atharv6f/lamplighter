// One job: where it stands as the page's title, then two columns. What it needs
// the owner for is first, else what it last came to; beside that is what it did
// lately, what comes next, and what it reads and asks. Each of these is a part the
// owner can move, rename or take off, by the handle beside it. What can be done with
// the job is in the menu at the top, from Change to Delete. Turning a job back on
// takes the service's stronger confirmation, and undoing its last change a yes to
// what comes back. The card of either is drawn under the head; a job that changes
// while one is up takes the prompt back. The page or sheet a job keeps up to date
// stands over the result, with everything its own page offers.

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
    @State private var chat: PageChatStart
    @State private var arranging: JobArranging
    @State private var needsYou: NeedsYouPresses
    /// The result picked, by its time's key, or nil for the newest.
    @State private var picked: OccurrenceKey?
    @State private var menuOpen: Bool
    @State private var desk: JobPartsDesk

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
        let source = context.source, acts = context.acts
        let chat = PageChatStart(
            on: .job(job), acts: acts, navigation: context.navigation,
            answersHere: { OpenChat(session: $0, source: source, acts: acts) })
        // Only the pictures' fixtures say this, and the two below.
        if case .string(let session) = context.local["page.answer"] {
            chat.show(SessionId(rawValue: session))
        }
        _chat = State(initialValue: chat)
        _arranging = State(initialValue: JobArranging(job: job, acts: acts))
        _menuOpen = State(initialValue: context.local["job.menu"] == .bool(true))
        let handled: JobPart? =
            if case .string(let part) = context.local["job.part"] {
                JobPart(rawValue: part)
            } else { nil }
        _desk = State(initialValue: JobPartsDesk(menuOf: handled))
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
        // The list of the models it can run on.
        .pickLists()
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
            arranging.leave()
            needsYou.leave()
        }
    }

    private var isAllPaused: Bool { context.source.store.status?.pausedSince != nil }

    private var isAtWork: Bool {
        jobWorking(job, in: context.source.store.status) != nil
    }

    /// What about the job needs the owner, now or once its time comes.
    private var needsYouNow: NeedsYouHere? {
        needsYouHere(.job(job), store: context.source.store, now: context.now())
    }

    /// Whether something about the job waits for the owner now.
    private var waitsForYou: Bool {
        if case .waits = needsYouNow { return true }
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
        let shown = jobPartsShown(facts, results: results, needsYou: needsYouNow)
        let layout = jobPageLayout(
            arranging.drawn(over: facts.layout), waitsForYou: waitsForYou,
            shown: results == .loading ? nil : shown)
        let parts = JobPartsOnPage(
            drawn: JobPageDrawn(layout: layout, saved: facts.layout, jobHash: facts.jobHash),
            shown: shown, arranging: arranging, desk: desk)
        return PlacePage(
            title: {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    RecordTextView(facts.name, role: .jobsName)
                    if parts.opensWithTheHeadline {
                        JobPartFrame(part: .headline, page: parts) { headline(facts) }
                    }
                }
            },
            width: .wide,
            back: {
                HStack(spacing: 0) {
                    BackLink(JobsWords.jobs) { context.navigation.back() }
                    Spacer(minLength: Space.inCard)
                    menuDots(facts, layout: layout)
                }
            },
            foot: {
                JobChangedLine(done: arranging.done?.said, mayUndo: arranging.mayChange) {
                    Task { await arranging.undo(shown: facts.jobHash) }
                } wasRead: {
                    arranging.doneWasRead()
                }
                if let saving = arranging.saving { PageActAfter(control: saving, pressAgain: nil) }
                PageChatStartBox(
                    JobsWords.askOrTell, start: chat, goingOnIn: results.shown(picked)?.chat,
                    context: context)
            }
        ) {
            now(facts)
            JobPageParts(page: parts) { part($0, facts, results: results, in: layout) }
        }
        .onChange(of: facts.jobHash) {
            controls.jobChanged()
            arranging.jobChanged()
        }
        .onChange(of: isAtWork) { _, atWork in
            if atWork { controls.runIsAtWork() }
        }
        .onChange(of: results.news(picked), initial: true) { _, news in
            if let news { Task { await controls.saw(news) } }
        }
    }

    /// Where the job stands, the line under that and, for a job that does not go on,
    /// the button that lets it.
    private func headline(_ facts: JobFacts) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if let headline = facts.headline { JobsLineView(headline, role: .pageTitle) }
            if let lead = facts.lead { JobsLineView(lead, role: .lead) }
            if let words = facts.goesOnBy, controls.resuming != nil {
                Button(words.text) { turn(on: true, facts) }
                    .buttonStyle(.canvas(.ink))
                    .disabled(controls.resuming?.state.isAtAnEnd != true)
            }
        }
    }

    /// What is so at this moment: that all is paused, a change that waits, how the
    /// last press went, and the run at work.
    @ViewBuilder private func now(_ facts: JobFacts) -> some View {
        // A job that is over waits for nothing, until it is asked to run.
        if isAllPaused, facts.going != .over || isStarting { JobsPausedNotice(context: context) }
        if changeWaits {
            Notice(JobsWords.changeWaiting) {
                TextLink(JobsWords.openTheChange) { context.navigation.open(.jobEdit(job)) }
            }
        }
        if isStarting { Phrase(JobControls.startingWords(context.source.store.status), .note) }
        JobAfterView(controls: controls)
        if let live = liveRun() {
            JobLiveView(context: context, job: live.job, working: live.working)
                .id(live.working.session)
        }
    }

    /// What one part of the page says.
    @ViewBuilder private func part(
        _ part: JobPart, _ facts: JobFacts, results: JobResultsList, in layout: JobLayout
    ) -> some View {
        switch part {
        case .headline: headline(facts)
        case .needsYou: JobNeedsYou(job: job, plugged: plugged, context: context)
        case .page: if let kept = facts.keeps { JobKeptView(kept: kept, context: context) }
        case .result:
            JobResultView(
                results: results, picked: picked, title: facts.headline, job: job,
                context: context
            ) {
                Task { await context.source.loader.tryAgain(Calls.jobRuns, runs) }
            }
        case .doneLately:
            JobLatelyView(
                name: layout.name(of: .doneLately), results: results, picked: $picked
            ) {
                Task { await context.source.loader.readMore(Calls.jobRuns, runs) }
            }
        case .comingUp:
            JobComingView(name: layout.name(of: .comingUp), coming: facts.coming)
        case .whatItMayDo: reach(facts)
        default: EmptyView()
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

    private var isStarting: Bool {
        !isAtWork && controls.isStarting(context.source.loader.list(Calls.jobRuns, runs))
    }

    /// While a run works its Stop is on the page, and a second run is not
    /// offered.
    private var offersRunNow: Bool {
        controls.runningNow != nil && !isAtWork && !isStarting
    }

    /// The menu of what can be done with the job.
    private func menuDots(_ facts: JobFacts, layout: JobLayout) -> some View {
        IconButton(.more, JobsWords.moreAboutJob) { menuOpen.toggle() }
            .menuOverPage(isOpen: menuOpen) {
                PageMenu(close: { menuOpen = false }) {
                    partsOff(facts, layout: layout)
                    entries(facts)
                }
            }
    }

    /// What was taken off the page waits here.
    @ViewBuilder private func partsOff(_ facts: JobFacts, layout: JobLayout) -> some View {
        let off = layout.off.filter(JobPart.known.contains)
        if arranging.mayChange, !off.isEmpty {
            ForEach(off, id: \.rawValue) { part in
                let name = layout.name(of: part)
                MenuEntry(label: Text(JobsLineView.drawn(JobArrangedWords.show(name)))) {
                    menuOpen = false
                    Task {
                        await arranging.change(
                            from: JobPageDrawn(
                                layout: layout, saved: facts.layout, jobHash: facts.jobHash),
                            to: layout.puttingBack(part), saying: JobArrangedWords.back(name))
                    }
                }
            }
            MenuRule()
        }
    }

    @ViewBuilder private func entries(_ facts: JobFacts) -> some View {
        if context.opens(.jobHow(job)) {
            entry(JobHowWords.title) { context.navigation.open(.jobHow(job)) }
        }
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
        if facts.going != .over, controls.ending != nil {
            MenuEntry(label: Text(verbatim: JobsWords.end.text), detail: JobsWords.endNote) {
                menuOpen = false
                Task { await controls.end() }
            }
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

/// Under the head: the card of the confirmation that turns the job back on or
/// undoes its last change, and the lines after each act with what they offer.
private struct JobAfterView: View {
    let controls: JobControls

    var body: some View {
        if let resuming = controls.resuming {
            PageActAfter(control: resuming, pressAgain: nil)
        }
        if let puttingBack = controls.puttingBack {
            PageActAfter(control: puttingBack, pressAgain: nil)
        }
        if let pausing = controls.pausing {
            PageActAfter(control: pausing, pressAgain: nil)
        }
        if let ending = controls.ending {
            PageActAfter(control: ending, pressAgain: nil)
        }
        if let running = controls.runningNow {
            PageActAfter(control: running, pressAgain: nil)
        }
    }
}
