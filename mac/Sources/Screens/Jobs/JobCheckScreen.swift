// A job's check: what its last try on planted answers found and what a pass
// from it is worth, the check whole, each planted case with how the check
// did on it, and "Try it again", which is long work the page follows. "Draft a
// new check" is for one that judges the job wrong: the job's own words stay.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of a job's check. The job's read names the check.
struct JobCheckScreen: View {
    let context: ScreenContext
    let job: JobId
    @State private var attempt: JobCheckTry
    @State private var flow: JobsFormFlow

    static let line = ViewLine(route: .jobCheck) { route, _, context in
        guard case .jobCheck(let job) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobCheckScreen(context: context, job: job).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext, job: JobId) {
        self.context = context
        self.job = job
        // Made here so the first frame has it; SwiftUI keeps the first one.
        _attempt = State(
            initialValue: JobCheckTry(store: context.source.store, acts: context.acts))
        _flow = State(
            initialValue: JobsFormFlow(
                store: context.source.store, acts: context.acts, navigation: context.navigation))
    }

    var body: some View {
        let loader = context.source.loader
        let read = JobGetParams(job: job)
        Group {
            switch loader.state(Calls.jobGet, read) {
            case .notAsked, .loading:
                PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.jobGet, read) }
                    }
                }
            case .loaded(let answer):
                if let words = jobCheckNone(answer.job) {
                    JobCheckNonePage(context: context, job: answer.job, words: words, flow: flow)
                } else {
                    JobCheckPage(context: context, job: answer.job, attempt: attempt, flow: flow)
                }
            }
        }
        .holdingRead(Calls.jobGet, read, in: loader)
        // Nothing is sent again from a page the owner left.
        .onDisappear {
            attempt.trying?.leave()
            flow.drafting?.leave()
        }
    }
}

/// The page of a job with no check of its own.
private struct JobCheckNonePage: View {
    let context: ScreenContext
    let job: Job
    /// What judges its runs.
    let words: AppWords
    let flow: JobsFormFlow

    var body: some View {
        PlacePage(
            title: { JobsLineView(jobCheckTitle(job.id), role: .pageTitle) },
            back: {
                JobsBackLink(JobsLine([.record(jobsName(job.id))])) {
                    context.navigation.back()
                }
            },
            lead: { Phrase(words, .lead) }
        ) {
            JobCheckDraftView(context: context, job: job, flow: flow, words: JobCheckWords.draft)
        }
    }
}

/// The page, once the job named its check.
private struct JobCheckPage: View {
    let context: ScreenContext
    let job: Job
    let attempt: JobCheckTry
    let flow: JobsFormFlow

    private var read: CheckGetParams { CheckGetParams(check: job.check) }

    var body: some View {
        let loader = context.source.loader
        Group {
            switch loader.state(Calls.checkGet, read) {
            case .notAsked, .loading:
                PlainPage { EmptyView() }
            case .failed(let failure):
                PlainPage {
                    JobsReadFailedView(failure) {
                        Task { await loader.tryAgain(Calls.checkGet, read) }
                    }
                }
            case .loaded(let answer):
                page(attempt.shown(answer.check))
            }
        }
        .holdingRead(Calls.checkGet, read, in: loader)
    }

    private func page(_ check: Check) -> some View {
        let facts = jobCheckFacts(check, job: job.id)
        return PlacePage(
            title: { JobsLineView(facts.title, role: .pageTitle) },
            back: {
                JobsBackLink(JobsLine([.record(jobsName(job.id))])) {
                    context.navigation.back()
                }
            },
            lead: { Phrase(facts.lead, .lead) }
        ) {
            LabelledPart(JobCheckWords.whatItTests) {
                WholeCode(text: facts.text, outsideLabel: JobsWords.fromOutside)
            }
            if !facts.wrong.isEmpty {
                RowGroup(JobCheckWords.plantedWrong, note: facts.wrongNote) {
                    JobCheckCases(cases: facts.wrong)
                }
            }
            if !facts.right.isEmpty {
                RowGroup(JobCheckWords.plantedRight, note: facts.rightNote) {
                    JobCheckCases(cases: facts.right)
                }
            }
            VStack(alignment: .leading, spacing: Space.blocks) {
                JobCheckTryView(attempt: attempt, check: check)
                JobCheckDraftView(
                    context: context, job: job, flow: flow, words: JobCheckWords.draftANewOne)
            }
        }
    }
}

/// Planted cases, each with how the check did on it.
private struct JobCheckCases: View {
    let cases: [JobCheckCase]

    var body: some View {
        ForEach(Array(cases.enumerated()), id: \.offset) { _, planted in
            HStack(alignment: .top, spacing: Space.inCard) {
                RecordTextView(planted.name, role: .itemTitle)
                    .frame(maxWidth: .infinity, alignment: .leading)
                JobsOutcomeView(planted.outcome)
            }
        }
    }
}

/// "Try it again", what the try is doing while it runs, and why it failed.
private struct JobCheckTryView: View {
    let attempt: JobCheckTry
    let check: Check

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch attempt.stage {
            case .trying(let work):
                VStack(alignment: .leading, spacing: Space.related) {
                    Outcome(.work, JobCheckWords.trying)
                    if let line = work.line {
                        MarkedTextView(line, role: .note, outsideLabel: JobsWords.fromTheService)
                    }
                }
            case .failed(let failure):
                VStack(alignment: .leading, spacing: Space.related) {
                    Outcome(.fail, JobCheckWords.tryFailed)
                    if let failure {
                        MarkedTextView(
                            failure.message, role: .note, outsideLabel: JobsWords.fromTheService)
                    }
                }
            case .idle, .tried:
                EmptyView()
            }
            if let trying = attempt.trying {
                ActButton(
                    JobCheckWords.tryAgain, kind: .ink,
                    state: trying.state == .sending || isTrying ? .sending : .ready
                ) {
                    Task { await attempt.tryAgain(check) }
                }
                if let after = actAfter(
                    trying.state, canTryAgain: trying.canTryAgain,
                    proofNotPossible: trying.proofNotPossible)
                {
                    ActAfterLines(after, drawing: [.tryAgain]) { _ in
                        Task { await trying.tryAgain() }
                    }
                }
            }
        }
    }

    private var isTrying: Bool {
        if case .trying = attempt.stage { return true }
        return false
    }
}

/// The button that drafts a check for the job as it is, and why it couldn't.
/// The drafting itself shows on the job's form, which it opens.
private struct JobCheckDraftView: View {
    let context: ScreenContext
    let job: Job
    let flow: JobsFormFlow
    let words: AppWords

    var body: some View {
        // Its repository's tests judge a coding job, so it has none to draft.
        if job.repo == nil, let drafting = flow.drafting, context.opens(.jobEdit(job.id)) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                ActButton(
                    words, kind: .line, state: drafting.state == .sending ? .sending : .ready
                ) {
                    Task { await draft() }
                }
                if let after = actAfter(
                    drafting.state, canTryAgain: drafting.canTryAgain,
                    proofNotPossible: drafting.proofNotPossible)
                {
                    ActAfterLines(after, drawing: [.pressAgain, .tryAgain]) { _ in
                        Task { await draft() }
                    }
                }
                if flow.cannotEdit { Notice(JobEditWords.cannotEdit) }
            }
        }
    }

    private func draft() async {
        await flow.draftANewCheck(for: job, keptIn: context.source.jobFormsLeft)
    }
}

/// The words only this page says.
enum JobCheckWords {
    static let whatItTests: AppWords = "The check, whole"
    static let plantedWrong: AppWords = "Wrong answers planted to test it"
    static let plantedRight: AppWords = "Right answers planted to test it"
    static let tryAgain: AppWords = "Try it again on its planted answers"
    static let trying: AppWords = "Trying it on its planted answers"
    static let draftANewOne: AppWords = "Draft a new check"
    static let draft: AppWords = "Draft a check"
    static let tryFailed: AppWords = "The try did not finish"
}
