// The review of a job drafted from the form: the planted answers its check
// was tried on, then the card that asks for the owner's yes. Before the press
// the card draws the draft's own lines; once the service asks for its
// confirmation, the challenge's lines stand there instead, and the second
// press confirms. "Back to the form" keeps what was typed, and the draft
// until another is being drafted. A check that got a planted answer wrong is
// said so on the card, whose main button is then "Draft it again".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The review of a drafted job, new or a change.
struct JobFormReviewView: View {
    let flow: JobsFormFlow
    let draft: JobDraft
    let context: ScreenContext
    let words: JobReviewWords

    var body: some View {
        PlacePage(
            draft.hasNoCheckOfItsOwn && draft.replaces == nil
                ? JobFormReviewWords.noCheckTitle : words.title,
            back: { BackLink(words.back) { flow.backToTheForm() } },
            lead: {
                Phrase(lead, .lead)
            }
        ) {
            JobFormPlantedView(planted: draft.planted.filter(\.wrong), wrong: true)
            JobFormPlantedView(planted: draft.planted.filter { !$0.wrong }, wrong: false)
            // Over the card, so it stands there before and after the press.
            if let paid = context.source.loader.sentTo(draft) {
                AccountLineView(SendingWords.whatTheJobRead(to: paid), role: .note)
            }
            switch flow.reviewCard(
                accounts: context.source.loader.ownersAccounts, zone: context.zone)
            {
            case .challenged(let card):
                if let saving = flow.saving {
                    ChallengeCardView(
                        card: card, state: saving.state, zone: context.zone,
                        confirm: { Task { await flow.confirm() } },
                        cancel: { flow.backToTheForm() },
                        cancelWords: JobFormReviewWords.backToTheForm)
                }
            case .drafted(let lines):
                draftedCard(lines)
            case .none:
                EmptyView()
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

    /// What was tried, or only that nothing is in force when no check was.
    private var lead: AppWords {
        guard draft.keepsItsCheck || draft.hasNoCheckOfItsOwn else { return words.lead }
        return draft.replaces == nil
            ? JobFormReviewWords.notSetUpYet : JobFormReviewWords.notSavedYet
    }

    /// The card as the page draws it before the press, from the draft.
    private func draftedCard(_ lines: [JobsCardLine]) -> some View {
        AskCard {
            Text(
                JobsLineView.drawn(
                    JobsLine(words.asks)
                        + JobsLine([.record(jobsName(draft.job.id))]) + "?"))
        } exact: {
            JobsCardView(
                lines: lines, check: flow.reviewText(.check),
                firstLook: flow.reviewText(.firstLook), foot: foot
            ) { which in
                Task { await flow.showWholeInReview(which) }
            }
        } why: {
            Text(verbatim: words.why.text)
        } actions: {
            VStack(alignment: .leading, spacing: Space.blocks) {
                if let gotWrong = flow.reviewGotWrong { Outcome(.fail, gotWrong) }
                if let noCheck = flow.reviewHasNoCheck { Outcome(.unknown, noCheck) }
                FlowRow(spacing: Space.blocks) {
                    ActButton(JobFormReviewWords.backToTheForm, kind: .line, state: .ready) {
                        flow.backToTheForm()
                    }
                    ActButton(
                        draft.level == .press ? words.saveByPress : words.save,
                        kind: flow.reviewGotWrong == nil ? .ink : .line,
                        state: flow.saving?.state == .sending ? .sending : .ready
                    ) {
                        Task { await flow.setUp() }
                    }
                    .off(flow.whySetUpIsOff)
                    // A check that got a planted answer wrong would judge
                    // real runs wrong too, so drafting it again is the
                    // main button. A job with no check does its work all the
                    // same, so there it is only offered.
                    if flow.reviewGotWrong != nil || flow.reviewHasNoCheck != nil {
                        ActButton(
                            JobFormReviewWords.draftAgain,
                            kind: flow.reviewGotWrong == nil ? .line : .ink, state: .ready
                        ) {
                            let sendOut = context.source.loader.sentTo(flow.values) != nil
                            Task { await flow.draftAgain(sendOut: sendOut) }
                        }
                        .off(flow.whyDraftIsOff)
                    }
                }
            }
        }
    }
}

extension JobFormReviewView {
    /// What a cut text's foot says now.
    private var foot: JobsCardFoot {
        if flow.reviewCannotReadWhole { return .notRead }
        if let reading = flow.reviewReading { return .reading(reading) }
        return .showAll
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
                    HStack(spacing: Space.inCard) {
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

/// The words of a review that differ between a new job and a change.
struct JobReviewWords {
    let title: AppWords
    let back: AppWords
    let lead: AppWords
    /// The card's question, before the job's name.
    let asks: AppWords
    let why: AppWords
    /// The saving button, when saving takes the stronger confirmation.
    let save: AppWords
    /// The saving button, when it takes only a press.
    let saveByPress: AppWords

    /// A new job's review.
    static let newJob = JobReviewWords(
        title: JobFormReviewWords.title, back: JobsWords.newJob, lead: JobFormReviewWords.lead,
        asks: JobFormReviewWords.setUpTheJob, why: JobFormReviewWords.why,
        save: JobFormReviewWords.setUp, saveByPress: JobFormReviewWords.setUpByPress)

    /// A change's review.
    static let change = JobReviewWords(
        title: JobFormReviewWords.changeTitle, back: JobFormReviewWords.backToTheForm,
        lead: JobFormReviewWords.changeLead, asks: JobFormReviewWords.changeTheJob,
        why: JobFormReviewWords.changeWhy, save: JobFormReviewWords.save,
        saveByPress: JobFormReviewWords.saveByPress)
}

/// The review's own words.
enum JobFormReviewWords {
    static let title: AppWords = "Read its check"
    static let noCheckTitle: AppWords = "Read the job"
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
        "A job runs without you, so setting one up needs the stronger confirmation, whether it came from a chat or a form. You can pause or delete it at any time with a press."
    static let backToTheForm: AppWords = "Back to the form"
    static let draftAgain: AppWords = "Draft it again"
    static let setUp: AppWords = "Set up, with Touch ID"
    static let setUpByPress: AppWords = "Set up"
    static let changeTitle: AppWords = "Read the change"
    static let changeLead: AppWords =
        "Lamplighter drafted the job as it would be, and tried its new check on planted answers. Nothing changes until you save it."
    static let notSetUpYet: AppWords = "Nothing runs until you set it up."
    static let notSavedYet: AppWords = "Nothing changes until you save it."
    static let changeTheJob: AppWords = "Change the job "
    static let changeWhy: AppWords =
        "A change to what a job does, when, what it reaches, where it replies or its limits takes the stronger confirmation. A change that only takes power away is a press."
    static let save: AppWords = "Save, with Touch ID"
    static let saveByPress: AppWords = "Save"
}
