// What one source has told the app, held in memory for the screens to draw.
// Only that source's link client changes it, through one `apply` function for
// each kind of arrival, each in a file of its own beside this one.

import LinkRecords
import Observation

/// One source's store. Nothing in it is kept on disk.
///
/// It lives on the main actor because the screens read it there, and every
/// change to it is one step of the main actor, so a screen never sees half of
/// an arrival.
@MainActor @Observable public final class Store {
    /// What `link.hello` gave. Kept when everything else is dropped.
    public internal(set) var facts: LinkFacts?
    /// The service's status.
    public internal(set) var status: Status?
    /// The sessions, of every kind.
    public internal(set) var sessions: [SessionId: Session] = [:]
    /// The folders of the side menu.
    public internal(set) var folders: [FolderId: Folder] = [:]
    /// The runs read or told so far.
    public internal(set) var runs: [RunId: Run] = [:]
    /// The questions open now.
    public internal(set) var openQuestions: [QuestionId: Question] = [:]
    /// What needs the owner, in the service's order.
    public internal(set) var attention: [AttentionEntry] = []
    /// The messages saved that have not started a run, in the service's order.
    public internal(set) var waiting: [WaitingMessage] = []
    /// For each session in the line for a worker, how many sessions are ahead
    /// of it. Zero means a worker has it.
    public internal(set) var placesInLine: [SessionId: Int] = [:]
    /// The timelines held, by session: the open chat's and those of the chats
    /// opened just before it.
    public internal(set) var timelines: [SessionId: Timeline] = [:]
    /// The newest reply the stream brought of each session, also of one whose
    /// timeline is not held: a notification says how its answer begins.
    public internal(set) var newestReplies: [SessionId: ReplyItem] = [:]
    /// The notices read or told so far.
    public internal(set) var notices: [ItemId: Notice] = [:]
    /// The operations read or told so far.
    public internal(set) var operations: [OperationId: LinkOperation] = [:]
    /// The replies the model is writing now. It tracks its own reads, so a
    /// page that reads only which call is writing is not made again for
    /// every piece of text.
    public let writing = LiveWriting()
    /// What the models think now. It tracks its own reads, as `writing` does.
    public let thinking = LiveThinking()
    /// What is being done for each comment on an artifact, while something
    /// works on it.
    public internal(set) var commentWork: [CommentId: CommentWork] = [:]
    /// The keys the service takes a signature from. Nil until read. Only the
    /// main source reads them.
    public internal(set) var enrolledKeys: [SigningKey]?
    /// The proofs the service takes now, as the keys' last read said. Nil
    /// until read. Unlike the hello's, this follows a key enrolled or taken
    /// out of the anchor.
    public internal(set) var keyProofs: [ProofKind]?
    /// The mark the service last told for each collection, by its name.
    public internal(set) var toldMarks: [String: Rev] = [:]
    /// The newest place of the event log this store has applied.
    public internal(set) var appliedPlace: Pos?
    /// Whether the stream has reached the newest saved event since the last
    /// connection began.
    public internal(set) var caughtUp = false
    /// Whether this store was dropped and read again from now, because one
    /// change could not be read. A band says so.
    public internal(set) var readAgainAfterBreaches = false

    /// The newest place that wrote each row, from a change's `pos` or a read's
    /// `at_pos`. A row is replaced only from a place at or after it, so an old
    /// answer never overwrites a newer one.
    var writtenAt: [StoreRow: Pos] = [:]
    /// The `head_pos` of the last snapshot. A question item at or before it is
    /// a replay, and does not open or close a question.
    var snapshotHead: Pos?
    /// The sessions whose timelines are held, the one opened last at the end.
    var timelineOrder: [SessionId] = []

    /// Makes an empty store.
    public init() {}

    /// Whether a row may be written from this place, which is when nothing
    /// newer has written it.
    func mayWrite(_ row: StoreRow, at place: Pos) -> Bool {
        guard let newest = writtenAt[row] else { return true }
        return place >= newest
    }

    /// The newest place the store was told of, by the stream or by any
    /// read's answer.
    var newestPlaceTold: Pos {
        max(appliedPlace ?? Pos.min, writtenAt.values.max() ?? Pos.min)
    }

    /// Notes that a row was written from this place.
    func noteWritten(_ row: StoreRow, at place: Pos) {
        writtenAt[row] = max(place, writtenAt[row] ?? place)
    }

    /// Empties every table, as a start-over does.
    func dropEverything() {
        status = nil
        sessions = [:]
        folders = [:]
        runs = [:]
        timelines = [:]
        timelineOrder = []
        newestReplies = [:]
        openQuestions = [:]
        attention = []
        waiting = []
        placesInLine = [:]
        notices = [:]
        operations = [:]
        writing.dropEverything()
        thinking.dropEverything()
        enrolledKeys = nil
        keyProofs = nil
        toldMarks = [:]
        appliedPlace = nil
        caughtUp = false
        writtenAt = [:]
        snapshotHead = nil
    }
}

/// A row whose newest writer the store keeps.
enum StoreRow: Hashable {
    case session(SessionId)
    case run(RunId)
    case question(QuestionId)
    /// An item of a timeline, by its session and its id as written. A question
    /// item's id is the question's.
    case item(SessionId, String)
}

/// Something the link client must do after an arrival, because the store
/// itself sends nothing.
public enum StoreFollowUp: Sendable, Equatable {
    /// Every open screen reads what it shows again.
    case everyScreenReadsAgain
    /// Send this read again, when its capability is listed.
    case readAgain(CallRow)
    /// The session was deleted. A screen that showed it goes home and says so.
    case sessionDeleted(SessionId)
}
