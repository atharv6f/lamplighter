// "What changed": two runs picked side by side, the first model call at which
// they differ and what differs between their configs; and, for a job, the
// first stored config under which its check began to fail.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What changed.
struct RecordComparePage: View {
    let context: ScreenContext
    @State private var first: RunId?
    @State private var second: RunId?
    @State private var job: JobId?
    /// The job whose first failure was asked for.
    @State private var searched: JobId?

    init(first: RunId?, second: RunId?, context: ScreenContext) {
        self.context = context
        _first = State(initialValue: first)
        _second = State(initialValue: second)
        // A picture names the job whose search it shows.
        if case .string(let job) = context.local["developer.searched_job"] {
            _job = State(initialValue: JobId(rawValue: job))
            _searched = State(initialValue: JobId(rawValue: job))
        }
    }

    var body: some View {
        let loader = context.source.loader
        let day = RecordDayParams(day: developerToday(context.now()))
        let compared = comparedParams
        let found = searched.map { RecordFirstFailureParams(job: $0) }
        PlacePage(
            RecordCompareWords.title, width: .wide,
            back: { DeveloperBack(navigation: context.navigation) }
        ) {
            Held({
                recordCompareState(
                    picks: RecordComparePicks(first: first, second: second, job: job),
                    today: loader.state(Calls.recordDay, day),
                    compared: compared.map { loader.state(Calls.recordCompare, $0) } ?? .notAsked,
                    found: found.map { loader.state(Calls.recordFirstFailure, $0) } ?? .notAsked,
                    store: context.source.store, now: context.now(), zone: context.zone)
            }) { state in
                HStack(spacing: Space.blocks) {
                    runPicker(state.choices, picked: state.first) { first = $0 }
                    Phrase(RecordCompareWords.against, .note)
                    runPicker(state.choices, picked: state.second) { second = $0 }
                }
                .zIndex(2)
                if let compared {
                    DeveloperReadView(state.difference) {
                        Task { await loader.tryAgain(Calls.recordCompare, compared) }
                    } content: { difference in
                        RecordCompareDifferenceView(difference: difference)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .holdingRead(Calls.recordCompare, compared, in: loader)
                }
                if !state.jobs.isEmpty {
                    search(state, found: found).zIndex(1)
                }
            }
        }
        .holdingRead(Calls.recordDay, day, in: loader)
    }

    /// Both runs, once both are picked.
    private var comparedParams: RecordCompareParams? {
        guard let first, let second else { return nil }
        return RecordCompareParams(first: first, second: second)
    }

    private func runPicker(
        _ choices: [RecordCompareChoice], picked: RecordCompareChoice?,
        pick: @escaping (RunId) -> Void
    ) -> some View {
        DeveloperPicker {
            if let picked {
                DeveloperRunNameView(name: picked.name, role: .pairValue)
            } else {
                Text(verbatim: RecordCompareWords.pickARun.text)
            }
        } entries: { close in
            ForEach(choices, id: \.id) { choice in
                DeveloperPickEntry(chosen: choice.id == picked?.id) {
                    pick(choice.id)
                    close()
                } words: {
                    DeveloperRunNameView(name: choice.name, role: .pairValue)
                }
            }
        }
    }

    /// When a job's check began to fail: the job, the press that asks, and
    /// what the last search found.
    private func search(_ state: RecordCompareState, found: RecordFirstFailureParams?)
        -> some View
    {
        RowGroup(RecordCompareWords.searchLabel) {
            ListRow {
                DeveloperPicker {
                    if let picked = state.job {
                        RecordTextView(picked.name, role: .pairValue)
                    } else {
                        Text(verbatim: RecordCompareWords.pickAJob.text)
                    }
                } entries: { close in
                    ForEach(state.jobs, id: \.id) { each in
                        DeveloperPickEntry(chosen: each.id == state.job?.id) {
                            job = each.id
                            close()
                        } words: {
                            RecordTextView(each.name, role: .pairValue)
                        }
                    }
                }
            } detail: {
                Text(verbatim: RecordCompareWords.searchDetail.text)
            } trailing: {
                Button {
                    searched = job
                } label: {
                    Text(verbatim: RecordCompareWords.find.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(job == nil)
            }
            if let found {
                DeveloperReadView(state.finding) {
                    Task {
                        await context.source.loader.tryAgain(Calls.recordFirstFailure, found)
                    }
                } content: { finding in
                    RecordCompareFindingView(finding: finding)
                }
                .holdingRead(Calls.recordFirstFailure, found, in: context.source.loader)
            }
        }
    }
}

/// Where the two runs differ.
private struct RecordCompareDifferenceView: View {
    let difference: RecordCompareDifference

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            Phrase(difference.firstStep, .itemTitle)
            if let line = difference.line {
                MarkedTextView(line, role: .pairValue, outsideLabel: ShellWords.fromOutside)
            }
            Phrase(difference.versions, .note)
            if !difference.parts.isEmpty {
                RowGroup(RecordCompareWords.configParts) {
                    ForEach(Array(difference.parts.enumerated()), id: \.offset) { _, part in
                        RecordComparePartView(part: part)
                    }
                }
            }
        }
    }
}

/// One part of the config that differs: where, what, before and after.
private struct RecordComparePartView: View {
    let part: RecordCompareConfigPart

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.related) {
                RecordTextView(part.surface, role: .note)
                RecordTextView(part.target, role: .itemTitle)
                Spacer(minLength: 16)
                if part.loosens {
                    Outcome(.needs, RecordCompareWords.loosens)
                }
            }
            if let before = part.before {
                LabelledPart(RecordCompareWords.before) {
                    MarkedTextView(before, role: .exact, outsideLabel: ShellWords.fromOutside)
                }
            }
            if let after = part.after {
                LabelledPart(RecordCompareWords.after) {
                    MarkedTextView(after, role: .exact, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}

/// What the search found: the last config the check passed under and the
/// first it failed under.
private struct RecordCompareFindingView: View {
    let finding: RecordCompareFinding

    var body: some View {
        ListRow {
            Text(verbatim: RecordCompareWords.lastSearch.text)
        } detail: {
            if let failedOn = finding.failedOn {
                // The words carry their own spaces, so the full stops sit
                // against the configs' ids.
                HStack(spacing: 0) {
                    if let passedOn = finding.passedOn {
                        Phrase(RecordCompareWords.passedOn, .itemDetail)
                        RecordTextView(passedOn, role: .itemDetail)
                        Phrase(". ", .itemDetail)
                    }
                    Phrase(RecordCompareWords.failedFirstOn, .itemDetail)
                    RecordTextView(failedOn, role: .itemDetail)
                    Phrase(".", .itemDetail)
                }
            } else {
                Text(verbatim: RecordCompareWords.neverFailed.text)
            }
        }
    }
}

/// The page's words.
private enum RecordCompareWords {
    static let title: AppWords = "What changed"
    static let against: AppWords = "against"
    static let pickARun: AppWords = "Pick a run"
    static let pickAJob: AppWords = "Pick a job"
    static let configParts: AppWords = "What differs between their versions"
    static let loosens: AppWords = "Allows more"
    static let before: AppWords = "Before"
    static let after: AppWords = "After"
    static let searchLabel: AppWords = "When did a job's check begin to fail?"
    static let searchDetail: AppWords =
        "Looks through its saved runs for the first stored config its check failed under."
    static let find: AppWords = "Find the first config that fails"
    static let lastSearch: AppWords = "Last search"
    static let passedOn: AppWords = "Passed on "
    static let failedFirstOn: AppWords = "Failed first on "
    static let neverFailed: AppWords = "Its check has not failed under any stored config."
}
