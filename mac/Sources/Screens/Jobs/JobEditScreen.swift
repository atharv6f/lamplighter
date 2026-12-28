// Editing a job: the same settings as a new job's form, filled in from the
// job, its limits and less used settings on pages of their own, its check and
// "Rehearse". "Save" asks for the confirmation at once. With "Check each run"
// on, a job with no check yet, or with new words, needs one drafted, which is
// long work in the service: the button then says so, and once the draft is
// ready the page turns into its review. A change left there earlier opens at
// its review again, and one left before it was sent opens as it was left,
// until "Cancel" drops it. A job that changes in the service while the owner
// edits it fills the form in again, and the page says so.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page that changes one job.
struct JobEditScreen: View {
    let context: ScreenContext
    let job: JobId
    @State private var flow: JobsFormFlow
    @State private var part: JobEditPart

    static let line = ViewLine(route: .jobEdit) { route, _, context in
        guard case .jobEdit(let job) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobEditScreen(context: context, job: job).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, job: JobId) {
        self.context = context
        self.job = job
        let left = context.source.jobFormsLeft.form(changing: job)
        let flow =
            left
            ?? JobsFormFlow(
                store: context.source.store, acts: context.acts, navigation: context.navigation)
        // A job the read already has fills the form in at once, so the first
        // frame shows it; one read later fills it in when it arrives.
        if case .loaded(let answer) = context.source.loader.state(
            Calls.jobGet, JobGetParams(job: job))
        {
            flow.startEditing(answer.job)
            let jobs = context.source.loader.state(Calls.jobList, JobListParams())
            if let waiting = jobsChangeWaiting(on: job, in: jobs) {
                flow.openWaitingChange(waiting)
            }
        }
        _flow = State(initialValue: flow)
        var seeded: JobEditPart?
        if case .string(let name) = context.local[JobEditPart.seed] {
            seeded = JobEditPart(rawValue: name)
        }
        _part = State(initialValue: seeded ?? .form)
    }

    var body: some View {
        let loader = context.source.loader
        let read = JobGetParams(job: job)
        let state = loader.state(Calls.jobGet, read)
        let shown = JobEditShown(
            job: Self.shownJob(state),
            waiting: jobsChangeWaiting(
                on: job, in: loader.state(Calls.jobList, JobListParams())))
        Group {
            switch state {
            case .notAsked, .loading:
                PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.jobGet, read) }
                    }
                }
            case .loaded(let answer):
                if case .review(let draft) = flow.stage {
                    JobFormReviewView(flow: flow, draft: draft, context: context, words: .change)
                } else {
                    switch part {
                    case .form:
                        JobEditView(
                            flow: flow, job: answer.job, context: context, open: { part = $0 })
                    case .more:
                        JobMoreView(flow: flow, job: answer.job) { part = .form }
                    case .limits:
                        JobUseView(flow: flow, job: answer.job, context: context) {
                            part = .form
                        }
                    }
                }
            }
        }
        .pickLists()
        .holdingRead(Calls.jobGet, read, in: loader)
        .holdingRead(Calls.jobList, JobListParams(), in: loader)
        .holdingModels(in: loader)
        .holdingAccounts(in: loader)
        .holdingSkills(in: loader)
        .task(id: shown) {
            guard let job = shown.job else { return }
            await flow.jobRead(job)
            if let waiting = shown.waiting { flow.openWaitingChange(waiting) }
        }
        .savingAtOnce(flow)
        // Nothing is confirmed, or sent again, on a page the owner left.
        .onDisappear {
            flow.drafting?.leave()
            flow.saving?.leave()
            context.source.jobFormsLeft.pageLeft(flow)
        }
    }

    private static func shownJob(_ state: ReadState<JobGetReturns>) -> Job? {
        if case .loaded(let answer) = state { return answer.job }
        return nil
    }
}

/// What the page is of: the job as its read has it, and the change to it that
/// waits to be saved.
private struct JobEditShown: Equatable {
    let job: Job?
    let waiting: JobDraft?
}

/// The form of the change.
private struct JobEditView: View {
    @Bindable var flow: JobsFormFlow
    let job: Job
    let context: ScreenContext
    /// Opens one of the pages under this one.
    let open: (JobEditPart) -> Void

    private var name: JobsLine { JobsLine([.record(jobsName(job.id))]) }

    var body: some View {
        PlacePage(
            title: { JobsLineView(JobsLine(JobEditWords.edit) + name, role: .pageTitle) },
            back: { JobsBackLink(name) { context.navigation.back() } }
        ) {
            if flow.changedWhileEditing {
                Notice(JobEditWords.changedWhileEditing)
            }
            if flow.cannotEdit {
                Notice(JobEditWords.cannotEdit)
            }
            JobFormFields(flow: flow, context: context) {
                if let limits = flow.values.limits {
                    SettingsRow(
                        title: { Text(verbatim: JobEditWords.limits.text) },
                        control: { TextLink(jobsLimitsWords(limits)) { open(.limits) } })
                }
                if job.hasItsOwnCheck || job.repo != nil, context.opens(.jobCheck(job.id)) {
                    SettingsRow(
                        title: { Text(verbatim: JobsWords.itsCheck.text) },
                        control: {
                            TextLink(JobEditWords.open) {
                                context.navigation.open(.jobCheck(job.id))
                            }
                        })
                }
            }
            SettingsGroup {
                SettingsRow(
                    title: { Text(verbatim: JobEditPartsWords.moreOptions.text) },
                    detail: { Text(verbatim: JobEditWords.moreDetail.text) }
                ) {
                    TextLink(JobEditWords.open) { open(.more) }
                }
            }
            JobFormDraftingView(flow: flow, loader: context.source.loader)
            VStack(alignment: .leading, spacing: Space.inCard) {
                FlowRow(spacing: Space.blocks) {
                    JobFormDraftButton(
                        flow: flow, loader: context.source.loader, whenNoCheck: JobEditWords.save)
                    if context.opens(.jobRehearse(job.id)) {
                        Button(JobEditWords.rehearse.text) {
                            context.navigation.open(.jobRehearse(job.id))
                        }
                        .buttonStyle(.canvas(.line))
                    }
                    Button(JobFormWords.cancel.text) { Task { await flow.cancel() } }
                        .buttonStyle(.canvas(.line))
                        .keyboardShortcut(.cancelAction)
                }
                if flow.needsACheck, flow.newWords, job.hasItsOwnCheck {
                    Phrase(JobEditWords.newWords, .note)
                }
            }
        }
    }
}

/// The words only this page says.
enum JobEditWords {
    static let edit: AppWords = "Edit "
    static let changedWhileEditing: AppWords =
        "This job changed while you were editing it. The form now shows it as it is, and what you typed is gone."
    static let cannotEdit: AppWords =
        "Its words came cut, so the form cannot hold them whole. Ask for the change in a chat."
    static let open: AppWords = "Open"
    static let limits: AppWords = "Limits for one run"
    static let moreDetail: AppWords =
        "How much it tells you, how long a question waits, a repository"
    static let save: AppWords = "Save"
    static let rehearse: AppWords = "Rehearse"
    static let newWords: AppWords =
        "You changed what the job does, so it needs a new check. You save it after you've read that."
}
