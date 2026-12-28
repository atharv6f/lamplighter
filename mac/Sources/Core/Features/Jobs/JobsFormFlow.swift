// A new job, or a change to one, from a form: the owner fills it in, and one
// press goes on to save it. For a job whose runs the owner wants checked, the
// service first drafts its check and tries it on planted answers, which is long
// work, and the review shows the draft before anything is saved. A change that
// leaves the job's words alone keeps the check it has. Saving takes the
// service's confirmation, whose lines then stand on the card in place of the
// page's own. "Back to the form" keeps what the owner typed, and that draft
// too, in the jobs' "Not saved yet", until another is being drafted in its
// place; "Cancel" throws it away and leaves. A change carries the mark of the
// job as the page drew it: only a draft of that job is saved, and a job that
// changes in the service while the owner edits it fills the form in again.

import Foundation
import LinkRecords
import Observation
import Words

/// Where a job's form stands.
public enum JobsFormStage: Sendable, Equatable {
    /// The owner is filling it in.
    case filling
    /// The service is drafting the check, as the long work says.
    case drafting(LinkOperation)
    /// The draft is ready to read.
    case review(JobDraft)
    /// The drafting failed, with the service's reason.
    case draftFailed(ErrorData?)
}

/// What the review's card says.
public enum JobsReviewCard {
    /// The page's own lines, from the draft, before the press.
    case drafted([JobsCardLine])
    /// The service's challenge, whose lines are the ones confirmed.
    case challenged(ChallengeCard)
}

/// One form for a job, from filling it in to the owner's yes.
@MainActor @Observable public final class JobsFormFlow {
    /// What the owner typed and picked.
    public var values = JobsFormValues()
    /// The act that starts the drafting. None on the reader, which takes no
    /// act.
    public let drafting: ActControl<JobDraftParams, JobDraftReturns>?
    /// The act that saves the draft. None on the reader.
    public let saving: ActControl<JobSaveParams, JobSaveReturns>?
    @ObservationIgnored private let discarding:
        ActControl<JobDiscardDraftParams, JobDiscardDraftReturns>?
    @ObservationIgnored private let stopping:
        ActControl<OperationCancelParams, OperationCancelReturns>?
    @ObservationIgnored private let store: Store
    @ObservationIgnored private let navigation: Navigation
    /// The client a cut text of the review is read whole through. None on
    /// the reader, which takes no act, so its review saves nothing anyway.
    @ObservationIgnored private let client: LinkClient?
    /// The texts of a reviewed draft read whole, once the owner asks for
    /// one. Those of an earlier draft count for nothing.
    private var readTexts: JobsCardBody?
    /// The long work of the drafting the page waits on, as its act gave it.
    private var started: LinkOperation?
    /// A draft left earlier and opened again from the jobs.
    private var reopened: JobDraft?
    /// Whether the owner went back to the form, after which no draft left
    /// earlier opens again on this page.
    private var wentBack = false
    /// The draft the owner went back to the form from. It stays with the
    /// service, so leaving the page loses no job, until another is being
    /// drafted in its place.
    private var draftToReplace: String?
    /// Whether the form was filled in from a job a chat proposed, which the
    /// chat still holds.
    private var isAProposal = false
    /// The job the form changes, as the page drew it. None for a new job.
    public private(set) var editing: Job?
    /// Whether the job changed in the service while the owner edited it, so
    /// the form now shows it as it is.
    public private(set) var changedWhileEditing = false
    /// Whether the job's words came cut, so no form of them can be saved.
    public private(set) var cannotEdit = false

    /// The form of the source whose store and act runner these are.
    public init(store: Store, acts: ActRunner?, navigation: Navigation) {
        self.store = store
        self.navigation = navigation
        drafting = acts?.control(for: Calls.jobDraft)
        saving = acts?.control(for: Calls.jobSave)
        discarding = acts?.control(for: Calls.jobDiscardDraft)
        stopping = acts?.control(for: Calls.operationCancel)
        client = acts?.client
    }

    /// Where the form stands: the long work as the store now has it, which
    /// the stream keeps up to date, or as the act gave it until then.
    public var stage: JobsFormStage {
        if let reopened { return .review(reopened) }
        guard let started else { return .filling }
        let work = store.operations[started.id] ?? started
        switch work.state {
        case .done:
            guard let draft = jobsResult(of: work, as: JobDraft.self) else {
                return .draftFailed(nil)
            }
            return .review(draft)
        case .failed: return .draftFailed(work.failure)
        default: return .drafting(work)
        }
    }

    /// The long work that drafts the check, once the form was sent.
    var longWork: OperationId? { started?.id }

    /// Whether the form is a new job's with something typed or picked in it
    /// that no one else holds: it was not sent, and it has no draft with the
    /// service.
    var holdsAnUnsentJob: Bool {
        guard case .filling = stage else { return false }
        return editing == nil && !isAProposal && !wentBack && values != JobsFormValues()
    }

    /// Whether the form is a change with something in it the job does not have
    /// yet, and it is not on its way to the service. After "Back to the form"
    /// too: the service holds the draft the owner left, and not what they
    /// typed since.
    var holdsAnUnsentChange: Bool {
        guard case .filling = stage, let editing else { return false }
        return values != Self.values(of: editing)
    }

    /// Whether the form is on its way to its review: sent and not yet
    /// answered, or being drafted. The page says so the whole time, so a
    /// slow answer never looks like nothing happening.
    public var isDrafting: Bool {
        if drafting?.state == .sending { return true }
        if case .drafting = stage { return true }
        return false
    }

    /// The card the review draws: the draft's own lines before the press,
    /// and the challenge's once the service asked for its confirmation.
    public func reviewCard(accounts: [Connector] = [], zone: DrawingZone) -> JobsReviewCard? {
        guard case .review(let draft) = stage else { return nil }
        if let card = saving?.card { return .challenged(card) }
        return .drafted(
            texts(of: draft)?.lines(accounts: accounts, zone: zone)
                ?? jobsCardLines(draft, accounts: accounts, zone: zone))
    }

    /// A text of the draft under review, read whole or as it came.
    public func reviewText(_ which: JobsCardText) -> MarkedText? {
        guard case .review(let draft) = stage else { return nil }
        return texts(of: draft)?.text(which) ?? jobsCardText(which, of: draft)
    }

    /// Whether every text of the draft under review is shown whole. A job
    /// runs its check and its script on its own once saved, so "Set up"
    /// waits until the owner has read them to their end.
    public var reviewIsWhole: Bool {
        JobsCardText.allCases.allSatisfy { reviewText($0)?.cut != true }
    }

    /// Why "Draft its check" takes no press, or nil when it does.
    public var whyDraftIsOff: AppWords? {
        if drafting == nil { return ActWords.notRunning }
        if values.job == nil, !jobsNameMakesAnId(values.name) { return JobsWords.nameItFirst }
        if !values.brief.contains(where: { !$0.isWhitespace }) {
            return JobsWords.writeWhatToDoFirst
        }
        return values.timesExist ? nil : JobsWords.aTimeIsNotOnAClock
    }

    /// Why "Set up" takes no press, or nil when it does. Nil too when no
    /// draft is under review, as then the button is not drawn.
    public var whySetUpIsOff: AppWords? {
        guard case .review(let draft) = stage else { return nil }
        if saving == nil { return ActWords.notRunning }
        if !isOfTheJobShown(draft) { return JobsWords.jobChangedSince }
        if draft.checkText == nil, !draft.keepsItsCheck, !draft.hasNoCheckOfItsOwn {
            return JobsWords.noCheckToRead
        }
        return reviewIsWhole ? nil : JobsWords.readItAllFirst
    }

    /// Whether the form as it stands needs a check drafted: only when the
    /// owner wants the runs checked, and for a change only when the job has no
    /// check yet, is asked to do something else, or is to get a new one.
    public var needsACheck: Bool {
        guard values.repo == nil, values.isChecked else { return false }
        guard let editing else { return true }
        return !editing.hasItsOwnCheck || values.newCheck || newWords
    }

    /// The form as it is sent.
    private func form(sendOut: Bool) -> JobForm {
        let draftCheck: Bool? = needsACheck ? true : values.isChecked ? nil : false
        return values.form(draftCheck: draftCheck, sendOut: sendOut)
    }

    /// Whether the form has other words for the job than it has now. The
    /// service leaves out the spaces around them, so those change nothing.
    public var newWords: Bool {
        guard let editing else { return true }
        return values.brief.trimmingCharacters(in: .whitespacesAndNewlines) != editing.brief.text
    }

    /// The draft this page's own press made that has nothing to read, so the
    /// press goes on to save it. A draft left earlier waits for a press.
    public var draftToSaveAtOnce: Hash? {
        guard started != nil, case .review(let draft) = stage,
            draft.keepsItsCheck || draft.hasNoCheckOfItsOwn, reviewHasNoCheck == nil
        else { return nil }
        return draft.draftHash
    }

    /// What the check under review got wrong on its planted answers, or nil
    /// when it got each one right. The page then offers "Draft it again"
    /// first.
    public var reviewGotWrong: AppWords? {
        guard case .review(let draft) = stage else { return nil }
        return jobsCheckGotWrong(draft.planted)
    }

    /// That the job under review gets no check though the owner wants one, as
    /// none that was drafted was fair, or nil. Drafting again may give one.
    public var reviewHasNoCheck: AppWords? {
        guard case .review(let draft) = stage, values.isChecked, draft.checkText == nil,
            draft.job.repo == nil, draft.job.check == builtInCheck
        else { return nil }
        return JobsWords.noFairCheck
    }

    /// Whether the rest of a text under review could not be read.
    public var reviewCannotReadWhole: Bool {
        guard case .review(let draft) = stage else { return false }
        return texts(of: draft)?.cannotReadWhole ?? false
    }

    /// The text under review whose rest is being read now.
    public var reviewReading: JobsCardText? {
        guard case .review(let draft) = stage else { return nil }
        return texts(of: draft)?.reading
    }

    /// "Show all of it" under a text of the draft under review.
    public func showWholeInReview(_ which: JobsCardText) async {
        guard case .review(let draft) = stage, let client else { return }
        if texts(of: draft) == nil { readTexts = JobsCardBody(draft: draft, client: client) }
        await readTexts?.showWhole(which)
    }

    /// The texts read for this draft, if any were.
    private func texts(of draft: JobDraft) -> JobsCardBody? {
        guard let readTexts, readTexts.draft?.draftHash == draft.draftHash else { return nil }
        return readTexts
    }

    /// Opens a draft left earlier at its review, with the form filled in
    /// from it for "Back to the form".
    public func reopen(_ draft: JobDraft) {
        guard started == nil, reopened == nil, !wentBack else { return }
        reopened = draft
        values = JobsFormValues(draft.job) ?? values
        values.job = draft.replaces == nil ? nil : draft.job.id
        // The draft holds the yes already, and the job behind it does not.
        values.isKept = draft.job.private || draft.sendsOut == true
        // Drafted again, it is a new check once more and not the job's old one.
        values.newCheck =
            values.isChecked && draft.replaces != nil && draft.changed.contains("check")
    }

    /// Opens a change that waits on the job this page edits at its review.
    /// Once the owner has changed the form it stays theirs.
    public func openWaitingChange(_ draft: JobDraft) {
        guard let editing, values == Self.values(of: editing) else { return }
        reopen(draft)
    }

    /// Fills the form in from a job a chat proposed, as a new job of its
    /// own: the owner changes the details and drafts its check here, while
    /// the chat's question stays for its own yes or no.
    public func fill(fromProposal draft: JobDraft) {
        guard let filled = JobsFormValues(draft.job) else { return }
        values = filled
        values.job = nil
        values.isKept = draft.job.private || draft.sendsOut == true
        isAProposal = true
    }

    /// Fills the form in from the job to change, the first time it is read.
    public func startEditing(_ job: Job) {
        guard editing == nil else { return }
        fill(from: job)
    }

    /// The job to change, as each read gives it. One with another mark
    /// changed in the service: any draft of the job as it was is thrown away,
    /// a card up for it is taken back, and the form shows the job as it is.
    public func jobRead(_ job: Job) async {
        guard let editing else { return startEditing(job) }
        guard editing.jobHash != job.jobHash else { return }
        await discardTheDraft()
        // The card was for the job as it was: a prompt that is up is taken
        // back, and a card waiting on its press is put away.
        saving?.recordChanged()
        saving?.cancel()
        started = nil
        changedWhileEditing = true
        fill(from: job)
    }

    private func fill(from job: Job) {
        editing = job
        cannotEdit = JobsFormValues(job) == nil
        values = Self.values(of: job)
    }

    /// The form of a change to the job, before the owner changes anything.
    private static func values(of job: Job) -> JobsFormValues {
        var filled = JobsFormValues(job) ?? JobsFormValues()
        filled.job = job.id
        return filled
    }

    /// "Draft its check", "Set up" or "Save": sends the form, and waits on the
    /// draft. After one that failed it sends the form again, as it stands now.
    /// `sendOut` is whether the form said that what was kept on this Mac is
    /// sent to a paid model.
    public func draftItsCheck(sendOut: Bool) async {
        if case .draftFailed = stage { started = nil }
        guard let drafting, values.canDraft, started == nil, reopened == nil else { return }
        await drafting.press(JobDraftParams(form: form(sendOut: sendOut)))
        started = drafting.result?.operation
        if started != nil { await discardTheReplaced() }
    }

    /// "Draft a new check": drafts one for the job as it is, and opens the
    /// job's form, which shows the drafting and then the review. A drafting the
    /// service did not start stays on the page of the press, which says why.
    public func draftANewCheck(for job: Job, keptIn forms: JobsFormsLeft) async {
        fill(from: job)
        guard !cannotEdit else { return }
        values.isChecked = true
        values.newCheck = true
        // The page of this press says nothing of a paid model, so it is no yes.
        await draftItsCheck(sendOut: false)
        guard started != nil else { return }
        forms.pageLeft(self)
        navigation.open(.jobEdit(job.id))
    }

    /// "Set up": saves the draft as it is shown, once it is shown whole. The
    /// service answers with its confirmation, whose card the page draws.
    /// A change is saved only when the draft replaces the job as the page
    /// drew it.
    public func setUp() async {
        guard let saving, case .review(let draft) = stage, isOfTheJobShown(draft), reviewIsWhole
        else { return }
        await saving.press(
            JobSaveParams(draft: draft.draft, draftHash: draft.draftHash),
            stillAsShown: { [weak self] in
                self?.shownHash == draft.draftHash && self?.isOfTheJobShown(draft) == true
            })
        openIfSaved()
    }

    /// The owner pressed the confirming control of the challenge's card.
    public func confirm() async {
        await saving?.pressConfirming()
        openIfSaved()
    }

    /// "Back to the form": shows the form with what the owner typed. The
    /// draft that was shown is kept until another is being drafted.
    public func backToTheForm() {
        if case .review(let draft) = stage { draftToReplace = draft.draft }
        saving?.cancel()
        started = nil
        reopened = nil
        wentBack = true
    }

    /// "Draft it again": sends the form as it stands for a new draft, in
    /// place of the one that was shown.
    public func draftAgain(sendOut: Bool) async {
        backToTheForm()
        await draftItsCheck(sendOut: sendOut)
    }

    /// "Cancel": throws away a draft that was made, also one the owner went
    /// back to the form from, stops one being made, and goes back to the jobs.
    public func cancel() async {
        if case .drafting(let work) = stage {
            await stopping?.press(OperationCancelParams(operation: work.id))
        }
        await discardTheDraft()
        started = nil
        navigation.openTop(.jobs)
        // The owner dropped what they typed, so a form left keeps none of it.
        values = editing.map(Self.values(of:)) ?? JobsFormValues()
    }

    /// Whether a draft is of the job the page drew: a new job for a new
    /// one, or a change replacing the job with the mark drawn.
    private func isOfTheJobShown(_ draft: JobDraft) -> Bool {
        draft.replaces == editing?.jobHash
    }

    /// The draft the page shows now, by its hash.
    private var shownHash: Hash? {
        if case .review(let draft) = stage { return draft.draftHash }
        return nil
    }

    /// Throws away the draft under review, and one the owner went back from.
    private func discardTheDraft() async {
        if case .review(let draft) = stage { await discard(draft.draft) }
        await discardTheReplaced()
    }

    private func discardTheReplaced() async {
        guard let replaced = draftToReplace else { return }
        draftToReplace = nil
        await discard(replaced)
    }

    private func discard(_ draft: String) async {
        await discarding?.press(JobDiscardDraftParams(draft: draft))
    }

    /// Opens the saved job, from the jobs, once the service put it in force.
    private func openIfSaved() {
        guard let saved = saving?.result else { return }
        navigation.openTop(.jobs)
        navigation.open(.job(saved.job.id))
    }
}

/// The result of long work that is done, as the record its starting call
/// names, or nil when it does not read as one.
func jobsResult<Result: Decodable>(of work: LinkOperation, as _: Result.Type) -> Result? {
    guard let result = work.result, let data = try? JSONEncoder().encode(result) else {
        return nil
    }
    return try? JSONDecoder().decode(Result.self, from: data)
}
