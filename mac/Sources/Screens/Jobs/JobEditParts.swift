// The two pages under a job's edit page: its less used settings, and its
// limits for one run beside what its runs used. Both change the same form as
// the edit page, so "Save" there drafts every change at once.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Which page of a job's edit is shown. The window's seed may name one, as a
/// picture does.
enum JobEditPart: String {
    case form
    case more
    case limits

    static let seed = "jobs.edit_part"
}

/// A job's less used settings.
struct JobMoreView: View {
    @Bindable var flow: JobsFormFlow
    let job: Job
    let back: () -> Void

    var body: some View {
        PlacePage(
            JobEditPartsWords.moreOptions,
            back: { JobsBackLink(JobEditPartsWords.editLine(job)) { back() } },
            lead: { Phrase(JobEditPartsWords.moreLead, .lead) }
        ) {
            SettingsGroup(JobEditPartsWords.tellingAndAsking) {
                SettingsRow(
                    title: { title(JobEditPartsWords.tellMe) },
                    detail: { title(JobEditPartsWords.tellMeDetail) }
                ) {
                    JobFormPick(
                        name: JobEditPartsWords.tellMe, value: $flow.values.telling,
                        choices: jobsTellingChoices)
                }
                SettingsRow(
                    title: { title(JobEditPartsWords.questionWaits) },
                    detail: { title(JobEditPartsWords.questionWaitsDetail) }
                ) {
                    JobFormPick(
                        name: JobEditPartsWords.questionWaits,
                        value: $flow.values.waitHours,
                        choices: jobsChoices(
                            jobsWaitChoices, holding: flow.values.waitHours,
                            words: { jobsHours($0 ?? 0) }))
                }
            }
            SettingsGroup(JobEditPartsWords.whatItMayUse) {
                SettingsRow(
                    title: { title(JobEditPartsWords.accountTools) },
                    detail: { title(JobEditPartsWords.accountToolsDetail) }
                ) {
                    names(flow.values.connectorTools ?? [])
                }
                SettingsRow(
                    title: { title(JobEditPartsWords.repository) },
                    detail: { title(JobEditPartsWords.repositoryDetail) }
                ) {
                    names([flow.values.repo, flow.values.base].compactMap(\.self))
                }
            }
        }
    }

    /// Names a job holds, as record text, or "None".
    @ViewBuilder private func names(_ names: [String]) -> some View {
        if names.isEmpty {
            Phrase(JobEditPartsWords.none, .pairValue)
        } else {
            JobsLineView(
                jobsList(names.map { JobsLine([.record(RecordText($0))]) }), role: .pairValue)
        }
    }

    private func title(_ words: AppWords) -> Text {
        Text(verbatim: words.text)
    }
}

/// A job's limits for one run, beside what its runs used.
struct JobUseView: View {
    @Bindable var flow: JobsFormFlow
    let job: Job
    let context: ScreenContext
    let back: () -> Void

    private var read: JobUseParams { JobUseParams(job: job.id) }

    var body: some View {
        let loader = context.source.loader
        let state = loader.state(Calls.jobUse, read)
        let facts: JobUseFacts? =
            if case .loaded(let use) = state { jobUseFacts(use) } else { nil }
        PlacePage(
            title: {
                JobsLineView(
                    JobsLine(JobEditPartsWords.limitsFor)
                        + JobsLine([.record(RecordText(job.id.rawValue))]), role: .pageTitle)
            },
            back: { JobsBackLink(JobEditPartsWords.editLine(job)) { back() } },
            lead: { Phrase(facts?.lead ?? JobEditPartsWords.limitsLead, .lead) }
        ) {
            if case .failed(let failure) = state {
                JobsReadFailedView(failure) {
                    Task { await loader.tryAgain(Calls.jobUse, read) }
                }
            }
            if let limits = flow.values.limits {
                limitRows(limits, facts: facts)
            }
            if let facts, !facts.counts.isEmpty {
                RowGroup(JobEditPartsWords.itsRecord) {
                    ForEach(Array(facts.counts.enumerated()), id: \.offset) { _, count in
                        HStack(spacing: Space.inCard) {
                            Phrase(count.name, .itemTitle)
                                .frame(maxWidth: .infinity, alignment: .leading)
                            Phrase(count.value, .said)
                        }
                    }
                }
            }
        }
        .holdingRead(Calls.jobUse, read, in: loader)
    }

    @ViewBuilder private func limitRows(_ limits: JobLimits, facts: JobUseFacts?) -> some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            SettingsGroup(JobEditPartsWords.oneRunMayUse) {
                SettingsRow(
                    title: { title(JobEditPartsWords.steps) }, detail: { title(facts?.steps) }
                ) {
                    JobFormPick(
                        name: JobEditPartsWords.steps,
                        value: limit(\.steps),
                        choices: jobsChoices(
                            jobsStepsChoices, holding: limits.steps, words: jobsSteps))
                }
                SettingsRow(
                    title: { title(JobEditPartsWords.time) }, detail: { title(facts?.time) }
                ) {
                    JobFormPick(
                        name: JobEditPartsWords.time,
                        value: limit(\.seconds),
                        choices: jobsChoices(
                            jobsSecondsChoices, holding: limits.seconds,
                            words: { jobsTook(seconds: $0) }))
                }
                SettingsRow(
                    title: { title(JobEditPartsWords.money) }, detail: { title(facts?.cost) }
                ) {
                    JobFormPick(
                        name: JobEditPartsWords.money,
                        value: limit(\.cost),
                        choices: jobsChoices(
                            jobsCostChoices, holding: limits.cost, words: { moneyWords($0) }))
                }
            }
            if let fitted = facts?.fitted, fitted != limits {
                FlowRow(spacing: Space.inCard) {
                    Button(JobEditPartsWords.fit.text) { flow.values.limits = fitted }
                        .buttonStyle(.canvas(.line, height: .small))
                    Phrase(jobsLimitsWords(fitted), .note)
                }
            }
        }
    }

    /// One limit of the form, as a pick sets it.
    private func limit(_ field: WritableKeyPath<JobsLimitsShown, Int>) -> Binding<Int> {
        Binding(
            get: { JobsLimitsShown(flow.values.limits)[keyPath: field] },
            set: { value in
                var shown = JobsLimitsShown(flow.values.limits)
                shown[keyPath: field] = value
                flow.values.limits = shown.limits
            })
    }

    private func title(_ words: AppWords?) -> Text {
        Text(verbatim: words?.text ?? "")
    }
}

/// A job's limits with each field writable, for the picks.
private struct JobsLimitsShown {
    var steps: Int
    var seconds: Int
    var cost: Int

    init(_ limits: JobLimits?) {
        steps = limits?.steps ?? 0
        seconds = limits?.seconds ?? 0
        cost = limits?.cost ?? 0
    }

    var limits: JobLimits { JobLimits(steps: steps, seconds: seconds, cost: cost) }
}

/// The words only these pages say.
enum JobEditPartsWords {
    static let moreOptions: AppWords = "More options"
    static let moreLead: AppWords =
        "Most jobs never need these. Each starts at the choice that suits a job like this one."
    static let tellingAndAsking: AppWords = "Telling and asking"
    static let tellMe: AppWords = "Tell me"
    static let tellMeDetail: AppWords =
        "When it stays silent, hearing nothing means it ran and passed."
    static let questionWaits: AppWords = "A question waits"
    static let questionWaitsDetail: AppWords = "After that it closes, and no answer means no."
    static let whatItMayUse: AppWords = "What it may use"
    static let accountTools: AppWords = "Account tools"
    static let accountToolsDetail: AppWords = "A job gets only the tools named here."
    static let repository: AppWords = "Repository"
    static let repositoryDetail: AppWords =
        "A coding job works in a copy and is judged by the repository's own tests."
    static let none: AppWords = "None"
    static let limitsFor: AppWords = "Limits for "
    static let limitsLead: AppWords = "What one run may use before it is stopped."
    static let oneRunMayUse: AppWords = "One run may use"
    static let steps: AppWords = "Steps"
    static let time: AppWords = "Time"
    static let money: AppWords = "Money"
    static let fit: AppWords = "Fit them to its record"
    static let itsRecord: AppWords = "Its record"

    /// "Edit release-watch", the way back to the edit page.
    static func editLine(_ job: Job) -> JobsLine {
        JobsLine(JobEditWords.edit) + JobsLine([.record(RecordText(job.id.rawValue))])
    }
}
