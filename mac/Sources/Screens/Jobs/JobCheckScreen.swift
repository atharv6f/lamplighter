// A job's check: what its last try on planted answers found and what a pass
// from it is worth, the check whole, each planted case with how the check
// did on it, and "Try it again", which is long work the page follows.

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
                JobCheckPage(context: context, job: job, check: answer.job.check, attempt: attempt)
            }
        }
        .holdingRead(Calls.jobGet, read, in: loader)
        // Nothing is sent again from a page the owner left.
        .onDisappear { attempt.trying?.leave() }
    }
}

/// The page, once the job named its check.
private struct JobCheckPage: View {
    let context: ScreenContext
    let job: JobId
    let check: String
    let attempt: JobCheckTry

    private var read: CheckGetParams { CheckGetParams(check: check) }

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

    private func checkText(_ text: MarkedText) -> MarkedTextView {
        MarkedTextView(code: text, role: .exact, outsideLabel: JobsWords.fromOutside)
    }

    private func page(_ check: Check) -> some View {
        let facts = jobCheckFacts(check, job: job)
        return PlacePage(
            title: { JobsLineView(facts.title, role: .pageTitle) },
            back: {
                JobsBackLink(JobsLine([.record(RecordText(job.rawValue))])) {
                    context.navigation.back()
                }
            },
            lead: { Phrase(facts.lead, .lead) }
        ) {
            LabelledPart(JobCheckWords.whatItTests) {
                // Code is set on the code box, as everywhere else; a text from
                // outside has the outside box instead, never both.
                if MarkedTextView.isOwnersOrAgents(facts.text.source) {
                    CodeBox { checkText(facts.text) }
                } else {
                    checkText(facts.text)
                }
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
            JobCheckTryView(attempt: attempt, check: check)
        }
    }
}

/// Planted cases, each with how the check did on it.
private struct JobCheckCases: View {
    let cases: [JobCheckCase]

    var body: some View {
        ForEach(Array(cases.enumerated()), id: \.offset) { _, planted in
            HStack(alignment: .top, spacing: 14) {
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
        VStack(alignment: .leading, spacing: 12) {
            switch attempt.stage {
            case .trying(let work):
                VStack(alignment: .leading, spacing: 6) {
                    Outcome(.work, JobCheckWords.trying)
                    if let line = work.line {
                        MarkedTextView(line, role: .note, outsideLabel: JobsWords.fromTheService)
                    }
                }
            case .failed(let failure):
                VStack(alignment: .leading, spacing: 6) {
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

/// The words only this page says.
enum JobCheckWords {
    static let whatItTests: AppWords = "The check, whole"
    static let plantedWrong: AppWords = "Wrong answers planted to test it"
    static let plantedRight: AppWords = "Right answers planted to test it"
    static let tryAgain: AppWords = "Try it again on its planted answers"
    static let trying: AppWords = "Trying it on its planted answers"
    static let tryFailed: AppWords = "The try did not finish"
}
