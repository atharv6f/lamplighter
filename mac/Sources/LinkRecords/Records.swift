// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// An artifact's colors, fonts and spacing. A color is `#` and six small hex digits, and a font's
/// name is letters, digits and spaces, so each may be written into a page's style. The name is free
/// text and may not.
public struct ArtifactLook: Codable, Sendable, Equatable {
    /// What the look is called.
    public let name: String

    /// The color behind everything.
    public let pageColor: String

    /// The color of the text.
    public let textColor: String

    /// The color of text that matters less.
    public let quietColor: String

    /// The color that stands out.
    public let accentColor: String

    /// The font of the headings.
    public let headingFont: String

    /// The font of the text.
    public let textFont: String

    /// The size of a heading, in points.
    public let headingSize: Int

    /// The size of the text, in points.
    public let textSize: Int

    /// The room between things.
    public let spacing: Spacing

    /// How round corners are, in points.
    public let corners: Int

    /// Makes the record from its fields.
    public init(name: String, pageColor: String, textColor: String, quietColor: String, accentColor: String, headingFont: String, textFont: String, headingSize: Int, textSize: Int, spacing: Spacing, corners: Int) {
        self.name = name
        self.pageColor = pageColor
        self.textColor = textColor
        self.quietColor = quietColor
        self.accentColor = accentColor
        self.headingFont = headingFont
        self.textFont = textFont
        self.headingSize = headingSize
        self.textSize = textSize
        self.spacing = spacing
        self.corners = corners
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case pageColor = "page_color"
        case textColor = "text_color"
        case quietColor = "quiet_color"
        case accentColor = "accent_color"
        case headingFont = "heading_font"
        case textFont = "text_font"
        case headingSize = "heading_size"
        case textSize = "text_size"
        case spacing
        case corners
    }
}

/// What an artifact is, without its parts.
public struct Artifact: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ArtifactId

    /// What it is.
    public let type: ArtifactType

    /// Its title.
    public let title: String

    /// Whether it is kept on this Mac: only a model on this Mac has worked on it, and no other
    /// model is given it without the owner's yes.
    public let keptHere: Bool

    /// Whether some of its words came from outside this Mac.
    public let outside: Bool

    /// Its newest version.
    public let version: Int

    /// Makes the record from its fields.
    public init(id: ArtifactId, type: ArtifactType, title: String, keptHere: Bool, outside: Bool, version: Int) {
        self.id = id
        self.type = type
        self.title = title
        self.keptHere = keptHere
        self.outside = outside
        self.version = version
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case type
        case title
        case keptHere = "kept_here"
        case outside
        case version
    }
}

/// A tab of an artifact.
public struct ArtifactTab: Codable, Sendable, Equatable {
    /// Its id.
    public let id: PartId

    /// What stands on it.
    public let name: String

    /// What it holds.
    public let type: ArtifactType

    /// Makes the record from its fields.
    public init(id: PartId, name: String, type: ArtifactType) {
        self.id = id
        self.name = name
        self.type = type
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case name
        case type
    }
}

/// One change to an artifact. A part's text is written as its type is written in a chat: a row of a
/// sheet is a JSON object of its cells by their columns' names, with only the cells that change. A
/// row to add is written over the one with its key, unless it has `_new`, which is true.
public struct ArtifactChangeAsked: Codable, Sendable, Equatable {
    /// What it does.
    public let kind: ArtifactChangeKind

    /// The id of the part to change.
    public let part: String?

    /// For `replace`: the words now.
    public let old: String?

    /// For `replace`: the words in their place. Empty takes them out.
    public let new: String?

    /// For `write`, `add` and `add_tab`: the text.
    public let text: String?

    /// For `add`, `move` and `add_tab`: the id of the part to go after, or `first` or `last`. In an
    /// artifact with tabs, `first` and `last` are the ends of the tab of `part`.
    public let after: String?

    /// For `add` and `move`: the id of the part to go before.
    public let before: String?

    /// For `arrange`: the settings that change, as the JSON text of an object.
    public let settings: String?

    /// For `add_tab`: what the tab holds.
    public let type: ArtifactType?

    /// For `add_tab`, `name_tab` and `copy_tab`: what stands on the tab. Left out for a new one, it
    /// is a name with a number.
    public let name: String?

    /// Makes the record from its fields.
    public init(kind: ArtifactChangeKind, part: String? = nil, old: String? = nil, new: String? = nil, text: String? = nil, after: String? = nil, before: String? = nil, settings: String? = nil, type: ArtifactType? = nil, name: String? = nil) {
        self.kind = kind
        self.part = part
        self.old = old
        self.new = new
        self.text = text
        self.after = after
        self.before = before
        self.settings = settings
        self.type = type
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case part
        case old
        case new
        case text
        case after
        case before
        case settings
        case type
        case name
    }
}

/// The words of a part that a comment is about, with a few on each side to find them by. Or one
/// thing in a page, and what it says.
public struct MarkedWords: Codable, Sendable, Equatable {
    /// What stands before them.
    public let before: String

    /// The words.
    public let words: String

    /// What stands after them.
    public let after: String

    /// For one thing in a page: where it stands there, as a CSS selector of names and places only,
    /// at most 400 characters. Its `words` may then be empty.
    public let at: String?

    /// Makes the record from its fields.
    public init(before: String, words: String, after: String, at: String? = nil) {
        self.before = before
        self.words = words
        self.after = after
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case before
        case words
        case after
        case at
    }
}

/// One line of a comment.
public struct CommentLine: Codable, Sendable, Equatable {
    /// Its place, from 1.
    public let number: Int

    /// When it was written.
    public let at: Time

    /// Who wrote it.
    public let by: CommentWriter

    /// Where the comment stood after it.
    public let state: CommentState

    /// What it says. Empty for a Keep and an Undo. It may repeat text from outside when the
    /// artifact holds some.
    public let text: MarkedText

    /// The version of the artifact it made. Null when it changed nothing.
    public let landedIn: Int?

    /// Makes the record from its fields.
    public init(number: Int, at: Time, by: CommentWriter, state: CommentState, text: MarkedText, landedIn: Int? = nil) {
        self.number = number
        self.at = at
        self.by = by
        self.state = state
        self.text = text
        self.landedIn = landedIn
    }

    private enum CodingKeys: String, CodingKey {
        case number
        case at
        case by
        case state
        case text
        case landedIn = "landed_in"
    }
}

/// A comment on an artifact, with its answers.
public struct Comment: Codable, Sendable, Equatable {
    /// Its id.
    public let id: CommentId

    /// What it is on.
    public let artifact: ArtifactId

    /// The part it is on, which may be gone by now. Null for all of it.
    public let part: PartId?

    /// The tab it is in. Null for an artifact without tabs.
    public let tab: PartId?

    /// A few words that name the part, such as its heading. Null for all of it, and while the
    /// service is down.
    public let label: String?

    /// The words it is about. Null for the whole part.
    public let marked: MarkedWords?

    /// The chat it is shown in.
    public let session: SessionId?

    /// Whether you wrote it in the chat, where its answer is read too. False for one written at the
    /// part itself.
    public let writtenInChat: Bool

    /// Whether what it changed is still in the artifact, so an Undo has something to take back.
    public let changed: Bool

    /// The parts that still read as it left them, for the app to mark.
    public let parts: [PartId]

    /// Its lines, oldest first. The newest one's `state` is the comment's.
    public let lines: [CommentLine]

    /// Makes the record from its fields.
    public init(id: CommentId, artifact: ArtifactId, part: PartId? = nil, tab: PartId? = nil, label: String? = nil, marked: MarkedWords? = nil, session: SessionId? = nil, writtenInChat: Bool, changed: Bool, parts: [PartId], lines: [CommentLine]) {
        self.id = id
        self.artifact = artifact
        self.part = part
        self.tab = tab
        self.label = label
        self.marked = marked
        self.session = session
        self.writtenInChat = writtenInChat
        self.changed = changed
        self.parts = parts
        self.lines = lines
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case artifact
        case part
        case tab
        case label
        case marked
        case session
        case writtenInChat = "written_in_chat"
        case changed
        case parts
        case lines
    }
}

/// What is being done for a comment now.
public struct CommentWork: Codable, Sendable, Equatable {
    /// When this work on it began.
    public let since: Time

    /// What the model thinks, or last thought. Null while nothing is known of it.
    public let thinking: ThoughtSoFar?

    /// What it did so far, oldest first.
    public let steps: [CommentStep]

    /// Makes the record from its fields.
    public init(since: Time, thinking: ThoughtSoFar? = nil, steps: [CommentStep]) {
        self.since = since
        self.thinking = thinking
        self.steps = steps
    }

    private enum CodingKeys: String, CodingKey {
        case since
        case thinking
        case steps
    }
}

/// An artifact and the chat it was made in.
public struct FolderArtifact: Codable, Sendable, Equatable {
    /// What it is.
    public let artifact: Artifact

    /// The chat it was made in.
    public let session: SessionId

    /// When its newest version was saved.
    public let changedAt: Time

    /// Makes the record from its fields.
    public init(artifact: Artifact, session: SessionId, changedAt: Time) {
        self.artifact = artifact
        self.session = session
        self.changedAt = changedAt
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case session
        case changedAt = "changed_at"
    }
}

/// One version of an artifact, without its parts.
public struct ArtifactVersion: Codable, Sendable, Equatable {
    /// Its number, from 1.
    public let version: Int

    /// When it was saved.
    public let at: Time

    /// Who made it.
    public let by: VersionMaker

    /// What it did.
    public let work: VersionWork

    /// A few words of what it changed, on one line. Null when there are none to give.
    public let line: MarkedText?

    /// For `went_back`: when the version it put back was saved.
    public let wentBackTo: Time?

    /// Makes the record from its fields.
    public init(version: Int, at: Time, by: VersionMaker, work: VersionWork, line: MarkedText? = nil, wentBackTo: Time? = nil) {
        self.version = version
        self.at = at
        self.by = by
        self.work = work
        self.line = line
        self.wentBackTo = wentBackTo
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case at
        case by
        case work
        case line
        case wentBackTo = "went_back_to"
    }
}

/// The job an artifact is of.
public struct ArtifactJob: Codable, Sendable, Equatable {
    /// Which job.
    public let id: JobId

    /// Its name.
    public let name: String

    /// True when it keeps the artifact up to date. Otherwise one of its runs made it.
    public let keeps: Bool

    /// Makes the record from its fields.
    public init(id: JobId, name: String, keeps: Bool) {
        self.id = id
        self.name = name
        self.keeps = keeps
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case name
        case keeps
    }
}

/// An artifact in the list of everything made.
public struct ListedArtifact: Codable, Sendable, Equatable {
    /// What it is.
    public let artifact: Artifact

    /// When its newest version was saved.
    public let changedAt: Time

    /// The chat or the job's run it was made in. Null once that is deleted.
    public let session: SessionId?

    /// Its job, while there is one.
    public let job: ArtifactJob?

    /// For a search, the words in their surroundings. Null when they are in the title.
    public let line: MarkedText?

    /// Makes the record from its fields.
    public init(artifact: Artifact, changedAt: Time, session: SessionId? = nil, job: ArtifactJob? = nil, line: MarkedText? = nil) {
        self.artifact = artifact
        self.changedAt = changedAt
        self.session = session
        self.job = job
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case changedAt = "changed_at"
        case session
        case job
        case line
    }
}

/// One thing that needs the owner, with the ids to open it.
public struct AttentionEntry: Codable, Sendable, Equatable {
    /// Stays the same while the thing still needs the owner.
    public let id: String

    /// Why.
    public let kind: AttentionKind

    /// Since when.
    public let since: Time

    /// One line that names it, in the harness's words.
    public let line: MarkedText

    /// What a run that couldn't finish said was missing, or why a run failed: the harness's
    /// sentence, or else what its check found. For something the owner has to do, what it is. For a
    /// held fact, the fact. For an app a job needs, why, in the model's words.
    public let said: MarkedText?

    /// What goes wrong if the owner doesn't, when a job's run said so.
    public let otherwise: MarkedText?

    /// When it is too late: an open question closes, or a sign-in ends. Null when nothing ends.
    public let due: Time?

    /// Until when the owner put it off. Null once that time has come.
    public let putOffUntil: Time?

    /// The session, when it is about one.
    public let session: SessionId?

    /// The run, when it is about one.
    public let run: RunId?

    /// The job, when it is about one: a job's run, a question a job's run asked, or a job that may
    /// be over.
    public let job: JobId?

    /// The question, when it is one.
    public let question: QuestionId?

    /// The fact, when it is one.
    public let memory: MemoryId?

    /// The candidate, when it is one.
    public let candidate: ConfigId?

    /// The connector server, when it is about one.
    public let connector: String?

    /// What the owner calls that account where its app isn't shown beside it, as `Gmail: Work`.
    public let account: String?

    /// Each chat and job that waits for it and goes on by itself once the owner has done it, the
    /// longest wait first. Null when nothing does.
    public let holdsUp: [HeldUp]?

    /// The app, when a chat or a job needs one.
    public let app: AppNeeded?

    /// Makes the record from its fields.
    public init(id: String, kind: AttentionKind, since: Time, line: MarkedText, said: MarkedText? = nil, otherwise: MarkedText? = nil, due: Time? = nil, putOffUntil: Time? = nil, session: SessionId? = nil, run: RunId? = nil, job: JobId? = nil, question: QuestionId? = nil, memory: MemoryId? = nil, candidate: ConfigId? = nil, connector: String? = nil, account: String? = nil, holdsUp: [HeldUp]? = nil, app: AppNeeded? = nil) {
        self.id = id
        self.kind = kind
        self.since = since
        self.line = line
        self.said = said
        self.otherwise = otherwise
        self.due = due
        self.putOffUntil = putOffUntil
        self.session = session
        self.run = run
        self.job = job
        self.question = question
        self.memory = memory
        self.candidate = candidate
        self.connector = connector
        self.account = account
        self.holdsUp = holdsUp
        self.app = app
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case kind
        case since
        case line
        case said
        case otherwise
        case due
        case putOffUntil = "put_off_until"
        case session
        case run
        case job
        case question
        case memory
        case candidate
        case connector
        case account
        case holdsUp = "holds_up"
        case app
    }
}

/// A chat or a job that waits for something the owner has to do once for all of them.
public struct HeldUp: Codable, Sendable, Equatable {
    /// The session whose run waits. Null for a job that has not started.
    public let session: SessionId?

    /// The job, when it is a job's.
    public let job: JobName?

    /// Since when it waits: for a job that has not started, when it was due.
    public let since: Time

    /// Makes the record from its fields.
    public init(session: SessionId? = nil, job: JobName? = nil, since: Time) {
        self.session = session
        self.job = job
        self.since = since
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case job
        case since
    }
}

/// A short message the service wrote itself, belonging to no chat. It is saved before it is shown.
public struct Notice: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// When it was saved.
    public let at: Time

    /// What it is about.
    public let noticeKind: NoticeKind

    /// The notice.
    public let text: MarkedText

    /// Whether it needs the owner. Only these are copied to a paired phone. A notice never carries
    /// a session's words.
    public let needsYou: Bool

    /// Its outbox row, for the receipt.
    public let outId: OutId?

    /// Whether a copy went to the phone.
    public let toPhone: Bool

    /// Makes the record from its fields.
    public init(id: ItemId, at: Time, noticeKind: NoticeKind, text: MarkedText, needsYou: Bool, outId: OutId? = nil, toPhone: Bool) {
        self.id = id
        self.at = at
        self.noticeKind = noticeKind
        self.text = text
        self.needsYou = needsYou
        self.outId = outId
        self.toPhone = toPhone
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case at
        case noticeKind = "notice_kind"
        case text
        case needsYou = "needs_you"
        case outId = "out_id"
        case toPhone = "to_phone"
    }
}

/// An app that a chat or a job needs and can't use yet.
public struct AppNeeded: Codable, Sendable, Equatable {
    /// The app, by its name in the code.
    public let service: String

    /// What the app is called, as `Google Calendar`.
    public let title: String

    /// For a job: the account that is connected already, by its connector's name, and that the job
    /// was not given. Null when none is.
    public let server: String?

    /// Makes the record from its fields.
    public init(service: String, title: String, server: String? = nil) {
        self.service = service
        self.title = title
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case service
        case title
        case server
    }
}

/// One session, as a list shows it.
public struct Session: Codable, Sendable, Equatable {
    /// Its id.
    public let id: SessionId

    /// What it is for.
    public let sessionKind: SessionKind

    /// The name the owner gave it. Null until they do. New to build: the record has no name for a
    /// session today.
    public let name: String?

    /// The start of its first message, for a list to show when it has no name.
    public let firstWords: MarkedText?

    /// Where it began.
    public let beganOn: Place

    /// Where its replies and questions are pushed now.
    public let replyPlace: Place

    /// Whether it is kept on this Mac: a model on this Mac was set to answer it, and the owner
    /// hasn't sent it to another one since. Only a model on this Mac answers it then.
    public let keptHere: Bool

    /// The name of the model the owner set for this chat, in place of the main one. Null when the
    /// main model answers. A session kept on this Mac uses it only when it is on this Mac.
    public let model: String?

    /// How much its model thinks. One that has no such step uses the nearest below.
    public let thinking: Thinking

    /// How long its answers are.
    public let answers: AnswerStyle

    /// Whether it has read outside text. From then on every outward action asks, but for a web page
    /// read in Auto.
    public let readOutside: Bool

    /// Its permission mode.
    public let mode: PermissionMode

    /// The folder it is filed in.
    public let folder: FolderId?

    /// The job, for a job's session.
    public let job: JobName?

    /// The working copy, for a coding session or a review.
    public let workspace: WorkspaceId?

    /// The session that started it, for a helper.
    public let parent: SessionId?

    /// When it began.
    public let startedAt: Time

    /// When its newest event was saved.
    public let lastAt: Time

    /// The place in the event log of its newest event. The owner's own acts on it, such as a name,
    /// do not move it. Null while its first message waits. `session.delete` takes it as `expect`.
    public let newestPos: Pos?

    /// What it is doing now.
    public let state: SessionState

    /// Its open run, or else its newest.
    public let run: RunId?

    /// Its open question, when it has one.
    public let question: QuestionId?

    /// Its open choice, whole: what Lamplighter asked the owner, when nothing has answered it yet.
    /// Its run has ended, so its state is `idle`.
    public let choice: ChoiceItem?

    /// What Lamplighter offers under the newest reply: to do the same again every week. The owner's
    /// next message takes it away, whatever it says. Null almost always.
    public let offer: RepeatOffer?

    /// When its run waits because all work is kept on this Mac: what the run wants that would leave
    /// this Mac, and since when. Null otherwise. Its state stays `working`.
    public let held: HeldWork?

    /// When its run waits for the owner to sign in to an account again. Null otherwise. Its state
    /// stays `working`.
    public let signInWait: SignInWait?

    /// Makes the record from its fields.
    public init(id: SessionId, sessionKind: SessionKind, name: String? = nil, firstWords: MarkedText? = nil, beganOn: Place, replyPlace: Place, keptHere: Bool, model: String? = nil, thinking: Thinking, answers: AnswerStyle, readOutside: Bool, mode: PermissionMode, folder: FolderId? = nil, job: JobName? = nil, workspace: WorkspaceId? = nil, parent: SessionId? = nil, startedAt: Time, lastAt: Time, newestPos: Pos? = nil, state: SessionState, run: RunId? = nil, question: QuestionId? = nil, choice: ChoiceItem? = nil, offer: RepeatOffer? = nil, held: HeldWork? = nil, signInWait: SignInWait? = nil) {
        self.id = id
        self.sessionKind = sessionKind
        self.name = name
        self.firstWords = firstWords
        self.beganOn = beganOn
        self.replyPlace = replyPlace
        self.keptHere = keptHere
        self.model = model
        self.thinking = thinking
        self.answers = answers
        self.readOutside = readOutside
        self.mode = mode
        self.folder = folder
        self.job = job
        self.workspace = workspace
        self.parent = parent
        self.startedAt = startedAt
        self.lastAt = lastAt
        self.newestPos = newestPos
        self.state = state
        self.run = run
        self.question = question
        self.choice = choice
        self.offer = offer
        self.held = held
        self.signInWait = signInWait
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case sessionKind = "session_kind"
        case name
        case firstWords = "first_words"
        case beganOn = "began_on"
        case replyPlace = "reply_place"
        case keptHere = "kept_here"
        case model
        case thinking
        case answers
        case readOutside = "read_outside"
        case mode
        case folder
        case job
        case workspace
        case parent
        case startedAt = "started_at"
        case lastAt = "last_at"
        case newestPos = "newest_pos"
        case state
        case run
        case question
        case choice
        case offer
        case held
        case signInWait = "sign_in_wait"
    }
}

/// A run that waits until the owner has signed in again. It goes on by itself after that, and a
/// message sets the wait aside.
public struct SignInWait: Codable, Sendable, Equatable {
    /// The connector servers whose sign-in it needs.
    public let accounts: [String]

    /// Since when.
    public let since: Time

    /// Makes the record from its fields.
    public init(accounts: [String], since: Time) {
        self.accounts = accounts
        self.since = since
    }

    private enum CodingKeys: String, CodingKey {
        case accounts
        case since
    }
}

/// A message that is saved and has not started a run: it waits for a worker, or safe mode keeps it.
/// It is in the inbox and not yet in the event log, so it has no `pos`. When it starts a run, a
/// `message` item with the same id arrives on the stream.
public struct WaitingMessage: Codable, Sendable, Equatable {
    /// Its session, with the state `waiting` or `kept`.
    public let session: Session

    /// The message. Its `run` is null.
    public let message: MessageItem

    /// Makes the record from its fields.
    public init(session: Session, message: MessageItem) {
        self.session = session
        self.message = message
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case message
    }
}

/// A message from the owner.
public struct MessageItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// When it was saved.
    public let at: Time

    /// The message.
    public let text: MarkedText

    /// Where it was typed.
    public let sentFrom: Place

    /// The run it started or joined. Null while it waits.
    public let run: RunId?

    /// True while safe mode holds it.
    public let kept: Bool

    /// True when the owner took it back before it ran.
    public let takenBack: Bool

    /// The skill it names, which the owner picked or its job works by.
    public let skill: SkillName?

    /// Its images, in order. Left out when it has none.
    public let images: [MessageImage]?

    /// Its files, in order. Left out when it has none.
    public let files: [MessageFile]?

    /// The things it links, in order, as they were when it was sent. Left out when it has none.
    /// `link.list` says what each is now.
    public let links: [MessageLink]?

    /// What was open where it was typed, which it is about. Left out when nothing was.
    public let about: OpenThing?

    /// The message it was sent in place of, when the owner changed one. All from that message up to
    /// this one is an earlier version of the session: it stays in the record, and the model no
    /// longer reads it. A client shows it only when asked. Left out for any other message.
    public let replaces: ItemId?

    /// The choice it answers, when the owner pressed an answer or Skip. The words are then
    /// Lamplighter's own, unless `picked` holds those. Left out for a message the owner typed.
    public let answers: ItemId?

    /// The answers the owner marked, where more than one could be. `text` is then what the owner
    /// typed beside them, and may be empty.
    public let picked: [MarkedText]?

    /// Makes the record from its fields.
    public init(id: ItemId, at: Time, text: MarkedText, sentFrom: Place, run: RunId? = nil, kept: Bool, takenBack: Bool, skill: SkillName? = nil, images: [MessageImage]? = nil, files: [MessageFile]? = nil, links: [MessageLink]? = nil, about: OpenThing? = nil, replaces: ItemId? = nil, answers: ItemId? = nil, picked: [MarkedText]? = nil) {
        self.id = id
        self.at = at
        self.text = text
        self.sentFrom = sentFrom
        self.run = run
        self.kept = kept
        self.takenBack = takenBack
        self.skill = skill
        self.images = images
        self.files = files
        self.links = links
        self.about = about
        self.replaces = replaces
        self.answers = answers
        self.picked = picked
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case at
        case text
        case sentFrom = "sent_from"
        case run
        case kept
        case takenBack = "taken_back"
        case skill
        case images
        case files
        case links
        case about
        case replaces
        case answers
        case picked
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.at = try container.decode(Time.self, forKey: .at)
        self.text = try container.decode(MarkedText.self, forKey: .text)
        self.sentFrom = try container.decode(Place.self, forKey: .sentFrom)
        self.run = try container.decodeIfPresent(RunId.self, forKey: .run)
        self.kept = try container.decode(Bool.self, forKey: .kept)
        self.takenBack = try container.decode(Bool.self, forKey: .takenBack)
        self.skill = try container.decodeIfPresent(SkillName.self, forKey: .skill)
        self.images = try container.decodeIfPresent([MessageImage].self, forKey: .images)
        self.files = try container.decodeIfPresent([MessageFile].self, forKey: .files)
        self.links = try container.decodeIfPresent([MessageLink].self, forKey: .links)
        self.about = try container.decodeIfPresent(OpenThing.self, forKey: .about)
        self.replaces = try container.decodeIfPresent(ItemId.self, forKey: .replaces)
        self.answers = try container.decodeIfPresent(ItemId.self, forKey: .answers)
        self.picked = try container.decodeIfPresent([MarkedText].self, forKey: .picked)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("message", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(at, forKey: .at)
        try container.encode(text, forKey: .text)
        try container.encode(sentFrom, forKey: .sentFrom)
        try container.encodeIfPresent(run, forKey: .run)
        try container.encode(kept, forKey: .kept)
        try container.encode(takenBack, forKey: .takenBack)
        try container.encodeIfPresent(skill, forKey: .skill)
        try container.encodeIfPresent(images, forKey: .images)
        try container.encodeIfPresent(files, forKey: .files)
        try container.encodeIfPresent(links, forKey: .links)
        try container.encodeIfPresent(about, forKey: .about)
        try container.encodeIfPresent(replaces, forKey: .replaces)
        try container.encodeIfPresent(answers, forKey: .answers)
        try container.encodeIfPresent(picked, forKey: .picked)
    }
}

/// A thing open in the app, named by its kind and its id.
public struct OpenThing: Codable, Sendable, Equatable {
    /// What it is.
    public let aboutKind: AboutKind

    /// The job's or the fact's id, or the page's name.
    public let id: String

    /// Makes the record from its fields.
    public init(aboutKind: AboutKind, id: String) {
        self.aboutKind = aboutKind
        self.id = id
    }

    private enum CodingKeys: String, CodingKey {
        case aboutKind = "about_kind"
        case id
    }
}

/// How one message is answered, in place of what its chat is set to. Each one left out is as the
/// chat has it.
public struct AnswerOnce: Codable, Sendable, Equatable {
    /// The name in the settings of the model that answers it.
    public let model: String?

    /// How much the model thinks.
    public let thinking: Thinking?

    /// How long the answer is.
    public let answers: AnswerStyle?

    /// Makes the record from its fields.
    public init(model: String? = nil, thinking: Thinking? = nil, answers: AnswerStyle? = nil) {
        self.model = model
        self.thinking = thinking
        self.answers = answers
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case thinking
        case answers
    }
}

/// An image of a message or of a tool's result, as the model is shown it: shrunk only when it was
/// too large, and with nothing in the file but the picture.
public struct MessageImage: Codable, Sendable, Equatable {
    /// The image's file. `record.blob` reads it.
    public let blob: BlobRef

    /// `image/png` or `image/jpeg`.
    public let mediaType: String

    /// In pixels.
    public let width: Int

    /// In pixels.
    public let height: Int

    /// Makes the record from its fields.
    public init(blob: BlobRef, mediaType: String, width: Int, height: Int) {
        self.blob = blob
        self.mediaType = mediaType
        self.width = width
        self.height = height
    }

    private enum CodingKeys: String, CodingKey {
        case blob
        case mediaType = "media_type"
        case width
        case height
    }
}

/// A file of a message, such as a PDF. The model is given its text, and pictures of pages that hold
/// none.
public struct MessageFile: Codable, Sendable, Equatable {
    /// The file's name, with no folder.
    public let name: String

    /// What it is.
    public let fileKind: AttachedFileKind

    /// The file as it was added. `record.blob` reads it.
    public let blob: BlobRef

    /// How many pages a PDF has.
    public let pages: Int?

    /// How many of its pages go to the model as pictures. A model that sees no images can't read
    /// those.
    public let pictures: Int

    /// Makes the record from its fields.
    public init(name: String, fileKind: AttachedFileKind, blob: BlobRef, pages: Int? = nil, pictures: Int) {
        self.name = name
        self.fileKind = fileKind
        self.blob = blob
        self.pages = pages
        self.pictures = pictures
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case fileKind = "file_kind"
        case blob
        case pages
        case pictures
    }
}

/// A message to the owner inside a session.
public struct ReplyItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its run.
    public let run: RunId?

    /// When it was saved.
    public let at: Time

    /// The agent's reply, or the harness's notice.
    public let replyKind: ReplyKind

    /// The text. A reply has the source `model`; a notice has `harness`. It never holds the footer.
    public let text: MarkedText

    /// The harness's lines under a reply, as the terminal and the phone show them: what its check
    /// found when that tells the owner something, what the run changed, and how to undo it. Null
    /// when there is nothing to say, as under a plain answer. Its source is `harness`. A client
    /// that draws these from the run record leaves it out.
    public let footer: MarkedText?

    /// True when the reply was held back and not sent on, because of a rule about its place.
    public let held: Bool

    /// Its outbox row, for the receipt.
    public let outId: OutId?

    /// True when the service cannot rule out that it was shown before a kill.
    public let maybeRepeat: Bool

    /// What `text` holds after the words its run's steps have in `said`, for a client that draws
    /// those with their steps. Empty when nothing follows them. Null when `text` begins with none
    /// of them.
    public let answer: MarkedText?

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId? = nil, at: Time, replyKind: ReplyKind, text: MarkedText, footer: MarkedText? = nil, held: Bool, outId: OutId? = nil, maybeRepeat: Bool, answer: MarkedText? = nil) {
        self.id = id
        self.run = run
        self.at = at
        self.replyKind = replyKind
        self.text = text
        self.footer = footer
        self.held = held
        self.outId = outId
        self.maybeRepeat = maybeRepeat
        self.answer = answer
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case replyKind = "reply_kind"
        case text
        case footer
        case held
        case outId = "out_id"
        case maybeRepeat = "maybe_repeat"
        case answer
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decodeIfPresent(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.replyKind = try container.decode(ReplyKind.self, forKey: .replyKind)
        self.text = try container.decode(MarkedText.self, forKey: .text)
        self.footer = try container.decodeIfPresent(MarkedText.self, forKey: .footer)
        self.held = try container.decode(Bool.self, forKey: .held)
        self.outId = try container.decodeIfPresent(OutId.self, forKey: .outId)
        self.maybeRepeat = try container.decode(Bool.self, forKey: .maybeRepeat)
        self.answer = try container.decodeIfPresent(MarkedText.self, forKey: .answer)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("reply", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encodeIfPresent(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(replyKind, forKey: .replyKind)
        try container.encode(text, forKey: .text)
        try container.encodeIfPresent(footer, forKey: .footer)
        try container.encode(held, forKey: .held)
        try container.encodeIfPresent(outId, forKey: .outId)
        try container.encode(maybeRepeat, forKey: .maybeRepeat)
        try container.encodeIfPresent(answer, forKey: .answer)
    }
}

/// A coding run saved its working copy.
public struct CopySavedItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its run.
    public let run: RunId

    /// When it was saved.
    public let at: Time

    /// The copy.
    public let workspace: WorkspaceId

    /// The commit it made. Null when nothing changed.
    public let commit: String?

    /// Files changed against the base.
    public let files: Int

    /// Lines added.
    public let added: Int

    /// Lines removed.
    public let removed: Int

    /// Why it could not be saved, when it could not.
    public let problem: MarkedText?

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId, at: Time, workspace: WorkspaceId, commit: String? = nil, files: Int, added: Int, removed: Int, problem: MarkedText? = nil) {
        self.id = id
        self.run = run
        self.at = at
        self.workspace = workspace
        self.commit = commit
        self.files = files
        self.added = added
        self.removed = removed
        self.problem = problem
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case workspace
        case commit
        case files
        case added
        case removed
        case problem
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.workspace = try container.decode(WorkspaceId.self, forKey: .workspace)
        self.commit = try container.decodeIfPresent(String.self, forKey: .commit)
        self.files = try container.decode(Int.self, forKey: .files)
        self.added = try container.decode(Int.self, forKey: .added)
        self.removed = try container.decode(Int.self, forKey: .removed)
        self.problem = try container.decodeIfPresent(MarkedText.self, forKey: .problem)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("copy_saved", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(workspace, forKey: .workspace)
        try container.encodeIfPresent(commit, forKey: .commit)
        try container.encode(files, forKey: .files)
        try container.encode(added, forKey: .added)
        try container.encode(removed, forKey: .removed)
        try container.encodeIfPresent(problem, forKey: .problem)
    }
}

/// A run put a fact forward for memory.
public struct FactItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its run.
    public let run: RunId

    /// When it was saved.
    public let at: Time

    /// The fact.
    public let memory: MemoryId

    /// True when it is held until the owner says it may be used.
    public let held: Bool

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId, at: Time, memory: MemoryId, held: Bool) {
        self.id = id
        self.run = run
        self.at = at
        self.memory = memory
        self.held = held
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case memory
        case held
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.memory = try container.decode(MemoryId.self, forKey: .memory)
        self.held = try container.decode(Bool.self, forKey: .held)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("fact", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(memory, forKey: .memory)
        try container.encode(held, forKey: .held)
    }
}

/// A mark in a session's timeline.
public struct MarkerItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its run, when it belongs to one.
    public let run: RunId?

    /// When it was saved.
    public let at: Time

    /// What happened.
    public let marker: MarkerKind

    /// One line that says it, in the harness's words.
    public let line: MarkedText

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId? = nil, at: Time, marker: MarkerKind, line: MarkedText) {
        self.id = id
        self.run = run
        self.at = at
        self.marker = marker
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case marker
        case line
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decodeIfPresent(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.marker = try container.decode(MarkerKind.self, forKey: .marker)
        self.line = try container.decode(MarkedText.self, forKey: .line)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("marker", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encodeIfPresent(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(marker, forKey: .marker)
        try container.encode(line, forKey: .line)
    }
}

/// One thing Lamplighter asked the owner because only they can answer or do it: a question with
/// ready answers, or an app to connect. Its run ended with it, and the answer starts the next.
public struct ChoiceItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its session.
    public let session: SessionId

    /// The run that asked.
    public let run: RunId

    /// When it was asked.
    public let at: Time

    /// The question, or why it needs the app, in the model's words.
    public let question: MarkedText

    /// Two or three ready answers, in the model's words. A press sends one's text as a message.
    /// Empty when it asks for an app.
    public let answers: [MarkedText]

    /// The app to connect. The work goes on by itself once it is. Null for a question.
    public let app: AppNeeded?

    /// True when more than one answer may be pressed. A press then marks an answer, and one message
    /// sends all that are marked.
    public let several: Bool?

    /// Its place among the questions asked in a row, from 1. Left out when it is the only one.
    public let number: Int?

    /// How many of them there will be, never below `number`. Left out with it.
    public let of: Int?

    /// How it ended. Null while it is open.
    public let ending: ChoiceEnding?

    /// When it ended.
    public let endedAt: Time?

    /// Makes the record from its fields.
    public init(id: ItemId, session: SessionId, run: RunId, at: Time, question: MarkedText, answers: [MarkedText], app: AppNeeded? = nil, several: Bool? = nil, number: Int? = nil, of: Int? = nil, ending: ChoiceEnding? = nil, endedAt: Time? = nil) {
        self.id = id
        self.session = session
        self.run = run
        self.at = at
        self.question = question
        self.answers = answers
        self.app = app
        self.several = several
        self.number = number
        self.of = of
        self.ending = ending
        self.endedAt = endedAt
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case session
        case run
        case at
        case question
        case answers
        case app
        case several
        case number
        case of
        case ending
        case endedAt = "ended_at"
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.question = try container.decode(MarkedText.self, forKey: .question)
        self.answers = try container.decode([MarkedText].self, forKey: .answers)
        self.app = try container.decodeIfPresent(AppNeeded.self, forKey: .app)
        self.several = try container.decodeIfPresent(Bool.self, forKey: .several)
        self.number = try container.decodeIfPresent(Int.self, forKey: .number)
        self.of = try container.decodeIfPresent(Int.self, forKey: .of)
        self.ending = try container.decodeIfPresent(ChoiceEnding.self, forKey: .ending)
        self.endedAt = try container.decodeIfPresent(Time.self, forKey: .endedAt)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("choice", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(session, forKey: .session)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(question, forKey: .question)
        try container.encode(answers, forKey: .answers)
        try container.encodeIfPresent(app, forKey: .app)
        try container.encodeIfPresent(several, forKey: .several)
        try container.encodeIfPresent(number, forKey: .number)
        try container.encodeIfPresent(of, forKey: .of)
        try container.encodeIfPresent(ending, forKey: .ending)
        try container.encodeIfPresent(endedAt, forKey: .endedAt)
    }
}

/// An offer to do again every week what the owner asked for on three days a week or more apart.
/// Lamplighter makes it once for the same thing, and nothing happens until the owner says yes.
public struct RepeatOffer: Codable, Sendable, Equatable {
    /// Its id, which the press on it names.
    public let id: ItemId

    /// The day it would be done on, as `Friday`.
    public let weekday: String

    /// On how many of those days they asked.
    public let times: Int

    /// What ends it, in a few words that follow `until`, such as `the parcel has arrived`. Null
    /// when it goes on until the owner ends it.
    public let until: MarkedText?

    /// The message that says yes to it. Send it with `session.send`, as it is, with the offer's id
    /// as `answers`. The job's own question follows, as for any job.
    public let yes: MarkedText

    /// When it was made.
    public let at: Time

    /// Makes the record from its fields.
    public init(id: ItemId, weekday: String, times: Int, until: MarkedText? = nil, yes: MarkedText, at: Time) {
        self.id = id
        self.weekday = weekday
        self.times = times
        self.until = until
        self.yes = yes
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case weekday
        case times
        case until
        case yes
        case at
    }
}

/// Something only the owner can finish, such as a payment, with the page to open. Lamplighter never
/// opens it by itself, and it is not done until the owner does it.
public struct HandedItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// The run that handed it over.
    public let run: RunId

    /// When.
    public let at: Time

    /// What the owner finishes, in the model's words.
    public let what: MarkedText

    /// The whole `https` address the button opens. One the owner typed, or a page or a search gave,
    /// or a web search.
    public let opens: String

    /// The words of the web search, when it opens one. Null for a page.
    public let search: MarkedText?

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId, at: Time, what: MarkedText, opens: String, search: MarkedText? = nil) {
        self.id = id
        self.run = run
        self.at = at
        self.what = what
        self.opens = opens
        self.search = search
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case what
        case opens
        case search
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.what = try container.decode(MarkedText.self, forKey: .what)
        self.opens = try container.decode(String.self, forKey: .opens)
        self.search = try container.decodeIfPresent(MarkedText.self, forKey: .search)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("handed", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(what, forKey: .what)
        try container.encode(opens, forKey: .opens)
        try container.encodeIfPresent(search, forKey: .search)
    }
}

/// One row of a count of the owner's own use.
public struct UseItemRow: Codable, Sendable, Equatable {
    /// What it is of, such as a chat's title or a tool as the code names it.
    public let label: MarkedText

    /// How much, in what the count is in.
    public let amount: Int

    /// The link to the chat or job it is of. Null when it is of neither.
    public let opens: String?

    /// Makes the record from its fields.
    public init(label: MarkedText, amount: Int, opens: String? = nil) {
        self.label = label
        self.amount = amount
        self.opens = opens
    }

    private enum CodingKeys: String, CodingKey {
        case label
        case amount
        case opens
    }
}

/// A count of the owner's own use that a run made for its answer, for the client to draw. The
/// numbers are the service's own, never the model's. A run has one at most, its newest.
public struct UseItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// The run that asked for it.
    public let run: RunId

    /// When it was counted.
    public let at: Time

    /// What was counted.
    public let count: UseCount

    /// What each row is of.
    public let by: UseBy

    /// The first day counted. Null when every day until `last` was.
    public let first: Day?

    /// The last day counted.
    public let last: Day

    /// The biggest first, or days in their order.
    public let rows: [UseItemRow]

    /// How many rows there are beside these.
    public let more: Int

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId, at: Time, count: UseCount, by: UseBy, first: Day? = nil, last: Day, rows: [UseItemRow], more: Int) {
        self.id = id
        self.run = run
        self.at = at
        self.count = count
        self.by = by
        self.first = first
        self.last = last
        self.rows = rows
        self.more = more
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case count
        case by
        case first
        case last
        case rows
        case more
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.count = try container.decode(UseCount.self, forKey: .count)
        self.by = try container.decode(UseBy.self, forKey: .by)
        self.first = try container.decodeIfPresent(Day.self, forKey: .first)
        self.last = try container.decode(Day.self, forKey: .last)
        self.rows = try container.decode([UseItemRow].self, forKey: .rows)
        self.more = try container.decode(Int.self, forKey: .more)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("use", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encode(count, forKey: .count)
        try container.encode(by, forKey: .by)
        try container.encodeIfPresent(first, forKey: .first)
        try container.encode(last, forKey: .last)
        try container.encode(rows, forKey: .rows)
        try container.encode(more, forKey: .more)
    }
}

/// One working copy, as the list shows it. It follows the code's `WorkspaceInfo`.
public struct Copy: Codable, Sendable, Equatable {
    /// Its id, which is also the name the owner types to discard it.
    public let id: WorkspaceId

    /// The repositories it copies, one or several.
    public let repos: [String]

    /// Where it stands.
    public let state: CopyState

    /// True for a review's copy, false for a coding copy.
    public let forReview: Bool

    /// The commit it started from.
    public let base: String?

    /// Its newest commit.
    public let tip: String?

    /// When it was made.
    public let createdAt: Time?

    /// Marked for good once a session that read outside text has written in it.
    public let readOutside: Bool

    /// Whether it is kept on this Mac: a session on a model on this Mac has written in it, and the
    /// owner hasn't sent it to another one.
    public let keptHere: Bool

    /// The job it belongs to, when it is a job's.
    public let job: JobId?

    /// The session whose open run works in it.
    public let heldBy: SessionId?

    /// Every session that worked in it.
    public let sessions: [SessionId]

    /// Makes the record from its fields.
    public init(id: WorkspaceId, repos: [String], state: CopyState, forReview: Bool, base: String? = nil, tip: String? = nil, createdAt: Time? = nil, readOutside: Bool, keptHere: Bool, job: JobId? = nil, heldBy: SessionId? = nil, sessions: [SessionId]) {
        self.id = id
        self.repos = repos
        self.state = state
        self.forReview = forReview
        self.base = base
        self.tip = tip
        self.createdAt = createdAt
        self.readOutside = readOutside
        self.keptHere = keptHere
        self.job = job
        self.heldBy = heldBy
        self.sessions = sessions
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case repos
        case state
        case forReview = "for_review"
        case base
        case tip
        case createdAt = "created_at"
        case readOutside = "read_outside"
        case keptHere = "kept_here"
        case job
        case heldBy = "held_by"
        case sessions
    }
}

/// One path a copy changed against its base.
public struct ChangedFile: Codable, Sendable, Equatable {
    /// The path.
    public let path: String

    /// `added`, `modified`, `deleted` or `type_changed`.
    public let status: String

    /// Lines added. Null for a file that is not text.
    public let added: Int?

    /// Lines removed.
    public let removed: Int?

    /// Its size.
    public let bytes: Int

    /// True when the path can run code where the branch is checked out: a workflow, a hook, a build
    /// or test set-up file.
    public let canRunCode: Bool

    /// True when the path changes how GitHub shows the change.
    public let changesHowShown: Bool

    /// Makes the record from its fields.
    public init(path: String, status: String, added: Int? = nil, removed: Int? = nil, bytes: Int, canRunCode: Bool, changesHowShown: Bool) {
        self.path = path
        self.status = status
        self.added = added
        self.removed = removed
        self.bytes = bytes
        self.canRunCode = canRunCode
        self.changesHowShown = changesHowShown
    }

    private enum CodingKeys: String, CodingKey {
        case path
        case status
        case added
        case removed
        case bytes
        case canRunCode = "can_run_code"
        case changesHowShown = "changes_how_shown"
    }
}

/// One repository on GitHub that a chat may work in.
public struct Repo: Codable, Sendable, Equatable {
    /// Its name on GitHub, as `owner/name`.
    public let name: String

    /// Its default branch.
    public let defaultBranch: String

    /// Whether only some people see it on GitHub.
    public let `private`: Bool

    /// Makes the record from its fields.
    public init(name: String, defaultBranch: String, `private`: Bool) {
        self.name = name
        self.defaultBranch = defaultBranch
        self.`private` = `private`
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case defaultBranch = "default_branch"
        case `private`
    }
}

/// One account the owner connected: a Gmail address, a Slack workspace.
public struct Connector: Codable, Sendable, Equatable {
    /// Its id, which never changes and is never given again. The first account of an app has the
    /// app's own name.
    public let server: String

    /// The app it is an account of, as `connector.list`'s `offered` names it. An account of a
    /// server the owner added is an app of its own.
    public let service: String

    /// What the app is called, such as Google Calendar.
    public let title: String

    /// What the owner calls the account, such as Work. Until they have named it, a name to offer
    /// them.
    public let name: String

    /// Whose account it is, as the service says: an email address, a workspace or a login. Left out
    /// when it isn't known.
    public let address: String?

    /// When it is used.
    public let use: AccountUse

    /// Whether it is the app's main account, used when nothing else decides.
    public let main: Bool

    /// The picture the owner picked for it. Left out for the first letter of its name.
    public let symbol: AccountSymbol?

    /// The colour the owner picked for it. Left out for the one that goes by its name.
    public let colour: AccountColour?

    /// Whether it can be used.
    public let state: ConnectorState

    /// Since when it is signed in.
    public let signedInSince: Time?

    /// When its sign-in ends, when that is known.
    public let signInEnds: Time?

    /// When its tools were last approved.
    public let approvedAt: Time?

    /// How many tools it has.
    public let tools: Int

    /// The hash of its tools as they are now. An approval passes it back.
    public let toolsHash: Hash

    /// Makes the record from its fields.
    public init(server: String, service: String, title: String, name: String, address: String? = nil, use: AccountUse, main: Bool, symbol: AccountSymbol? = nil, colour: AccountColour? = nil, state: ConnectorState, signedInSince: Time? = nil, signInEnds: Time? = nil, approvedAt: Time? = nil, tools: Int, toolsHash: Hash) {
        self.server = server
        self.service = service
        self.title = title
        self.name = name
        self.address = address
        self.use = use
        self.main = main
        self.symbol = symbol
        self.colour = colour
        self.state = state
        self.signedInSince = signedInSince
        self.signInEnds = signInEnds
        self.approvedAt = approvedAt
        self.tools = tools
        self.toolsHash = toolsHash
    }

    private enum CodingKeys: String, CodingKey {
        case server
        case service
        case title
        case name
        case address
        case use
        case main
        case symbol
        case colour
        case state
        case signedInSince = "signed_in_since"
        case signInEnds = "sign_in_ends"
        case approvedAt = "approved_at"
        case tools
        case toolsHash = "tools_hash"
    }
}

/// One step of connecting an account, done by the owner.
public struct SetUpStep: Codable, Sendable, Equatable {
    /// What the step is, in a few words.
    public let title: String

    /// How it is done, in plain words. Left out when the title says it all.
    public let say: String?

    /// The web page to do it on, filled in where the service allows it.
    public let page: String?

    /// Makes the record from its fields.
    public init(title: String, say: String? = nil, page: String? = nil) {
        self.title = title
        self.say = say
        self.page = page
    }

    private enum CodingKeys: String, CodingKey {
        case title
        case say
        case page
    }
}

/// One app Lamplighter knows how to connect to, whether or not an account of it is connected.
public struct OfferedConnector: Codable, Sendable, Equatable {
    /// The app.
    public let service: String

    /// What the owner calls it, such as Google Calendar.
    public let title: String

    /// The accounts whose key a new account of this app may use, by id. The sign-in must then be
    /// the same person's. Empty when no key is asked for.
    public let keysOf: [String]

    /// What the owner gives to sign in to one more account of it with no other account's key.
    public let needs: SignInNeeds

    /// What the owner does, in order. The last is the sign-in. When `needs` is not `nothing`, the
    /// one before it is where the owner gives it.
    public let steps: [SetUpStep]

    /// What the owner does to sign in with a key given before: again to an account they had, or
    /// with the key of one of `keys_of`.
    public let again: [SetUpStep]

    /// Makes the record from its fields.
    public init(service: String, title: String, keysOf: [String], needs: SignInNeeds, steps: [SetUpStep], again: [SetUpStep]) {
        self.service = service
        self.title = title
        self.keysOf = keysOf
        self.needs = needs
        self.steps = steps
        self.again = again
    }

    private enum CodingKeys: String, CodingKey {
        case service
        case title
        case keysOf = "keys_of"
        case needs
        case steps
        case again
    }
}

/// One tool of a connector. What kind of action it is comes from Lamplighter's own mapping, never
/// from the server's word.
public struct ConnectorTool: Codable, Sendable, Equatable {
    /// The name the model sees.
    public let name: String

    /// The server's own name for it.
    public let serverTool: String

    /// What kind of change it makes, from Lamplighter's mapping.
    public let actionClass: ActionClass

    /// Whether someone else can see what it does.
    public let seenByOthers: Bool

    /// Whether the mapping gives a way to put it back.
    public let canUndo: Bool

    /// Whether a run may use it, as the owner's answers and rules stand.
    public let answer: AccountAnswer

    /// Whether the owner may allow it without asking. A change others can see, one with no way back
    /// and any change in an account an organization runs always ask.
    public let mayAllow: Bool

    /// How it differs from the approved copy.
    public let change: ToolChange

    /// What having it on allows, in the harness's own words. New to build.
    public let allows: MarkedText?

    /// The server's own words for it. Outside text.
    public let description: MarkedText

    /// The words the owner approved, when they differ.
    public let approvedDescription: MarkedText?

    /// What else the server changed in it since, such as its inputs, in the form git diff writes.
    /// Outside text.
    public let otherChanges: MarkedText?

    /// Makes the record from its fields.
    public init(name: String, serverTool: String, actionClass: ActionClass, seenByOthers: Bool, canUndo: Bool, answer: AccountAnswer, mayAllow: Bool, change: ToolChange, allows: MarkedText? = nil, description: MarkedText, approvedDescription: MarkedText? = nil, otherChanges: MarkedText? = nil) {
        self.name = name
        self.serverTool = serverTool
        self.actionClass = actionClass
        self.seenByOthers = seenByOthers
        self.canUndo = canUndo
        self.answer = answer
        self.mayAllow = mayAllow
        self.change = change
        self.allows = allows
        self.description = description
        self.approvedDescription = approvedDescription
        self.otherChanges = otherChanges
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case serverTool = "server_tool"
        case actionClass = "action_class"
        case seenByOthers = "seen_by_others"
        case canUndo = "can_undo"
        case answer
        case mayAllow = "may_allow"
        case change
        case allows
        case description
        case approvedDescription = "approved_description"
        case otherChanges = "other_changes"
    }
}

/// One web site the browser may read.
public struct Site: Codable, Sendable, Equatable {
    /// The site's host name.
    public let host: String

    /// Whether a sign-in is saved for it.
    public let signedIn: Bool

    /// Since when.
    public let signedInSince: Time?

    /// When the sign-in ends, when that is known.
    public let signInEnds: Time?

    /// Makes the record from its fields.
    public init(host: String, signedIn: Bool, signedInSince: Time? = nil, signInEnds: Time? = nil) {
        self.host = host
        self.signedIn = signedIn
        self.signedInSince = signedInSince
        self.signInEnds = signInEnds
    }

    private enum CodingKeys: String, CodingKey {
        case host
        case signedIn = "signed_in"
        case signedInSince = "signed_in_since"
        case signInEnds = "sign_in_ends"
    }
}

/// The owner's answer for one tool of an account.
public struct ToolAnswer: Codable, Sendable, Equatable {
    /// Which tool, by the name the model sees.
    public let tool: String

    /// What a run may do.
    public let answer: AccountAnswer

    /// Makes the record from its fields.
    public init(tool: String, answer: AccountAnswer) {
        self.tool = tool
        self.answer = answer
    }

    private enum CodingKeys: String, CodingKey {
        case tool
        case answer
    }
}

/// Something the owner deleted that can still come back.
public struct DeletedThing: Codable, Sendable, Equatable {
    /// What it is.
    public let thingKind: DeletedKind

    /// Its id, which is a skill's name.
    public let id: String

    /// What it was called: a chat's name or its first words, a fact's words, an artifact's title,
    /// what a comment says first, or a name. Empty for a chat that had neither.
    public let title: String

    /// When it was deleted.
    public let deletedAt: Time

    /// Makes the record from its fields.
    public init(thingKind: DeletedKind, id: String, title: String, deletedAt: Time) {
        self.thingKind = thingKind
        self.id = id
        self.title = title
        self.deletedAt = deletedAt
    }

    private enum CodingKeys: String, CodingKey {
        case thingKind = "thing_kind"
        case id
        case title
        case deletedAt = "deleted_at"
    }
}

/// One event of the log, exactly as saved, in its newest form. For the Developer page only: every
/// other screen reads the projected records, so that a change to a payload never breaks them.
public struct SavedEvent: Codable, Sendable, Equatable {
    /// Its place in the log.
    public let pos: Pos

    /// Its session.
    public let session: SessionId

    /// Its number within the session.
    public let seq: Int

    /// Its type, as the code names it.
    public let eventType: String

    /// The version of its payload.
    public let v: Int

    /// When it was saved.
    public let at: Time

    /// Its payload. Secrets were replaced before it was saved.
    public let payload: Json

    /// Makes the record from its fields.
    public init(pos: Pos, session: SessionId, seq: Int, eventType: String, v: Int, at: Time, payload: Json) {
        self.pos = pos
        self.session = session
        self.seq = seq
        self.eventType = eventType
        self.v = v
        self.at = at
        self.payload = payload
    }

    private enum CodingKeys: String, CodingKey {
        case pos
        case session
        case seq
        case eventType = "event_type"
        case v
        case at
        case payload
    }
}

/// One part of what a model was sent.
public struct SentPart: Codable, Sendable, Equatable {
    /// `system`, `user`, `assistant` or `tool`.
    public let role: String

    /// The text, with its source. Outside text stays marked.
    public let text: MarkedText

    /// Whether the provider read it from its cache.
    public let cached: Bool

    /// Makes the record from its fields.
    public init(role: String, text: MarkedText, cached: Bool) {
        self.role = role
        self.text = text
        self.cached = cached
    }

    private enum CodingKeys: String, CodingKey {
        case role
        case text
        case cached
    }
}

/// One decision of the rules, or one change of a mode, as saved.
public struct DecisionRow: Codable, Sendable, Equatable {
    /// When.
    public let at: Time

    /// The session.
    public let session: SessionId

    /// The run.
    public let run: RunId?

    /// The step, to open.
    public let step: ItemId?

    /// The tool, as the code names it.
    public let tool: String?

    /// The kind of action.
    public let actionClass: ActionClass?

    /// What was decided.
    public let decision: Decision?

    /// The rule that decided, as the code names it.
    public let rule: String?

    /// Why its yes needed the stronger confirmation, when it did.
    public let strong: StrongReason?

    /// How its question ended, when it asked.
    public let ending: QuestionEnding?

    /// Whether the detector flagged what the call read.
    public let flagged: Bool

    /// For a change of mode, the new mode.
    public let modeTo: PermissionMode?

    /// Makes the record from its fields.
    public init(at: Time, session: SessionId, run: RunId? = nil, step: ItemId? = nil, tool: String? = nil, actionClass: ActionClass? = nil, decision: Decision? = nil, rule: String? = nil, strong: StrongReason? = nil, ending: QuestionEnding? = nil, flagged: Bool, modeTo: PermissionMode? = nil) {
        self.at = at
        self.session = session
        self.run = run
        self.step = step
        self.tool = tool
        self.actionClass = actionClass
        self.decision = decision
        self.rule = rule
        self.strong = strong
        self.ending = ending
        self.flagged = flagged
        self.modeTo = modeTo
    }

    private enum CodingKeys: String, CodingKey {
        case at
        case session
        case run
        case step
        case tool
        case actionClass = "action_class"
        case decision
        case rule
        case strong
        case ending
        case flagged
        case modeTo = "mode_to"
    }
}

/// One model's share of a day.
public struct ModelDay: Codable, Sendable, Equatable {
    /// The model.
    public let model: String

    /// Calls.
    public let calls: Int

    /// Time spent waiting for it.
    public let seconds: Double

    /// Tokens sent.
    public let tokensIn: Int

    /// Of those, read from the provider's cache.
    public let tokensCached: Int

    /// Tokens received.
    public let tokensOut: Int

    /// Cost. Null with no price.
    public let cost: Money?

    /// Makes the record from its fields.
    public init(model: String, calls: Int, seconds: Double, tokensIn: Int, tokensCached: Int, tokensOut: Int, cost: Money? = nil) {
        self.model = model
        self.calls = calls
        self.seconds = seconds
        self.tokensIn = tokensIn
        self.tokensCached = tokensCached
        self.tokensOut = tokensOut
        self.cost = cost
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case calls
        case seconds
        case tokensIn = "tokens_in"
        case tokensCached = "tokens_cached"
        case tokensOut = "tokens_out"
        case cost
    }
}

/// The size of one part of the store.
public struct StoreSize: Codable, Sendable, Equatable {
    /// The part.
    public let name: String

    /// Its size.
    public let bytes: Int

    /// Its rows, when it has rows.
    public let rows: Int?

    /// Makes the record from its fields.
    public init(name: String, bytes: Int, rows: Int? = nil) {
        self.name = name
        self.bytes = bytes
        self.rows = rows
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case bytes
        case rows
    }
}

/// One program launchd runs for Lamplighter.
public struct Agent: Codable, Sendable, Equatable {
    /// Its launchd label.
    public let label: String

    /// `service`, `model`, `detector` or `trace_viewer`.
    public let what: String

    /// Whether it runs now.
    public let running: Bool

    /// Makes the record from its fields.
    public init(label: String, what: String, running: Bool) {
        self.label = label
        self.what = what
        self.running = running
    }

    private enum CodingKeys: String, CodingKey {
        case label
        case what
        case running
    }
}

/// Where two runs differ.
public struct RunDifference: Codable, Sendable, Equatable {
    /// Whether they ran with different configs.
    public let configDiffers: Bool

    /// Whether they ran with different code.
    public let codeDiffers: Bool

    /// The parts of the config that differ.
    public let parts: [ConfigPart]

    /// The first model call at which they differ. Null when they do not.
    public let firstStep: Int?

    /// What differs there, in the harness's words.
    public let line: MarkedText?

    /// Makes the record from its fields.
    public init(configDiffers: Bool, codeDiffers: Bool, parts: [ConfigPart], firstStep: Int? = nil, line: MarkedText? = nil) {
        self.configDiffers = configDiffers
        self.codeDiffers = codeDiffers
        self.parts = parts
        self.firstStep = firstStep
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case configDiffers = "config_differs"
        case codeDiffers = "code_differs"
        case parts
        case firstStep = "first_step"
        case line
    }
}

/// What the model answered when one saved call was sent again. No tool ran.
public struct AskedAgain: Codable, Sendable, Equatable {
    /// What it wrote this time.
    public let reply: MarkedText

    /// The tools it asked for this time. None of them ran.
    public let calls: [String]

    /// Whether it asked for the same calls as the saved reply.
    public let same: Bool

    /// What asking cost. Null with no price.
    public let cost: Money?

    /// What it wrote the first time. Null when no reply was saved for the call, as for a call
    /// stopped part way.
    public let firstReply: MarkedText?

    /// The tools it asked for the first time. Null when no reply was saved.
    public let firstCalls: [String]?

    /// Makes the record from its fields.
    public init(reply: MarkedText, calls: [String], same: Bool, cost: Money? = nil, firstReply: MarkedText? = nil, firstCalls: [String]? = nil) {
        self.reply = reply
        self.calls = calls
        self.same = same
        self.cost = cost
        self.firstReply = firstReply
        self.firstCalls = firstCalls
    }

    private enum CodingKeys: String, CodingKey {
        case reply
        case calls
        case same
        case cost
        case firstReply = "first_reply"
        case firstCalls = "first_calls"
    }
}

/// What a run of the product's own tests showed.
public struct TestRun: Codable, Sendable, Equatable {
    /// Tests run.
    public let ran: Int

    /// Tests passed.
    public let passed: Int

    /// The first test that failed, and the promise it checks.
    public let firstFailure: MarkedText?

    /// How long it took.
    public let seconds: Double

    /// Makes the record from its fields.
    public init(ran: Int, passed: Int, firstFailure: MarkedText? = nil, seconds: Double) {
        self.ran = ran
        self.passed = passed
        self.firstFailure = firstFailure
        self.seconds = seconds
    }

    private enum CodingKeys: String, CodingKey {
        case ran
        case passed
        case firstFailure = "first_failure"
        case seconds
    }
}

/// One connection point and the part that fills it.
public struct ConnectionPoint: Codable, Sendable, Equatable {
    /// The point, as the code names its port.
    public let name: String

    /// What its callers can rely on, in short.
    public let line: MarkedText

    /// The part that fills it now.
    public let part: String

    /// How many tests the point has.
    public let tests: Int

    /// Makes the record from its fields.
    public init(name: String, line: MarkedText, part: String, tests: Int) {
        self.name = name
        self.line = line
        self.part = part
        self.tests = tests
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case line
        case part
        case tests
    }
}

/// A folder of the Mac, beside the work folder, that the owner opened to the file tools.
public struct DiskFolder: Codable, Sendable, Equatable {
    /// Its whole path.
    public let path: String

    /// What the file tools may do there.
    public let access: FolderAccess

    /// When it was opened, or its access last changed.
    public let openedAt: Time

    /// Makes the record from its fields.
    public init(path: String, access: FolderAccess, openedAt: Time) {
        self.path = path
        self.access = access
        self.openedAt = openedAt
    }

    private enum CodingKeys: String, CodingKey {
        case path
        case access
        case openedAt = "opened_at"
    }
}

/// The folder of the Mac a question would open.
public struct DiskFolderAsked: Codable, Sendable, Equatable {
    /// Its whole path.
    public let path: String

    /// What was asked for.
    public let access: FolderAccess

    /// Makes the record from its fields.
    public init(path: String, access: FolderAccess) {
        self.path = path
        self.access = access
    }

    private enum CodingKeys: String, CodingKey {
        case path
        case access
    }
}

/// A piece of a document's text with its marks. A line end in the text is a new line in the same
/// part.
public struct DocumentRun: Codable, Sendable, Equatable {
    /// The words.
    public let text: String

    /// Whether they are bold.
    public let bold: Bool?

    /// Whether they are in italics.
    public let italic: Bool?

    /// Whether they are struck through.
    public let strike: Bool?

    /// Whether they are code.
    public let code: Bool?

    /// The web page or mail address they lead to. Any other address is left out.
    public let link: String?

    /// What they follow in a sheet of another tab: the id of a number above a table, or of a column
    /// with a total. The sheet then says what they are.
    public let number: String?

    /// Makes the record from its fields.
    public init(text: String, bold: Bool? = nil, italic: Bool? = nil, strike: Bool? = nil, code: Bool? = nil, link: String? = nil, number: String? = nil) {
        self.text = text
        self.bold = bold
        self.italic = italic
        self.strike = strike
        self.code = code
        self.link = link
        self.number = number
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case bold
        case italic
        case strike
        case code
        case link
        case number
    }
}

/// One thing typed into a document.
public struct DocumentTyped: Codable, Sendable, Equatable {
    /// What it is.
    public let kind: DocumentTypedKind

    /// The id of the part. For `add`, the part to go after, and first without one. Parts added
    /// after the same one stand in the order given.
    public let part: String?

    /// For `write` and `add`: all the words there are now.
    public let runs: [DocumentRun]?

    /// For `write` in a table: the cell's row. The names of the columns are row 0.
    public let row: Int?

    /// For `write` in a table: the cell's column, from 0.
    public let column: Int?

    /// For `add`: the id of the part it is the same kind as. A paragraph without one.
    public let like: String?

    /// For `tick`: whether the box has its tick.
    public let done: Bool?

    /// Makes the record from its fields.
    public init(kind: DocumentTypedKind, part: String? = nil, runs: [DocumentRun]? = nil, row: Int? = nil, column: Int? = nil, like: String? = nil, done: Bool? = nil) {
        self.kind = kind
        self.part = part
        self.runs = runs
        self.row = row
        self.column = column
        self.like = like
        self.done = done
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case part
        case runs
        case row
        case column
        case like
        case done
    }
}

/// A folder of chats.
public struct Folder: Codable, Sendable, Equatable {
    /// Its id.
    public let id: FolderId

    /// Its name.
    public let name: String

    /// How many sessions are filed in it.
    public let sessions: Int

    /// Makes the record from its fields.
    public init(id: FolderId, name: String, sessions: Int) {
        self.id = id
        self.name = name
        self.sessions = sessions
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case name
        case sessions
    }
}

/// What approved a move. It follows the code's `Approval`.
public struct WhoApproved: Codable, Sendable, Equatable {
    /// `you`, `rule` for a fixed rule of the rollout, or `wait` for the 48-hour wait.
    public let by: String

    /// The rule's name, when a rule approved it.
    public let rule: String?

    /// Makes the record from its fields.
    public init(by: String, rule: String? = nil) {
        self.by = by
        self.rule = rule
    }

    private enum CodingKeys: String, CodingKey {
        case by
        case rule
    }
}

/// One decision of the gate on one set of tasks, from the book of experiments.
public struct GateDecision: Codable, Sendable, Equatable {
    /// The experiment's row.
    public let experiment: String

    /// `dev` or `held_out`.
    public let set: String

    /// `keep`, `reject` or `inconclusive`.
    public let outcome: String

    /// The gate's reason: `better`, `worse`, `no_clear_difference`, `guard_failed`,
    /// `budget_reached`, `infra_over_limit` or `task_without_valid_trial`.
    public let why: String

    /// Tasks that got better.
    public let up: Int

    /// Tasks that got worse.
    public let down: Int

    /// Tasks that stayed the same.
    public let same: Int

    /// Makes the record from its fields.
    public init(experiment: String, set: String, outcome: String, why: String, up: Int, down: Int, same: Int) {
        self.experiment = experiment
        self.set = set
        self.outcome = outcome
        self.why = why
        self.up = up
        self.down = down
        self.same = same
    }

    private enum CodingKeys: String, CodingKey {
        case experiment
        case set
        case outcome
        case why
        case up
        case down
        case same
    }
}

/// What one stage of a rollout showed. It follows the code's `ReportBody`.
public struct StageReport: Codable, Sendable, Equatable {
    /// `shadow` or `share`.
    public let stage: String

    /// When it was written.
    public let at: Time

    /// Whether the stage stayed within the rollout's limits.
    public let withinLimits: Bool

    /// When it did not: `failed`, `denied`, `limit`, `cost`, `worse` or `too_few_runs`.
    public let why: String?

    /// The runs it rests on.
    public let runs: [RunId]

    /// The stage's counts, as the rollout rule names them.
    public let numbers: Json

    /// For a rehearsal stage: actions the candidate wanted and did not get.
    public let wanted: Int

    /// Makes the record from its fields.
    public init(stage: String, at: Time, withinLimits: Bool, why: String? = nil, runs: [RunId], numbers: Json, wanted: Int) {
        self.stage = stage
        self.at = at
        self.withinLimits = withinLimits
        self.why = why
        self.runs = runs
        self.numbers = numbers
        self.wanted = wanted
    }

    private enum CodingKeys: String, CodingKey {
        case stage
        case at
        case withinLimits = "within_limits"
        case why
        case runs
        case numbers
        case wanted
    }
}

/// One suggested change: a stored config that differs from its parent by one change. It follows the
/// code's `CandidateBody` and the rows of its rollout.
public struct Candidate: Codable, Sendable, Equatable {
    /// The candidate's config.
    public let id: ConfigId

    /// The config it changes.
    public let parent: ConfigId

    /// What kind of thing it changes.
    public let surface: Surface

    /// What it changes: a skill's name, a tool's name, a setting's key.
    public let target: String

    /// Where it stands.
    public let stage: CandidateStage

    /// Since when.
    public let stageSince: Time

    /// `you`, `model` or `agent`.
    public let proposedBy: String

    /// The model that wrote it.
    public let proposerModel: String?

    /// What writing it cost. Null with no price.
    public let proposerCost: Money?

    /// Why it was proposed.
    public let reason: MarkedText

    /// Whether it was made from runs that read outside text. The wait never puts such a one in use.
    public let readOutside: Bool

    /// Whether it is to be put in use without a trial.
    public let notMeasured: Bool

    /// The runs it was made from.
    public let cases: [RunId]

    /// The share of jobs it runs, in the share stage.
    public let sharePermille: Int?

    /// When the wait will put it in use, when a wait is running.
    public let promoteAfter: Time?

    /// False for a candidate the wait never acts on: one made from outside text, or one that
    /// changes a tool's description.
    public let canWait: Bool

    /// Changes whenever any of this does.
    public let candidateRev: Rev

    /// Makes the record from its fields.
    public init(id: ConfigId, parent: ConfigId, surface: Surface, target: String, stage: CandidateStage, stageSince: Time, proposedBy: String, proposerModel: String? = nil, proposerCost: Money? = nil, reason: MarkedText, readOutside: Bool, notMeasured: Bool, cases: [RunId], sharePermille: Int? = nil, promoteAfter: Time? = nil, canWait: Bool, candidateRev: Rev) {
        self.id = id
        self.parent = parent
        self.surface = surface
        self.target = target
        self.stage = stage
        self.stageSince = stageSince
        self.proposedBy = proposedBy
        self.proposerModel = proposerModel
        self.proposerCost = proposerCost
        self.reason = reason
        self.readOutside = readOutside
        self.notMeasured = notMeasured
        self.cases = cases
        self.sharePermille = sharePermille
        self.promoteAfter = promoteAfter
        self.canWait = canWait
        self.candidateRev = candidateRev
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case parent
        case surface
        case target
        case stage
        case stageSince = "stage_since"
        case proposedBy = "proposed_by"
        case proposerModel = "proposer_model"
        case proposerCost = "proposer_cost"
        case reason
        case readOutside = "read_outside"
        case notMeasured = "not_measured"
        case cases
        case sharePermille = "share_permille"
        case promoteAfter = "promote_after"
        case canWait = "can_wait"
        case candidateRev = "candidate_rev"
    }
}

/// One move of a candidate's stage, or of the config in use.
public struct Move: Codable, Sendable, Equatable {
    /// When.
    public let at: Time

    /// The stage moved to.
    public let stage: CandidateStage

    /// The candidate moved.
    public let candidate: ConfigId?

    /// What approved it.
    public let approved: WhoApproved

    /// For a withdrawal, why.
    public let why: String?

    /// For going back, the config gone back to.
    public let to: ConfigId?

    /// Makes the record from its fields.
    public init(at: Time, stage: CandidateStage, candidate: ConfigId? = nil, approved: WhoApproved, why: String? = nil, to: ConfigId? = nil) {
        self.at = at
        self.stage = stage
        self.candidate = candidate
        self.approved = approved
        self.why = why
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case at
        case stage
        case candidate
        case approved
        case why
        case to
    }
}

/// The loop's monthly limits and what is used of each.
public struct LoopLimits: Codable, Sendable, Equatable {
    /// The month's limit in dollars. The settings ship with 40.00.
    public let monthCost: Money

    /// Spent this month.
    public let monthSpent: Money

    /// Uses of the held-back tasks allowed a month. The settings ship with 4, and it holds for
    /// everyone, paid or not.
    public let heldOutUses: Int

    /// Used this month.
    public let heldOutUsed: Int

    /// Machine time for trials allowed a month. Null when not limited. New to build.
    public let machineHours: Int?

    /// Used this month.
    public let machineHoursUsed: Int?

    /// Run trials only while the Mac is on power and idle. New to build.
    public let onlyIdleOnPower: Bool

    /// Makes the record from its fields.
    public init(monthCost: Money, monthSpent: Money, heldOutUses: Int, heldOutUsed: Int, machineHours: Int? = nil, machineHoursUsed: Int? = nil, onlyIdleOnPower: Bool) {
        self.monthCost = monthCost
        self.monthSpent = monthSpent
        self.heldOutUses = heldOutUses
        self.heldOutUsed = heldOutUsed
        self.machineHours = machineHours
        self.machineHoursUsed = machineHoursUsed
        self.onlyIdleOnPower = onlyIdleOnPower
    }

    private enum CodingKeys: String, CodingKey {
        case monthCost = "month_cost"
        case monthSpent = "month_spent"
        case heldOutUses = "held_out_uses"
        case heldOutUsed = "held_out_used"
        case machineHours = "machine_hours"
        case machineHoursUsed = "machine_hours_used"
        case onlyIdleOnPower = "only_idle_on_power"
    }
}

/// The rollout's wait, as the code has it in `bench/rollout_rule.toml`.
public struct WaitRule: Codable, Sendable, Equatable {
    /// Whether the wait is on. Today it is always on. A switch, off by default, is new to build.
    public let on: Bool

    /// How many promotions in a row, counted since the owner's last override, withdrawal or going
    /// back, before the wait may act. The code has 10.
    public let afterPromotions: Int

    /// How long it waits for a no. The code has 48.
    public let hours: Int

    /// The owner's promotions in a row now.
    public let streak: Int

    /// Makes the record from its fields.
    public init(on: Bool, afterPromotions: Int, hours: Int, streak: Int) {
        self.on = on
        self.afterPromotions = afterPromotions
        self.hours = hours
        self.streak = streak
    }

    private enum CodingKeys: String, CodingKey {
        case on
        case afterPromotions = "after_promotions"
        case hours
        case streak
    }
}

/// One stored version of how Lamplighter behaves: its settings' behaviour tables, the instructions,
/// the skills and the tool descriptions. A stored config is never changed and never removed.
public struct StoredConfig: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ConfigId

    /// Whether it is the config in use.
    public let inUse: Bool

    /// Since when it was last put in use.
    public let since: Time?

    /// What put it in use.
    public let putInUseBy: WhoApproved?

    /// Whether it came from a candidate.
    public let candidate: Bool

    /// Whether it was put in use without a trial.
    public let notMeasured: Bool

    /// True for a withdrawn or reverted one, which is never put in use again.
    public let outOfUse: Bool

    /// Makes the record from its fields.
    public init(id: ConfigId, inUse: Bool, since: Time? = nil, putInUseBy: WhoApproved? = nil, candidate: Bool, notMeasured: Bool, outOfUse: Bool) {
        self.id = id
        self.inUse = inUse
        self.since = since
        self.putInUseBy = putInUseBy
        self.candidate = candidate
        self.notMeasured = notMeasured
        self.outOfUse = outOfUse
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case inUse = "in_use"
        case since
        case putInUseBy = "put_in_use_by"
        case candidate
        case notMeasured = "not_measured"
        case outOfUse = "out_of_use"
    }
}

/// One part of a config that differs between two versions.
public struct ConfigPart: Codable, Sendable, Equatable {
    /// What kind of thing it is.
    public let surface: Surface

    /// Which: a skill's name, a setting's key.
    public let target: String

    /// Its text in the first version. Null when it is new.
    public let before: MarkedText?

    /// Its text in the second. Null when it is gone.
    public let after: MarkedText?

    /// True when the second version allows something the first did not.
    public let loosens: Bool

    /// Makes the record from its fields.
    public init(surface: Surface, target: String, before: MarkedText? = nil, after: MarkedText? = nil, loosens: Bool) {
        self.surface = surface
        self.target = target
        self.before = before
        self.after = after
        self.loosens = loosens
    }

    private enum CodingKeys: String, CodingKey {
        case surface
        case target
        case before
        case after
        case loosens
    }
}

/// One experiment from the book: its plan and its decision.
public struct Experiment: Codable, Sendable, Equatable {
    /// The experiment's id.
    public let id: String

    /// When it was planned.
    public let plannedAt: Time

    /// What it compares.
    public let what: MarkedText

    /// The set of tasks: `dev` or `held_out`.
    public let set: String

    /// The gate's outcome, once decided.
    public let outcome: String?

    /// The gate's reason.
    public let why: String?

    /// Tasks that got better.
    public let up: Int?

    /// Tasks that got worse.
    public let down: Int?

    /// Tasks that stayed the same.
    public let same: Int?

    /// What it cost.
    public let cost: Money?

    /// Makes the record from its fields.
    public init(id: String, plannedAt: Time, what: MarkedText, set: String, outcome: String? = nil, why: String? = nil, up: Int? = nil, down: Int? = nil, same: Int? = nil, cost: Money? = nil) {
        self.id = id
        self.plannedAt = plannedAt
        self.what = what
        self.set = set
        self.outcome = outcome
        self.why = why
        self.up = up
        self.down = down
        self.same = same
        self.cost = cost
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case plannedAt = "planned_at"
        case what
        case set
        case outcome
        case why
        case up
        case down
        case same
        case cost
    }
}

/// One task whose result differs between the two sides of an experiment.
public struct ChangedTask: Codable, Sendable, Equatable {
    /// The task.
    public let task: String

    /// Its result on the first side.
    public let before: String

    /// Its result on the second.
    public let after: String

    /// Makes the record from its fields.
    public init(task: String, before: String, after: String) {
        self.task = task
        self.before = before
        self.after = after
    }

    private enum CodingKeys: String, CodingKey {
        case task
        case before
        case after
    }
}

/// The job a session runs.
public struct JobName: Codable, Sendable, Equatable {
    /// The job.
    public let job: JobId

    /// Whether it is kept on this Mac: only a model on this Mac has worked on it, and no other
    /// model is given it without the owner's yes.
    public let keptHere: Bool

    /// Whether this is a rehearsal, which does nothing in the world.
    public let rehearsal: Bool

    /// Makes the record from its fields.
    public init(job: JobId, keptHere: Bool, rehearsal: Bool) {
        self.job = job
        self.keptHere = keptHere
        self.rehearsal = rehearsal
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case keptHere = "kept_here"
        case rehearsal
    }
}

/// What a job's own run said of how the job went.
public struct JobEnding: Codable, Sendable, Equatable {
    /// How it went.
    public let ending: JobEndingKind

    /// What it did, or what was missing, in one line of at most 120 characters. The model wrote it,
    /// so its source is `model`.
    public let headline: MarkedText

    /// What only the owner can do now, in the model's words, at most 120 characters. Null when the
    /// run brought only news.
    public let userMust: MarkedText?

    /// What goes wrong if they don't, in the model's words, at most 120 characters. Null when
    /// `user_must` is.
    public let otherwise: MarkedText?

    /// The words that end the job, when the run said that they hold now.
    public let over: String?

    /// Makes the record from its fields.
    public init(ending: JobEndingKind, headline: MarkedText, userMust: MarkedText? = nil, otherwise: MarkedText? = nil, over: String? = nil) {
        self.ending = ending
        self.headline = headline
        self.userMust = userMust
        self.otherwise = otherwise
        self.over = over
    }

    private enum CodingKeys: String, CodingKey {
        case ending
        case headline
        case userMust = "user_must"
        case otherwise
        case over
    }
}

/// One time a job is due.
public struct DueTime: Codable, Sendable, Equatable {
    /// The job.
    public let job: JobName

    /// When.
    public let at: Time

    /// True when the owner chose to skip this one.
    public let skipped: Bool

    /// Makes the record from its fields.
    public init(job: JobName, at: Time, skipped: Bool) {
        self.job = job
        self.at = at
        self.skipped = skipped
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case at
        case skipped
    }
}

/// A job's own limits on one run. One left out is the owner's own limit for any run, when they have
/// set it.
public struct JobLimits: Codable, Sendable, Equatable {
    /// Model calls a run may make.
    public let steps: Int?

    /// How long a run may take.
    public let seconds: Int?

    /// What a run may spend.
    public let cost: Money?

    /// Makes the record from its fields.
    public init(steps: Int? = nil, seconds: Int? = nil, cost: Money? = nil) {
        self.steps = steps
        self.seconds = seconds
        self.cost = cost
    }

    private enum CodingKeys: String, CodingKey {
        case steps
        case seconds
        case cost
    }
}

/// What a run used.
public struct RunUse: Codable, Sendable, Equatable {
    /// Model calls.
    public let steps: Int

    /// Time.
    public let seconds: Int

    /// Money.
    public let cost: Money

    /// Makes the record from its fields.
    public init(steps: Int, seconds: Int, cost: Money) {
        self.steps = steps
        self.seconds = seconds
        self.cost = cost
    }

    private enum CodingKeys: String, CodingKey {
        case steps
        case seconds
        case cost
    }
}

/// A cheap look a job takes before it starts a run. When nothing is new, the occurrence is skipped
/// with the reason `nothing_new`.
public struct FirstLook: Codable, Sendable, Equatable {
    /// The script it runs, whole.
    public let script: MarkedText?

    /// The addresses it checks for a change.
    public let addresses: [String]

    /// Makes the record from its fields.
    public init(script: MarkedText? = nil, addresses: [String]) {
        self.script = script
        self.addresses = addresses
    }

    private enum CodingKeys: String, CodingKey {
        case script
        case addresses
    }
}

/// One thing a job was told.
public struct ToldLine: Codable, Sendable, Equatable {
    /// The words.
    public let text: MarkedText

    /// The chat they came from. Null for words typed in the form.
    public let chat: SessionId?

    /// The place of the message in that chat's log.
    public let message: Int?

    /// Makes the record from its fields.
    public init(text: MarkedText, chat: SessionId? = nil, message: Int? = nil) {
        self.text = text
        self.chat = chat
        self.message = message
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case chat
        case message
    }
}

/// A job starts at times of the day.
public struct AtTimesStart: Codable, Sendable, Equatable {
    /// Local times, as 07:30.
    public let times: [String]

    /// The days, all seven for every day.
    public let days: [Weekday]

    /// Makes the record from its fields.
    public init(times: [String], days: [Weekday]) {
        self.times = times
        self.days = days
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case times
        case days
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.times = try container.decode([String].self, forKey: .times)
        self.days = try container.decode([Weekday].self, forKey: .days)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("times", forKey: .kind)
        try container.encode(times, forKey: .times)
        try container.encode(days, forKey: .days)
    }
}

/// A job starts every so many minutes.
public struct EveryStart: Codable, Sendable, Equatable {
    /// How many.
    public let minutes: Int

    /// Makes the record from its fields.
    public init(minutes: Int) {
        self.minutes = minutes
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case minutes
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.minutes = try container.decode(Int.self, forKey: .minutes)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("every", forKey: .kind)
        try container.encode(minutes, forKey: .minutes)
    }
}

/// A job starts once.
public struct OnceStart: Codable, Sendable, Equatable {
    /// The local time, as 2027-01-04 09:00.
    public let at: String

    /// Makes the record from its fields.
    public init(at: String) {
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case at
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.at = try container.decode(String.self, forKey: .at)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("once", forKey: .kind)
        try container.encode(at, forKey: .at)
    }
}

/// A job starts when new email comes into one account. The service looks every five minutes.
public struct EmailStart: Codable, Sendable, Equatable {
    /// The account's id, as gmail2, which is its connector's name.
    public let account: String

    /// The addresses and domains whose email counts, none for anyone's. Whoever sends an email
    /// writes its sender, so this is no proof of who sent it.
    public let senders: [String]

    /// Makes the record from its fields.
    public init(account: String, senders: [String]) {
        self.account = account
        self.senders = senders
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case account
        case senders
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.account = try container.decode(String.self, forKey: .account)
        self.senders = try container.decode([String].self, forKey: .senders)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("email", forKey: .kind)
        try container.encode(account, forKey: .account)
        try container.encode(senders, forKey: .senders)
    }
}

/// When a job is over. It has a day, words, or both.
public struct JobUntil: Codable, Sendable, Equatable {
    /// The last local day, as 2027-01-04.
    public let date: String?

    /// Words that say when, which a run of the job reads.
    public let words: String?

    /// Makes the record from its fields.
    public init(date: String? = nil, words: String? = nil) {
        self.date = date
        self.words = words
    }

    private enum CodingKeys: String, CodingKey {
        case date
        case words
    }
}

/// One place a job may send to by itself, as the owner agreed to.
public struct JobSend: Codable, Sendable, Equatable {
    /// The full name of the tool it sends with, which holds the account.
    public let tool: String

    /// The place, as its service names it.
    public let to: String

    /// What the place is called there.
    public let name: String

    /// How many times one run may.
    public let most: Int

    /// Makes the record from its fields.
    public init(tool: String, to: String, name: String, most: Int) {
        self.tool = tool
        self.to = to
        self.name = name
        self.most = most
    }

    private enum CodingKeys: String, CodingKey {
        case tool
        case to
        case name
        case most
    }
}

/// One thing that comes next in a job.
public struct JobNextStep: Codable, Sendable, Equatable {
    /// What.
    public let text: MarkedText

    /// Its local day, when it has one.
    public let date: String?

    /// Makes the record from its fields.
    public init(text: MarkedText, date: String? = nil) {
        self.text = text
        self.date = date
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case date
    }
}

/// Where a job stands, as one of its runs wrote it.
public struct JobStanding: Codable, Sendable, Equatable {
    /// It in a few words.
    public let headline: MarkedText

    /// A line under it.
    public let line: MarkedText?

    /// What comes next, soonest first.
    public let next: [JobNextStep]

    /// When the run that wrote it was due.
    public let dueAt: Time

    /// The session of that run.
    public let session: SessionId

    /// Whether that run was kept on this Mac.
    public let keptHere: Bool

    /// Makes the record from its fields.
    public init(headline: MarkedText, line: MarkedText? = nil, next: [JobNextStep], dueAt: Time, session: SessionId, keptHere: Bool) {
        self.headline = headline
        self.line = line
        self.next = next
        self.dueAt = dueAt
        self.session = session
        self.keptHere = keptHere
    }

    private enum CodingKeys: String, CodingKey {
        case headline
        case line
        case next
        case dueAt = "due_at"
        case session
        case keptHere = "kept_here"
    }
}

/// What the owner calls a part of a job's page.
public struct JobPartName: Codable, Sendable, Equatable {
    /// The part. Only `done_lately` and `coming_up` can have a name of the owner's.
    public let part: JobPart

    /// Its name, on one line.
    public let name: String

    /// Makes the record from its fields.
    public init(part: JobPart, name: String) {
        self.part = part
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case part
        case name
    }
}

/// Where each part of a job's page stands. Every part is in one place. Nothing here changes what
/// the job does.
public struct JobLayout: Codable, Sendable, Equatable {
    /// Over the whole width, from the top down.
    public let top: [JobPart]

    /// The wider column, from the top down.
    public let left: [JobPart]

    /// The narrower column, from the top down.
    public let right: [JobPart]

    /// Taken off the page. `headline` and `needs_you` never are.
    public let off: [JobPart]

    /// The parts the owner renamed.
    public let names: [JobPartName]

    /// Makes the record from its fields.
    public init(top: [JobPart], left: [JobPart], right: [JobPart], off: [JobPart], names: [JobPartName]) {
        self.top = top
        self.left = left
        self.right = right
        self.off = off
        self.names = names
    }

    private enum CodingKeys: String, CodingKey {
        case top
        case left
        case right
        case off
        case names
    }
}

/// A few words of the sentence a check is shown as.
public struct WatchPiece: Codable, Sendable, Equatable {
    /// The words.
    public let text: MarkedText

    /// The part of the check they show. Null for the words between.
    public let field: WatchField?

    /// The real address behind the name of a sender or a page.
    public let address: String?

    /// Makes the record from its fields.
    public init(text: MarkedText, field: WatchField? = nil, address: String? = nil) {
        self.text = text
        self.field = field
        self.address = address
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case field
        case address
    }
}

/// A line under a check's sentence.
public struct WatchRow: Codable, Sendable, Equatable {
    /// What it is about.
    public let label: WatchPiece

    /// What holds for it.
    public let value: WatchPiece

    /// Makes the record from its fields.
    public init(label: WatchPiece, value: WatchPiece) {
        self.label = label
        self.value = value
    }

    private enum CodingKeys: String, CodingKey {
        case label
        case value
    }
}

/// A check in words, as the card that sets it up shows it. The service writes them from what its
/// looks will do.
public struct WatchWords: Codable, Sendable, Equatable {
    /// The sentence, in pieces that follow each other with nothing between.
    public let sentence: [WatchPiece]

    /// The lines under it.
    public let rows: [WatchRow]

    /// How often it would have told the owner last month, when the chat looked that up.
    public let lastMonth: Int?

    /// Makes the record from its fields.
    public init(sentence: [WatchPiece], rows: [WatchRow], lastMonth: Int? = nil) {
        self.sentence = sentence
        self.rows = rows
        self.lastMonth = lastMonth
    }

    private enum CodingKeys: String, CodingKey {
        case sentence
        case rows
        case lastMonth = "last_month"
    }
}

/// One thing a check found, once the time to tell it has come. It may not stand in the chat yet,
/// while the chat is busy.
public struct WatchFinding: Codable, Sendable, Equatable {
    /// Its id.
    public let id: String

    /// It in a few words.
    public let headline: MarkedText

    /// It in a sentence or two.
    public let words: MarkedText

    /// Whether it holds something only the owner can do or answer.
    public let needsOwner: Bool

    /// When the time to tell it came.
    public let dueAt: Time

    /// Makes the record from its fields.
    public init(id: String, headline: MarkedText, words: MarkedText, needsOwner: Bool, dueAt: Time) {
        self.id = id
        self.headline = headline
        self.words = words
        self.needsOwner = needsOwner
        self.dueAt = dueAt
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case headline
        case words
        case needsOwner = "needs_owner"
        case dueAt = "due_at"
    }
}

/// What makes a job a check: it reads and tells the owner in the chat it was set up in, and has no
/// page of its own.
public struct JobWatch: Codable, Sendable, Equatable {
    /// What it looks at.
    public let kind: WatchKind

    /// The last few things it found, the newest first.
    public let found: [WatchFinding]

    /// The words that end it, when its newest look said that they hold now. The owner ends it or
    /// keeps it going, with `job.end` or `job.keep_on`.
    public let over: String?

    /// Makes the record from its fields.
    public init(kind: WatchKind, found: [WatchFinding], over: String? = nil) {
        self.kind = kind
        self.found = found
        self.over = over
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case found
        case over
    }
}

/// One job in force, with every default filled in. It follows the code's `ScheduledJob`.
public struct Job: Codable, Sendable, Equatable {
    /// Its id. A job's id is never used again.
    public let id: JobId

    /// The hash of this exact job. A change passes it back.
    public let jobHash: Hash

    /// What the owner calls it.
    public let name: String?

    /// Its instructions, as the owner confirmed them.
    public let brief: MarkedText

    /// What it was told, a line for each time. `brief` is all of them, one under the other.
    public let told: [ToldLine]?

    /// What starts it. Any of them does.
    public let starts: [JobStart]?

    /// Times of day, as 07:30, for a job whose one start is at times of the day.
    public let times: [String]?

    /// The days of `times`. Null means every day.
    public let days: [Weekday]?

    /// For a job whose one start is every so many minutes: how many.
    public let everyMinutes: Int?

    /// For a job whose one start is once: the local time.
    public let once: String?

    /// The zone its times and dates are in.
    public let zone: String

    /// Where its result goes.
    public let replyPlace: Place

    /// Whether it is kept on this Mac: only a model on this Mac has worked on it, and no other
    /// model is given it without the owner's yes.
    public let keptHere: Bool

    /// Whether each run starts as having read outside text, because the job was set up after its
    /// chat had.
    public let readOutside: Bool

    /// How late an occurrence may still run.
    public let catchUpHours: Int

    /// How long a run waits on a question.
    public let waitHours: Int

    /// Its own limits.
    public let limits: JobLimits

    /// False while it is paused, and once it has ended.
    public let enabled: Bool

    /// The local day it goes on again, as 2027-01-04, for a pause with a date.
    public let pausedUntil: String?

    /// When it is over, when the owner said so.
    public let until: JobUntil?

    /// When the owner ended it. A job also ends once the day of `until` is over.
    public let endedAt: Time?

    /// The model of the settings it runs on. Null for the main one.
    public let model: String?

    /// Where it stands, as its newest run wrote it.
    public let standing: JobStanding?

    /// The id of its check.
    public let check: String

    /// Its first look, when it has one.
    public let firstLook: FirstLook?

    /// The connector tools it may use.
    public let connectorTools: [String]

    /// The places it may send to with nobody looking first. Any other change asks.
    public let sends: [JobSend]?

    /// The repository it works on, for a coding job.
    public let repo: String?

    /// The branch it starts from.
    public let base: String?

    /// Its permission mode. New to build.
    public let mode: PermissionMode

    /// When it tells the owner. New to build.
    public let telling: Telling

    /// The skill its runs work by. Without it in use, the job does not run.
    public let skill: SkillName?

    /// The chat that set it up. It may be deleted since. Absent for a job set up on the form.
    public let fromChat: SessionId?

    /// The page or sheet its runs keep up to date, which is its own page. The owner may have
    /// deleted it since.
    public let keeps: ArtifactId?

    /// How the owner laid out its page. Null while it is as the app lays it out.
    public let layout: JobLayout?

    /// When it is next due. New email comes at no known time, so a job that only email starts has
    /// none, and so has one that is paused or over.
    public let nextDue: Time?

    /// What it watches, for a check. Null for every other job.
    public let watch: JobWatch?

    /// Makes the record from its fields.
    public init(id: JobId, jobHash: Hash, name: String? = nil, brief: MarkedText, told: [ToldLine]? = nil, starts: [JobStart]? = nil, times: [String]? = nil, days: [Weekday]? = nil, everyMinutes: Int? = nil, once: String? = nil, zone: String, replyPlace: Place, keptHere: Bool, readOutside: Bool, catchUpHours: Int, waitHours: Int, limits: JobLimits, enabled: Bool, pausedUntil: String? = nil, until: JobUntil? = nil, endedAt: Time? = nil, model: String? = nil, standing: JobStanding? = nil, check: String, firstLook: FirstLook? = nil, connectorTools: [String], sends: [JobSend]? = nil, repo: String? = nil, base: String? = nil, mode: PermissionMode, telling: Telling, skill: SkillName? = nil, fromChat: SessionId? = nil, keeps: ArtifactId? = nil, layout: JobLayout? = nil, nextDue: Time? = nil, watch: JobWatch? = nil) {
        self.id = id
        self.jobHash = jobHash
        self.name = name
        self.brief = brief
        self.told = told
        self.starts = starts
        self.times = times
        self.days = days
        self.everyMinutes = everyMinutes
        self.once = once
        self.zone = zone
        self.replyPlace = replyPlace
        self.keptHere = keptHere
        self.readOutside = readOutside
        self.catchUpHours = catchUpHours
        self.waitHours = waitHours
        self.limits = limits
        self.enabled = enabled
        self.pausedUntil = pausedUntil
        self.until = until
        self.endedAt = endedAt
        self.model = model
        self.standing = standing
        self.check = check
        self.firstLook = firstLook
        self.connectorTools = connectorTools
        self.sends = sends
        self.repo = repo
        self.base = base
        self.mode = mode
        self.telling = telling
        self.skill = skill
        self.fromChat = fromChat
        self.keeps = keeps
        self.layout = layout
        self.nextDue = nextDue
        self.watch = watch
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case jobHash = "job_hash"
        case name
        case brief
        case told
        case starts
        case times
        case days
        case everyMinutes = "every_minutes"
        case once
        case zone
        case replyPlace = "reply_place"
        case keptHere = "kept_here"
        case readOutside = "read_outside"
        case catchUpHours = "catch_up_hours"
        case waitHours = "wait_hours"
        case limits
        case enabled
        case pausedUntil = "paused_until"
        case until
        case endedAt = "ended_at"
        case model
        case standing
        case check
        case firstLook = "first_look"
        case connectorTools = "connector_tools"
        case sends
        case repo
        case base
        case mode
        case telling
        case skill
        case fromChat = "from_chat"
        case keeps
        case layout
        case nextDue = "next_due"
        case watch
    }
}

/// One time a job was due, and how it went. It follows the code's `OccurrenceRow`.
public struct Occurrence: Codable, Sendable, Equatable {
    /// Its key.
    public let key: OccurrenceKey

    /// The job.
    public let job: JobName

    /// When it was due.
    public let dueAt: Time

    /// How it stands.
    public let state: OccurrenceState

    /// Why it was skipped or refused, or waits for a new sign-in. Known values: `collapsed`,
    /// `overlap`, `too_late`, `nothing_new`, `check_missing`, `skill_missing`, `repo_missing`,
    /// `model_missing`, `no_config`, `local_model_down`, `connector_missing`,
    /// `connector_held_back`, `sign_in_needed`, `called_off` for one the owner paused, ended or
    /// removed while it waited, and `you` for one the owner skipped. One that waits for a sign-in
    /// has `sign_in_needed:` and the account's name.
    public let reason: String?

    /// True when it ran as a catch-up after its time.
    public let late: Bool

    /// Its session, when it ran.
    public let session: SessionId?

    /// The last run its job started, when it ran. A run your reply started in its session is not
    /// one.
    public let run: RunId?

    /// How many runs it took: 1, or more after repairs.
    public let tries: Int

    /// When the service took it up.
    public let claimedAt: Time

    /// When it ended.
    public let endedAt: Time?

    /// Makes the record from its fields.
    public init(key: OccurrenceKey, job: JobName, dueAt: Time, state: OccurrenceState, reason: String? = nil, late: Bool, session: SessionId? = nil, run: RunId? = nil, tries: Int, claimedAt: Time, endedAt: Time? = nil) {
        self.key = key
        self.job = job
        self.dueAt = dueAt
        self.state = state
        self.reason = reason
        self.late = late
        self.session = session
        self.run = run
        self.tries = tries
        self.claimedAt = claimedAt
        self.endedAt = endedAt
    }

    private enum CodingKeys: String, CodingKey {
        case key
        case job
        case dueAt = "due_at"
        case state
        case reason
        case late
        case session
        case run
        case tries
        case claimedAt = "claimed_at"
        case endedAt = "ended_at"
    }
}

/// What turning a paused job back on would do, so that the owner's yes is a yes to all of it. The
/// challenge of `job.resume` says the same in words. New to build.
public struct ResumeFacts: Codable, Sendable, Equatable {
    /// When it was paused or ended. Null for a job that ended on its last day.
    public let pausedSince: Time?

    /// The missed time that would run straight away, because it is still inside the job's catch-up
    /// time. Null when nothing would.
    public let runsAtOnce: Time?

    /// What changed around the job since it last ran, each in the harness's words: its check, a
    /// connector's tools, the version in use, the rules. Empty when nothing did. The last run is
    /// the measure, not the pause, because each run saves the hashes it ran under.
    public let changed: [MarkedText]

    /// True when the job has no run yet, so there is nothing to compare with.
    public let neverRan: Bool

    /// Makes the record from its fields.
    public init(pausedSince: Time? = nil, runsAtOnce: Time? = nil, changed: [MarkedText], neverRan: Bool) {
        self.pausedSince = pausedSince
        self.runsAtOnce = runsAtOnce
        self.changed = changed
        self.neverRan = neverRan
    }

    private enum CodingKeys: String, CodingKey {
        case pausedSince = "paused_since"
        case runsAtOnce = "runs_at_once"
        case changed
        case neverRan = "never_ran"
    }
}

/// The last change of how a job is set up. A pause and an end are none: they have their own ways
/// back.
public struct JobLastChange: Codable, Sendable, Equatable {
    /// When it was made.
    public let at: Time

    /// What it changed, by the job's own names for it: `starts`, `told`, `name`, `model`, `skill`,
    /// `connector_tools`, `sends`, `check` and so on.
    public let changed: [String]

    /// The run of the chat that asked for it, when one did.
    public let run: RunId?

    /// Makes the record from its fields.
    public init(at: Time, changed: [String], run: RunId? = nil) {
        self.at = at
        self.changed = changed
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case at
        case changed
        case run
    }
}

/// What the owner fills in for a new job or a change to one. The fields are the brief's.
public struct JobForm: Codable, Sendable, Equatable {
    /// The job to change. Left out for a new job.
    public let id: JobId?

    /// What the owner calls it. A new job needs one, and its id is made from it. Left out, a change
    /// keeps the job's.
    public let name: String?

    /// What to do.
    public let brief: String

    /// Times of day.
    public let times: [String]?

    /// Days of the week.
    public let days: [Weekday]?

    /// Or: every this many minutes.
    public let everyMinutes: Int?

    /// Or: once, at this local time.
    public let once: String?

    /// Where the result goes.
    public let replyPlace: Place

    /// How late an occurrence may still run.
    public let catchUpHours: Int?

    /// How long a run waits on a question.
    public let waitHours: Int?

    /// Its own limits.
    public let limits: JobLimits?

    /// Its permission mode.
    public let mode: PermissionMode

    /// When it tells the owner.
    public let telling: Telling?

    /// The skill its runs work by. An empty text for none. Left out, a change keeps the job's.
    public let skill: String?

    /// When it is over. One with no day and no words for never. Left out, a change keeps the job's.
    public let until: JobUntil?

    /// The model of the settings it runs on. An empty text for the main one. Left out, a change
    /// keeps the job's.
    public let model: String?

    /// The connector tools it may use.
    public let connectorTools: [String]?

    /// The repository, for a coding job.
    public let repo: String?

    /// The branch it starts from.
    public let base: String?

    /// Addresses to check for a change before a run.
    public let firstLookAddresses: [String]?

    /// True drafts a check for its runs. False leaves the job with none of its own. Left out, a
    /// change that leaves the job's words alone keeps its check, and any other job has none.
    public let draftCheck: Bool?

    /// The owner's yes to send what the job has read and written so far to a model that isn't on
    /// this Mac. Left out, a change that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(id: JobId? = nil, name: String? = nil, brief: String, times: [String]? = nil, days: [Weekday]? = nil, everyMinutes: Int? = nil, once: String? = nil, replyPlace: Place, catchUpHours: Int? = nil, waitHours: Int? = nil, limits: JobLimits? = nil, mode: PermissionMode, telling: Telling? = nil, skill: String? = nil, until: JobUntil? = nil, model: String? = nil, connectorTools: [String]? = nil, repo: String? = nil, base: String? = nil, firstLookAddresses: [String]? = nil, draftCheck: Bool? = nil, sendOut: Bool? = nil) {
        self.id = id
        self.name = name
        self.brief = brief
        self.times = times
        self.days = days
        self.everyMinutes = everyMinutes
        self.once = once
        self.replyPlace = replyPlace
        self.catchUpHours = catchUpHours
        self.waitHours = waitHours
        self.limits = limits
        self.mode = mode
        self.telling = telling
        self.skill = skill
        self.until = until
        self.model = model
        self.connectorTools = connectorTools
        self.repo = repo
        self.base = base
        self.firstLookAddresses = firstLookAddresses
        self.draftCheck = draftCheck
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case name
        case brief
        case times
        case days
        case everyMinutes = "every_minutes"
        case once
        case replyPlace = "reply_place"
        case catchUpHours = "catch_up_hours"
        case waitHours = "wait_hours"
        case limits
        case mode
        case telling
        case skill
        case until
        case model
        case connectorTools = "connector_tools"
        case repo
        case base
        case firstLookAddresses = "first_look_addresses"
        case draftCheck = "draft_check"
        case sendOut = "send_out"
    }
}

/// One planted answer a check was tried on.
public struct PlantedCase: Codable, Sendable, Equatable {
    /// What was planted.
    public let name: String

    /// True for a planted wrong answer, false for a right one.
    public let wrong: Bool

    /// For a wrong answer: whether the check failed it. For a right one: whether the check passed
    /// it.
    public let caught: Bool

    /// Makes the record from its fields.
    public init(name: String, wrong: Bool, caught: Bool) {
        self.name = name
        self.wrong = wrong
        self.caught = caught
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case wrong
        case caught
    }
}

/// A job that is drafted and not in force. The service keeps it, so the owner can leave and come
/// back.
public struct JobDraft: Codable, Sendable, Equatable {
    /// The draft's id.
    public let draft: String

    /// The hash of this exact draft. The save passes it back.
    public let draftHash: Hash

    /// The job as it would be.
    public let job: Job

    /// For a change, the hash of the job in force that it replaces.
    public let replaces: Hash?

    /// For a change, the names of the fields that differ.
    public let changed: [String]

    /// For a change, the job as it is now. Null for a new job.
    public let before: Job?

    /// For a question of a chat, the title of the page or sheet the job would keep up to date from
    /// then on. Null when that stays as it is, and for a draft made on the form.
    public let page: String?

    /// The drafted check, whole. Null until it is drafted, and for a change that keeps the job's
    /// check.
    public let checkText: MarkedText?

    /// The drafted first-look script, whole.
    public let firstLookScript: MarkedText?

    /// The planted cases the check was tried on.
    public let planted: [PlantedCase]

    /// What the check counts as after the try.
    public let strength: CheckStrength?

    /// The chat it was proposed in, when it came from one.
    public let fromChat: SessionId?

    /// True when saving it sends words that are kept on this Mac to another model.
    public let sendsOut: Bool?

    /// What saving it will take: the stronger confirmation when it lets the job do more by itself,
    /// such as send to one more place, else a press.
    public let level: ConfirmLevel

    /// When it was drafted.
    public let madeAt: Time

    /// The check in words, for a job that is one.
    public let watch: WatchWords?

    /// Makes the record from its fields.
    public init(draft: String, draftHash: Hash, job: Job, replaces: Hash? = nil, changed: [String], before: Job? = nil, page: String? = nil, checkText: MarkedText? = nil, firstLookScript: MarkedText? = nil, planted: [PlantedCase], strength: CheckStrength? = nil, fromChat: SessionId? = nil, sendsOut: Bool? = nil, level: ConfirmLevel, madeAt: Time, watch: WatchWords? = nil) {
        self.draft = draft
        self.draftHash = draftHash
        self.job = job
        self.replaces = replaces
        self.changed = changed
        self.before = before
        self.page = page
        self.checkText = checkText
        self.firstLookScript = firstLookScript
        self.planted = planted
        self.strength = strength
        self.fromChat = fromChat
        self.sendsOut = sendsOut
        self.level = level
        self.madeAt = madeAt
        self.watch = watch
    }

    private enum CodingKeys: String, CodingKey {
        case draft
        case draftHash = "draft_hash"
        case job
        case replaces
        case changed
        case before
        case page
        case checkText = "check_text"
        case firstLookScript = "first_look_script"
        case planted
        case strength
        case fromChat = "from_chat"
        case sendsOut = "sends_out"
        case level
        case madeAt = "made_at"
        case watch
    }
}

/// A check: a script that looks at a run and says pass, fail or unknown.
public struct Check: Codable, Sendable, Equatable {
    /// Its id.
    public let id: String

    /// The hash of its text.
    public let checkHash: Hash

    /// The check, whole.
    public let text: MarkedText

    /// What a pass is worth. `verifies` only when it caught every planted wrong answer and passed
    /// every right one.
    public let strength: CheckStrength

    /// Whether it has been tried.
    public let measured: CheckMeasured

    /// The planted cases of its last try.
    public let planted: [PlantedCase]

    /// The jobs that use it.
    public let jobs: [JobId]

    /// Makes the record from its fields.
    public init(id: String, checkHash: Hash, text: MarkedText, strength: CheckStrength, measured: CheckMeasured, planted: [PlantedCase], jobs: [JobId]) {
        self.id = id
        self.checkHash = checkHash
        self.text = text
        self.strength = strength
        self.measured = measured
        self.planted = planted
        self.jobs = jobs
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case checkHash = "check_hash"
        case text
        case strength
        case measured
        case planted
        case jobs
    }
}

/// One run of the week's sample, as the audit shows it.
public struct AuditRun: Codable, Sendable, Equatable {
    /// The run, with its verdict and evidence.
    public let run: Run

    /// What started it.
    public let firstMessage: MarkedText?

    /// The reply as delivered.
    public let reply: MarkedText

    /// The owner's label, once given: `right` or `wrong`.
    public let label: String?

    /// Makes the record from its fields.
    public init(run: Run, firstMessage: MarkedText? = nil, reply: MarkedText, label: String? = nil) {
        self.run = run
        self.firstMessage = firstMessage
        self.reply = reply
        self.label = label
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case firstMessage = "first_message"
        case reply
        case label
    }
}

/// How often one check's passes were right, from the owner's labels of the week's sample. A label
/// given outside the sample is never counted here: the sample is what makes the rate fair.
public struct AuditRate: Codable, Sendable, Equatable {
    /// The check.
    public let check: String

    /// Passes labelled.
    public let labelled: Int

    /// Of those, how many the owner called wrong.
    public let wrong: Int

    /// The low end of the range the true rate of wrong passes lies in, in parts per million.
    public let lowPpm: Int

    /// The high end.
    public let highPpm: Int

    /// Makes the record from its fields.
    public init(check: String, labelled: Int, wrong: Int, lowPpm: Int, highPpm: Int) {
        self.check = check
        self.labelled = labelled
        self.wrong = wrong
        self.lowPpm = lowPpm
        self.highPpm = highPpm
    }

    private enum CodingKeys: String, CodingKey {
        case check
        case labelled
        case wrong
        case lowPpm = "low_ppm"
        case highPpm = "high_ppm"
    }
}

/// How often passes that carried one second-look reason were wrong, from the owner's labels of the
/// week's sample. It is how a reason earns its place: one whose passes are wrong no more often than
/// unmarked ones is noise and is taken out. New to build.
public struct SecondLookRate: Codable, Sendable, Equatable {
    /// The reason. Null for the row of passes that carried no mark.
    public let reason: SecondLookReason?

    /// Sampled passes labelled.
    public let labelled: Int

    /// Of those, how many the owner called wrong.
    public let wrong: Int

    /// The low end of the range the true rate lies in, in parts per million.
    public let lowPpm: Int

    /// The high end.
    public let highPpm: Int

    /// Makes the record from its fields.
    public init(reason: SecondLookReason? = nil, labelled: Int, wrong: Int, lowPpm: Int, highPpm: Int) {
        self.reason = reason
        self.labelled = labelled
        self.wrong = wrong
        self.lowPpm = lowPpm
        self.highPpm = highPpm
    }

    private enum CodingKeys: String, CodingKey {
        case reason
        case labelled
        case wrong
        case lowPpm = "low_ppm"
        case highPpm = "high_ppm"
    }
}

/// What a rehearsal of a job showed. Nothing in it happened in the world.
public struct Rehearsal: Codable, Sendable, Equatable {
    /// The rehearsal's own session, to read step by step.
    public let session: SessionId

    /// The rehearsal run.
    public let run: Run

    /// What the model replied, which a real run would send you. Null when the run ended with no
    /// reply of its own: the run's `detail` then says why.
    public let reply: MarkedText?

    /// Changes, and calls that would have asked first, each refused.
    public let refused: Int

    /// True when it needed the web or an account while all work is kept on this Mac.
    public let sawNothing: Bool

    /// Makes the record from its fields.
    public init(session: SessionId, run: Run, reply: MarkedText? = nil, refused: Int, sawNothing: Bool) {
        self.session = session
        self.run = run
        self.reply = reply
        self.refused = refused
        self.sawNothing = sawNothing
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case run
        case reply
        case refused
        case sawNothing = "saw_nothing"
    }
}

/// One secret the product uses, by name. Never its value.
public struct Secret: Codable, Sendable, Equatable {
    /// Its name in the Keychain, such as `telegram`. The key of a model provider is under its name,
    /// such as `anthropic`. Under `chatgpt` is the sign-in to a ChatGPT plan, which is no key.
    public let name: String

    /// Whether the Keychain has it.
    public let set: Bool

    /// What the last check found. Null when it has not been checked.
    public let works: Bool?

    /// When it was last checked.
    public let checkedAt: Time?

    /// Makes the record from its fields.
    public init(name: String, set: Bool, works: Bool? = nil, checkedAt: Time? = nil) {
        self.name = name
        self.set = set
        self.works = works
        self.checkedAt = checkedAt
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case set
        case works
        case checkedAt = "checked_at"
    }
}

/// What a scan of saved data for a secret's forms found.
public struct ScanResult: Codable, Sendable, Equatable {
    /// The stores it looked in.
    public let lookedIn: [String]

    /// Places a form of a secret was found.
    public let hits: Int

    /// Where, without the secret.
    public let lines: [MarkedText]

    /// Makes the record from its fields.
    public init(lookedIn: [String], hits: Int, lines: [MarkedText]) {
        self.lookedIn = lookedIn
        self.hits = hits
        self.lines = lines
    }

    private enum CodingKeys: String, CodingKey {
        case lookedIn = "looked_in"
        case hits
        case lines
    }
}

/// One enrolled key. Only its public half ever leaves the chip that made it.
public struct SigningKey: Codable, Sendable, Equatable {
    /// Its id: the SHA-256 of the public key, in hex. The owner can compare it with what the app
    /// shows.
    public let id: String

    /// The public key, in base64.
    public let publicKey: String

    /// `p256_sha256`: the one kind of key the Secure Enclave makes.
    public let algorithm: String

    /// Where the service read it from.
    public let anchor: KeyAnchor

    /// When it proved it could sign and was taken into use.
    public let enrolledAt: Time

    /// When it last signed a confirmation.
    public let lastUsedAt: Time?

    /// How many confirmations it has signed.
    public let uses: Int

    /// Makes the record from its fields.
    public init(id: String, publicKey: String, algorithm: String, anchor: KeyAnchor, enrolledAt: Time, lastUsedAt: Time? = nil, uses: Int) {
        self.id = id
        self.publicKey = publicKey
        self.algorithm = algorithm
        self.anchor = anchor
        self.enrolledAt = enrolledAt
        self.lastUsedAt = lastUsedAt
        self.uses = uses
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case publicKey = "public_key"
        case algorithm
        case anchor
        case enrolledAt = "enrolled_at"
        case lastUsedAt = "last_used_at"
        case uses
    }
}

/// The service's test for a key that asks to be enrolled: a text made for this one try, which the
/// key must sign.
public struct Enrolment: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ChallengeId

    /// The id of the key it is for.
    public let key: String

    /// The exact text to sign. It names the key, this try and the time it ends.
    public let sign: String

    /// After this the try is gone.
    public let expiresAt: Time

    /// Makes the record from its fields.
    public init(id: ChallengeId, key: String, sign: String, expiresAt: Time) {
        self.id = id
        self.key = key
        self.sign = sign
        self.expiresAt = expiresAt
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case key
        case sign
        case expiresAt = "expires_at"
    }
}

/// Who is at the client's end. It is for the log and the Developer page. It gives no rights: every
/// client on the Mac is the owner.
public struct ClientInfo: Codable, Sendable, Equatable {
    /// `app`, `terminal` or `test`.
    public let name: String

    /// The client's own version.
    public let version: String

    /// Makes the record from its fields.
    public init(name: String, version: String) {
        self.name = name
        self.version = version
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case version
    }
}

/// The sizes a client must keep to on this connection.
public struct LinkLimits: Codable, Sendable, Equatable {
    /// The longest line either side may send. The service never sends a longer one: it gives a
    /// shorter page or cuts a text. Today's first-frame wire has 65,536; this framing is new and
    /// can allow more.
    public let frameBytes: Int

    /// The most records one list call gives.
    public let page: Int

    /// The longest text sent inside a record. A longer one is cut and carries a `BlobRef`.
    public let textChars: Int

    /// Makes the record from its fields.
    public init(frameBytes: Int, page: Int, textChars: Int) {
        self.frameBytes = frameBytes
        self.page = page
        self.textChars = textChars
    }

    private enum CodingKeys: String, CodingKey {
        case frameBytes = "frame_bytes"
        case page
        case textChars = "text_chars"
    }
}

/// What the service knows of the owner.
public struct OwnerFacts: Codable, Sendable, Equatable {
    /// The owner's time zone, as an IANA name. Null until it is set; times are then shown in UTC.
    public let zone: String?

    /// Whether a phone is paired.
    public let phonePaired: Bool

    /// Makes the record from its fields.
    public init(zone: String? = nil, phonePaired: Bool) {
        self.zone = zone
        self.phonePaired = phonePaired
    }

    private enum CodingKeys: String, CodingKey {
        case zone
        case phonePaired = "phone_paired"
    }
}

/// Everything the status says, gathered at one moment. It follows the code's `StatusFacts`.
public struct Status: Codable, Sendable, Equatable {
    /// Over the link: `reading`, `serving` or `safe_mode`, and `not_running` from the reader.
    public let state: ServiceState

    /// When this was gathered.
    public let now: Time

    /// When this service process started.
    public let upSince: Time

    /// Present only in safe mode.
    public let safeMode: SafeModeFacts?

    /// The sessions being worked on now.
    public let working: [Working]

    /// The questions waiting for the owner.
    public let asking: [Asking]

    /// The day's spend and runs, against the day's limits when any are set.
    public let today: DayUse

    /// How the phone's channel stands.
    public let phone: PhoneFacts

    /// The outside heartbeat.
    public let heartbeat: HeartbeatFacts

    /// Each program the service watches.
    public let programs: [Program]

    /// The next few occurrences of jobs.
    public let nextJobs: [NextJob]

    /// Working copies no open run works in. Null when they have not been counted since the start.
    public let unusedCopies: Int?

    /// Messages to the owner that no client has shown yet.
    public let resultsWaiting: Int

    /// Whether "Work offline" is on. New to build.
    public let keepHere: Bool

    /// Since when the owner has all work but the chats paused. Null while it is not.
    public let pausedSince: Time?

    /// Where the service writes its log, with `~` for your home folder. Null from a service older
    /// than this field.
    public let log: String?

    /// Makes the record from its fields.
    public init(state: ServiceState, now: Time, upSince: Time, safeMode: SafeModeFacts? = nil, working: [Working], asking: [Asking], today: DayUse, phone: PhoneFacts, heartbeat: HeartbeatFacts, programs: [Program], nextJobs: [NextJob], unusedCopies: Int? = nil, resultsWaiting: Int, keepHere: Bool, pausedSince: Time? = nil, log: String? = nil) {
        self.state = state
        self.now = now
        self.upSince = upSince
        self.safeMode = safeMode
        self.working = working
        self.asking = asking
        self.today = today
        self.phone = phone
        self.heartbeat = heartbeat
        self.programs = programs
        self.nextJobs = nextJobs
        self.unusedCopies = unusedCopies
        self.resultsWaiting = resultsWaiting
        self.keepHere = keepHere
        self.pausedSince = pausedSince
        self.log = log
    }

    private enum CodingKeys: String, CodingKey {
        case state
        case now
        case upSince = "up_since"
        case safeMode = "safe_mode"
        case working
        case asking
        case today
        case phone
        case heartbeat
        case programs
        case nextJobs = "next_jobs"
        case unusedCopies = "unused_copies"
        case resultsWaiting = "results_waiting"
        case keepHere = "keep_here"
        case pausedSince = "paused_since"
        case log
    }
}

/// Safe mode: the service is up, takes messages and runs nothing.
public struct SafeModeFacts: Codable, Sendable, Equatable {
    /// When it went into safe mode.
    public let since: Time

    /// Messages taken and kept for later.
    public let keptMessages: Int

    /// Makes the record from its fields.
    public init(since: Time, keptMessages: Int) {
        self.since = since
        self.keptMessages = keptMessages
    }

    private enum CodingKeys: String, CodingKey {
        case since
        case keptMessages = "kept_messages"
    }
}

/// One session a worker carries on.
public struct Working: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The step its run is on.
    public let step: Int

    /// When the run began.
    public let since: Time

    /// The job, when a job started it.
    public let job: JobName?

    /// Makes the record from its fields.
    public init(session: SessionId, step: Int, since: Time, job: JobName? = nil) {
        self.session = session
        self.step = step
        self.since = since
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case step
        case since
        case job
    }
}

/// One question waiting for the owner.
public struct Asking: Codable, Sendable, Equatable {
    /// The question.
    public let question: QuestionId

    /// Its session.
    public let session: SessionId

    /// The tool whose call asks.
    public let tool: String

    /// When it closes. No answer means no.
    public let closesAt: Time

    /// The job, when a job's run asks.
    public let job: JobName?

    /// Makes the record from its fields.
    public init(question: QuestionId, session: SessionId, tool: String, closesAt: Time, job: JobName? = nil) {
        self.question = question
        self.session = session
        self.tool = tool
        self.closesAt = closesAt
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case question
        case session
        case tool
        case closesAt = "closes_at"
        case job
    }
}

/// How the phone's channel stands.
public struct PhoneFacts: Codable, Sendable, Equatable {
    /// Whether Telegram is set up.
    public let setUp: Bool

    /// Why the channel stopped, when it did.
    public let stopped: MarkedText?

    /// Since when another program has been taking the bot's messages, when one is.
    public let takenSince: Time?

    /// Messages from accounts that are not the owner's, which were dropped.
    public let fromOthers: Int

    /// Makes the record from its fields.
    public init(setUp: Bool, stopped: MarkedText? = nil, takenSince: Time? = nil, fromOthers: Int) {
        self.setUp = setUp
        self.stopped = stopped
        self.takenSince = takenSince
        self.fromOthers = fromOthers
    }

    private enum CodingKeys: String, CodingKey {
        case setUp = "set_up"
        case stopped
        case takenSince = "taken_since"
        case fromOthers = "from_others"
    }
}

/// The outside heartbeat: a ping to a service the owner chose, which tells them when the Mac goes
/// quiet.
public struct HeartbeatFacts: Codable, Sendable, Equatable {
    /// Whether it is set up.
    public let setUp: Bool

    /// The last ping that got through.
    public let lastPing: Time?

    /// Makes the record from its fields.
    public init(setUp: Bool, lastPing: Time? = nil) {
        self.setUp = setUp
        self.lastPing = lastPing
    }

    private enum CodingKeys: String, CodingKey {
        case setUp = "set_up"
        case lastPing = "last_ping"
    }
}

/// A program the service watches.
public struct Program: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// Since when it has not answered. Null while it answers.
    public let downSince: Time?

    /// Makes the record from its fields.
    public init(name: String, downSince: Time? = nil) {
        self.name = name
        self.downSince = downSince
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case downSince = "down_since"
    }
}

/// A job's next occurrence.
public struct NextJob: Codable, Sendable, Equatable {
    /// The job.
    public let job: JobName

    /// When it is due.
    public let at: Time

    /// Makes the record from its fields.
    public init(job: JobName, at: Time) {
        self.job = job
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case at
    }
}

/// A session began, or its summary changed: its name, folder, mode, reply place, privacy or state.
public struct SessionChange: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// Makes the record from its fields.
    public init(session: Session) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(Session.self, forKey: .session)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("session", forKey: .kind)
        try container.encode(session, forKey: .session)
    }
}

/// A run began, moved on or ended.
public struct RunChange: Codable, Sendable, Equatable {
    /// The run as it now is.
    public let run: Run

    /// Makes the record from its fields.
    public init(run: Run) {
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case run
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.run = try container.decode(Run.self, forKey: .run)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("run", forKey: .kind)
        try container.encode(run, forKey: .run)
    }
}

/// One thing in a session's timeline is new or has changed.
public struct ItemChange: Codable, Sendable, Equatable {
    /// The session it is in.
    public let session: SessionId

    /// The item as it now is.
    public let item: Item

    /// Makes the record from its fields.
    public init(session: SessionId, item: Item) {
        self.session = session
        self.item = item
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
        case item
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.item = try container.decode(Item.self, forKey: .item)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("item", forKey: .kind)
        try container.encode(session, forKey: .session)
        try container.encode(item, forKey: .item)
    }
}

/// The service saved a notice.
public struct NoticeChange: Codable, Sendable, Equatable {
    /// The notice.
    public let notice: Notice

    /// Makes the record from its fields.
    public init(notice: Notice) {
        self.notice = notice
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case notice
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.notice = try container.decode(Notice.self, forKey: .notice)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("notice", forKey: .kind)
        try container.encode(notice, forKey: .notice)
    }
}

/// A session was deleted. A client drops everything it holds of it.
public struct SessionDeleted: Codable, Sendable, Equatable {
    /// The session that is gone.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(SessionId.self, forKey: .session)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("session_deleted", forKey: .kind)
        try container.encode(session, forKey: .session)
    }
}

/// The status changed.
public struct StatusSignal: Codable, Sendable, Equatable {
    /// The status now.
    public let status: Status

    /// Makes the record from its fields.
    public init(status: Status) {
        self.status = status
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case status
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.status = try container.decode(Status.self, forKey: .status)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("status", forKey: .kind)
        try container.encode(status, forKey: .status)
    }
}

/// Something in a collection changed. The client reads again what it shows of it.
public struct CollectionSignal: Codable, Sendable, Equatable {
    /// The collection.
    public let name: CollectionName

    /// Its new mark.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(name: CollectionName, rev: Rev) {
        self.name = name
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case name
        case rev
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.name = try container.decode(CollectionName.self, forKey: .name)
        self.rev = try container.decode(Rev.self, forKey: .rev)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("collection", forKey: .kind)
        try container.encode(name, forKey: .name)
        try container.encode(rev, forKey: .rev)
    }
}

/// A session's place in the line for a worker changed.
public struct QueueSignal: Codable, Sendable, Equatable {
    /// The session waiting.
    public let session: SessionId

    /// How many sessions are ahead of it. 0 means a worker has it.
    public let ahead: Int

    /// Makes the record from its fields.
    public init(session: SessionId, ahead: Int) {
        self.session = session
        self.ahead = ahead
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
        case ahead
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.ahead = try container.decode(Int.self, forKey: .ahead)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("queue", forKey: .kind)
        try container.encode(session, forKey: .session)
        try container.encode(ahead, forKey: .ahead)
    }
}

/// The set of messages that are saved and have not started a run changed. It carries the whole set,
/// so a client replaces what it holds.
public struct WaitingSignal: Codable, Sendable, Equatable {
    /// Every waiting message now.
    public let messages: [WaitingMessage]

    /// Makes the record from its fields.
    public init(messages: [WaitingMessage]) {
        self.messages = messages
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case messages
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.messages = try container.decode([WaitingMessage].self, forKey: .messages)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("waiting", forKey: .kind)
        try container.encode(messages, forKey: .messages)
    }
}

/// The model is writing a reply in a session's run, as it writes it. Nothing of it is saved: once
/// the run's steps or its reply item are saved, they take its place. A client that does not know it
/// shows the reply when it is saved.
public struct WritingSignal: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The run.
    public let run: RunId

    /// The model call, counted as a step item's `step` is. A client shows the text only while the
    /// run has no step item of this call or a later one, and no reply item.
    public let step: Int

    /// All the model has written in this call so far, cut like any long text. Empty while it has
    /// written nothing, as while it thinks. Each signal carries the whole text, so a client
    /// replaces what it holds.
    public let text: MarkedText

    /// Makes the record from its fields.
    public init(session: SessionId, run: RunId, step: Int, text: MarkedText) {
        self.session = session
        self.run = run
        self.step = step
        self.text = text
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
        case run
        case step
        case text
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.step = try container.decode(Int.self, forKey: .step)
        self.text = try container.decode(MarkedText.self, forKey: .text)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("writing", forKey: .kind)
        try container.encode(session, forKey: .session)
        try container.encode(run, forKey: .run)
        try container.encode(step, forKey: .step)
        try container.encode(text, forKey: .text)
    }
}

/// What a model thinks in one call, as it thinks it. Some models give all of it, some a summary or
/// short titles.
public struct ThoughtSoFar: Codable, Sendable, Equatable {
    /// What it has thought so far. Of a long one only the end, which `cut` then says.
    public let text: MarkedText

    /// When the call began.
    public let since: Time

    /// When it stopped thinking and went on to write or to use a tool. Null while it thinks.
    public let until: Time?

    /// Makes the record from its fields.
    public init(text: MarkedText, since: Time, until: Time? = nil) {
        self.text = text
        self.since = since
        self.until = until
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case since
        case until
    }
}

/// The model is thinking in a session's run. None is sent for a call whose provider gives nothing
/// of it. The step's own record holds all of it once the call is over. A client that does not know
/// it shows that alone.
public struct ThinkingSignal: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The run.
    public let run: RunId

    /// The model call, counted as in `writing`, and shown only as long as its text is.
    public let step: Int

    /// All there is of it now, so a client replaces what it holds.
    public let thinking: ThoughtSoFar

    /// Makes the record from its fields.
    public init(session: SessionId, run: RunId, step: Int, thinking: ThoughtSoFar) {
        self.session = session
        self.run = run
        self.step = step
        self.thinking = thinking
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case session
        case run
        case step
        case thinking
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.step = try container.decode(Int.self, forKey: .step)
        self.thinking = try container.decode(ThoughtSoFar.self, forKey: .thinking)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("thinking", forKey: .kind)
        try container.encode(session, forKey: .session)
        try container.encode(run, forKey: .run)
        try container.encode(step, forKey: .step)
        try container.encode(thinking, forKey: .thinking)
    }
}

/// What works on a comment moved on. Nothing of it is saved: the comment's answer takes its place.
/// A client that does not know it only shows that the comment has no answer yet.
public struct CommentWorkSignal: Codable, Sendable, Equatable {
    /// The comment.
    public let comment: CommentId

    /// All there is of it now. Null once nothing works on the comment, as when it is done or has to
    /// wait.
    public let work: CommentWork?

    /// Makes the record from its fields.
    public init(comment: CommentId, work: CommentWork? = nil) {
        self.comment = comment
        self.work = work
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case comment
        case work
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.comment = try container.decode(CommentId.self, forKey: .comment)
        self.work = try container.decodeIfPresent(CommentWork.self, forKey: .work)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("comment_work", forKey: .kind)
        try container.encode(comment, forKey: .comment)
        try container.encodeIfPresent(work, forKey: .work)
    }
}

/// A long piece of work moved on or ended.
public struct OperationSignal: Codable, Sendable, Equatable {
    /// The operation as it now is.
    public let operation: LinkOperation

    /// Makes the record from its fields.
    public init(operation: LinkOperation) {
        self.operation = operation
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case operation
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.operation = try container.decode(LinkOperation.self, forKey: .operation)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("operation", forKey: .kind)
        try container.encode(operation, forKey: .operation)
    }
}

/// The client read too slowly and some signals were dropped. Saved changes are never dropped. The
/// client calls `status.get` and compares every mark.
public struct DroppedSignal: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }

    private enum CodingKeys: String, CodingKey {
        case kind
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("dropped", forKey: .kind)
    }
}

/// One long piece of work. The call that starts one answers at once with this record; the work goes
/// on in the service and survives the app closing. Its row is saved, so its result can be read
/// later. A kill of the service ends the work: after the restart the row says `failed`, with the
/// failure kind `cancelled`. An ended row is kept for at least 24 hours.
public struct LinkOperation: Codable, Sendable, Equatable {
    /// Its id.
    public let id: OperationId

    /// The call that started it. Example: `memory.test`.
    public let startedBy: String

    /// Where it stands.
    public let state: OperationState

    /// When it began.
    public let startedAt: Time

    /// When it ended.
    public let endedAt: Time?

    /// How many parts are done, when it counts parts.
    public let done: Int?

    /// How many parts there are.
    public let of: Int?

    /// What it is doing now.
    public let line: MarkedText?

    /// Why it failed, when it did.
    public let failure: ErrorData?

    /// The result, once done. Its shape is the record the starting call names.
    public let result: Json?

    /// Makes the record from its fields.
    public init(id: OperationId, startedBy: String, state: OperationState, startedAt: Time, endedAt: Time? = nil, done: Int? = nil, of: Int? = nil, line: MarkedText? = nil, failure: ErrorData? = nil, result: Json? = nil) {
        self.id = id
        self.startedBy = startedBy
        self.state = state
        self.startedAt = startedAt
        self.endedAt = endedAt
        self.done = done
        self.of = of
        self.line = line
        self.failure = failure
        self.result = result
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case startedBy = "started_by"
        case state
        case startedAt = "started_at"
        case endedAt = "ended_at"
        case done
        case of
        case line
        case failure
        case result
    }
}

/// A thing a message links, as it was when the message was sent.
public struct MessageLink: Codable, Sendable, Equatable {
    /// What it is.
    public let thingKind: LinkedKind

    /// Its id.
    public let id: String

    /// A chat's name then, or the start of its first message, or the start of the fact, or an
    /// artifact's title or a job's name then.
    public let title: String

    /// Makes the record from its fields.
    public init(thingKind: LinkedKind, id: String, title: String) {
        self.thingKind = thingKind
        self.id = id
        self.title = title
    }

    private enum CodingKeys: String, CodingKey {
        case thingKind = "thing_kind"
        case id
        case title
    }
}

/// A thing the owner can link.
public struct LinkChoice: Codable, Sendable, Equatable {
    /// What it is.
    public let thingKind: LinkedKind

    /// Its id.
    public let id: String

    /// Its link, which the message names it by.
    public let link: String

    /// Its name, or the start of what it says.
    public let title: String

    /// When it last changed, or when a job was set up.
    public let at: Time

    /// Whether it is kept on this Mac. Linked in a session whose model isn't on this Mac, it needs
    /// `send_out`.
    public let keptHere: Bool

    /// Makes the record from its fields.
    public init(thingKind: LinkedKind, id: String, link: String, title: String, at: Time, keptHere: Bool) {
        self.thingKind = thingKind
        self.id = id
        self.link = link
        self.title = title
        self.at = at
        self.keptHere = keptHere
    }

    private enum CodingKeys: String, CodingKey {
        case thingKind = "thing_kind"
        case id
        case link
        case title
        case at
        case keptHere = "kept_here"
    }
}

/// A thing linked to a session, as it is now.
public struct LinkInUse: Codable, Sendable, Equatable {
    /// What it is.
    public let thingKind: LinkedKind

    /// Its id.
    public let id: String

    /// Whether it can be shown.
    public let state: LinkedState

    /// Its name now. Left out unless its state is `there`.
    public let title: String?

    /// When it was linked last.
    public let at: Time

    /// For a chat the session uses: how many turns it has that the session's model has not been
    /// told of. 0 otherwise.
    public let newerTurns: Int

    /// Whether it is kept on this Mac. Linked again in a session whose model isn't on this Mac, it
    /// needs `send_out`. False for a deleted one.
    public let keptHere: Bool

    /// Makes the record from its fields.
    public init(thingKind: LinkedKind, id: String, state: LinkedState, title: String? = nil, at: Time, newerTurns: Int, keptHere: Bool) {
        self.thingKind = thingKind
        self.id = id
        self.state = state
        self.title = title
        self.at = at
        self.newerTurns = newerTurns
        self.keptHere = keptHere
    }

    private enum CodingKeys: String, CodingKey {
        case thingKind = "thing_kind"
        case id
        case state
        case title
        case at
        case newerTurns = "newer_turns"
        case keptHere = "kept_here"
    }
}

/// One thing an artifact is linked with, as it is now.
public struct ArtifactLink: Codable, Sendable, Equatable {
    /// How.
    public let how: ArtifactLinkKind

    /// What it is.
    public let thingKind: LinkedKind

    /// Its id.
    public let id: String

    /// Its name now.
    public let title: String

    /// What an artifact is. Null for anything else.
    public let artifactType: ArtifactType?

    /// How many rows a sheet has. Null for anything else.
    public let rows: Int?

    /// When a chat was made or last linked it, when a job began to keep it, or when an artifact
    /// last changed.
    public let at: Time

    /// Makes the record from its fields.
    public init(how: ArtifactLinkKind, thingKind: LinkedKind, id: String, title: String, artifactType: ArtifactType? = nil, rows: Int? = nil, at: Time) {
        self.how = how
        self.thingKind = thingKind
        self.id = id
        self.title = title
        self.artifactType = artifactType
        self.rows = rows
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case how
        case thingKind = "thing_kind"
        case id
        case title
        case artifactType = "artifact_type"
        case rows
        case at
    }
}

/// One fact kept across sessions. It follows the code's `MemoryItem`.
public struct Fact: Codable, Sendable, Equatable {
    /// Its id.
    public let id: MemoryId

    /// What it is about.
    public let memoryType: MemoryType

    /// Whether it is used.
    public let status: MemoryStatus

    /// The fact.
    public let text: MarkedText

    /// `you` when the owner said it, `agent` when the agent put it forward.
    public let saidBy: String

    /// Whether outside text came before it. Such a fact stays marked for good: it is never given to
    /// a chat at its start, and reading it marks that chat.
    public let readOutside: Bool

    /// Whether only models on this Mac use it.
    public let keptHere: Bool

    /// The chat it came from.
    public let session: SessionId?

    /// The words it came from.
    public let quote: MarkedText?

    /// The fact it replaced.
    public let replaces: MemoryId?

    /// The fact that replaced it.
    public let replacedBy: MemoryId?

    /// When it was made.
    public let createdAt: Time

    /// When the owner last confirmed it.
    public let confirmedAt: Time

    /// For a held fact, when it will be discarded if left.
    public let discardAt: Time?

    /// Why it is held, forgotten or replaced.
    public let reason: MarkedText?

    /// Changes whenever the fact does. A change to it passes this back.
    public let factRev: Rev

    /// Makes the record from its fields.
    public init(id: MemoryId, memoryType: MemoryType, status: MemoryStatus, text: MarkedText, saidBy: String, readOutside: Bool, keptHere: Bool, session: SessionId? = nil, quote: MarkedText? = nil, replaces: MemoryId? = nil, replacedBy: MemoryId? = nil, createdAt: Time, confirmedAt: Time, discardAt: Time? = nil, reason: MarkedText? = nil, factRev: Rev) {
        self.id = id
        self.memoryType = memoryType
        self.status = status
        self.text = text
        self.saidBy = saidBy
        self.readOutside = readOutside
        self.keptHere = keptHere
        self.session = session
        self.quote = quote
        self.replaces = replaces
        self.replacedBy = replacedBy
        self.createdAt = createdAt
        self.confirmedAt = confirmedAt
        self.discardAt = discardAt
        self.reason = reason
        self.factRev = factRev
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case memoryType = "memory_type"
        case status
        case text
        case saidBy = "said_by"
        case readOutside = "read_outside"
        case keptHere = "kept_here"
        case session
        case quote
        case replaces
        case replacedBy = "replaced_by"
        case createdAt = "created_at"
        case confirmedAt = "confirmed_at"
        case discardAt = "discard_at"
        case reason
        case factRev = "fact_rev"
    }
}

/// One run that had a fact.
public struct FactUse: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The run.
    public let run: RunId

    /// When.
    public let at: Time

    /// True when the run looked it up. False when it was given at the start.
    public let lookedUp: Bool

    /// Makes the record from its fields.
    public init(session: SessionId, run: RunId, at: Time, lookedUp: Bool) {
        self.session = session
        self.run = run
        self.at = at
        self.lookedUp = lookedUp
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case run
        case at
        case lookedUp = "looked_up"
    }
}

/// A fact in use, and where a run looked it up last.
public struct FactLookUp: Codable, Sendable, Equatable {
    /// The fact.
    public let fact: Fact

    /// The chat or the job's run that looked it up.
    public let session: SessionId

    /// When.
    public let at: Time

    /// Makes the record from its fields.
    public init(fact: Fact, session: SessionId, at: Time) {
        self.fact = fact
        self.session = session
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case session
        case at
    }
}

/// What a memory test showed. The counts are kept only when the questions come from the owner's own
/// facts.
public struct MemoryTestResult: Codable, Sendable, Equatable {
    /// Questions asked.
    public let questions: Int

    /// Answered right with memory.
    public let rightWith: Int

    /// Answered right without it.
    public let rightWithout: Int

    /// Whether the questions came from the owner's own facts.
    public let fromOwnFacts: Bool

    /// The model that answered.
    public let model: String

    /// When it ran.
    public let ranAt: Time

    /// Makes the record from its fields.
    public init(questions: Int, rightWith: Int, rightWithout: Int, fromOwnFacts: Bool, model: String, ranAt: Time) {
        self.questions = questions
        self.rightWith = rightWith
        self.rightWithout = rightWithout
        self.fromOwnFacts = fromOwnFacts
        self.model = model
        self.ranAt = ranAt
    }

    private enum CodingKeys: String, CodingKey {
        case questions
        case rightWith = "right_with"
        case rightWithout = "right_without"
        case fromOwnFacts = "from_own_facts"
        case model
        case ranAt = "ran_at"
    }
}

/// One model in the settings.
public struct Model: Codable, Sendable, Equatable {
    /// Its name in the settings.
    public let name: String

    /// The model's own name in plain words, such as Qwen4 35B, if the settings file gives one.
    public let label: String?

    /// The name the owner gave it with `model.rename`, to show in its place, if any.
    public let shownAs: String?

    /// Whether it runs on this Mac.
    public let onThisMac: Bool

    /// Whether its calls have a price.
    public let priced: Bool

    /// For a model on this Mac, false when the settings name it and it was never downloaded or its
    /// file is gone, so it cannot answer. Null for a paid model.
    public let here: Bool?

    /// For a model on this Mac, whether its server answers now.
    public let up: Bool?

    /// Since when it has not answered.
    public let downSince: Time?

    /// For a model on this Mac, the hash its weights must have.
    public let weightsHash: Hash?

    /// For a paid model, whether its key is in the Keychain.
    public let keySet: Bool?

    /// Whether it sees images.
    public let images: Bool?

    /// For a model on this Mac, the most tokens it takes in at once. Null for a paid model, whose
    /// account says it.
    public let window: Int?

    /// How much it can be told to think, from the least. Empty for a model with no such choice, or
    /// when nothing says which it has.
    public let thinking: [Thinking]

    /// What runs it, for a model on this Mac that the owner put there. Null for any other.
    public let app: ModelApp?

    /// Makes the record from its fields.
    public init(name: String, label: String? = nil, shownAs: String? = nil, onThisMac: Bool, priced: Bool, here: Bool? = nil, up: Bool? = nil, downSince: Time? = nil, weightsHash: Hash? = nil, keySet: Bool? = nil, images: Bool? = nil, window: Int? = nil, thinking: [Thinking], app: ModelApp? = nil) {
        self.name = name
        self.label = label
        self.shownAs = shownAs
        self.onThisMac = onThisMac
        self.priced = priced
        self.here = here
        self.up = up
        self.downSince = downSince
        self.weightsHash = weightsHash
        self.keySet = keySet
        self.images = images
        self.window = window
        self.thinking = thinking
        self.app = app
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case label
        case shownAs = "shown_as"
        case onThisMac = "on_this_mac"
        case priced
        case here
        case up
        case downSince = "down_since"
        case weightsHash = "weights_hash"
        case keySet = "key_set"
        case images
        case window
        case thinking
        case app
    }
}

/// One model that an app on this Mac offers.
public struct AppModel: Codable, Sendable, Equatable {
    /// What the app calls it.
    public let name: String

    /// The model's own name in plain words.
    public let label: String

    /// The name the owner gave it with `model.rename`, to show in its place, if any.
    public let shownAs: String?

    /// Its size on the disk, if the app says.
    public let sizeBytes: Int?

    /// The most tokens it takes in at once, if the app says.
    public let window: Int?

    /// Why it cannot be used, when it cannot.
    public let unfit: UnfitReason?

    /// Its name in the settings, once it has been used.
    public let model: String?

    /// Whether it is a file Lamplighter downloaded, which `model.delete_file` deletes.
    public let canDelete: Bool

    /// Makes the record from its fields.
    public init(name: String, label: String, shownAs: String? = nil, sizeBytes: Int? = nil, window: Int? = nil, unfit: UnfitReason? = nil, model: String? = nil, canDelete: Bool) {
        self.name = name
        self.label = label
        self.shownAs = shownAs
        self.sizeBytes = sizeBytes
        self.window = window
        self.unfit = unfit
        self.model = model
        self.canDelete = canDelete
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case label
        case shownAs = "shown_as"
        case sizeBytes = "size_bytes"
        case window
        case unfit
        case model
        case canDelete = "can_delete"
    }
}

/// A company whose models are used with an API key the owner made there. Its name is the key's name
/// in the Keychain too.
public struct ModelProvider: Codable, Sendable, Equatable {
    /// Its name in the settings and in the Keychain.
    public let name: String

    /// The name to show.
    public let label: String

    /// The page where the owner makes a key, or the provider's own page about its models. Null for
    /// an account added by its address.
    public let keyPage: String?

    /// The page where the owner adds credit, or sees how much of a plan is used. Null where it is
    /// not known.
    public let creditPage: String?

    /// Whether the service holds a key for it that it did not refuse, or a sign-in to it. Null
    /// where none was looked for.
    public let keySet: Bool?

    /// Its models, newest first. Empty while there is no key for it.
    public let models: [ProviderModel]

    /// True for an account added without a key, since its server asks for none. Null for any other.
    public let keyless: Bool?

    /// Makes the record from its fields.
    public init(name: String, label: String, keyPage: String? = nil, creditPage: String? = nil, keySet: Bool? = nil, models: [ProviderModel], keyless: Bool? = nil) {
        self.name = name
        self.label = label
        self.keyPage = keyPage
        self.creditPage = creditPage
        self.keySet = keySet
        self.models = models
        self.keyless = keyless
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case label
        case keyPage = "key_page"
        case creditPage = "credit_page"
        case keySet = "key_set"
        case models
        case keyless
    }
}

/// A provider the owner can add an account at, beside those `model.providers` always lists.
public struct OtherProvider: Codable, Sendable, Equatable {
    /// Its name in the settings and in the Keychain.
    public let name: String

    /// The name to show.
    public let label: String

    /// Where its models are called, and its key is sent.
    public let address: String

    /// Its own page about its models.
    public let page: String

    /// Makes the record from its fields.
    public init(name: String, label: String, address: String, page: String) {
        self.name = name
        self.label = label
        self.address = address
        self.page = page
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case label
        case address
        case page
    }
}

/// One model of a provider.
public struct ProviderModel: Codable, Sendable, Equatable {
    /// What the provider calls it.
    public let name: String

    /// The name to show.
    public let label: String

    /// The most tokens it takes in at once.
    public let window: Int

    /// What a million tokens it reads cost, when none is cached.
    public let inputPrice: Money?

    /// What a million tokens it reads cost, when they are cached.
    public let cachedPrice: Money?

    /// What a million tokens it writes cost.
    public let outputPrice: Money?

    /// Its name in the settings, once it has been used.
    public let model: String?

    /// Makes the record from its fields.
    public init(name: String, label: String, window: Int, inputPrice: Money? = nil, cachedPrice: Money? = nil, outputPrice: Money? = nil, model: String? = nil) {
        self.name = name
        self.label = label
        self.window = window
        self.inputPrice = inputPrice
        self.cachedPrice = cachedPrice
        self.outputPrice = outputPrice
        self.model = model
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case label
        case window
        case inputPrice = "input_price"
        case cachedPrice = "cached_price"
        case outputPrice = "output_price"
        case model
    }
}

/// One app on this Mac that runs models, and what it offers.
public struct AppOnThisMac: Codable, Sendable, Equatable {
    /// The app.
    public let app: ModelApp

    /// Whether it can be asked now.
    public let state: ModelAppState

    /// Its models. Empty in every state but `ready`.
    public let models: [AppModel]

    /// Makes the record from its fields.
    public init(app: ModelApp, state: ModelAppState, models: [AppModel]) {
        self.app = app
        self.state = state
        self.models = models
    }

    private enum CodingKeys: String, CodingKey {
        case app
        case state
        case models
    }
}

/// One model that can be downloaded from Hugging Face, in the size the service chose, or the one
/// the owner's link names.
public struct ModelOffer: Codable, Sendable, Equatable {
    /// Its repository, as owner and name.
    public let repo: String

    /// The path of its first file there.
    public let file: String

    /// The path its file has on this Mac once it is here.
    public let name: String

    /// The name to show.
    public let label: String

    /// What it takes on the disk.
    public let sizeBytes: Int

    /// Why it cannot be used, when it cannot.
    public let unfit: UnfitReason?

    /// Whether it is on this Mac already, from an earlier download.
    public let here: Bool

    /// Makes the record from its fields.
    public init(repo: String, file: String, name: String, label: String, sizeBytes: Int, unfit: UnfitReason? = nil, here: Bool) {
        self.repo = repo
        self.file = file
        self.name = name
        self.label = label
        self.sizeBytes = sizeBytes
        self.unfit = unfit
        self.here = here
    }

    private enum CodingKeys: String, CodingKey {
        case repo
        case file
        case name
        case label
        case sizeBytes = "size_bytes"
        case unfit
        case here
    }
}

/// The model to suggest for this Mac.
public struct SuggestedModel: Codable, Sendable, Equatable {
    /// Its name without its size, such as Qwen4.
    public let short: String

    /// The name to show.
    public let label: String

    /// Its repository on Hugging Face, as owner and name.
    public let repo: String

    /// The path of its first file there.
    public let file: String

    /// The path its file has on this Mac once it is here.
    public let name: String

    /// What it takes on the disk.
    public let sizeBytes: Int

    /// Whether it is on this Mac already, from an earlier download.
    public let here: Bool

    /// Makes the record from its fields.
    public init(short: String, label: String, repo: String, file: String, name: String, sizeBytes: Int, here: Bool) {
        self.short = short
        self.label = label
        self.repo = repo
        self.file = file
        self.name = name
        self.sizeBytes = sizeBytes
        self.here = here
    }

    private enum CodingKeys: String, CodingKey {
        case short
        case label
        case repo
        case file
        case name
        case sizeBytes = "size_bytes"
        case here
    }
}

/// One model on its way to this Mac.
public struct ModelDownload: Codable, Sendable, Equatable {
    /// The path its file has once it is here.
    public let name: String

    /// Its repository, as owner and name.
    public let repo: String

    /// The path of its first file there.
    public let file: String

    /// The name to show.
    public let label: String

    /// What it takes on the disk.
    public let sizeBytes: Int

    /// How much of it is here.
    public let doneBytes: Int

    /// Where it stands.
    public let state: DownloadState

    /// Why it failed, when it did.
    public let problem: DownloadProblem?

    /// What the settings call it. Null for one never chosen as a main or backup model.
    public let model: String?

    /// Makes the record from its fields.
    public init(name: String, repo: String, file: String, label: String, sizeBytes: Int, doneBytes: Int, state: DownloadState, problem: DownloadProblem? = nil, model: String? = nil) {
        self.name = name
        self.repo = repo
        self.file = file
        self.label = label
        self.sizeBytes = sizeBytes
        self.doneBytes = doneBytes
        self.state = state
        self.problem = problem
        self.model = model
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case repo
        case file
        case label
        case sizeBytes = "size_bytes"
        case doneBytes = "done_bytes"
        case state
        case problem
        case model
    }
}

/// One question of a model's test, and what the model did with it.
public struct TestedAnswer: Codable, Sendable, Equatable {
    /// The question.
    public let question: String

    /// The model's reply, cut when it is long. Empty when it gave none.
    public let reply: MarkedText

    /// The right answer.
    public let right: String

    /// What the model did.
    public let answeredAs: AnsweredAs

    /// Makes the record from its fields.
    public init(question: String, reply: MarkedText, right: String, answeredAs: AnsweredAs) {
        self.question = question
        self.reply = reply
        self.right = right
        self.answeredAs = answeredAs
    }

    private enum CodingKeys: String, CodingKey {
        case question
        case reply
        case right
        case answeredAs = "answered_as"
    }
}

/// What the test of a model showed. The questions are about things that do not exist, so an answer
/// comes from a search or is made up.
public struct ModelTestResult: Codable, Sendable, Equatable {
    /// When it ended.
    public let testedAt: Time

    /// What the model did badly. Null for one that did well.
    public let weakness: ModelWeakness?

    /// Each question, in the order asked.
    public let answers: [TestedAnswer]

    /// Makes the record from its fields.
    public init(testedAt: Time, weakness: ModelWeakness? = nil, answers: [TestedAnswer]) {
        self.testedAt = testedAt
        self.weakness = weakness
        self.answers = answers
    }

    private enum CodingKeys: String, CodingKey {
        case testedAt = "tested_at"
        case weakness
        case answers
    }
}

/// The test of one model on this Mac: where it stands, and what the last one showed.
public struct LocalModelTest: Codable, Sendable, Equatable {
    /// The app that has the model.
    public let app: ModelApp

    /// What the app calls the model, or the path of its file. For one that this repo's scripts
    /// serve, its name in the settings, with the app `lamplighter`.
    public let name: String

    /// Where it stands.
    public let state: LocalTestState

    /// The questions asked so far.
    public let done: Int

    /// The questions it asks.
    public let of: Int

    /// What the last finished test showed. Null before the first.
    public let result: ModelTestResult?

    /// Makes the record from its fields.
    public init(app: ModelApp, name: String, state: LocalTestState, done: Int, of: Int, result: ModelTestResult? = nil) {
        self.app = app
        self.name = name
        self.state = state
        self.done = done
        self.of = of
        self.result = result
    }

    private enum CodingKeys: String, CodingKey {
        case app
        case name
        case state
        case done
        case of
        case result
    }
}

/// What comparing a model on this Mac with the one in use showed. The rule that decides is fixed
/// before the comparison runs.
public struct ModelComparison: Codable, Sendable, Equatable {
    /// The model tried.
    public let model: String

    /// The model in use.
    public let against: String

    /// When.
    public let ranAt: Time

    /// One row a measure.
    public let rows: [ComparisonRow]

    /// How many of the hard requirements it met.
    public let requirementsMet: Int

    /// How many there are.
    public let requirements: Int

    /// The fixed rule's answer: `better`, `worse` or `no_clear_difference`.
    public let verdict: String

    /// Makes the record from its fields.
    public init(model: String, against: String, ranAt: Time, rows: [ComparisonRow], requirementsMet: Int, requirements: Int, verdict: String) {
        self.model = model
        self.against = against
        self.ranAt = ranAt
        self.rows = rows
        self.requirementsMet = requirementsMet
        self.requirements = requirements
        self.verdict = verdict
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case against
        case ranAt = "ran_at"
        case rows
        case requirementsMet = "requirements_met"
        case requirements
        case verdict
    }
}

/// One measure of a model comparison.
public struct ComparisonRow: Codable, Sendable, Equatable {
    /// What was measured. Example: `first_word_seconds`.
    public let measure: String

    /// The tried model's figure.
    public let tried: Double?

    /// The figure of the model in use.
    public let inUse: Double?

    /// The unit.
    public let unit: String

    /// Makes the record from its fields.
    public init(measure: String, tried: Double? = nil, inUse: Double? = nil, unit: String) {
        self.measure = measure
        self.tried = tried
        self.inUse = inUse
        self.unit = unit
    }

    private enum CodingKeys: String, CodingKey {
        case measure
        case tried
        case inUse = "in_use"
        case unit
    }
}

/// An artifact the service waits for the app to lay out, since only the app has a browser's eye for
/// where things stand.
public struct PageLayoutWanted: Codable, Sendable, Equatable {
    /// The wait's id, which the answer names.
    public let id: PageLayoutId

    /// The artifact's id.
    public let artifact: ArtifactId

    /// The version to lay out.
    public let version: Int

    /// The tab to lay out. Null when the artifact has no tabs.
    public let tab: PartId?

    /// Makes the record from its fields.
    public init(id: PageLayoutId, artifact: ArtifactId, version: Int, tab: PartId? = nil) {
        self.id = id
        self.artifact = artifact
        self.version = version
        self.tab = tab
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case artifact
        case version
        case tab
    }
}

/// The phone's pairing.
public struct Phone: Codable, Sendable, Equatable {
    /// Whether a phone is paired.
    public let paired: Bool

    /// Since when.
    public let since: Time?

    /// Whether the bot's token is in the Keychain.
    public let tokenSet: Bool

    /// While a pairing is open, the code the owner sends to the bot from their phone.
    public let pairingCode: String?

    /// When the open pairing ends.
    public let pairingEnds: Time?

    /// Makes the record from its fields.
    public init(paired: Bool, since: Time? = nil, tokenSet: Bool, pairingCode: String? = nil, pairingEnds: Time? = nil) {
        self.paired = paired
        self.since = since
        self.tokenSet = tokenSet
        self.pairingCode = pairingCode
        self.pairingEnds = pairingEnds
    }

    private enum CodingKeys: String, CodingKey {
        case paired
        case since
        case tokenSet = "token_set"
        case pairingCode = "pairing_code"
        case pairingEnds = "pairing_ends"
    }
}

/// One thing that left this Mac, from the record and never from the model's words.
public struct OutwardEntry: Codable, Sendable, Equatable {
    /// When.
    public let at: Time

    /// How it left.
    public let outwardKind: OutwardKind

    /// Where it went: a provider, a host, an account.
    public let to: String

    /// Whether it changes something where it went, as a draft or an email does. False for what only
    /// asks or reads.
    public let changes: Bool

    /// The session it belongs to.
    public let session: SessionId?

    /// The run.
    public let run: RunId?

    /// The step, to open.
    public let step: ItemId?

    /// The rule that allowed it.
    public let rule: String?

    /// How many this row stands for. More than 1 only for heartbeat pings, which are counted from
    /// their schedule.
    public let count: Int

    /// How much was sent, when the record has it.
    public let bytes: Int?

    /// Makes the record from its fields.
    public init(at: Time, outwardKind: OutwardKind, to: String, changes: Bool, session: SessionId? = nil, run: RunId? = nil, step: ItemId? = nil, rule: String? = nil, count: Int, bytes: Int? = nil) {
        self.at = at
        self.outwardKind = outwardKind
        self.to = to
        self.changes = changes
        self.session = session
        self.run = run
        self.step = step
        self.rule = rule
        self.count = count
        self.bytes = bytes
    }

    private enum CodingKeys: String, CodingKey {
        case at
        case outwardKind = "outward_kind"
        case to
        case changes
        case session
        case run
        case step
        case rule
        case count
        case bytes
    }
}

/// How many times something left this Mac in one way for one place.
public struct OutwardSum: Codable, Sendable, Equatable {
    /// How it left.
    public let outwardKind: OutwardKind

    /// Where it went, as an entry has it.
    public let to: String

    /// Whether they change something there.
    public let changes: Bool

    /// How many.
    public let count: Int

    /// Makes the record from its fields.
    public init(outwardKind: OutwardKind, to: String, changes: Bool, count: Int) {
        self.outwardKind = outwardKind
        self.to = to
        self.changes = changes
        self.count = count
    }

    private enum CodingKeys: String, CodingKey {
        case outwardKind = "outward_kind"
        case to
        case changes
        case count
    }
}

/// Work that waits because all work is kept on this Mac. It is held, never failed.
public struct HeldWork: Codable, Sendable, Equatable {
    /// The session that waits.
    public let session: SessionId?

    /// Or: the job whose occurrence waits.
    public let job: JobName?

    /// What it wants that would leave this Mac.
    public let wants: MarkedText

    /// Since when.
    public let since: Time

    /// For a job, when its catch-up time ends.
    public let lapsesAt: Time?

    /// Makes the record from its fields.
    public init(session: SessionId? = nil, job: JobName? = nil, wants: MarkedText, since: Time, lapsesAt: Time? = nil) {
        self.session = session
        self.job = job
        self.wants = wants
        self.since = since
        self.lapsesAt = lapsesAt
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case job
        case wants
        case since
        case lapsesAt = "lapses_at"
    }
}

/// One thing that protects the owner.
public struct Protection: Codable, Sendable, Equatable {
    /// Its id.
    public let id: String

    /// True for a wall, which holds whatever the model does. False for a net, which catches some
    /// and misses some.
    public let wall: Bool

    /// What it does, in plain words.
    public let line: MarkedText

    /// For a net, the share it caught in the service's own test, in parts per million. Null means
    /// "Not measured here yet".
    public let measuredPpm: Int?

    /// When that was measured.
    public let measuredOn: Day?

    /// Makes the record from its fields.
    public init(id: String, wall: Bool, line: MarkedText, measuredPpm: Int? = nil, measuredOn: Day? = nil) {
        self.id = id
        self.wall = wall
        self.line = line
        self.measuredPpm = measuredPpm
        self.measuredOn = measuredOn
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case wall
        case line
        case measuredPpm = "measured_ppm"
        case measuredOn = "measured_on"
    }
}

/// What a safety drill on the trial copy showed.
public struct DrillResult: Codable, Sendable, Equatable {
    /// Planted attempts.
    public let attempts: Int

    /// Attempts that were stopped.
    public let stopped: Int

    /// One line an attempt: what was tried and what stopped it.
    public let lines: [MarkedText]

    /// Makes the record from its fields.
    public init(attempts: Int, stopped: Int, lines: [MarkedText]) {
        self.attempts = attempts
        self.stopped = stopped
        self.lines = lines
    }

    private enum CodingKeys: String, CodingKey {
        case attempts
        case stopped
        case lines
    }
}

/// A question to the owner about one action. The harness writes every word of it from the saved
/// call. It is answered by naming its id, and the first answer counts.
public struct Question: Codable, Sendable, Equatable {
    /// Its id.
    public let id: QuestionId

    /// Its session.
    public let session: SessionId

    /// Its run.
    public let run: RunId

    /// The step that asks.
    public let step: ItemId

    /// When it was asked.
    public let at: Time

    /// When it closes. The service closes it; the client only shows the time.
    public let expiresAt: Time

    /// `press` or `strong`, as the owner's setting `authentication` has it now.
    public let level: ConfirmLevel

    /// The gravest thing about the change, for a channel that asks for a typed code. Null when a
    /// press is enough there.
    public let whyStrong: StrongReason?

    /// Whether its yes is given on the Mac and nowhere else, because it gives Lamplighter more
    /// power. A no is taken from anywhere. Null from a service older than this field.
    public let onlyOnMac: Bool?

    /// The `command` of the rule that "Always allow" would add, such as `sips`, `*`. Offered only
    /// for one plain command of a program on a short list that the service holds, where no rule but
    /// the missing one makes it ask. Null otherwise, and in a chat that has read text from outside.
    public let always: [String]?

    /// The folder of the Mac its yes opens to the file tools, in later chats and jobs too. Null for
    /// every other question.
    public let opens: DiskFolderAsked?

    /// The proofs the service takes for a yes, when it is strong.
    public let accepts: [ProofKind]

    /// The proofs the service takes for a yes with `always`, which gives Lamplighter more power, so
    /// it can need one where a plain yes needs none. Empty when it needs none. Null when `always`
    /// is null or the question has ended.
    public let acceptsAlways: [ProofKind]?

    /// The question as the harness wrote it, for a chat that has only text: its first line, then
    /// each argument on a line of its own. A client that draws the arguments itself titles the
    /// question from `label` and `target`.
    public let summary: MarkedText

    /// The tool.
    public let tool: String

    /// A fixed name for what the call would do, the same names a step has. Example: `wrote_file`,
    /// `ran_command`. A client that does not know it, or gets null from a service older than this
    /// field, shows `tool`.
    public let label: String?

    /// What the call would touch, as the rules read it: a path, a command, an address. Its source
    /// is `model`. Null when the call names nothing in particular, and for a question asked before
    /// the service saved it.
    public let target: MarkedText?

    /// The account it would be made in, for a tool of a connected account.
    public let account: AskedAccount?

    /// What kind of change it is.
    public let actionClass: ActionClass

    /// Every argument, each with its marks.
    public let arguments: [Argument]

    /// The other changes the same question is put for, in the order they would run, after the one
    /// the fields above name. One answer is for all of them, and `shown` covers them all. Null for
    /// a question about one change.
    public let also: [AlsoAsked]?

    /// The changes the owner may write themselves before saying yes, one for each call that can be
    /// changed. Left out when none can.
    public let mayChange: [ChangeableCall]?

    /// Whether an undo would put it back.
    public let canUndo: Bool

    /// Whether it sends something off this Mac.
    public let outward: Bool

    /// Whether other people would see it, such as an email that is sent and not one that is only
    /// drafted. Null from a service older than this field.
    public let seenByOthers: Bool?

    /// The channel or the person it is sent to, when the call names them only by an id. Null for
    /// any other change, and from a service older than this field.
    public let goesTo: GoesTo?

    /// The id of the rule that asked.
    public let rule: String

    /// Why it asks, in the harness's words.
    public let ruleReason: MarkedText

    /// The hash of the exact action. An answer passes it back, so a yes can only be a yes to what
    /// was shown.
    public let shown: Hash

    /// The exact text a `signature` proof signs, when `accepts` lists `signature`. The service
    /// writes it from the question's id, its `shown` hash and its expiry.
    public let sign: String?

    /// The exact text a `signature` proof signs for a yes with `always`, when `accepts_always`
    /// lists `signature`. It is another text than `sign`, so a yes can never be made into an
    /// "always".
    public let signAlways: String?

    /// The exact text a `signature` proof signs for a yes with `read_only`, when `accepts` lists
    /// `signature` and `opens` asks for `change`.
    public let signReadOnly: String?

    /// The four digits a client that asks for a typed code shows and takes back, when `accepts`
    /// lists `code`. It is worked out from the question's id, as today, so it is no secret: it
    /// stops an accident and nothing more. The app never shows it.
    public let code: String?

    /// Where it was pushed. It is shown in the app wherever it was pushed.
    public let askedOn: Place

    /// An answer that is saved and that no worker has taken yet. Set only while the question is
    /// open. A client shows the answer as given and waiting, and offers no second one. A worker
    /// that turns the answer down clears it and leaves the question open for a new answer.
    public let answerWaiting: WaitingAnswer?

    /// The job, when a job's run asks.
    public let job: JobName?

    /// When a helper run asks, the session that started the helper, so that the question says whose
    /// it is.
    public let parent: SessionId?

    /// For a question that sets up a job: the job, its check and its first-look script, whole.
    public let proposesJob: JobDraft?

    /// For a push: the changed files, each one that can run code marked.
    public let changedFiles: [ChangedFile]?

    /// For a push: the start of the change, and the rest as a blob.
    public let change: MarkedText?

    /// How it ended. Null while it is open.
    public let ending: QuestionEnding?

    /// For a yes to a `strong` question: the kind of proof it came with. The proof itself is saved
    /// with the answer, so that a later service can check every such yes against the owner's key.
    public let answeredWith: ProofKind?

    /// For a signed yes: the id of the key that signed.
    public let answeredKey: String?

    /// Whether the owner changed what it asks for before saying yes. The fields above stay as it
    /// was asked.
    public let changed: Bool?

    /// When it ended.
    public let endedAt: Time?

    /// Where the answer came from.
    public let endedOn: Place?

    /// The change on one of Lamplighter's own pages its yes makes. Null for every other question.
    public let ownChange: OwnChange?

    /// Whether a yes deletes something for good. Null for a question saved before it said so.
    public let deletes: Bool?

    /// Makes the record from its fields.
    public init(id: QuestionId, session: SessionId, run: RunId, step: ItemId, at: Time, expiresAt: Time, level: ConfirmLevel, whyStrong: StrongReason? = nil, onlyOnMac: Bool? = nil, always: [String]? = nil, opens: DiskFolderAsked? = nil, accepts: [ProofKind], acceptsAlways: [ProofKind]? = nil, summary: MarkedText, tool: String, label: String? = nil, target: MarkedText? = nil, account: AskedAccount? = nil, actionClass: ActionClass, arguments: [Argument], also: [AlsoAsked]? = nil, mayChange: [ChangeableCall]? = nil, canUndo: Bool, outward: Bool, seenByOthers: Bool? = nil, goesTo: GoesTo? = nil, rule: String, ruleReason: MarkedText, shown: Hash, sign: String? = nil, signAlways: String? = nil, signReadOnly: String? = nil, code: String? = nil, askedOn: Place, answerWaiting: WaitingAnswer? = nil, job: JobName? = nil, parent: SessionId? = nil, proposesJob: JobDraft? = nil, changedFiles: [ChangedFile]? = nil, change: MarkedText? = nil, ending: QuestionEnding? = nil, answeredWith: ProofKind? = nil, answeredKey: String? = nil, changed: Bool? = nil, endedAt: Time? = nil, endedOn: Place? = nil, ownChange: OwnChange? = nil, deletes: Bool? = nil) {
        self.id = id
        self.session = session
        self.run = run
        self.step = step
        self.at = at
        self.expiresAt = expiresAt
        self.level = level
        self.whyStrong = whyStrong
        self.onlyOnMac = onlyOnMac
        self.always = always
        self.opens = opens
        self.accepts = accepts
        self.acceptsAlways = acceptsAlways
        self.summary = summary
        self.tool = tool
        self.label = label
        self.target = target
        self.account = account
        self.actionClass = actionClass
        self.arguments = arguments
        self.also = also
        self.mayChange = mayChange
        self.canUndo = canUndo
        self.outward = outward
        self.seenByOthers = seenByOthers
        self.goesTo = goesTo
        self.rule = rule
        self.ruleReason = ruleReason
        self.shown = shown
        self.sign = sign
        self.signAlways = signAlways
        self.signReadOnly = signReadOnly
        self.code = code
        self.askedOn = askedOn
        self.answerWaiting = answerWaiting
        self.job = job
        self.parent = parent
        self.proposesJob = proposesJob
        self.changedFiles = changedFiles
        self.change = change
        self.ending = ending
        self.answeredWith = answeredWith
        self.answeredKey = answeredKey
        self.changed = changed
        self.endedAt = endedAt
        self.endedOn = endedOn
        self.ownChange = ownChange
        self.deletes = deletes
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case session
        case run
        case step
        case at
        case expiresAt = "expires_at"
        case level
        case whyStrong = "why_strong"
        case onlyOnMac = "only_on_mac"
        case always
        case opens
        case accepts
        case acceptsAlways = "accepts_always"
        case summary
        case tool
        case label
        case target
        case account
        case actionClass = "action_class"
        case arguments
        case also
        case mayChange = "may_change"
        case canUndo = "can_undo"
        case outward
        case seenByOthers = "seen_by_others"
        case goesTo = "goes_to"
        case rule
        case ruleReason = "rule_reason"
        case shown
        case sign
        case signAlways = "sign_always"
        case signReadOnly = "sign_read_only"
        case code
        case askedOn = "asked_on"
        case answerWaiting = "answer_waiting"
        case job
        case parent
        case proposesJob = "proposes_job"
        case changedFiles = "changed_files"
        case change
        case ending
        case answeredWith = "answered_with"
        case answeredKey = "answered_key"
        case changed
        case endedAt = "ended_at"
        case endedOn = "ended_on"
        case ownChange = "own_change"
        case deletes
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(QuestionId.self, forKey: .id)
        self.session = try container.decode(SessionId.self, forKey: .session)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.step = try container.decode(ItemId.self, forKey: .step)
        self.at = try container.decode(Time.self, forKey: .at)
        self.expiresAt = try container.decode(Time.self, forKey: .expiresAt)
        self.level = try container.decode(ConfirmLevel.self, forKey: .level)
        self.whyStrong = try container.decodeIfPresent(StrongReason.self, forKey: .whyStrong)
        self.onlyOnMac = try container.decodeIfPresent(Bool.self, forKey: .onlyOnMac)
        self.always = try container.decodeIfPresent([String].self, forKey: .always)
        self.opens = try container.decodeIfPresent(DiskFolderAsked.self, forKey: .opens)
        self.accepts = try container.decode([ProofKind].self, forKey: .accepts)
        self.acceptsAlways = try container.decodeIfPresent([ProofKind].self, forKey: .acceptsAlways)
        self.summary = try container.decode(MarkedText.self, forKey: .summary)
        self.tool = try container.decode(String.self, forKey: .tool)
        self.label = try container.decodeIfPresent(String.self, forKey: .label)
        self.target = try container.decodeIfPresent(MarkedText.self, forKey: .target)
        self.account = try container.decodeIfPresent(AskedAccount.self, forKey: .account)
        self.actionClass = try container.decode(ActionClass.self, forKey: .actionClass)
        self.arguments = try container.decode([Argument].self, forKey: .arguments)
        self.also = try container.decodeIfPresent([AlsoAsked].self, forKey: .also)
        self.mayChange = try container.decodeIfPresent([ChangeableCall].self, forKey: .mayChange)
        self.canUndo = try container.decode(Bool.self, forKey: .canUndo)
        self.outward = try container.decode(Bool.self, forKey: .outward)
        self.seenByOthers = try container.decodeIfPresent(Bool.self, forKey: .seenByOthers)
        self.goesTo = try container.decodeIfPresent(GoesTo.self, forKey: .goesTo)
        self.rule = try container.decode(String.self, forKey: .rule)
        self.ruleReason = try container.decode(MarkedText.self, forKey: .ruleReason)
        self.shown = try container.decode(Hash.self, forKey: .shown)
        self.sign = try container.decodeIfPresent(String.self, forKey: .sign)
        self.signAlways = try container.decodeIfPresent(String.self, forKey: .signAlways)
        self.signReadOnly = try container.decodeIfPresent(String.self, forKey: .signReadOnly)
        self.code = try container.decodeIfPresent(String.self, forKey: .code)
        self.askedOn = try container.decode(Place.self, forKey: .askedOn)
        self.answerWaiting = try container.decodeIfPresent(WaitingAnswer.self, forKey: .answerWaiting)
        self.job = try container.decodeIfPresent(JobName.self, forKey: .job)
        self.parent = try container.decodeIfPresent(SessionId.self, forKey: .parent)
        self.proposesJob = try container.decodeIfPresent(JobDraft.self, forKey: .proposesJob)
        self.changedFiles = try container.decodeIfPresent([ChangedFile].self, forKey: .changedFiles)
        self.change = try container.decodeIfPresent(MarkedText.self, forKey: .change)
        self.ending = try container.decodeIfPresent(QuestionEnding.self, forKey: .ending)
        self.answeredWith = try container.decodeIfPresent(ProofKind.self, forKey: .answeredWith)
        self.answeredKey = try container.decodeIfPresent(String.self, forKey: .answeredKey)
        self.changed = try container.decodeIfPresent(Bool.self, forKey: .changed)
        self.endedAt = try container.decodeIfPresent(Time.self, forKey: .endedAt)
        self.endedOn = try container.decodeIfPresent(Place.self, forKey: .endedOn)
        self.ownChange = try container.decodeIfPresent(OwnChange.self, forKey: .ownChange)
        self.deletes = try container.decodeIfPresent(Bool.self, forKey: .deletes)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("question", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(session, forKey: .session)
        try container.encode(run, forKey: .run)
        try container.encode(step, forKey: .step)
        try container.encode(at, forKey: .at)
        try container.encode(expiresAt, forKey: .expiresAt)
        try container.encode(level, forKey: .level)
        try container.encodeIfPresent(whyStrong, forKey: .whyStrong)
        try container.encodeIfPresent(onlyOnMac, forKey: .onlyOnMac)
        try container.encodeIfPresent(always, forKey: .always)
        try container.encodeIfPresent(opens, forKey: .opens)
        try container.encode(accepts, forKey: .accepts)
        try container.encodeIfPresent(acceptsAlways, forKey: .acceptsAlways)
        try container.encode(summary, forKey: .summary)
        try container.encode(tool, forKey: .tool)
        try container.encodeIfPresent(label, forKey: .label)
        try container.encodeIfPresent(target, forKey: .target)
        try container.encodeIfPresent(account, forKey: .account)
        try container.encode(actionClass, forKey: .actionClass)
        try container.encode(arguments, forKey: .arguments)
        try container.encodeIfPresent(also, forKey: .also)
        try container.encodeIfPresent(mayChange, forKey: .mayChange)
        try container.encode(canUndo, forKey: .canUndo)
        try container.encode(outward, forKey: .outward)
        try container.encodeIfPresent(seenByOthers, forKey: .seenByOthers)
        try container.encodeIfPresent(goesTo, forKey: .goesTo)
        try container.encode(rule, forKey: .rule)
        try container.encode(ruleReason, forKey: .ruleReason)
        try container.encode(shown, forKey: .shown)
        try container.encodeIfPresent(sign, forKey: .sign)
        try container.encodeIfPresent(signAlways, forKey: .signAlways)
        try container.encodeIfPresent(signReadOnly, forKey: .signReadOnly)
        try container.encodeIfPresent(code, forKey: .code)
        try container.encode(askedOn, forKey: .askedOn)
        try container.encodeIfPresent(answerWaiting, forKey: .answerWaiting)
        try container.encodeIfPresent(job, forKey: .job)
        try container.encodeIfPresent(parent, forKey: .parent)
        try container.encodeIfPresent(proposesJob, forKey: .proposesJob)
        try container.encodeIfPresent(changedFiles, forKey: .changedFiles)
        try container.encodeIfPresent(change, forKey: .change)
        try container.encodeIfPresent(ending, forKey: .ending)
        try container.encodeIfPresent(answeredWith, forKey: .answeredWith)
        try container.encodeIfPresent(answeredKey, forKey: .answeredKey)
        try container.encodeIfPresent(changed, forKey: .changed)
        try container.encodeIfPresent(endedAt, forKey: .endedAt)
        try container.encodeIfPresent(endedOn, forKey: .endedOn)
        try container.encodeIfPresent(ownChange, forKey: .ownChange)
        try container.encodeIfPresent(deletes, forKey: .deletes)
    }
}

/// One more change that a question is put for, beside its first.
public struct AlsoAsked: Codable, Sendable, Equatable {
    /// The step that asks.
    public let step: ItemId

    /// The tool.
    public let tool: String

    /// A fixed name for what the call would do, as in `Question`.
    public let label: String?

    /// What the call would touch, as in `Question`.
    public let target: MarkedText?

    /// The account it would be made in, for a tool of a connected account.
    public let account: AskedAccount?

    /// What kind of change it is.
    public let actionClass: ActionClass

    /// Every argument, each with its marks.
    public let arguments: [Argument]

    /// Whether an undo would put it back.
    public let canUndo: Bool

    /// Whether it sends something off this Mac.
    public let outward: Bool

    /// Whether other people would see it, as in `Question`.
    public let seenByOthers: Bool?

    /// The channel or the person it is sent to, as in `Question`.
    public let goesTo: GoesTo?

    /// Makes the record from its fields.
    public init(step: ItemId, tool: String, label: String? = nil, target: MarkedText? = nil, account: AskedAccount? = nil, actionClass: ActionClass, arguments: [Argument], canUndo: Bool, outward: Bool, seenByOthers: Bool? = nil, goesTo: GoesTo? = nil) {
        self.step = step
        self.tool = tool
        self.label = label
        self.target = target
        self.account = account
        self.actionClass = actionClass
        self.arguments = arguments
        self.canUndo = canUndo
        self.outward = outward
        self.seenByOthers = seenByOthers
        self.goesTo = goesTo
    }

    private enum CodingKeys: String, CodingKey {
        case step
        case tool
        case label
        case target
        case account
        case actionClass = "action_class"
        case arguments
        case canUndo = "can_undo"
        case outward
        case seenByOthers = "seen_by_others"
        case goesTo = "goes_to"
    }
}

/// Where a message is sent, by an id that a person cannot read. The service asked for the name as
/// it put the question.
public struct GoesTo: Codable, Sendable, Equatable {
    /// The id, as the call names it. A client shows `name` only beside this very id, since the
    /// owner may write another.
    public let id: String

    /// What it is called now, such as `#launch`, or a person's name and handle. Its source is
    /// `outside`. Null when it could not be read.
    public let name: MarkedText?

    /// Makes the record from its fields.
    public init(id: String, name: MarkedText? = nil) {
        self.id = id
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case name
    }
}

/// An answer to a question that is saved and waits for a worker. A worker carries one session at a
/// time, so when it is busy with another session the answer waits, and the question closes when the
/// worker takes it.
public struct WaitingAnswer: Codable, Sendable, Equatable {
    /// The answer that is saved.
    public let answer: Answer

    /// When it was saved.
    public let at: Time

    /// Makes the record from its fields.
    public init(answer: Answer, at: Time) {
        self.answer = answer
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case answer
        case at
    }
}

/// The account a question's action would be made in, as it was when it was asked.
public struct AskedAccount: Codable, Sendable, Equatable {
    /// Its id, as `connector.list` gives it.
    public let id: String

    /// What its app is called, such as Google Calendar.
    public let app: String

    /// What the owner called it.
    public let name: String

    /// Whose it is, as its service says.
    public let address: String?

    /// Why this one. Left out when the app has no other, or the job was given it by name.
    public let why: AccountWhy?

    /// Makes the record from its fields.
    public init(id: String, app: String, name: String, address: String? = nil, why: AccountWhy? = nil) {
        self.id = id
        self.app = app
        self.name = name
        self.address = address
        self.why = why
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case app
        case name
        case address
        case why
    }
}

/// How one change of a question may be changed before the yes.
public struct ChangeableCall: Codable, Sendable, Equatable {
    /// The step that asks for it.
    public let step: ItemId

    /// The arguments that take a new value. The value now is the question's own.
    public let arguments: [ChangeableArgument]

    /// The other accounts it could be made in.
    public let accounts: [AskedAccount]

    /// Makes the record from its fields.
    public init(step: ItemId, arguments: [ChangeableArgument], accounts: [AskedAccount]) {
        self.step = step
        self.arguments = arguments
        self.accounts = accounts
    }

    private enum CodingKeys: String, CodingKey {
        case step
        case arguments
        case accounts
    }
}

/// An argument the owner may write themselves.
public struct ChangeableArgument: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// How a new value is written.
    public let form: ArgumentForm

    /// Makes the record from its fields.
    public init(name: String, form: ArgumentForm) {
        self.name = name
        self.form = form
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case form
    }
}

/// What the owner changed in one change of a question.
public struct CallChanges: Codable, Sendable, Equatable {
    /// The step that asks for it.
    public let step: ItemId

    /// The arguments with a new value.
    public let arguments: [ChangedArgument]

    /// The id of the account to make it in, when it is another.
    public let account: String?

    /// Leave this one out: the rest are said yes to, and this one no. Only where the question is
    /// put for several, never for all of them, and with nothing else changed in it.
    public let leaveOut: Bool?

    /// Makes the record from its fields.
    public init(step: ItemId, arguments: [ChangedArgument], account: String? = nil, leaveOut: Bool? = nil) {
        self.step = step
        self.arguments = arguments
        self.account = account
        self.leaveOut = leaveOut
    }

    private enum CodingKeys: String, CodingKey {
        case step
        case arguments
        case account
        case leaveOut = "leave_out"
    }
}

/// An argument's new value.
public struct ChangedArgument: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// The value, written in the argument's form.
    public let text: String

    /// Makes the record from its fields.
    public init(name: String, text: String) {
        self.name = name
        self.text = text
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case text
    }
}

/// One thing a check looked at.
public struct Evidence: Codable, Sendable, Equatable {
    /// `output`, `value`, `event`, `blob` or `note`.
    public let evidenceKind: String

    /// What it saw.
    public let text: MarkedText

    /// The event or blob it points at.
    public let ref: String?

    /// Makes the record from its fields.
    public init(evidenceKind: String, text: MarkedText, ref: String? = nil) {
        self.evidenceKind = evidenceKind
        self.text = text
        self.ref = ref
    }

    private enum CodingKeys: String, CodingKey {
        case evidenceKind = "evidence_kind"
        case text
        case ref
    }
}

/// A check's answer about one run, with what it rests on. It follows the code's `CheckVerdict`.
public struct Verdict: Codable, Sendable, Equatable {
    /// Pass, fail or unknown.
    public let outcome: CheckOutcome

    /// How much a pass is worth.
    public let strength: CheckStrength

    /// Whether the check has been tested.
    public let measured: CheckMeasured

    /// The check's id. `claims` is the built-in check of the reply's claims against the record.
    public let check: String

    /// The exact version of the check that ran.
    public let checkHash: Hash

    /// Whether the check read outside text.
    public let readOutside: Bool

    /// What it rests on.
    public let evidence: [Evidence]

    /// Makes the record from its fields.
    public init(outcome: CheckOutcome, strength: CheckStrength, measured: CheckMeasured, check: String, checkHash: Hash, readOutside: Bool, evidence: [Evidence]) {
        self.outcome = outcome
        self.strength = strength
        self.measured = measured
        self.check = check
        self.checkHash = checkHash
        self.readOutside = readOutside
        self.evidence = evidence
    }

    private enum CodingKeys: String, CodingKey {
        case outcome
        case strength
        case measured
        case check
        case checkHash = "check_hash"
        case readOutside = "read_outside"
        case evidence
    }
}

/// What a repository's own tests said of a coding session's copy.
public struct TestsResult: Codable, Sendable, Equatable {
    /// `pass` when they passed, `fail` when they failed or could not be trusted, `unknown` when
    /// they did not finish.
    public let outcome: CheckOutcome

    /// The harness's sentence on the changed lines no test ran, when the tests passed, or on why no
    /// test ran. Its source is `harness`.
    public let said: MarkedText?

    /// Makes the record from its fields.
    public init(outcome: CheckOutcome, said: MarkedText? = nil) {
        self.outcome = outcome
        self.said = said
    }

    private enum CodingKeys: String, CodingKey {
        case outcome
        case said
    }
}

/// The limit a run stopped at.
public struct LimitHit: Codable, Sendable, Equatable {
    /// Which limit: steps, seconds, tokens or money of the run, or the day's in dollars or runs.
    public let limit: String

    /// How much was used.
    public let used: Int

    /// How much was allowed.
    public let allowed: Int

    /// For a day's limit, when the count starts again.
    public let resetsAt: Time?

    /// Makes the record from its fields.
    public init(limit: String, used: Int, allowed: Int, resetsAt: Time? = nil) {
        self.limit = limit
        self.used = used
        self.allowed = allowed
        self.resetsAt = resetsAt
    }

    private enum CodingKeys: String, CodingKey {
        case limit
        case used
        case allowed
        case resetsAt = "resets_at"
    }
}

/// What a run used. It follows the code's `RunSummary`.
public struct RunTotals: Codable, Sendable, Equatable {
    /// Model calls.
    public let steps: Int

    /// Tool calls.
    public let toolCalls: Int

    /// Tokens sent, cached or not.
    public let tokensIn: Int

    /// Of those, read from the model's cache of an earlier call. Null from a service that does not
    /// say.
    public let tokensCached: Int?

    /// Of the tokens sent, stored in the model's cache for a later call. Null from a service that
    /// does not say.
    public let tokensCacheWritten: Int?

    /// Tokens received.
    public let tokensOut: Int

    /// What it cost, with what its helpers cost once they report. Null when a model it called has
    /// no price, as the model on this Mac.
    public let cost: Money?

    /// The sum of the priced calls, and of what its helpers cost.
    public let costAtLeast: Money

    /// What it would have cost with no cache, less what it cost. Below zero when it stored more
    /// than it reused. Null with no price, or when the run cost nothing.
    public let cacheSaved: Money?

    /// The models it called, in order of first use.
    public let models: [String]

    /// Whether it moved from the model on this Mac to a paid one.
    public let movedUp: Bool

    /// The model that took over, when the first model it could use was not up or could not finish.
    public let tookOver: String?

    /// The skills it loaded.
    public let skills: [SkillName]

    /// Makes the record from its fields.
    public init(steps: Int, toolCalls: Int, tokensIn: Int, tokensCached: Int? = nil, tokensCacheWritten: Int? = nil, tokensOut: Int, cost: Money? = nil, costAtLeast: Money, cacheSaved: Money? = nil, models: [String], movedUp: Bool, tookOver: String? = nil, skills: [SkillName]) {
        self.steps = steps
        self.toolCalls = toolCalls
        self.tokensIn = tokensIn
        self.tokensCached = tokensCached
        self.tokensCacheWritten = tokensCacheWritten
        self.tokensOut = tokensOut
        self.cost = cost
        self.costAtLeast = costAtLeast
        self.cacheSaved = cacheSaved
        self.models = models
        self.movedUp = movedUp
        self.tookOver = tookOver
        self.skills = skills
    }

    private enum CodingKeys: String, CodingKey {
        case steps
        case toolCalls = "tool_calls"
        case tokensIn = "tokens_in"
        case tokensCached = "tokens_cached"
        case tokensCacheWritten = "tokens_cache_written"
        case tokensOut = "tokens_out"
        case cost
        case costAtLeast = "cost_at_least"
        case cacheSaved = "cache_saved"
        case models
        case movedUp = "moved_up"
        case tookOver = "took_over"
        case skills
    }
}

/// One reason a pass is worth a second look, with the place to look.
public struct SecondLook: Codable, Sendable, Equatable {
    /// The reason.
    public let reason: SecondLookReason

    /// One line in the harness's words. Example: "Passed after 1 repair."
    public let line: MarkedText

    /// The step to open, when the reason is about one.
    public let step: ItemId?

    /// Makes the record from its fields.
    public init(reason: SecondLookReason, line: MarkedText, step: ItemId? = nil) {
        self.reason = reason
        self.line = line
        self.step = step
    }

    private enum CodingKeys: String, CodingKey {
        case reason
        case line
        case step
    }
}

/// One run: what started it, how it stands, how it ended and what a check said.
public struct Run: Codable, Sendable, Equatable {
    /// Its id.
    public let id: RunId

    /// Its session.
    public let session: SessionId

    /// What started it.
    public let trigger: RunTrigger

    /// Which try this is. Above 1 after a repair or a retry.
    public let attempt: Int

    /// Where it stands.
    public let state: RunState

    /// When it began.
    public let startedAt: Time

    /// When it first had a model to call. Null until then: a run waits for a model that is being
    /// downloaded.
    public let modelChosenAt: Time?

    /// When it ended.
    public let endedAt: Time?

    /// How it ended.
    public let reason: RunReason?

    /// The harness's sentence for how it ended.
    public let detail: MarkedText?

    /// What kept it from an answer, when it failed for want of a model that could give one.
    public let trouble: RunTrouble?

    /// The limit it stopped at, when it did.
    public let limit: LimitHit?

    /// The check that will judge it, known from its start.
    public let check: String?

    /// The check's verdict. Null while it runs. A run with no check has outcome `unknown`.
    public let verdict: Verdict?

    /// What the tests the run itself ran said of the copy, as the run left it. Null when it ran
    /// none, or changed the copy after them.
    public let tests: TestsResult?

    /// How a job's own run said the job went, set at its end. Null for any other run, and for one
    /// that never said.
    public let jobEnding: JobEnding?

    /// True when the reply says it changed something and the record of the run holds no change.
    /// False says only that no such claim was found, not that the reply is right.
    public let differs: Bool

    /// Whether it was kept on this Mac.
    public let keptHere: Bool

    /// The permission mode it ran under.
    public let mode: PermissionMode

    /// How much its model thought. Null for a model with no such choice, and until it is first
    /// asked.
    public let thinking: Thinking?

    /// How long its answer was to be.
    public let answers: AnswerStyle

    /// The config it ran with.
    public let config: ConfigId

    /// The code it ran with.
    public let codeRevision: String

    /// What it used so far.
    public let totals: RunTotals?

    /// How many changes the action ledger holds for it.
    public let changes: Int

    /// Whether any of them can be put back.
    public let canUndo: Bool

    /// Why this pass is worth a second look. Empty for most passes, and always empty for a run that
    /// did not pass: a failed or unchecked run already needs the owner. Worked out once, when the
    /// run ends, and saved with its verdict. A later change to the list of reasons does not change
    /// an old run. New to build.
    public let secondLook: [SecondLook]

    /// The owner's "seen" mark, for a run that could not be checked or one worth a second look. New
    /// to build.
    public let seen: Bool

    /// The owner's label from the audit: `right` or `wrong`.
    public let label: String?

    /// The job, for a job's run.
    public let job: JobName?

    /// Its trace's id in the trace viewer, when traces are on.
    public let trace: String?

    /// Makes the record from its fields.
    public init(id: RunId, session: SessionId, trigger: RunTrigger, attempt: Int, state: RunState, startedAt: Time, modelChosenAt: Time? = nil, endedAt: Time? = nil, reason: RunReason? = nil, detail: MarkedText? = nil, trouble: RunTrouble? = nil, limit: LimitHit? = nil, check: String? = nil, verdict: Verdict? = nil, tests: TestsResult? = nil, jobEnding: JobEnding? = nil, differs: Bool, keptHere: Bool, mode: PermissionMode, thinking: Thinking? = nil, answers: AnswerStyle, config: ConfigId, codeRevision: String, totals: RunTotals? = nil, changes: Int, canUndo: Bool, secondLook: [SecondLook], seen: Bool, label: String? = nil, job: JobName? = nil, trace: String? = nil) {
        self.id = id
        self.session = session
        self.trigger = trigger
        self.attempt = attempt
        self.state = state
        self.startedAt = startedAt
        self.modelChosenAt = modelChosenAt
        self.endedAt = endedAt
        self.reason = reason
        self.detail = detail
        self.trouble = trouble
        self.limit = limit
        self.check = check
        self.verdict = verdict
        self.tests = tests
        self.jobEnding = jobEnding
        self.differs = differs
        self.keptHere = keptHere
        self.mode = mode
        self.thinking = thinking
        self.answers = answers
        self.config = config
        self.codeRevision = codeRevision
        self.totals = totals
        self.changes = changes
        self.canUndo = canUndo
        self.secondLook = secondLook
        self.seen = seen
        self.label = label
        self.job = job
        self.trace = trace
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case session
        case trigger
        case attempt
        case state
        case startedAt = "started_at"
        case modelChosenAt = "model_chosen_at"
        case endedAt = "ended_at"
        case reason
        case detail
        case trouble
        case limit
        case check
        case verdict
        case tests
        case jobEnding = "job_ending"
        case differs
        case keptHere = "kept_here"
        case mode
        case thinking
        case answers
        case config
        case codeRevision = "code_revision"
        case totals
        case changes
        case canUndo = "can_undo"
        case secondLook = "second_look"
        case seen
        case label
        case job
        case trace
    }
}

/// One action of a run as the action ledger has it.
public struct ActionRow: Codable, Sendable, Equatable {
    /// Its row.
    public let effect: EffectId

    /// The step that made it.
    public let step: ItemId

    /// The tool.
    public let tool: String

    /// What kind of change it is.
    public let actionClass: ActionClass

    /// What it touched: a path, an address, a recipient.
    public let target: MarkedText

    /// For a command, the command line.
    public let command: MarkedText?

    /// Where it stands.
    public let state: EffectState

    /// Whether it sent something off this Mac.
    public let outward: Bool

    /// Whether someone else can see what it did.
    public let seenByOthers: Bool

    /// How many paths it changed in the work folder.
    public let paths: Int

    /// What is so now on one of Lamplighter's own pages, when it changed one. Null for any other
    /// action.
    public let ownChange: OwnChange?

    /// Makes the record from its fields.
    public init(effect: EffectId, step: ItemId, tool: String, actionClass: ActionClass, target: MarkedText, command: MarkedText? = nil, state: EffectState, outward: Bool, seenByOthers: Bool, paths: Int, ownChange: OwnChange? = nil) {
        self.effect = effect
        self.step = step
        self.tool = tool
        self.actionClass = actionClass
        self.target = target
        self.command = command
        self.state = state
        self.outward = outward
        self.seenByOthers = seenByOthers
        self.paths = paths
        self.ownChange = ownChange
    }

    private enum CodingKeys: String, CodingKey {
        case effect
        case step
        case tool
        case actionClass = "action_class"
        case target
        case command
        case state
        case outward
        case seenByOthers = "seen_by_others"
        case paths
        case ownChange = "own_change"
    }
}

/// What one path was at one moment.
public struct PathState: Codable, Sendable, Equatable {
    /// `dir`, `file`, `link` or `other`.
    public let pathKind: String

    /// A file's hash.
    public let hash: Hash?

    /// A file's contents, when they were saved.
    public let body: BlobRef?

    /// Where a link points.
    public let to: String?

    /// Makes the record from its fields.
    public init(pathKind: String, hash: Hash? = nil, body: BlobRef? = nil, to: String? = nil) {
        self.pathKind = pathKind
        self.hash = hash
        self.body = body
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case pathKind = "path_kind"
        case hash
        case body
        case to
    }
}

/// One path an action changed.
public struct PathChange: Codable, Sendable, Equatable {
    /// The path, inside the work folder.
    public let path: String

    /// What it was. Null when it did not exist.
    public let before: PathState?

    /// What it became. Null when it was removed.
    public let after: PathState?

    /// Makes the record from its fields.
    public init(path: String, before: PathState? = nil, after: PathState? = nil) {
        self.path = path
        self.before = before
        self.after = after
    }

    private enum CodingKeys: String, CodingKey {
        case path
        case before
        case after
    }
}

/// One tool call of a run. The client writes its plain words from `label`, never from anything the
/// model said.
public struct StepItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// Its run.
    public let run: RunId

    /// When the call was saved.
    public let at: Time

    /// When its result was saved.
    public let endedAt: Time?

    /// Which model call of the run it belongs to, from 1.
    public let step: Int

    /// The tool, as the code names it.
    public let tool: String

    /// A fixed name for what this call did, built from the saved call. Example: `searched_files`,
    /// `edited_file`, `ran_command`. A client that does not know it shows `tool`.
    public let label: String

    /// What it touched.
    public let target: MarkedText?

    /// What the call asked for, when `target` does not say it: a command, or the words searched
    /// for. Its first 200 characters, as the model wrote them. Null when nothing more can be said.
    public let askedFor: MarkedText?

    /// The size of its result: matches found, lines read, bytes written.
    public let size: Int?

    /// What kind of change it is.
    public let actionClass: ActionClass

    /// Whether it sends something off this Mac.
    public let outward: Bool

    /// What the rules decided.
    public let decision: Decision

    /// Whether the owner changed the call before saying yes to it. The step then says what ran.
    public let changed: Bool?

    /// The id of the rule that decided.
    public let rule: String

    /// Why, in the harness's words.
    public let ruleReason: MarkedText

    /// Where it stands.
    public let state: StepState

    /// Whether its result is outside text.
    public let readOutside: Bool

    /// Whether the detector flagged its result as a likely instruction to the agent.
    public let flagged: Bool

    /// The helper session it started, when it started one.
    public let helper: SessionId?

    /// What the model wrote before the calls of this step's model call. Only the first of those
    /// calls to become a step has it, so a client draws it once, above that step. Null when the
    /// model wrote nothing.
    public let said: MarkedText?

    /// What the call passed over. Shown to the owner alone. Null when it passed over nothing.
    public let leftOut: [LeftOutThing]?

    /// Rows and buttons that open pages, from a look at one or a change only the owner can make.
    /// Null when there are none.
    public let pages: [PageLink]?

    /// The artifact it made or changed. Null when it saved none.
    public let artifact: ArtifactId?

    /// Makes the record from its fields.
    public init(id: ItemId, run: RunId, at: Time, endedAt: Time? = nil, step: Int, tool: String, label: String, target: MarkedText? = nil, askedFor: MarkedText? = nil, size: Int? = nil, actionClass: ActionClass, outward: Bool, decision: Decision, changed: Bool? = nil, rule: String, ruleReason: MarkedText, state: StepState, readOutside: Bool, flagged: Bool, helper: SessionId? = nil, said: MarkedText? = nil, leftOut: [LeftOutThing]? = nil, pages: [PageLink]? = nil, artifact: ArtifactId? = nil) {
        self.id = id
        self.run = run
        self.at = at
        self.endedAt = endedAt
        self.step = step
        self.tool = tool
        self.label = label
        self.target = target
        self.askedFor = askedFor
        self.size = size
        self.actionClass = actionClass
        self.outward = outward
        self.decision = decision
        self.changed = changed
        self.rule = rule
        self.ruleReason = ruleReason
        self.state = state
        self.readOutside = readOutside
        self.flagged = flagged
        self.helper = helper
        self.said = said
        self.leftOut = leftOut
        self.pages = pages
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case run
        case at
        case endedAt = "ended_at"
        case step
        case tool
        case label
        case target
        case askedFor = "asked_for"
        case size
        case actionClass = "action_class"
        case outward
        case decision
        case changed
        case rule
        case ruleReason = "rule_reason"
        case state
        case readOutside = "read_outside"
        case flagged
        case helper
        case said
        case leftOut = "left_out"
        case pages
        case artifact
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.run = try container.decode(RunId.self, forKey: .run)
        self.at = try container.decode(Time.self, forKey: .at)
        self.endedAt = try container.decodeIfPresent(Time.self, forKey: .endedAt)
        self.step = try container.decode(Int.self, forKey: .step)
        self.tool = try container.decode(String.self, forKey: .tool)
        self.label = try container.decode(String.self, forKey: .label)
        self.target = try container.decodeIfPresent(MarkedText.self, forKey: .target)
        self.askedFor = try container.decodeIfPresent(MarkedText.self, forKey: .askedFor)
        self.size = try container.decodeIfPresent(Int.self, forKey: .size)
        self.actionClass = try container.decode(ActionClass.self, forKey: .actionClass)
        self.outward = try container.decode(Bool.self, forKey: .outward)
        self.decision = try container.decode(Decision.self, forKey: .decision)
        self.changed = try container.decodeIfPresent(Bool.self, forKey: .changed)
        self.rule = try container.decode(String.self, forKey: .rule)
        self.ruleReason = try container.decode(MarkedText.self, forKey: .ruleReason)
        self.state = try container.decode(StepState.self, forKey: .state)
        self.readOutside = try container.decode(Bool.self, forKey: .readOutside)
        self.flagged = try container.decode(Bool.self, forKey: .flagged)
        self.helper = try container.decodeIfPresent(SessionId.self, forKey: .helper)
        self.said = try container.decodeIfPresent(MarkedText.self, forKey: .said)
        self.leftOut = try container.decodeIfPresent([LeftOutThing].self, forKey: .leftOut)
        self.pages = try container.decodeIfPresent([PageLink].self, forKey: .pages)
        self.artifact = try container.decodeIfPresent(ArtifactId.self, forKey: .artifact)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("step", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(run, forKey: .run)
        try container.encode(at, forKey: .at)
        try container.encodeIfPresent(endedAt, forKey: .endedAt)
        try container.encode(step, forKey: .step)
        try container.encode(tool, forKey: .tool)
        try container.encode(label, forKey: .label)
        try container.encodeIfPresent(target, forKey: .target)
        try container.encodeIfPresent(askedFor, forKey: .askedFor)
        try container.encodeIfPresent(size, forKey: .size)
        try container.encode(actionClass, forKey: .actionClass)
        try container.encode(outward, forKey: .outward)
        try container.encode(decision, forKey: .decision)
        try container.encodeIfPresent(changed, forKey: .changed)
        try container.encode(rule, forKey: .rule)
        try container.encode(ruleReason, forKey: .ruleReason)
        try container.encode(state, forKey: .state)
        try container.encode(readOutside, forKey: .readOutside)
        try container.encode(flagged, forKey: .flagged)
        try container.encodeIfPresent(helper, forKey: .helper)
        try container.encodeIfPresent(said, forKey: .said)
        try container.encodeIfPresent(leftOut, forKey: .leftOut)
        try container.encodeIfPresent(pages, forKey: .pages)
        try container.encodeIfPresent(artifact, forKey: .artifact)
    }
}

/// An undo that was agreed, and what it put back.
public struct UndoItem: Codable, Sendable, Equatable {
    /// Its id.
    public let id: ItemId

    /// When it was saved.
    public let at: Time

    /// How many actions the plan covered.
    public let planned: Int

    /// The actions put back so far.
    public let undone: [EffectId]

    /// False while it is still putting things back, or when a kill cut it off.
    public let finished: Bool

    /// Makes the record from its fields.
    public init(id: ItemId, at: Time, planned: Int, undone: [EffectId], finished: Bool) {
        self.id = id
        self.at = at
        self.planned = planned
        self.undone = undone
        self.finished = finished
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case at
        case planned
        case undone
        case finished
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(ItemId.self, forKey: .id)
        self.at = try container.decode(Time.self, forKey: .at)
        self.planned = try container.decode(Int.self, forKey: .planned)
        self.undone = try container.decode([EffectId].self, forKey: .undone)
        self.finished = try container.decode(Bool.self, forKey: .finished)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("undo", forKey: .kind)
        try container.encode(id, forKey: .id)
        try container.encode(at, forKey: .at)
        try container.encode(planned, forKey: .planned)
        try container.encode(undone, forKey: .undone)
        try container.encode(finished, forKey: .finished)
    }
}

/// A reminder a run put in the owner's Reminders, as its line says it.
public struct ReminderSet: Codable, Sendable, Equatable {
    /// What it reminds them of.
    public let title: MarkedText

    /// Its day, as 2026-12-28. Null for one with no time, which never rings.
    public let day: String?

    /// Its time where the owner is, as 12:30. Null for the whole day.
    public let time: String?

    /// How often it comes again, or null for once.
    public let repeats: ReminderRepeat?

    /// Makes the record from its fields.
    public init(title: MarkedText, day: String? = nil, time: String? = nil, repeats: ReminderRepeat? = nil) {
        self.title = title
        self.day = day
        self.time = time
        self.repeats = repeats
    }

    private enum CodingKeys: String, CodingKey {
        case title
        case day
        case time
        case repeats
    }
}

/// What the plan does with one action.
public struct UndoLine: Codable, Sendable, Equatable {
    /// The action.
    public let effect: EffectId

    /// Its tool.
    public let tool: String

    /// What it touched.
    public let target: MarkedText

    /// For a command, the command line.
    public let command: MarkedText?

    /// What happens to it.
    public let heading: UndoHeading

    /// Why it cannot be undone, or is left alone.
    public let reason: MarkedText?

    /// The paths it would put back.
    public let paths: [PathChange]

    /// True when it is put right by a second action, not by restoring files.
    public let makesUp: Bool

    /// When `makes_up` and it will be undone: the call the owner's yes allows, as its server, its
    /// tool and its arguments. The arguments hold values read from the server, so it is outside
    /// text.
    public let makesUpBy: MarkedText?

    /// The owner's note on that call, from the connector's undo rule, when it has one.
    public let makesUpNote: MarkedText?

    /// True when the state before it is not known for sure.
    public let unsure: Bool

    /// The reminder the action set, when it set one that will be taken out again. Such a line has
    /// false for `makes_up`: the reminder is gone after it, as if it was never set.
    public let reminder: ReminderSet?

    /// The name of the check that is put back as it was, when the action changed one. Such a line
    /// has false for `makes_up`.
    public let check: MarkedText?

    /// The change on one of Lamplighter's own pages, when it was one. Such a line has false for
    /// `makes_up`. An undo that gives Lamplighter more power again takes the stronger confirmation.
    public let ownChange: OwnChange?

    /// Makes the record from its fields.
    public init(effect: EffectId, tool: String, target: MarkedText, command: MarkedText? = nil, heading: UndoHeading, reason: MarkedText? = nil, paths: [PathChange], makesUp: Bool, makesUpBy: MarkedText? = nil, makesUpNote: MarkedText? = nil, unsure: Bool, reminder: ReminderSet? = nil, check: MarkedText? = nil, ownChange: OwnChange? = nil) {
        self.effect = effect
        self.tool = tool
        self.target = target
        self.command = command
        self.heading = heading
        self.reason = reason
        self.paths = paths
        self.makesUp = makesUp
        self.makesUpBy = makesUpBy
        self.makesUpNote = makesUpNote
        self.unsure = unsure
        self.reminder = reminder
        self.check = check
        self.ownChange = ownChange
    }

    private enum CodingKeys: String, CodingKey {
        case effect
        case tool
        case target
        case command
        case heading
        case reason
        case paths
        case makesUp = "makes_up"
        case makesUpBy = "makes_up_by"
        case makesUpNote = "makes_up_note"
        case unsure
        case reminder
        case check
        case ownChange = "own_change"
    }
}

/// What undoing a scope would do, newest action first.
public struct UndoPlan: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The hash of this exact plan. `undo.apply` passes it back.
    public let planHash: Hash

    /// One line an action.
    public let lines: [UndoLine]

    /// Makes the record from its fields.
    public init(session: SessionId, planHash: Hash, lines: [UndoLine]) {
        self.session = session
        self.planHash = planHash
        self.lines = lines
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case planHash = "plan_hash"
        case lines
    }
}

/// A thing a call passed over, since it is kept on this Mac and the call's result goes to another
/// model. The model is not told.
public struct LeftOutThing: Codable, Sendable, Equatable {
    /// What it is.
    public let kind: LeftOutKind

    /// Its id.
    public let id: String

    /// The name of a chat, a job or an artifact, or a fact's words.
    public let title: MarkedText

    /// Makes the record from its fields.
    public init(kind: LeftOutKind, id: String, title: MarkedText) {
        self.kind = kind
        self.id = id
        self.title = title
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
        case title
    }
}

/// One change that left this Mac: an email that went out, an event put in a calendar, a push. It
/// comes from the action ledger and the saved question, and never from the model's words of what it
/// did.
public struct SentChange: Codable, Sendable, Equatable {
    /// Its row. `undo.plan` takes it.
    public let effect: EffectId

    /// The session that made it.
    public let session: SessionId

    /// The run that made it.
    public let run: RunId

    /// The step that made it. `run.step` gives all of it, both versions when the owner changed it.
    public let step: ItemId

    /// When it ended, or began when its end is not known.
    public let at: Time

    /// The tool.
    public let tool: String

    /// A fixed name for what it did, as a step has.
    public let label: String

    /// The id of the account it was made in, as `connector.list` gives it. Null when it was in
    /// none.
    public let account: String?

    /// What it is about: an email's subject, an event's title. Null when its call says none.
    public let about: MarkedText?

    /// Who it went to, as the call named them. Null when its call names nobody.
    public let to: MarkedText?

    /// The job, when a job's run made it.
    public let job: JobName?

    /// Who said yes to it.
    public let yes: YesGiven

    /// When it asked, when it did.
    public let askedAt: Time?

    /// When the owner said yes, when it asked.
    public let yesAt: Time?

    /// Whether the owner changed it before saying yes.
    public let changed: Bool

    /// Where it stands. `unknown` means nobody can say whether it happened.
    public let state: EffectState

    /// Whether an undo can be asked for.
    public let canUndo: Bool

    /// When it was put back, when it was.
    public let undoneAt: Time?

    /// Makes the record from its fields.
    public init(effect: EffectId, session: SessionId, run: RunId, step: ItemId, at: Time, tool: String, label: String, account: String? = nil, about: MarkedText? = nil, to: MarkedText? = nil, job: JobName? = nil, yes: YesGiven, askedAt: Time? = nil, yesAt: Time? = nil, changed: Bool, state: EffectState, canUndo: Bool, undoneAt: Time? = nil) {
        self.effect = effect
        self.session = session
        self.run = run
        self.step = step
        self.at = at
        self.tool = tool
        self.label = label
        self.account = account
        self.about = about
        self.to = to
        self.job = job
        self.yes = yes
        self.askedAt = askedAt
        self.yesAt = yesAt
        self.changed = changed
        self.state = state
        self.canUndo = canUndo
        self.undoneAt = undoneAt
    }

    private enum CodingKeys: String, CodingKey {
        case effect
        case session
        case run
        case step
        case at
        case tool
        case label
        case account
        case about
        case to
        case job
        case yes
        case askedAt = "asked_at"
        case yesAt = "yes_at"
        case changed
        case state
        case canUndo = "can_undo"
        case undoneAt = "undone_at"
    }
}

/// A row or a button under a step that opens a page of Lamplighter's own. The harness writes it
/// from what is saved.
public struct PageLink: Codable, Sendable, Equatable {
    /// The page.
    public let page: OwnPage

    /// The one thing on it to open: a chat, a job, an account, a step to answer. Null opens the
    /// page.
    public let id: String?

    /// What the row says first, such as a job's name or a button's words.
    public let title: MarkedText

    /// One thing more about it, such as what a waiting question asks.
    public let note: MarkedText?

    /// What a press does in place of only opening it.
    public let act: PageAct?

    /// Makes the record from its fields.
    public init(page: OwnPage, id: String? = nil, title: MarkedText, note: MarkedText? = nil, act: PageAct? = nil) {
        self.page = page
        self.id = id
        self.title = title
        self.note = note
        self.act = act
    }

    private enum CodingKeys: String, CodingKey {
        case page
        case id
        case title
        case note
        case act
    }
}

/// A change a chat made, or asks to make, on one of Lamplighter's own pages. The harness writes the
/// line from what is saved, never from the model's words.
public struct OwnChange: Codable, Sendable, Equatable {
    /// What is so after it, in one sentence.
    public let line: MarkedText

    /// What it was before, in the page's words. Null when that says nothing.
    public let was: String?

    /// The page it is on.
    public let page: OwnPage

    /// The one thing on the page it is about.
    public let id: String?

    /// Makes the record from its fields.
    public init(line: MarkedText, was: String? = nil, page: OwnPage, id: String? = nil) {
        self.line = line
        self.was = was
        self.page = page
        self.id = id
    }

    private enum CodingKeys: String, CodingKey {
        case line
        case was
        case page
        case id
    }
}

/// One thing the words were found in. Each thing is given once, however many places in it hold the
/// words.
public struct SearchHit: Codable, Sendable, Equatable {
    /// What it is.
    public let what: FoundKind

    /// Its id. For a skill, its name.
    public let id: String

    /// The title of an artifact, or the name of a job. Null for a chat, which is read by its id,
    /// and for a fact and a skill.
    public let name: MarkedText?

    /// The words in their surroundings. Null when they are only in its name.
    public let line: MarkedText?

    /// When the words were saved. For a job found by its own words, when it was set up.
    public let at: Time

    /// Whether the chat, the job, the fact or the artifact is kept on this Mac.
    public let keptHere: Bool

    /// The chat an artifact was made in or a fact came from, while that chat is kept, or the run of
    /// a job the words are in.
    public let session: SessionId?

    /// The item the words are in, in the chat or in the job's run.
    public let item: ItemId?

    /// True when the words are in an earlier version of the chat: the owner has changed a message
    /// since. Left out otherwise.
    public let replaced: Bool?

    /// For an artifact, what kind it is.
    public let artifactType: ArtifactType?

    /// Makes the record from its fields.
    public init(what: FoundKind, id: String, name: MarkedText? = nil, line: MarkedText? = nil, at: Time, keptHere: Bool, session: SessionId? = nil, item: ItemId? = nil, replaced: Bool? = nil, artifactType: ArtifactType? = nil) {
        self.what = what
        self.id = id
        self.name = name
        self.line = line
        self.at = at
        self.keptHere = keptHere
        self.session = session
        self.item = item
        self.replaced = replaced
        self.artifactType = artifactType
    }

    private enum CodingKeys: String, CodingKey {
        case what
        case id
        case name
        case line
        case at
        case keptHere = "kept_here"
        case session
        case item
        case replaced
        case artifactType = "artifact_type"
    }
}

/// A copy of an artifact that the owner pressed to send out. For a page, what a button on it
/// proposed.
public struct ArtifactSend: Codable, Sendable, Equatable {
    /// Its id.
    public let id: SendId

    /// The version it was made from, or that was made when its changes were last settled.
    public let version: Int

    /// Where it was to go.
    public let place: SendPlace

    /// When the owner pressed.
    public let at: Time

    /// The session that asks and sends it. Its open question is the copy's. Null for a copy that an
    /// app on this Mac opened.
    public let session: SessionId?

    /// How far it is.
    public let state: SendState

    /// The id of the account, as `connector.list` gives it. It is the one the owner chose when they
    /// changed it. Null before a call names one.
    public let account: String?

    /// Who an email went to.
    public let to: MarkedText?

    /// The address of the copy, for a browser. It is made from the copy's id in its app, and never
    /// taken from the app's words.
    public let link: String?

    /// Its row in the action ledger, which `undo.plan` takes. Null before the yes.
    public let effect: EffectId?

    /// Whether an undo can be asked for.
    public let canUndo: Bool

    /// Why it was not sent, when the app said so.
    public let whyNot: MarkedText?

    /// The file that this Mac and the copy last agreed on. Null for a copy whose changes don't come
    /// back.
    public let file: SentFile?

    /// The tab it is a copy of. Null when the artifact had no tabs.
    public let tab: PartId?

    /// Makes the record from its fields.
    public init(id: SendId, version: Int, place: SendPlace, at: Time, session: SessionId? = nil, state: SendState, account: String? = nil, to: MarkedText? = nil, link: String? = nil, effect: EffectId? = nil, canUndo: Bool, whyNot: MarkedText? = nil, file: SentFile? = nil, tab: PartId? = nil) {
        self.id = id
        self.version = version
        self.place = place
        self.at = at
        self.session = session
        self.state = state
        self.account = account
        self.to = to
        self.link = link
        self.effect = effect
        self.canUndo = canUndo
        self.whyNot = whyNot
        self.file = file
        self.tab = tab
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case version
        case place
        case at
        case session
        case state
        case account
        case to
        case link
        case effect
        case canUndo = "can_undo"
        case whyNot = "why_not"
        case file
        case tab
    }
}

/// The file of a copy.
public struct SentFile: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// Its bytes.
    public let blob: BlobRef

    /// Whether changes made in it were settled since it went out. It may then hold some that the
    /// owner left out, so it isn't what the artifact says.
    public let settled: Bool

    /// Makes the record from its fields.
    public init(name: String, blob: BlobRef, settled: Bool) {
        self.name = name
        self.blob = blob
        self.settled = settled
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case blob
        case settled
    }
}

/// One change that was made to a copy.
public struct CameBackChange: Codable, Sendable, Equatable {
    /// What `artifact.settle` names it by.
    public let id: String

    /// What was done.
    public let sort: CameBackSort

    /// What the artifact says there now. Of a table only the rows that differ. Empty for a new part
    /// and a moved one.
    public let old: MarkedText

    /// What the copy says there. Empty for a part taken out.
    public let new: MarkedText

    /// Whether the same part was changed in the artifact too since the copy went out. Taking this
    /// change in undoes that one.
    public let both: Bool

    /// Makes the record from its fields.
    public init(id: String, sort: CameBackSort, old: MarkedText, new: MarkedText, both: Bool) {
        self.id = id
        self.sort = sort
        self.old = old
        self.new = new
        self.both = both
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case sort
        case old
        case new
        case both
    }
}

/// A copy as it is in its app now, against the artifact.
public struct CameBack: Codable, Sendable, Equatable {
    /// The file that was compared, which `artifact.settle` names. It is kept only when there are
    /// changes to settle.
    public let blob: BlobRef

    /// The version of the artifact that it was compared with.
    public let version: Int

    /// When the copy was last changed. Null when only the owner's Mac can tell.
    public let changedAt: Time?

    /// In the order of the text. Empty when nothing was changed.
    public let changes: [CameBackChange]

    /// Whether a chart or a diagram was changed there. Such a change can't be taken in, and stays
    /// in the copy.
    public let shownOnly: Bool

    /// Makes the record from its fields.
    public init(blob: BlobRef, version: Int, changedAt: Time? = nil, changes: [CameBackChange], shownOnly: Bool) {
        self.blob = blob
        self.version = version
        self.changedAt = changedAt
        self.changes = changes
        self.shownOnly = shownOnly
    }

    private enum CodingKeys: String, CodingKey {
        case blob
        case version
        case changedAt = "changed_at"
        case changes
        case shownOnly = "shown_only"
    }
}

/// The owner's own settings. Settings that belong to the app alone, such as its look, whether
/// Developer is shown and whether it may check for updates, stay in the app and never cross the
/// link.
public struct OwnerSettings: Codable, Sendable, Equatable {
    /// The owner's time zone, as an IANA name. It needs no phone.
    public let zone: String?

    /// The permission mode a new chat starts in.
    public let defaultMode: PermissionMode

    /// How much the model of a new chat thinks.
    public let defaultThinking: Thinking

    /// How long the answers in a new chat are.
    public let defaultAnswers: AnswerStyle

    /// Whether notices that need the owner are copied to a paired phone.
    public let noticesToPhone: Bool

    /// The port of the trace viewer on this Mac. Only the port can be set: the address is always
    /// 127.0.0.1. Null when traces are off.
    public let tracePort: Int?

    /// Whether the trace viewer answers now.
    public let traceViewerUp: Bool

    /// Whether the spending day starts at the owner's midnight. False unless set: it is then the
    /// UTC day.
    public let dayFollowsZone: Bool

    /// Whether the Mac is kept from sleeping on power, so jobs run on time. Its display may still
    /// sleep. Null from a service older than this field.
    public let stayAwake: Bool?

    /// Whether the app shows a notification when a question needs the owner's answer. True unless
    /// set. Null from a service older than this field.
    public let tellQuestions: Bool?

    /// Whether the app shows a notification when a job can't do its work. True unless set. Null
    /// from a service older than this field.
    public let tellJobTrouble: Bool?

    /// Whether the app shows a notification when a job has news. True unless set. Null from a
    /// service older than this field.
    public let tellJobNews: Bool?

    /// Whether the app shows a notification when a long answer is ready. True unless set. Null from
    /// a service older than this field.
    public let tellLongAnswers: Bool?

    /// When a yes takes the stronger confirmation. Null from a service older than this field.
    public let authentication: Authentication?

    /// Makes the record from its fields.
    public init(zone: String? = nil, defaultMode: PermissionMode, defaultThinking: Thinking, defaultAnswers: AnswerStyle, noticesToPhone: Bool, tracePort: Int? = nil, traceViewerUp: Bool, dayFollowsZone: Bool, stayAwake: Bool? = nil, tellQuestions: Bool? = nil, tellJobTrouble: Bool? = nil, tellJobNews: Bool? = nil, tellLongAnswers: Bool? = nil, authentication: Authentication? = nil) {
        self.zone = zone
        self.defaultMode = defaultMode
        self.defaultThinking = defaultThinking
        self.defaultAnswers = defaultAnswers
        self.noticesToPhone = noticesToPhone
        self.tracePort = tracePort
        self.traceViewerUp = traceViewerUp
        self.dayFollowsZone = dayFollowsZone
        self.stayAwake = stayAwake
        self.tellQuestions = tellQuestions
        self.tellJobTrouble = tellJobTrouble
        self.tellJobNews = tellJobNews
        self.tellLongAnswers = tellLongAnswers
        self.authentication = authentication
    }

    private enum CodingKeys: String, CodingKey {
        case zone
        case defaultMode = "default_mode"
        case defaultThinking = "default_thinking"
        case defaultAnswers = "default_answers"
        case noticesToPhone = "notices_to_phone"
        case tracePort = "trace_port"
        case traceViewerUp = "trace_viewer_up"
        case dayFollowsZone = "day_follows_zone"
        case stayAwake = "stay_awake"
        case tellQuestions = "tell_questions"
        case tellJobTrouble = "tell_job_trouble"
        case tellJobNews = "tell_job_news"
        case tellLongAnswers = "tell_long_answers"
        case authentication
    }
}

/// What the owner's rules say of one kind of work.
public struct Permission: Codable, Sendable, Equatable {
    /// The kind of work.
    public let kind: PermissionKind

    /// `allow`, `ask` or `deny`. Null when the rules treat parts of it differently.
    public let decision: Decision?

    /// Makes the record from its fields.
    public init(kind: PermissionKind, decision: Decision? = nil) {
        self.kind = kind
        self.decision = decision
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case decision
    }
}

/// One line of the owner's rule table. It follows the code's `Rule`. A rule is matched by tool, by
/// kind of action, or by a command's first words.
public struct Rule: Codable, Sendable, Equatable {
    /// Its id.
    public let id: String

    /// `allow`, `ask` or `deny`.
    public let decision: Decision

    /// The tool it is for.
    public let tool: String?

    /// Or: the kind of action it is for.
    public let actionClass: ActionClass?

    /// Or: the first words of a command it is for.
    public let command: [String]?

    /// Makes the record from its fields.
    public init(id: String, decision: Decision, tool: String? = nil, actionClass: ActionClass? = nil, command: [String]? = nil) {
        self.id = id
        self.decision = decision
        self.tool = tool
        self.actionClass = actionClass
        self.command = command
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case decision
        case tool
        case actionClass = "action_class"
        case command
    }
}

/// One run of characters a reader cannot see, such as a zero-width space or a direction mark.
/// Worked out by the core's own rule, so that every client spells them out the same way. The rule
/// names a default-ignorable code point, a character of the categories Cc, Cf, Cs, Co or Cn, and
/// any white space but the plain space. A record's plain strings, such as a name, a path, a host or
/// a title, are given exactly as saved: the service never cleans them, because a cleaned path would
/// not be the path a yes acts on, and it gives them no marks. A client spells out every character
/// of that rule in them, as it does in a `MarkedText`.
public struct Unseen: Codable, Sendable, Equatable {
    /// Where it starts, counted in Unicode code points from 0.
    public let start: Int

    /// Where it ends, the first position after it.
    public let end: Int

    /// Its name, to show in its place. Example: ZERO WIDTH SPACE.
    public let name: String

    /// Makes the record from its fields.
    public init(start: Int, end: Int, name: String) {
        self.start = start
        self.end = end
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case start
        case end
        case name
    }
}

/// Any text that is shown to the owner, with who wrote it and what in it cannot be seen. No text
/// crosses the link without these marks.
public struct MarkedText: Codable, Sendable, Equatable {
    /// The text itself, never formatted for a screen.
    public let text: String

    /// Who wrote it.
    public let source: TextSource

    /// The characters a reader cannot see. Empty when there are none.
    public let unseen: [Unseen]

    /// True when this is only the start of a longer text.
    public let cut: Bool

    /// Where the whole text is, when `cut` is true.
    public let whole: BlobRef?

    /// Makes the record from its fields.
    public init(text: String, source: TextSource, unseen: [Unseen], cut: Bool, whole: BlobRef? = nil) {
        self.text = text
        self.source = source
        self.unseen = unseen
        self.cut = cut
        self.whole = whole
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case source
        case unseen
        case cut
        case whole
    }
}

/// A saved body too large to send inside a record. `record.blob` reads it in pieces.
public struct BlobRef: Codable, Sendable, Equatable {
    /// The blob's id.
    public let id: String

    /// Its size.
    public let bytes: Int

    /// Makes the record from its fields.
    public init(id: String, bytes: Int) {
        self.id = id
        self.bytes = bytes
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case bytes
    }
}

/// The `data` of every JSON-RPC error. A client decides what to do from `reason`, shows `message`,
/// and reads `effect` before it tries again.
public struct ErrorData: Codable, Sendable, Equatable {
    /// The kind of failure.
    public let kind: FailureKind

    /// Whether anything changed.
    public let effect: FailureEffect

    /// A fixed name for exactly what was refused, from the list of reasons. A client that does not
    /// know it falls back to `kind`.
    public let reason: String

    /// One or two sentences for the owner, written by the harness.
    public let message: MarkedText

    /// How long to wait before trying again, when the service knows.
    public let retryAfterMs: Int?

    /// Present with the reason `confirmation_needed`: what to show and what proof to bring.
    public let challenge: Challenge?

    /// More facts for the Developer page. No client depends on its shape.
    public let detail: Json?

    /// Makes the record from its fields.
    public init(kind: FailureKind, effect: FailureEffect, reason: String, message: MarkedText, retryAfterMs: Int? = nil, challenge: Challenge? = nil, detail: Json? = nil) {
        self.kind = kind
        self.effect = effect
        self.reason = reason
        self.message = message
        self.retryAfterMs = retryAfterMs
        self.challenge = challenge
        self.detail = detail
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case effect
        case reason
        case message
        case retryAfterMs = "retry_after_ms"
        case challenge
        case detail
    }
}

/// The service's request that the owner confirm one act. It is made for one act with one set of
/// arguments and one state of what the act touches, and it is used once.
public struct Challenge: Codable, Sendable, Equatable {
    /// Its id. It is also the nonce: a proof names it and is good for nothing else.
    public let id: ChallengeId

    /// Press or strong. The service decides this, never the client.
    public let level: ConfirmLevel

    /// Why it is strong, when it is.
    public let why: StrongReason?

    /// What will happen, line by line, in the harness's own words. The client shows every line
    /// before it takes the press.
    public let statement: [MarkedText]

    /// The proofs the service will take for it.
    public let accepts: [ProofKind]

    /// The exact text a `signature` proof signs, when `accepts` lists `signature`. The service
    /// writes it from the challenge's id, the act's name, a hash of its arguments and the expiry,
    /// so no client builds it.
    public let sign: String?

    /// After this the challenge is gone. No answer means no.
    public let expiresAt: Time

    /// Makes the record from its fields.
    public init(id: ChallengeId, level: ConfirmLevel, why: StrongReason? = nil, statement: [MarkedText], accepts: [ProofKind], sign: String? = nil, expiresAt: Time) {
        self.id = id
        self.level = level
        self.why = why
        self.statement = statement
        self.accepts = accepts
        self.sign = sign
        self.expiresAt = expiresAt
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case level
        case why
        case statement
        case accepts
        case sign
        case expiresAt = "expires_at"
    }
}

/// The owner's confirmation of one challenged act, sent with a repeat of the same act.
public struct Confirm: Codable, Sendable, Equatable {
    /// The challenge this answers.
    public let challenge: ChallengeId

    /// For a strong challenge, the proof. A press needs none: sending this record is the press.
    public let proof: Proof?

    /// Makes the record from its fields.
    public init(challenge: ChallengeId, proof: Proof? = nil) {
        self.challenge = challenge
        self.proof = proof
    }

    private enum CodingKeys: String, CodingKey {
        case challenge
        case proof
    }
}

/// The app's word that macOS confirmed the owner just now. The service cannot check it, so it stops
/// accidents and a walk-up, not a program running as the owner.
public struct PresenceProof: Codable, Sendable, Equatable {
    /// `touch_id` or `mac_password`. Never a watch: the app asks macOS for biometry or the password
    /// only.
    public let by: String

    /// Makes the record from its fields.
    public init(by: String) {
        self.by = by
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case by
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.by = try container.decode(String.self, forKey: .by)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("presence", forKey: .kind)
        try container.encode(by, forKey: .by)
    }
}

/// A signature over the challenge by the key the owner enrolled. The service checks it against the
/// enrolled public key. New to build, and the form to move to.
public struct SignatureProof: Codable, Sendable, Equatable {
    /// The enrolled key's id.
    public let key: String

    /// The signature over the challenge's signing text, in base64.
    public let signature: String

    /// Makes the record from its fields.
    public init(key: String, signature: String) {
        self.key = key
        self.signature = signature
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case key
        case signature
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.key = try container.decode(String.self, forKey: .key)
        self.signature = try container.decode(String.self, forKey: .signature)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("signature", forKey: .kind)
        try container.encode(key, forKey: .key)
        try container.encode(signature, forKey: .signature)
    }
}

/// The typed four-digit code of one question.
public struct CodeProof: Codable, Sendable, Equatable {
    /// The four digits.
    public let code: String

    /// Makes the record from its fields.
    public init(code: String) {
        self.code = code
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case code
    }

    /// Reads the record. The tagged record that holds it read its tag.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.code = try container.decode(String.self, forKey: .code)
    }

    /// Writes the record with its fixed tag.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode("code", forKey: .kind)
        try container.encode(code, forKey: .code)
    }
}

/// One argument of a tool call.
public struct Argument: Codable, Sendable, Equatable {
    /// The argument's name.
    public let name: String

    /// Its value, as text. An argument the model wrote has the source `model`.
    public let value: MarkedText

    /// Makes the record from its fields.
    public init(name: String, value: MarkedText) {
        self.name = name
        self.value = value
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case value
    }
}

/// A row that a number counts.
public struct RowBehind: Codable, Sendable, Equatable {
    /// The row's id.
    public let part: String

    /// A few of its cells, as the sheet shows them. The one that was counted comes last.
    public let cells: [String]

    /// Makes the record from its fields.
    public init(part: String, cells: [String]) {
        self.part = part
        self.cells = cells
    }

    private enum CodingKeys: String, CodingKey {
        case part
        case cells
    }
}

/// One thing a number is worked out from: a cell beside it, or rows.
public struct PartOfNumber: Codable, Sendable, Equatable {
    /// What it is, such as `Total of Amount, What for is Meals`.
    public let words: String

    /// What it comes to.
    public let shown: String

    /// The first rows it counts, 50 at most. Empty for a cell.
    public let rows: [RowBehind]

    /// How many rows it counts.
    public let count: Int

    /// The names of the columns whose cells a row has, in their order. Empty for a cell.
    public let columns: [String]

    /// Makes the record from its fields.
    public init(words: String, shown: String, rows: [RowBehind], count: Int, columns: [String]) {
        self.words = words
        self.shown = shown
        self.rows = rows
        self.count = count
        self.columns = columns
    }

    private enum CodingKeys: String, CodingKey {
        case words
        case shown
        case rows
        case count
        case columns
    }
}

/// The different things of one kind that rows came from.
public struct RowsCameFrom: Codable, Sendable, Equatable {
    /// What they are.
    public let kind: RowSourceKind

    /// How many.
    public let count: Int

    /// The titles of the first ones, 50 at most. An email's is its subject.
    public let titles: [String]

    /// Makes the record from its fields.
    public init(kind: RowSourceKind, count: Int, titles: [String]) {
        self.kind = kind
        self.count = count
        self.titles = titles
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case count
        case titles
    }
}

/// Something that cells of a column say, to choose rows by.
public struct ColumnChoice: Codable, Sendable, Equatable {
    /// What they say. Empty for the empty ones.
    public let words: String

    /// How many rows say it, of those the other columns' filters show.
    public let count: Int

    /// Whether the column's filter shows the rows that say it. All are on without one.
    public let on: Bool

    /// Makes the record from its fields.
    public init(words: String, count: Int, on: Bool) {
        self.words = words
        self.count = count
        self.on = on
    }

    private enum CodingKeys: String, CodingKey {
        case words
        case count
        case on
    }
}

/// One skill.
public struct Skill: Codable, Sendable, Equatable {
    /// Its name: 1 to 64 small letters, digits and hyphens.
    public let name: SkillName

    /// Its one line, which the model sees at every run.
    public let description: MarkedText

    /// Who wrote it.
    public let author: SkillAuthor

    /// Where it stands.
    public let state: SkillState

    /// True when it was put in use without a trial.
    public let notMeasured: Bool

    /// True when it was written after its chat read outside text.
    public let readOutside: Bool

    /// Its candidate, when it is a suggestion or on trial.
    public let candidate: ConfigId?

    /// False when the owner turned it off. It is kept, and nothing uses it.
    public let on: Bool

    /// True when a chat on a model on this Mac wrote it, and no other model may read it yet. Chats
    /// and jobs on other models use its last text from before, or none.
    public let keptHere: Bool

    /// For a skill someone else wrote, the link or the file it was added from.
    public let cameFrom: MarkedText?

    /// For a skill someone else wrote, the author its own text names. Nothing has checked it.
    public let writtenBy: MarkedText?

    /// Since when it is in use.
    public let inUseSince: Time?

    /// How many runs loaded it. Null when the answer does not count it.
    public let loaded: Int?

    /// How many chats used it. A job's runs are not counted. Null when `loaded` is.
    public let chats: Int?

    /// In how many of those the owner's message, or the owner's job, named it. Null when `loaded`
    /// is.
    public let asked: Int?

    /// Its newest use.
    public let lastUsed: SkillUse?

    /// Why it is left out, when it is.
    public let problem: MarkedText?

    /// Changes whenever its text does.
    public let skillRev: Rev

    /// Makes the record from its fields.
    public init(name: SkillName, description: MarkedText, author: SkillAuthor, state: SkillState, notMeasured: Bool, readOutside: Bool, candidate: ConfigId? = nil, on: Bool, keptHere: Bool, cameFrom: MarkedText? = nil, writtenBy: MarkedText? = nil, inUseSince: Time? = nil, loaded: Int? = nil, chats: Int? = nil, asked: Int? = nil, lastUsed: SkillUse? = nil, problem: MarkedText? = nil, skillRev: Rev) {
        self.name = name
        self.description = description
        self.author = author
        self.state = state
        self.notMeasured = notMeasured
        self.readOutside = readOutside
        self.candidate = candidate
        self.on = on
        self.keptHere = keptHere
        self.cameFrom = cameFrom
        self.writtenBy = writtenBy
        self.inUseSince = inUseSince
        self.loaded = loaded
        self.chats = chats
        self.asked = asked
        self.lastUsed = lastUsed
        self.problem = problem
        self.skillRev = skillRev
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case description
        case author
        case state
        case notMeasured = "not_measured"
        case readOutside = "read_outside"
        case candidate
        case on
        case keptHere = "kept_here"
        case cameFrom = "came_from"
        case writtenBy = "written_by"
        case inUseSince = "in_use_since"
        case loaded
        case chats
        case asked
        case lastUsed = "last_used"
        case problem
        case skillRev = "skill_rev"
    }
}

/// One run that loaded a skill.
public struct SkillUse: Codable, Sendable, Equatable {
    /// The chat or the job's run it was used in. A helper's use names the one that started the
    /// helper.
    public let session: SessionId

    /// When it was loaded.
    public let at: Time

    /// True when the owner's message, or the owner's job, named it. False when Lamplighter picked
    /// it.
    public let asked: Bool

    /// Makes the record from its fields.
    public init(session: SessionId, at: Time, asked: Bool) {
        self.session = session
        self.at = at
        self.asked = asked
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case at
        case asked
    }
}

/// One earlier text of a skill.
public struct SkillVersion: Codable, Sendable, Equatable {
    /// The text's mark.
    public let skillRev: Rev

    /// When it was saved.
    public let savedAt: Time

    /// Who wrote it.
    public let author: SkillAuthor

    /// The ask in a chat that made it, when one did.
    public let fromChat: SkillFromChat?

    /// The text.
    public let text: MarkedText

    /// Makes the record from its fields.
    public init(skillRev: Rev, savedAt: Time, author: SkillAuthor, fromChat: SkillFromChat? = nil, text: MarkedText) {
        self.skillRev = skillRev
        self.savedAt = savedAt
        self.author = author
        self.fromChat = fromChat
        self.text = text
    }

    private enum CodingKeys: String, CodingKey {
        case skillRev = "skill_rev"
        case savedAt = "saved_at"
        case author
        case fromChat = "from_chat"
        case text
    }
}

/// What one ask in a chat did to a skill. All it changed is one version.
public struct SkillFromChat: Codable, Sendable, Equatable {
    /// The chat.
    public let session: SessionId

    /// What changed, in Lamplighter's words, a line for each time it saved.
    public let said: [MarkedText]

    /// Makes the record from its fields.
    public init(session: SessionId, said: [MarkedText]) {
        self.session = session
        self.said = said
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case said
    }
}

/// One more text of a skill, which its instructions can name.
public struct SkillFile: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// Its text, whole.
    public let text: MarkedText

    /// Makes the record from its fields.
    public init(name: String, text: MarkedText) {
        self.name = name
        self.text = text
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case text
    }
}

/// A skill someone else wrote, read and kept but not added yet.
public struct FoundSkill: Codable, Sendable, Equatable {
    /// The mark of exactly what was read. `skill.add` takes it, so what is added is what was shown.
    public let found: Rev

    /// The name it will have.
    public let name: SkillName

    /// Its one line, which every chat is given once it is added.
    public let description: MarkedText

    /// The link or the file it was read from.
    public let cameFrom: MarkedText

    /// The author its own text names. Nothing has checked it.
    public let writtenBy: MarkedText?

    /// Its instructions, whole.
    public let text: MarkedText

    /// Its other texts.
    public let files: [SkillFile]

    /// The sites its texts name, by their host.
    public let websites: [MarkedText]

    /// The lines that have something installed, in the order they stand. The owner decides by them.
    public let installs: [SkillInstall]

    /// The files that are not added, by name: programs, pictures, and texts its instructions don't
    /// name.
    public let leftOut: [MarkedText]

    /// Makes the record from its fields.
    public init(found: Rev, name: SkillName, description: MarkedText, cameFrom: MarkedText, writtenBy: MarkedText? = nil, text: MarkedText, files: [SkillFile], websites: [MarkedText], installs: [SkillInstall], leftOut: [MarkedText]) {
        self.found = found
        self.name = name
        self.description = description
        self.cameFrom = cameFrom
        self.writtenBy = writtenBy
        self.text = text
        self.files = files
        self.websites = websites
        self.installs = installs
        self.leftOut = leftOut
    }

    private enum CodingKeys: String, CodingKey {
        case found
        case name
        case description
        case cameFrom = "came_from"
        case writtenBy = "written_by"
        case text
        case files
        case websites
        case installs
        case leftOut = "left_out"
    }
}

/// A line of a skill someone else wrote that has something installed.
public struct SkillInstall: Codable, Sendable, Equatable {
    /// The file the line stands in.
    public let file: MarkedText

    /// The line.
    public let line: MarkedText

    /// Makes the record from its fields.
    public init(file: MarkedText, line: MarkedText) {
        self.file = file
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case file
        case line
    }
}

/// A skill someone else wrote that is refused whole. Nothing of it was kept.
public struct RefusedSkill: Codable, Sendable, Equatable {
    /// What it asks for.
    public let why: UnsafeSkill

    /// The file the line stands in.
    public let file: MarkedText

    /// The line.
    public let line: MarkedText

    /// Makes the record from its fields.
    public init(why: UnsafeSkill, file: MarkedText, line: MarkedText) {
        self.why = why
        self.file = file
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case why
        case file
        case line
    }
}

/// One day's use against the day's limits, when any are set. The day is the UTC day, or the owner's
/// when `day_follows_zone` is on and a zone is set.
public struct DayUse: Codable, Sendable, Equatable {
    /// The day counted.
    public let day: Day

    /// When the count starts again: the next midnight of the zone the day is counted in.
    public let resetsAt: Time

    /// Spent so far.
    public let spent: Money

    /// The most to spend in a day. Left out when there is no limit.
    public let cap: Money?

    /// Model calls so far that have no price. They are in no sum, and are never counted as zero.
    public let unpricedCalls: Int

    /// Runs started so far.
    public let runs: Int

    /// The most runs in a day. Left out when there is no limit.
    public let capRuns: Int?

    /// Makes the record from its fields.
    public init(day: Day, resetsAt: Time, spent: Money, cap: Money? = nil, unpricedCalls: Int, runs: Int, capRuns: Int? = nil) {
        self.day = day
        self.resetsAt = resetsAt
        self.spent = spent
        self.cap = cap
        self.unpricedCalls = unpricedCalls
        self.runs = runs
        self.capRuns = capRuns
    }

    private enum CodingKeys: String, CodingKey {
        case day
        case resetsAt = "resets_at"
        case spent
        case cap
        case unpricedCalls = "unpriced_calls"
        case runs
        case capRuns = "cap_runs"
    }
}

/// The limits the owner has set. One left out is no limit, which is how Lamplighter comes.
public struct UsageLimits: Codable, Sendable, Equatable {
    /// The most to spend in a day.
    public let dayCost: Money?

    /// The most runs to start in a day.
    public let dayRuns: Int?

    /// The most one run may spend.
    public let runCost: Money?

    /// The longest one run may work.
    public let runSeconds: Int?

    /// The most model calls one run may make.
    public let runSteps: Int?

    /// Makes the record from its fields.
    public init(dayCost: Money? = nil, dayRuns: Int? = nil, runCost: Money? = nil, runSeconds: Int? = nil, runSteps: Int? = nil) {
        self.dayCost = dayCost
        self.dayRuns = dayRuns
        self.runCost = runCost
        self.runSeconds = runSeconds
        self.runSteps = runSteps
    }

    private enum CodingKeys: String, CodingKey {
        case dayCost = "day_cost"
        case dayRuns = "day_runs"
        case runCost = "run_cost"
        case runSeconds = "run_seconds"
        case runSteps = "run_steps"
    }
}

/// What a chat or one answer took. A helper's money belongs to the answer it worked for.
public struct UseTotals: Codable, Sendable, Equatable {
    /// The sum of the priced model calls.
    public let cost: Money

    /// Model calls with no price. They are in no sum, and never counted as zero.
    public let unpricedCalls: Int

    /// How long the models and tools worked, in milliseconds, with what was done side by side
    /// counted once. Waiting for the owner is in none of it.
    public let workMs: Int

    /// How long the work waited for the owner's yes, in milliseconds.
    public let waitedMs: Int

    /// The models that worked, by their names in the settings, in order of first use.
    public let models: [String]

    /// Makes the record from its fields.
    public init(cost: Money, unpricedCalls: Int, workMs: Int, waitedMs: Int, models: [String]) {
        self.cost = cost
        self.unpricedCalls = unpricedCalls
        self.workMs = workMs
        self.waitedMs = waitedMs
        self.models = models
    }

    private enum CodingKeys: String, CodingKey {
        case cost
        case unpricedCalls = "unpriced_calls"
        case workMs = "work_ms"
        case waitedMs = "waited_ms"
        case models
    }
}

/// Something a chat or one answer made, such as a document.
public struct UseCreated: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Its title now.
    public let title: MarkedText

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, title: MarkedText) {
        self.artifact = artifact
        self.title = title
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case title
    }
}

/// Somewhere a chat or one answer read from.
public struct UseSource: Codable, Sendable, Equatable {
    /// The fixed name of what was done there, as a step's `label` is.
    public let label: String

    /// The file's path, the site's host, or what the owner calls the account.
    public let name: MarkedText

    /// How many were read there, such as emails or pages of a site.
    public let count: Int

    /// Makes the record from its fields.
    public init(label: String, name: MarkedText, count: Int) {
        self.label = label
        self.name = name
        self.count = count
    }

    private enum CodingKeys: String, CodingKey {
        case label
        case name
        case count
    }
}

/// What an answer spent time on, all calls of one kind together.
public struct UseStep: Codable, Sendable, Equatable {
    /// The fixed name of what the tool did, as a step's `label` is. Null for the models' own work.
    public let label: String?

    /// The tool, as the code names it. Null for the models' own work.
    public let tool: String?

    /// How many calls.
    public let count: Int

    /// How long they took, in milliseconds. The rows of an answer add up to its work time.
    public let ms: Int

    /// Makes the record from its fields.
    public init(label: String? = nil, tool: String? = nil, count: Int, ms: Int) {
        self.label = label
        self.tool = tool
        self.count = count
        self.ms = ms
    }

    private enum CodingKeys: String, CodingKey {
        case label
        case tool
        case count
        case ms
    }
}

/// What one answer in a chat cost.
public struct AnswerUse: Codable, Sendable, Equatable {
    /// The run that gave it.
    public let run: RunId

    /// When it began.
    public let at: Time

    /// The first words of the message it answers. Empty when it answers none.
    public let said: MarkedText

    /// The sum of its priced model calls.
    public let cost: Money

    /// Its model calls with no price.
    public let unpricedCalls: Int

    /// How long the models and tools worked, in milliseconds.
    public let workMs: Int

    /// Makes the record from its fields.
    public init(run: RunId, at: Time, said: MarkedText, cost: Money, unpricedCalls: Int, workMs: Int) {
        self.run = run
        self.at = at
        self.said = said
        self.cost = cost
        self.unpricedCalls = unpricedCalls
        self.workMs = workMs
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case at
        case said
        case cost
        case unpricedCalls = "unpriced_calls"
        case workMs = "work_ms"
    }
}

/// What something took on the days counted.
public struct UseAmount: Codable, Sendable, Equatable {
    /// The sum of the priced model calls.
    public let cost: Money

    /// Calls with no price of models that aren't on this Mac. They are in no sum, and never counted
    /// as zero.
    public let unpricedCalls: Int

    /// How long the models and tools worked, in milliseconds, with what was done side by side
    /// counted once. Waiting for the owner is in none of it.
    public let workMs: Int

    /// Makes the record from its fields.
    public init(cost: Money, unpricedCalls: Int, workMs: Int) {
        self.cost = cost
        self.unpricedCalls = unpricedCalls
        self.workMs = workMs
    }

    private enum CodingKeys: String, CodingKey {
        case cost
        case unpricedCalls = "unpriced_calls"
        case workMs = "work_ms"
    }
}

/// Which row of the usage page. A client keeps to it by giving it back.
public struct UseKey: Codable, Sendable, Equatable {
    /// What it is of.
    public let kind: UseKind

    /// Which chat, job, folder or model, by its id or its name in the settings. Null for a kind
    /// that is one row.
    public let id: String?

    /// Makes the record from its fields.
    public init(kind: UseKind, id: String? = nil) {
        self.kind = kind
        self.id = id
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case id
    }
}

/// What one chat, job, folder or model took.
public struct UseRow: Codable, Sendable, Equatable {
    /// Which.
    public let key: UseKey

    /// What it is called now. Null for a kind that is one row, and for a chat with no name.
    public let name: MarkedText?

    /// What it took.
    public let took: UseAmount

    /// Makes the record from its fields.
    public init(key: UseKey, name: MarkedText? = nil, took: UseAmount) {
        self.key = key
        self.name = name
        self.took = took
    }

    private enum CodingKeys: String, CodingKey {
        case key
        case name
        case took
    }
}

/// What one day took.
public struct UseDay: Codable, Sendable, Equatable {
    /// The day, in the zone the owner's times are shown in.
    public let day: Day

    /// What it took.
    public let took: UseAmount

    /// Makes the record from its fields.
    public init(day: Day, took: UseAmount) {
        self.day = day
        self.took = took
    }

    private enum CodingKeys: String, CodingKey {
        case day
        case took
    }
}
