// A new job, or a change to one, from a form: the owner fills it in, the service drafts the job's
// check and tries it on planted answers, which is long work, and the review
// shows the draft before anything is saved. Saving takes the service's
// confirmation, whose lines then stand on the card in place of the page's
// own. "Back to the form" throws that draft away and keeps what the owner
// typed; "Cancel" throws it away and leaves. A change carries the mark of the
// job as the page drew it: only a draft of that job is saved, and a job that
// changes in the service while the owner edits it fills the form in again.

import Foundation
import LinkRecords
import Observation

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
    @ObservationIgnored private let store: Store
    @ObservationIgnored private let navigation: Navigation
    /// The long work of the drafting the page waits on, as its act gave it.
    private var started: LinkOperation?
    /// A draft left earlier and opened again from the jobs.
    private var reopened: JobDraft?
    /// Whether the owner went back to the form, after which no draft left
    /// earlier opens again on this page.
    private var wentBack = false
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

    /// The card the review draws: the draft's own lines before the press,
    /// and the challenge's once the service asked for its confirmation.
    public func reviewCard(zone: DrawingZone) -> JobsReviewCard? {
        guard case .review(let draft) = stage else { return nil }
        if let card = saving?.card { return .challenged(card) }
        return .drafted(jobsCardLines(draft, zone: zone))
    }

    /// Opens a draft left earlier at its review, with the form filled in
    /// from it for "Back to the form".
    public func reopen(_ draft: JobDraft) {
        guard started == nil, reopened == nil, !wentBack else { return }
        reopened = draft
        values = JobsFormValues(draft.job) ?? values
        values.job = draft.replaces == nil ? nil : draft.job.id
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
        let filled = JobsFormValues(job)
        cannotEdit = filled == nil
        values = filled ?? JobsFormValues()
        values.job = job.id
    }

    /// "Draft its check": sends the form, and waits on the long work.
    public func draftItsCheck() async {
        guard let drafting, values.canDraft, started == nil, reopened == nil else { return }
        await drafting.press(JobDraftParams(form: values.form))
        started = drafting.result?.operation
    }

    /// "Set up": saves the draft as it is shown. The service answers with
    /// its confirmation, whose card the page draws.
    /// A change is saved only when the draft replaces the job as the page
    /// drew it.
    public func setUp() async {
        guard let saving, case .review(let draft) = stage, isOfTheJobShown(draft) else { return }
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

    /// "Back to the form": throws the draft that was shown away, and shows
    /// the form with what the owner typed.
    public func backToTheForm() async {
        await discardTheDraft()
        saving?.cancel()
        started = nil
        reopened = nil
        wentBack = true
    }

    /// "Cancel": throws away a draft that was made, and goes back to the
    /// jobs.
    public func cancel() async {
        await discardTheDraft()
        navigation.openTop(.jobs)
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

    private func discardTheDraft() async {
        guard let discarding, case .review(let draft) = stage else { return }
        await discarding.press(JobDiscardDraftParams(draft: draft.draft))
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
