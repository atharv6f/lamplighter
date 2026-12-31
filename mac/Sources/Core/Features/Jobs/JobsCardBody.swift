// The body of a question that asks to set up a job or change one, and the
// texts of a job the form's review shows. Once saved, the job runs on these by
// itself with standing power, so the yes waits until the card holds each of them
// whole. A text the question carries only the start of is read to its end with
// `record.blob` once the card is on screen. One that cannot be read keeps the yes
// off, and no and "I did not expect this" still work.

import LinkRecords
import Observation

/// A text a job's card shows that may come cut.
public enum JobsCardText: Sendable, Hashable, CaseIterable {
    /// What the job does.
    case brief
    /// What it did before a change, which the change is measured by.
    case briefBefore
    /// Its check.
    case check
    /// Its first-look script.
    case firstLook
}

/// A job's body on its question's card.
@MainActor @Observable public final class JobsCardBody: CardPart {
    /// The job as it would be set up. Nil only for a question that was
    /// replaced by one that proposes no job.
    public private(set) var draft: JobDraft?
    /// Whether the rest of a text could not be read.
    public private(set) var cannotReadWhole = false
    /// The text whose rest is being read now.
    public private(set) var reading: JobsCardText?

    /// The texts read whole, each in place of its start.
    private var wholes: [JobsCardText: MarkedText] = [:]
    @ObservationIgnored private var shown: Hash
    @ObservationIgnored private let client: LinkClient

    /// The body for a question, which reads through the client.
    public convenience init(question: Question, client: LinkClient) {
        self.init(draft: question.proposesJob, shown: question.shown, client: client)
    }

    /// The texts of a draft the form's review shows, which read through the
    /// client. The draft's own hash marks what was shown.
    convenience init(draft: JobDraft, client: LinkClient) {
        self.init(draft: draft, shown: draft.draftHash, client: client)
    }

    private init(draft: JobDraft?, shown: Hash, client: LinkClient) {
        self.draft = draft
        self.shown = shown
        self.client = client
    }

    /// The text as the card draws it: read whole, or as the question sent it.
    public func text(_ which: JobsCardText) -> MarkedText? {
        wholes[which] ?? draft.flatMap { jobsCardText(which, of: $0) }
    }

    /// The job's card. `models` are those of the settings, so that its model is
    /// said by the name they show.
    public func card(
        accounts: [Connector] = [], models: [Model] = [], zone: DrawingZone
    ) -> JobsCard? {
        draft.map {
            jobsCard($0, text: text, accounts: accounts, models: models, zone: zone)
        }
    }

    /// What the job will read, and what it will ask before doing, in one
    /// sentence. Nil for a change to a job, whose lines say what is different.
    public func reaches(accounts: [Connector]) -> JobsLine? {
        guard let draft, draft.before == nil else { return nil }
        return jobWillReach(draft.job, accounts: accounts)
    }

    /// Whether the card holds every text of the job whole.
    public var isWhole: Bool {
        JobsCardText.allCases.allSatisfy { text($0)?.cut != true }
    }

    /// What the call gives that the job's lines say, or its two scripts. A
    /// limit the call sets is not among them, so the card lists it.
    /// `outside` is the chat's own mark, which the service holds the call to,
    /// and the card's reason says it.
    public var argumentsItShows: Set<String> {
        guard let draft else { return [] }
        guard draft.before == nil else { return jobsChangeArguments }
        return [
            "id", "name", "brief", "times", "days", "every_minutes", "once", "more_times",
            "on_email",
            "catch_up_hours",
            "channel", "private", "outside", "accounts", "sends", "skill",
            "until", "check", "wake_test", "wake_on_change",
        ]
    }

    /// The question was replaced: its job is drawn from its start again.
    public func recordChanged(to question: Question) {
        draft = question.proposesJob
        shown = question.shown
        wholes = [:]
        cannotReadWhole = false
    }

    /// Reads the rest of each text that came cut. It stops at the first that
    /// cannot be read, since the yes stays off then.
    public func readWholes() async {
        for which in JobsCardText.allCases where !cannotReadWhole {
            await showWhole(which)
        }
    }

    /// Reads the rest of one text. A read that ends after the question was replaced
    /// counts for nothing.
    private func showWhole(_ which: JobsCardText) async {
        guard let start = text(which), start.cut, reading == nil else { return }
        let readFor = shown
        reading = which
        defer { reading = nil }
        let whole = await readWhole(start, client: client)
        guard shown == readFor else { return }
        if let whole {
            wholes[which] = whole
        } else {
            cannotReadWhole = true
        }
    }
}

/// What a call to change a job gives, each said by the card's lines.
private let jobsChangeArguments: Set<String> = [
    "job", "name", "brief", "skill", "model", "times", "days", "every_minutes", "once",
    "more_times", "on_email",
    "accounts", "sends", "paused", "private", "outside",
]

/// One of the draft's texts as it came.
func jobsCardText(_ which: JobsCardText, of draft: JobDraft) -> MarkedText? {
    switch which {
    case .brief: draft.job.brief
    // Words that stay as they are need no reading to say so.
    case .briefBefore: draft.changed.contains("brief") ? draft.before?.brief : nil
    case .check: draft.checkText
    case .firstLook: draft.firstLookScript
    }
}
