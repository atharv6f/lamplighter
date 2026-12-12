// The review of a job drafted from the form: the planted answers its check
// was tried on, then the card that asks for the owner's yes. Before the press
// the card draws the draft's own lines; once the service asks for its
// confirmation, the challenge's lines stand there instead, and the second
// press confirms. "Back to the form" throws the draft away and keeps what
// was typed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The review of a drafted job.
struct JobFormReviewView: View {
    let flow: JobsFormFlow
    let draft: JobDraft
    let context: ScreenContext

    var body: some View {
        PlacePage(
            JobFormReviewWords.title,
            back: { BackLink(JobsWords.newJob) { Task { await flow.backToTheForm() } } },
            lead: { Phrase(JobFormReviewWords.lead, .lead) }
        ) {
            JobFormPlantedView(planted: draft.planted.filter(\.wrong), wrong: true)
            JobFormPlantedView(planted: draft.planted.filter { !$0.wrong }, wrong: false)
            switch flow.reviewCard(zone: context.zone) {
            case .challenged(let card):
                if let saving = flow.saving {
                    ChallengeCardView(
                        card: card, state: saving.state, zone: context.zone,
                        confirm: { Task { await flow.confirm() } },
                        cancel: { Task { await flow.backToTheForm() } },
                        cancelWords: JobFormReviewWords.backToTheForm)
                }
            case .drafted, .none:
                draftedCard
            }
            if let saving = flow.saving,
                let after = actAfter(
                    saving.state, canTryAgain: saving.canTryAgain,
                    proofNotPossible: saving.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                    switch offer {
                    case .tryAgain, .pressAgain: Task { await saving.tryAgain() }
                    case .seeWhatWasSaved: saving.seeWhatWasSaved()
                    case .openWorkingChat: break
                    }
                }
            }
        }
    }

    /// The card as the page draws it before the press, from the draft.
    private var draftedCard: some View {
        AskCard {
            Text(
                JobsLineView.drawn(
                    JobsLine(JobFormReviewWords.setUpTheJob)
                        + JobsLine([.record(RecordText(draft.job.id.rawValue))]) + "?"))
        } exact: {
            JobsCardView(draft: draft, zone: context.zone)
        } why: {
            Text(verbatim: JobFormReviewWords.why.text)
        } actions: {
            FlowRow(spacing: 10) {
                ActButton(JobFormReviewWords.backToTheForm, kind: .line, state: .ready) {
                    Task { await flow.backToTheForm() }
                }
                ActButton(
                    JobFormReviewWords.setUp, kind: .ink,
                    state: flow.saving?.state == .sending ? .sending : .ready
                ) {
                    Task { await flow.setUp() }
                }
                .disabled(flow.saving == nil || draft.checkText == nil)
            }
        }
    }
}

/// The planted answers of one kind, and how many the check got right.
private struct JobFormPlantedView: View {
    let planted: [PlantedCase]
    let wrong: Bool

    var body: some View {
        if !planted.isEmpty {
            RowGroup(
                wrong ? JobFormReviewWords.plantedWrong : JobFormReviewWords.plantedRight,
                note: countWords(planted.filter(\.caught).count) + " of "
                    + countWords(planted.count) + (wrong ? " caught" : " passed")
            ) {
                ForEach(Array(planted.enumerated()), id: \.offset) { _, planted in
                    HStack(spacing: 16) {
                        RecordTextView(RecordText(planted.name), role: .itemTitle)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        result(planted)
                    }
                }
            }
        }
    }

    private func result(_ planted: PlantedCase) -> Outcome {
        switch (wrong, planted.caught) {
        case (true, true): Outcome(.pass, JobFormReviewWords.caught)
        case (true, false): Outcome(.fail, JobFormReviewWords.missed)
        case (false, true): Outcome(.pass, JobFormReviewWords.passed)
        case (false, false): Outcome(.fail, JobFormReviewWords.failed)
        }
    }
}

/// The review's own words.
enum JobFormReviewWords {
    static let title: AppWords = "Read its check"
    static let lead: AppWords =
        "Lamplighter drafted a check from the form and tried it on planted answers. This is the same review a job set up in a chat ends at."
    static let plantedWrong: AppWords = "Wrong answers planted to test it"
    static let plantedRight: AppWords = "Right answers it must pass"
    static let caught: AppWords = "Caught"
    static let missed: AppWords = "Missed"
    static let passed: AppWords = "Passed"
    static let failed: AppWords = "Failed"
    static let setUpTheJob: AppWords = "Set up the job "
    static let why: AppWords =
        "A job runs without you, so setting one up needs the stronger confirmation, whether it came from a chat or a form. You can pause or remove it at any time with a press."
    static let backToTheForm: AppWords = "Back to the form"
    static let setUp: AppWords = "Set up, with Touch ID"
}
