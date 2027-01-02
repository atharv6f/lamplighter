// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// What an artifact is, which says how its parts are read.
public struct ArtifactType: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Text with headings, tables and charts.
    public static let document = ArtifactType(rawValue: "document")

    /// Slides.
    public static let slides = ArtifactType(rawValue: "slides")

    /// Rows and columns.
    public static let sheet = ArtifactType(rawValue: "sheet")

    /// One web page that does what it was asked for.
    public static let page = ArtifactType(rawValue: "page")

    /// Boxes and arrows.
    public static let whiteboard = ArtifactType(rawValue: "whiteboard")

    /// Every value this app knows, in the contract's order.
    public static let known: [ArtifactType] = [ArtifactType.document, ArtifactType.slides, ArtifactType.sheet, ArtifactType.page, ArtifactType.whiteboard]
}

/// How much room an artifact's look leaves between things.
public struct Spacing: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Little.
    public static let tight = Spacing(rawValue: "tight")

    /// The usual.
    public static let normal = Spacing(rawValue: "normal")

    /// A lot.
    public static let airy = Spacing(rawValue: "airy")

    /// Every value this app knows, in the contract's order.
    public static let known: [Spacing] = [Spacing.tight, Spacing.normal, Spacing.airy]
}

/// A look that every artifact is offered.
public struct OfferedLook: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The one an artifact starts with.
    public static let plain = OfferedLook(rawValue: "plain")

    /// Warm, in one typeface with serifs, with a lot of room.
    public static let letter = OfferedLook(rawValue: "letter")

    /// Blue and close together, in one typeface without serifs.
    public static let report = OfferedLook(rawValue: "report")

    /// Every value this app knows, in the contract's order.
    public static let known: [OfferedLook] = [OfferedLook.plain, OfferedLook.letter, OfferedLook.report]
}

/// What a change does to an artifact.
public struct ArtifactChangeKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Puts `new` in place of `old`, words that are in the part exactly once.
    public static let replace = ArtifactChangeKind(rawValue: "replace")

    /// Writes the part anew as `text`.
    public static let write = ArtifactChangeKind(rawValue: "write")

    /// Puts `text` after or before a part.
    public static let add = ArtifactChangeKind(rawValue: "add")

    /// Takes the part out, with what is under it.
    public static let remove = ArtifactChangeKind(rawValue: "remove")

    /// Puts the part after or before another.
    public static let move = ArtifactChangeKind(rawValue: "move")

    /// Lays the part out as `settings` says, such as where a box was dragged to or what was typed
    /// in it.
    public static let arrange = ArtifactChangeKind(rawValue: "arrange")

    /// Adds a tab of `type`, with `text` in it, or empty when that is left out. It goes last, or
    /// after the tab of `after`. An artifact without tabs first gets one for what is in it.
    public static let addTab = ArtifactChangeKind(rawValue: "add_tab")

    /// Gives the tab another name, which no other tab has.
    public static let nameTab = ArtifactChangeKind(rawValue: "name_tab")

    /// Adds a copy of the tab after it. With no part it copies all of an artifact without tabs.
    public static let copyTab = ArtifactChangeKind(rawValue: "copy_tab")

    /// Every value this app knows, in the contract's order.
    public static let known: [ArtifactChangeKind] = [ArtifactChangeKind.replace, ArtifactChangeKind.write, ArtifactChangeKind.add, ArtifactChangeKind.remove, ArtifactChangeKind.move, ArtifactChangeKind.arrange, ArtifactChangeKind.addTab, ArtifactChangeKind.nameTab, ArtifactChangeKind.copyTab]
}

/// Where a comment stands after one of its lines.
public struct CommentState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// You wrote it, and it has no answer yet.
    public static let waiting = CommentState(rawValue: "waiting")

    /// Lamplighter needs something from you before it can go on.
    public static let asks = CommentState(rawValue: "asks")

    /// It is answered, and what it changed is in the artifact.
    public static let done = CommentState(rawValue: "done")

    /// You kept it.
    public static let kept = CommentState(rawValue: "kept")

    /// You took back what it changed.
    public static let undone = CommentState(rawValue: "undone")

    /// Every value this app knows, in the contract's order.
    public static let known: [CommentState] = [CommentState.waiting, CommentState.asks, CommentState.done, CommentState.kept, CommentState.undone]
}

/// Who wrote a line of a comment.
public struct CommentWriter: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner.
    public static let you = CommentWriter(rawValue: "you")

    /// Lamplighter.
    public static let lamplighter = CommentWriter(rawValue: "lamplighter")

    /// Every value this app knows, in the contract's order.
    public static let known: [CommentWriter] = [CommentWriter.you, CommentWriter.lamplighter]
}

/// Who made a version of an artifact.
public struct VersionMaker: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner, in the app.
    public static let you = VersionMaker(rawValue: "you")

    /// Lamplighter, in a chat, a job or an answer to a comment.
    public static let lamplighter = VersionMaker(rawValue: "lamplighter")

    /// Every value this app knows, in the contract's order.
    public static let known: [VersionMaker] = [VersionMaker.you, VersionMaker.lamplighter]
}

/// What a version of an artifact did.
public struct VersionWork: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Made the artifact.
    public static let made = VersionWork(rawValue: "made")

    /// Changed what it says or how it is laid out.
    public static let changed = VersionWork(rawValue: "changed")

    /// Changed only its colors, fonts and spacing.
    public static let look = VersionWork(rawValue: "look")

    /// Gave it another title.
    public static let title = VersionWork(rawValue: "title")

    /// Put an earlier version back.
    public static let wentBack = VersionWork(rawValue: "went_back")

    /// Took back what an earlier version changed.
    public static let undid = VersionWork(rawValue: "undid")

    /// Every value this app knows, in the contract's order.
    public static let known: [VersionWork] = [VersionWork.made, VersionWork.changed, VersionWork.look, VersionWork.title, VersionWork.wentBack, VersionWork.undid]
}

/// One thing done for a comment while it is worked on.
public struct CommentStep: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A change that fits is written. It is made together with the answer.
    public static let wroteChange = CommentStep(rawValue: "wrote_change")

    /// A change was written and could not be taken, so it is written again.
    public static let changeDidNotFit = CommentStep(rawValue: "change_did_not_fit")

    /// Every value this app knows, in the contract's order.
    public static let known: [CommentStep] = [CommentStep.wroteChange, CommentStep.changeDidNotFit]
}

/// Why something needs the owner.
public struct AttentionKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A question is open.
    public static let question = AttentionKind(rawValue: "question")

    /// Lamplighter asked the owner something only they know. It stays until they answer or skip it.
    /// A job's also goes when the owner ends or removes the job, or when a later run of it asks
    /// something else.
    public static let choice = AttentionKind(rawValue: "choice")

    /// A chat or a job needs an app that it can't use yet. A chat's stays until the owner connects
    /// it or says not now, a job's until the job has it or goes on without it.
    public static let connect = AttentionKind(rawValue: "connect")

    /// A run failed, or its check failed.
    public static let failedRun = AttentionKind(rawValue: "failed_run")

    /// A job's run ended and said it couldn't finish. It stays until the owner marks it as seen or
    /// the job runs again.
    public static let unfinishedRun = AttentionKind(rawValue: "unfinished_run")

    /// A job's newest run said that the words which end the job hold now. It stays until the owner
    /// ends the job or keeps it going, or a later run no longer says so.
    public static let jobOver = AttentionKind(rawValue: "job_over")

    /// A job's run ended with something only the owner can do. It stays until the owner marks it as
    /// seen or carries on in its session, for 30 days at most.
    public static let yoursToDo = AttentionKind(rawValue: "yours_to_do")

    /// A run ended and could not be checked. It stays until the owner marks it as seen, runs it
    /// again or labels it. New to build.
    public static let uncheckedRun = AttentionKind(rawValue: "unchecked_run")

    /// A change Lamplighter suggests has finished its trial and waits for the owner.
    public static let candidateReady = AttentionKind(rawValue: "candidate_ready")

    /// A fact is held until the owner says it may be used.
    public static let heldFact = AttentionKind(rawValue: "held_fact")

    /// A connector's tools changed and are held back.
    public static let connectorHeldBack = AttentionKind(rawValue: "connector_held_back")

    /// A sign-in ends within a week, has ended, or was refused while a chat or a job needed it.
    public static let signInEnding = AttentionKind(rawValue: "sign_in_ending")

    /// A message was kept in safe mode and waits.
    public static let keptMessage = AttentionKind(rawValue: "kept_message")

    /// Every value this app knows, in the contract's order.
    public static let known: [AttentionKind] = [AttentionKind.question, AttentionKind.choice, AttentionKind.connect, AttentionKind.failedRun, AttentionKind.unfinishedRun, AttentionKind.jobOver, AttentionKind.yoursToDo, AttentionKind.uncheckedRun, AttentionKind.candidateReady, AttentionKind.heldFact, AttentionKind.connectorHeldBack, AttentionKind.signInEnding, AttentionKind.keptMessage]
}

/// What a notice is about.
public struct NoticeKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The service went into safe mode, or left it.
    public static let safeMode = NoticeKind(rawValue: "safe_mode")

    /// A watched program stopped answering, or answers again.
    public static let programDown = NoticeKind(rawValue: "program_down")

    /// A connector was held back, or a sign-in is ending.
    public static let connector = NoticeKind(rawValue: "connector")

    /// A step of the improvement loop: a trial began, ended, or a wait started.
    public static let improvement = NoticeKind(rawValue: "improvement")

    /// The service was off for more than a day.
    public static let wasOff = NoticeKind(rawValue: "was_off")

    /// The phone's channel stopped, or another program is taking its messages.
    public static let phone = NoticeKind(rawValue: "phone")

    /// A key for the stronger confirmation was enrolled. New to build.
    public static let keyEnrolled = NoticeKind(rawValue: "key_enrolled")

    /// A key for the stronger confirmation was dropped, because it left the anchor. New to build.
    public static let keyRemoved = NoticeKind(rawValue: "key_removed")

    /// Every value this app knows, in the contract's order.
    public static let known: [NoticeKind] = [NoticeKind.safeMode, NoticeKind.programDown, NoticeKind.connector, NoticeKind.improvement, NoticeKind.wasOff, NoticeKind.phone, NoticeKind.keyEnrolled, NoticeKind.keyRemoved]
}

/// A chat's or a job's permission mode. A mode only tightens the owner's rules and never loosens
/// them. New to build.
public struct PermissionMode: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Only actions that read. Every change is refused without a question.
    public static let readOnly = PermissionMode(rawValue: "read_only")

    /// Every change asks first.
    public static let ask = PermissionMode(rawValue: "ask")

    /// The owner's rules decide, as today. The default.
    public static let auto = PermissionMode(rawValue: "auto")

    /// Every value this app knows, in the contract's order.
    public static let known: [PermissionMode] = [PermissionMode.readOnly, PermissionMode.ask, PermissionMode.auto]
}

/// How much the model of a chat thinks before it answers. Each word means the same for every model,
/// and a model has only some of them.
public struct Thinking: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// As little as the model can, where that is less than its maker set.
    public static let quick = Thinking(rawValue: "quick")

    /// As its maker set it. The default.
    public static let normal = Thinking(rawValue: "normal")

    /// One step more than normal.
    public static let deep = Thinking(rawValue: "deep")

    /// The most the model can, where that is more than deep.
    public static let max = Thinking(rawValue: "max")

    /// Every value this app knows, in the contract's order.
    public static let known: [Thinking] = [Thinking.quick, Thinking.normal, Thinking.deep, Thinking.max]
}

/// How long the answers in a chat are. It never changes what the owner asks to have written, nor
/// how thoroughly the work is done.
public struct AnswerStyle: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The answer first, and then only what is needed. Warnings, errors and corrections stay whole.
    public static let short = AnswerStyle(rawValue: "short")

    /// As Lamplighter answers by itself. The default.
    public static let normal = AnswerStyle(rawValue: "normal")

    /// The answer, and then why it is so in plain words, with an example.
    public static let explain = AnswerStyle(rawValue: "explain")

    /// Every value this app knows, in the contract's order.
    public static let known: [AnswerStyle] = [AnswerStyle.short, AnswerStyle.normal, AnswerStyle.explain]
}

/// What a message can be about.
public struct AboutKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// One of the owner's jobs.
    public static let job = AboutKind(rawValue: "job")

    /// A saved fact.
    public static let fact = AboutKind(rawValue: "fact")

    /// One of Lamplighter's own pages, whose box the message was typed in. Its id is the page's
    /// name: `needs_you`, `sent_and_changed`, `connections`, `deleted`, `settings`, `jobs`,
    /// `artifacts`, `memory` or `skills`.
    public static let page = AboutKind(rawValue: "page")

    /// Every value this app knows, in the contract's order.
    public static let known: [AboutKind] = [AboutKind.job, AboutKind.fact, AboutKind.page]
}

/// What a session is for.
public struct SessionKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A chat.
    public static let chat = SessionKind(rawValue: "chat")

    /// A coding session: its runs work in a copy of a repository.
    public static let coding = SessionKind(rawValue: "coding")

    /// A review of a pull request or a branch.
    public static let review = SessionKind(rawValue: "review")

    /// The session of one occurrence of a job.
    public static let job = SessionKind(rawValue: "job")

    /// A helper run's own session, linked to the session that started it. Example: the browser
    /// reader.
    public static let helper = SessionKind(rawValue: "helper")

    /// The service's own session, which holds its notices.
    public static let service = SessionKind(rawValue: "service")

    /// Every value this app knows, in the contract's order.
    public static let known: [SessionKind] = [SessionKind.chat, SessionKind.coding, SessionKind.review, SessionKind.job, SessionKind.helper, SessionKind.service]
}

/// What a session is doing now.
public struct SessionState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// No run is open.
    public static let idle = SessionState(rawValue: "idle")

    /// A message is saved and waits for a worker.
    public static let waiting = SessionState(rawValue: "waiting")

    /// A run is working.
    public static let working = SessionState(rawValue: "working")

    /// A run waits on a question.
    public static let asking = SessionState(rawValue: "asking")

    /// Safe mode holds its message for later.
    public static let kept = SessionState(rawValue: "kept")

    /// Every value this app knows, in the contract's order.
    public static let known: [SessionState] = [SessionState.idle, SessionState.waiting, SessionState.working, SessionState.asking, SessionState.kept]
}

/// What a message to the owner is.
public struct ReplyKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The agent's reply.
    public static let reply = ReplyKind(rawValue: "reply")

    /// The harness's own notice inside a session: a run stopped, a question closed.
    public static let notice = ReplyKind(rawValue: "notice")

    /// Every value this app knows, in the contract's order.
    public static let known: [ReplyKind] = [ReplyKind.reply, ReplyKind.notice]
}

/// Something that happened in a session that is neither a message nor a step.
public struct MarkerKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The reply place moved.
    public static let moved = MarkerKind(rawValue: "moved")

    /// The permission mode changed.
    public static let modeChanged = MarkerKind(rawValue: "mode_changed")

    /// Older parts of the conversation were summarised or dropped to fit the model.
    public static let contextShortened = MarkerKind(rawValue: "context_shortened")

    /// The conversation could not be made to fit the model.
    public static let contextTooLarge = MarkerKind(rawValue: "context_too_large")

    /// The service carried this run on after a restart.
    public static let carriedOn = MarkerKind(rawValue: "carried_on")

    /// The working copy was marked as kept on this Mac.
    public static let markedKeptHere = MarkerKind(rawValue: "marked_kept_here")

    /// The session read outside text for the first time.
    public static let readOutside = MarkerKind(rawValue: "read_outside")

    /// An answer arrived that could not be taken: late, typed where a press was needed, or without
    /// its proof.
    public static let answerNotTaken = MarkerKind(rawValue: "answer_not_taken")

    /// Every value this app knows, in the contract's order.
    public static let known: [MarkerKind] = [MarkerKind.moved, MarkerKind.modeChanged, MarkerKind.contextShortened, MarkerKind.contextTooLarge, MarkerKind.carriedOn, MarkerKind.markedKeptHere, MarkerKind.readOutside, MarkerKind.answerNotTaken]
}

/// What a file of a message is.
public struct AttachedFileKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A PDF.
    public static let pdf = AttachedFileKind(rawValue: "pdf")

    /// A text file of any kind, such as notes, a table or code.
    public static let text = AttachedFileKind(rawValue: "text")

    /// A Word file.
    public static let word = AttachedFileKind(rawValue: "word")

    /// An Excel file.
    public static let workbook = AttachedFileKind(rawValue: "workbook")

    /// Every value this app knows, in the contract's order.
    public static let known: [AttachedFileKind] = [AttachedFileKind.pdf, AttachedFileKind.text, AttachedFileKind.word, AttachedFileKind.workbook]
}

/// How a choice ended.
public struct ChoiceEnding: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner pressed one of its answers.
    public static let answered = ChoiceEnding(rawValue: "answered")

    /// The owner pressed Skip.
    public static let skipped = ChoiceEnding(rawValue: "skipped")

    /// The owner typed something else, which was no question.
    public static let typed = ChoiceEnding(rawValue: "typed")

    /// Lamplighter asked something newer.
    public static let newer = ChoiceEnding(rawValue: "newer")

    /// The owner changed an earlier message, and it fell away with the rest.
    public static let replaced = ChoiceEnding(rawValue: "replaced")

    /// The owner connected the app it asked for.
    public static let connected = ChoiceEnding(rawValue: "connected")

    /// Every value this app knows, in the contract's order.
    public static let known: [ChoiceEnding] = [ChoiceEnding.answered, ChoiceEnding.skipped, ChoiceEnding.typed, ChoiceEnding.newer, ChoiceEnding.replaced, ChoiceEnding.connected]
}

/// What a count of the owner's own use counts, which says what its amounts are in.
public struct UseCount: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// What was spent, in millionths of a dollar.
    public static let money = UseCount(rawValue: "money")

    /// How long the work took, in milliseconds.
    public static let workTime = UseCount(rawValue: "work_time")

    /// Messages the owner sent.
    public static let messages = UseCount(rawValue: "messages")

    /// Runs of jobs.
    public static let jobRuns = UseCount(rawValue: "job_runs")

    /// Chats.
    public static let chats = UseCount(rawValue: "chats")

    /// Tool calls.
    public static let toolCalls = UseCount(rawValue: "tool_calls")

    /// Times the owner was asked for a yes.
    public static let permissionAsks = UseCount(rawValue: "permission_asks")

    /// Tokens.
    public static let tokens = UseCount(rawValue: "tokens")

    /// Every value this app knows, in the contract's order.
    public static let known: [UseCount] = [UseCount.money, UseCount.workTime, UseCount.messages, UseCount.jobRuns, UseCount.chats, UseCount.toolCalls, UseCount.permissionAsks, UseCount.tokens]
}

/// What each row of a count of the owner's own use is of.
public struct UseBy: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// All of it.
    public static let total = UseBy(rawValue: "total")

    /// A tool, by the name the code gives it.
    public static let tool = UseBy(rawValue: "tool")

    /// A model.
    public static let model = UseBy(rawValue: "model")

    /// A chat.
    public static let chat = UseBy(rawValue: "chat")

    /// A folder of chats.
    public static let folder = UseBy(rawValue: "folder")

    /// A job.
    public static let job = UseBy(rawValue: "job")

    /// A day.
    public static let day = UseBy(rawValue: "day")

    /// A day of the week.
    public static let weekday = UseBy(rawValue: "weekday")

    /// An hour of the day.
    public static let hour = UseBy(rawValue: "hour")

    /// Models, tools and waiting for the owner.
    public static let part = UseBy(rawValue: "part")

    /// One run.
    public static let run = UseBy(rawValue: "run")

    /// One step of a run.
    public static let step = UseBy(rawValue: "step")

    /// Every value this app knows, in the contract's order.
    public static let known: [UseBy] = [UseBy.total, UseBy.tool, UseBy.model, UseBy.chat, UseBy.folder, UseBy.job, UseBy.day, UseBy.weekday, UseBy.hour, UseBy.part, UseBy.run, UseBy.step]
}

/// Where a working copy stands.
public struct CopyState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It can be worked in.
    public static let ready = CopyState(rawValue: "ready")

    /// It was discarded.
    public static let discarded = CopyState(rawValue: "discarded")

    /// A kill cut its making off. It can only be discarded.
    public static let unfinished = CopyState(rawValue: "unfinished")

    /// Every value this app knows, in the contract's order.
    public static let known: [CopyState] = [CopyState.ready, CopyState.discarded, CopyState.unfinished]
}

/// Whether a connector can be used.
public struct ConnectorState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Its tools are approved and its sign-in works.
    public static let ready = ConnectorState(rawValue: "ready")

    /// Its tools changed since the owner approved them. Nothing of it is used until they have
    /// looked.
    public static let heldBack = ConnectorState(rawValue: "held_back")

    /// Its tools have never been approved.
    public static let notApproved = ConnectorState(rawValue: "not_approved")

    /// It is not signed in, or its sign-in has ended.
    public static let signInNeeded = ConnectorState(rawValue: "sign_in_needed")

    /// Its server does not answer.
    public static let down = ConnectorState(rawValue: "down")

    /// Every value this app knows, in the contract's order.
    public static let known: [ConnectorState] = [ConnectorState.ready, ConnectorState.heldBack, ConnectorState.notApproved, ConnectorState.signInNeeded, ConnectorState.down]
}

/// What the owner must give Lamplighter to sign in to an account.
public struct SignInNeeds: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Nothing: the sign-in opens in the browser.
    public static let nothing = SignInNeeds(rawValue: "nothing")

    /// The id of an app the owner makes at the service.
    public static let clientId = SignInNeeds(rawValue: "client_id")

    /// The id and the secret of an app the owner makes at the service.
    public static let clientIdAndSecret = SignInNeeds(rawValue: "client_id_and_secret")

    /// An access token, and the day it ends.
    public static let token = SignInNeeds(rawValue: "token")

    /// Every value this app knows, in the contract's order.
    public static let known: [SignInNeeds] = [SignInNeeds.nothing, SignInNeeds.clientId, SignInNeeds.clientIdAndSecret, SignInNeeds.token]
}

/// How a tool differs from the copy the owner approved.
public struct ToolChange: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Unchanged.
    public static let same = ToolChange(rawValue: "same")

    /// Its description or its arguments changed.
    public static let changed = ToolChange(rawValue: "changed")

    /// It was not there when the owner approved.
    public static let new = ToolChange(rawValue: "new")

    /// It was approved and is no longer offered.
    public static let gone = ToolChange(rawValue: "gone")

    /// Every value this app knows, in the contract's order.
    public static let known: [ToolChange] = [ToolChange.same, ToolChange.changed, ToolChange.new, ToolChange.gone]
}

/// When Lamplighter uses an account.
public struct AccountUse: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// When it fits what the owner asked for.
    public static let fits = AccountUse(rawValue: "fits")

    /// Only when the owner names it.
    public static let named = AccountUse(rawValue: "named")

    /// Only in chats on a model on this Mac. In any other chat it isn't there.
    public static let `private` = AccountUse(rawValue: "private")

    /// Every value this app knows, in the contract's order.
    public static let known: [AccountUse] = [AccountUse.fits, AccountUse.named, AccountUse.`private`]
}

/// Whether a run may use one tool of an account.
public struct AccountAnswer: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Without asking.
    public static let allow = AccountAnswer(rawValue: "allow")

    /// After asking the owner each time.
    public static let ask = AccountAnswer(rawValue: "ask")

    /// No run is given it.
    public static let never = AccountAnswer(rawValue: "never")

    /// Every value this app knows, in the contract's order.
    public static let known: [AccountAnswer] = [AccountAnswer.allow, AccountAnswer.ask, AccountAnswer.never]
}

/// The picture in an account's round mark.
public struct AccountSymbol: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The first letter of the account's name.
    public static let letter = AccountSymbol(rawValue: "letter")

    /// A briefcase.
    public static let briefcase = AccountSymbol(rawValue: "briefcase")

    /// A house.
    public static let house = AccountSymbol(rawValue: "house")

    /// Office buildings.
    public static let buildings = AccountSymbol(rawValue: "buildings")

    /// A graduation cap.
    public static let school = AccountSymbol(rawValue: "school")

    /// One person.
    public static let person = AccountSymbol(rawValue: "person")

    /// Two people.
    public static let people = AccountSymbol(rawValue: "people")

    /// A heart.
    public static let heart = AccountSymbol(rawValue: "heart")

    /// A bank.
    public static let bank = AccountSymbol(rawValue: "bank")

    /// A shopping bag.
    public static let bag = AccountSymbol(rawValue: "bag")

    /// An aeroplane.
    public static let plane = AccountSymbol(rawValue: "plane")

    /// The marks around code.
    public static let code = AccountSymbol(rawValue: "code")

    /// A flask.
    public static let flask = AccountSymbol(rawValue: "flask")

    /// A book.
    public static let book = AccountSymbol(rawValue: "book")

    /// A painter's palette.
    public static let palette = AccountSymbol(rawValue: "palette")

    /// A note of music.
    public static let music = AccountSymbol(rawValue: "music")

    /// A camera.
    public static let camera = AccountSymbol(rawValue: "camera")

    /// A wrench.
    public static let wrench = AccountSymbol(rawValue: "wrench")

    /// A leaf.
    public static let leaf = AccountSymbol(rawValue: "leaf")

    /// A star.
    public static let star = AccountSymbol(rawValue: "star")

    /// A flag.
    public static let flag = AccountSymbol(rawValue: "flag")

    /// A shield.
    public static let shield = AccountSymbol(rawValue: "shield")

    /// A bolt of lightning.
    public static let bolt = AccountSymbol(rawValue: "bolt")

    /// A globe.
    public static let globe = AccountSymbol(rawValue: "globe")

    /// A desk lamp.
    public static let lamp = AccountSymbol(rawValue: "lamp")

    /// Every value this app knows, in the contract's order.
    public static let known: [AccountSymbol] = [AccountSymbol.letter, AccountSymbol.briefcase, AccountSymbol.house, AccountSymbol.buildings, AccountSymbol.school, AccountSymbol.person, AccountSymbol.people, AccountSymbol.heart, AccountSymbol.bank, AccountSymbol.bag, AccountSymbol.plane, AccountSymbol.code, AccountSymbol.flask, AccountSymbol.book, AccountSymbol.palette, AccountSymbol.music, AccountSymbol.camera, AccountSymbol.wrench, AccountSymbol.leaf, AccountSymbol.star, AccountSymbol.flag, AccountSymbol.shield, AccountSymbol.bolt, AccountSymbol.globe, AccountSymbol.lamp]
}

/// The colour of an account's round mark.
public struct AccountColour: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Olive green.
    public static let olive = AccountColour(rawValue: "olive")

    /// Plum.
    public static let plum = AccountColour(rawValue: "plum")

    /// Dark amber.
    public static let amber = AccountColour(rawValue: "amber")

    /// Teal.
    public static let teal = AccountColour(rawValue: "teal")

    /// Blue.
    public static let blue = AccountColour(rawValue: "blue")

    /// Rust red.
    public static let rust = AccountColour(rawValue: "rust")

    /// Every value this app knows, in the contract's order.
    public static let known: [AccountColour] = [AccountColour.olive, AccountColour.plum, AccountColour.amber, AccountColour.teal, AccountColour.blue, AccountColour.rust]
}

/// What kind of thing was deleted. It names the thing together with its id.
public struct DeletedKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// An artifact.
    public static let artifact = DeletedKind(rawValue: "artifact")

    /// A chat.
    public static let chat = DeletedKind(rawValue: "chat")

    /// A comment on an artifact.
    public static let comment = DeletedKind(rawValue: "comment")

    /// A fact you forgot.
    public static let fact = DeletedKind(rawValue: "fact")

    /// A folder of chats.
    public static let folder = DeletedKind(rawValue: "folder")

    /// A job.
    public static let job = DeletedKind(rawValue: "job")

    /// A skill.
    public static let skill = DeletedKind(rawValue: "skill")

    /// Every value this app knows, in the contract's order.
    public static let known: [DeletedKind] = [DeletedKind.artifact, DeletedKind.chat, DeletedKind.comment, DeletedKind.fact, DeletedKind.folder, DeletedKind.job, DeletedKind.skill]
}

/// What the file tools may do in a folder of the Mac the owner opened.
public struct FolderAccess: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Read what is in it, and change nothing.
    public static let read = FolderAccess(rawValue: "read")

    /// Read and change what is in it.
    public static let change = FolderAccess(rawValue: "change")

    /// Every value this app knows, in the contract's order.
    public static let known: [FolderAccess] = [FolderAccess.read, FolderAccess.change]
}

/// What was typed into a document.
public struct DocumentTypedKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The words of a part or of one cell of a table are now `runs`.
    public static let write = DocumentTypedKind(rawValue: "write")

    /// A box was ticked or its tick taken away, as `done` says.
    public static let tick = DocumentTypedKind(rawValue: "tick")

    /// A new part, with `runs` as its words, right after `part` or first.
    public static let add = DocumentTypedKind(rawValue: "add")

    /// The part was deleted. A heading goes alone, and its section stays.
    public static let remove = DocumentTypedKind(rawValue: "remove")

    /// Every value this app knows, in the contract's order.
    public static let known: [DocumentTypedKind] = [DocumentTypedKind.write, DocumentTypedKind.tick, DocumentTypedKind.add, DocumentTypedKind.remove]
}

/// What kind of thing a candidate changes.
public struct Surface: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A skill.
    public static let skill = Surface(rawValue: "skill")

    /// The words that describe a tool to the model.
    public static let toolDescription = Surface(rawValue: "tool_description")

    /// The standing instructions.
    public static let instructions = Surface(rawValue: "instructions")

    /// A setting of the config.
    public static let settings = Surface(rawValue: "settings")

    /// Every value this app knows, in the contract's order.
    public static let known: [Surface] = [Surface.skill, Surface.toolDescription, Surface.instructions, Surface.settings]
}

/// Where a candidate stands.
public struct CandidateStage: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is stored and nothing tries it yet.
    public static let suggested = CandidateStage(rawValue: "suggested")

    /// The gate kept it on both sets of tasks. Its rollout starts here.
    public static let gatePassed = CandidateStage(rawValue: "gate_passed")

    /// It rehearses beside real jobs and does nothing.
    public static let shadow = CandidateStage(rawValue: "shadow")

    /// It runs a share of real jobs.
    public static let share = CandidateStage(rawValue: "share")

    /// It is the config in use.
    public static let promoted = CandidateStage(rawValue: "promoted")

    /// The owner or its rollout put it away, and it is out of use.
    public static let withdrawn = CandidateStage(rawValue: "withdrawn")

    /// It was in use, and the owner went back to the version before it.
    public static let reverted = CandidateStage(rawValue: "reverted")

    /// Every value this app knows, in the contract's order.
    public static let known: [CandidateStage] = [CandidateStage.suggested, CandidateStage.gatePassed, CandidateStage.shadow, CandidateStage.share, CandidateStage.promoted, CandidateStage.withdrawn, CandidateStage.reverted]
}

/// How a job's own run said the job went. It is the model's word: `could_not_finish` can be taken
/// at that, and `done` never makes a run verified.
public struct JobEndingKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It did all that was asked, also when what it found is bad news.
    public static let done = JobEndingKind(rawValue: "done")

    /// It looked, and there was nothing to report.
    public static let nothingNew = JobEndingKind(rawValue: "nothing_new")

    /// Some part of it couldn't be done. The headline names what was missing.
    public static let couldNotFinish = JobEndingKind(rawValue: "could_not_finish")

    /// Every value this app knows, in the contract's order.
    public static let known: [JobEndingKind] = [JobEndingKind.done, JobEndingKind.nothingNew, JobEndingKind.couldNotFinish]
}

/// How one occurrence of a job stands.
public struct OccurrenceState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Its run is open.
    public static let running = OccurrenceState(rawValue: "running")

    /// It waits for the owner: for an answer to a question, or for a new sign-in, which `reason`
    /// says.
    public static let waiting = OccurrenceState(rawValue: "waiting")

    /// It ran and its result reached the owner.
    public static let ok = OccurrenceState(rawValue: "ok")

    /// It ran and failed, or its check failed.
    public static let failed = OccurrenceState(rawValue: "failed")

    /// It ran and its result could not be delivered.
    public static let deliveryFailed = OccurrenceState(rawValue: "delivery_failed")

    /// It was not started. `reason` says why.
    public static let refused = OccurrenceState(rawValue: "refused")

    /// It was not started because of another occurrence or because nothing was new. `reason` says
    /// which.
    public static let skipped = OccurrenceState(rawValue: "skipped")

    /// It waited on a question nobody answered.
    public static let expired = OccurrenceState(rawValue: "expired")

    /// Every value this app knows, in the contract's order.
    public static let known: [OccurrenceState] = [OccurrenceState.running, OccurrenceState.waiting, OccurrenceState.ok, OccurrenceState.failed, OccurrenceState.deliveryFailed, OccurrenceState.refused, OccurrenceState.skipped, OccurrenceState.expired]
}

/// A day of the week.
public struct Weekday: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Monday.
    public static let mon = Weekday(rawValue: "mon")

    /// Tuesday.
    public static let tue = Weekday(rawValue: "tue")

    /// Wednesday.
    public static let wed = Weekday(rawValue: "wed")

    /// Thursday.
    public static let thu = Weekday(rawValue: "thu")

    /// Friday.
    public static let fri = Weekday(rawValue: "fri")

    /// Saturday.
    public static let sat = Weekday(rawValue: "sat")

    /// Sunday.
    public static let sun = Weekday(rawValue: "sun")

    /// Every value this app knows, in the contract's order.
    public static let known: [Weekday] = [Weekday.mon, Weekday.tue, Weekday.wed, Weekday.thu, Weekday.fri, Weekday.sat, Weekday.sun]
}

/// When a job tells the owner about a run. New to build.
public struct Telling: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// After every run.
    public static let always = Telling(rawValue: "always")

    /// Only when there is news or a problem. Silence then means it ran, passed and said it found
    /// nothing new.
    public static let newsOrProblem = Telling(rawValue: "news_or_problem")

    /// Every value this app knows, in the contract's order.
    public static let known: [Telling] = [Telling.always, Telling.newsOrProblem]
}

/// What starts a job.
public struct JobStartKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Times of the day.
    public static let times = JobStartKind(rawValue: "times")

    /// Every so many minutes.
    public static let every = JobStartKind(rawValue: "every")

    /// One time.
    public static let once = JobStartKind(rawValue: "once")

    /// New email.
    public static let email = JobStartKind(rawValue: "email")

    /// Every value this app knows, in the contract's order.
    public static let known: [JobStartKind] = [JobStartKind.times, JobStartKind.every, JobStartKind.once, JobStartKind.email]
}

/// One part of a job's page.
public struct JobPart: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Where the job stands, in a line.
    public static let headline = JobPart(rawValue: "headline")

    /// What waits for the owner, while something does.
    public static let needsYou = JobPart(rawValue: "needs_you")

    /// The page or sheet it keeps up to date.
    public static let page = JobPart(rawValue: "page")

    /// Its newest result.
    public static let result = JobPart(rawValue: "result")

    /// What it did lately.
    public static let doneLately = JobPart(rawValue: "done_lately")

    /// What comes next.
    public static let comingUp = JobPart(rawValue: "coming_up")

    /// What it may use, and where it may send.
    public static let whatItMayDo = JobPart(rawValue: "what_it_may_do")

    /// Every value this app knows, in the contract's order.
    public static let known: [JobPart] = [JobPart.headline, JobPart.needsYou, JobPart.page, JobPart.result, JobPart.doneLately, JobPart.comingUp, JobPart.whatItMayDo]
}

/// What a check looks at.
public struct WatchKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// New email.
    public static let email = WatchKind(rawValue: "email")

    /// Web pages.
    public static let web = WatchKind(rawValue: "web")

    /// Every value this app knows, in the contract's order.
    public static let known: [WatchKind] = [WatchKind.email, WatchKind.web]
}

/// The part of a check that words of its sentence show. The owner changes it by saying so in the
/// chat.
public struct WatchField: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A sender, an account or a page.
    public static let looksAt = WatchField(rawValue: "looks_at")

    /// When it looks at the pages.
    public static let looksWhen = WatchField(rawValue: "looks_when")

    /// What is worth telling.
    public static let tells = WatchField(rawValue: "tells")

    /// When it is told.
    public static let when = WatchField(rawValue: "when")

    /// What ends the check.
    public static let until = WatchField(rawValue: "until")

    /// What is told at night.
    public static let atNight = WatchField(rawValue: "at_night")

    /// Every value this app knows, in the contract's order.
    public static let known: [WatchField] = [WatchField.looksAt, WatchField.looksWhen, WatchField.tells, WatchField.when, WatchField.until, WatchField.atNight]
}

/// Where the service reads the owner's public keys from. The anchor is what makes a key the
/// owner's: it must be a place that a program running as the owner cannot write without the owner.
/// The service says which anchors it takes. Which ones it takes is built into the service and is
/// never a setting, because a setting is a file a program could change.
public struct KeyAnchor: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A file that belongs to the system. macOS itself asks for an administrator's password or
    /// Touch ID before it is written. The service takes it only when the file, its folder and every
    /// folder above it belong to root and can be written by root alone. The first anchor to build.
    public static let adminFile = KeyAnchor(rawValue: "admin_file")

    /// A keychain group that only programs signed by Lamplighter's maker can write. No password is
    /// asked. Later, once a run on the Mac has shown it holds.
    public static let signedKeychain = KeyAnchor(rawValue: "signed_keychain")

    /// A file in the store folder. Any program running as the owner could replace it, so it proves
    /// nothing. For the trial copy and for tests only. A service that takes it says
    /// `signed_confirmation` is false in `protection.list`.
    public static let store = KeyAnchor(rawValue: "store")

    /// Every value this app knows, in the contract's order.
    public static let known: [KeyAnchor] = [KeyAnchor.adminFile, KeyAnchor.signedKeychain, KeyAnchor.store]
}

/// The five states the app can always tell apart. The link reports three; the app works out the
/// other two with Mac steps.
public struct ServiceState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// No service process. Known from launchd and the heartbeat file. The read-only reader gives it
    /// as its own state.
    public static let notRunning = ServiceState(rawValue: "not_running")

    /// launchd runs the process and the socket is not open yet. Known from launchd, never from the
    /// link.
    public static let starting = ServiceState(rawValue: "starting")

    /// The service is open and still reading the runs a kill left open. Reads work. A message is
    /// saved and runs after. Any other act that would run work is refused with `not_ready`.
    public static let reading = ServiceState(rawValue: "reading")

    /// It is up and doing work.
    public static let serving = ServiceState(rawValue: "serving")

    /// It is up, takes messages and runs nothing.
    public static let safeMode = ServiceState(rawValue: "safe_mode")

    /// Every value this app knows, in the contract's order.
    public static let known: [ServiceState] = [ServiceState.notRunning, ServiceState.starting, ServiceState.reading, ServiceState.serving, ServiceState.safeMode]
}

/// What is at the other end of the socket.
public struct LinkRole: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The running service.
    public static let service = LinkRole(rawValue: "service")

    /// The read-only reader, started while the service is not running. Every act is refused.
    public static let reader = LinkRole(rawValue: "reader")

    /// A trial copy of the service with its own store. It says so, so that the app can never
    /// mistake it for the real one.
    public static let trial = LinkRole(rawValue: "trial")

    /// Every value this app knows, in the contract's order.
    public static let known: [LinkRole] = [LinkRole.service, LinkRole.reader, LinkRole.trial]
}

/// A set of records kept outside the event log. Each has a `Rev` that changes when anything in it
/// does.
public struct CollectionName: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// What needs the owner.
    public static let attention = CollectionName(rawValue: "attention")

    /// The jobs in force.
    public static let jobs = CollectionName(rawValue: "jobs")

    /// The run ledger: every occurrence of every job.
    public static let jobRuns = CollectionName(rawValue: "job_runs")

    /// The facts kept across sessions.
    public static let memory = CollectionName(rawValue: "memory")

    /// The skills in the config in use, and the owner's drafts.
    public static let skills = CollectionName(rawValue: "skills")

    /// Candidates, their moves and reports, and the active config.
    public static let improvement = CollectionName(rawValue: "improvement")

    /// The book of experiments.
    public static let experiments = CollectionName(rawValue: "experiments")

    /// Connector servers and their tools.
    public static let connectors = CollectionName(rawValue: "connectors")

    /// The folders of the Mac the owner opened.
    public static let diskFolders = CollectionName(rawValue: "disk_folders")

    /// The web sites the browser may read signed in.
    public static let sites = CollectionName(rawValue: "sites")

    /// Working copies.
    public static let copies = CollectionName(rawValue: "copies")

    /// The models, the routes and whether each local server is up.
    public static let models = CollectionName(rawValue: "models")

    /// The models on their way to this Mac.
    public static let downloads = CollectionName(rawValue: "downloads")

    /// The tests of the models on this Mac.
    public static let modelTests = CollectionName(rawValue: "model_tests")

    /// The owner's settings, rules and instructions.
    public static let settings = CollectionName(rawValue: "settings")

    /// Which secrets are set. Never their values.
    public static let secrets = CollectionName(rawValue: "secrets")

    /// The phone's pairing.
    public static let phone = CollectionName(rawValue: "phone")

    /// Folders of chats.
    public static let folders = CollectionName(rawValue: "folders")

    /// Pages the service waits for the app to lay out.
    public static let pageLayouts = CollectionName(rawValue: "page_layouts")

    /// Long pieces of work the service does for a client.
    public static let operations = CollectionName(rawValue: "operations")

    /// The documents, slides, sheets, pages and whiteboards.
    public static let artifacts = CollectionName(rawValue: "artifacts")

    /// The comments on them.
    public static let comments = CollectionName(rawValue: "comments")

    /// What the owner deleted and can bring back.
    public static let deleted = CollectionName(rawValue: "deleted")

    /// Every value this app knows, in the contract's order.
    public static let known: [CollectionName] = [CollectionName.attention, CollectionName.jobs, CollectionName.jobRuns, CollectionName.memory, CollectionName.skills, CollectionName.improvement, CollectionName.experiments, CollectionName.connectors, CollectionName.diskFolders, CollectionName.sites, CollectionName.copies, CollectionName.models, CollectionName.downloads, CollectionName.modelTests, CollectionName.settings, CollectionName.secrets, CollectionName.phone, CollectionName.folders, CollectionName.pageLayouts, CollectionName.operations, CollectionName.artifacts, CollectionName.comments, CollectionName.deleted]
}

/// Where a piece of work stands.
public struct OperationState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is going.
    public static let running = OperationState(rawValue: "running")

    /// It finished and has a result.
    public static let done = OperationState(rawValue: "done")

    /// It ended with a failure.
    public static let failed = OperationState(rawValue: "failed")

    /// It was stopped.
    public static let cancelled = OperationState(rawValue: "cancelled")

    /// Every value this app knows, in the contract's order.
    public static let known: [OperationState] = [OperationState.running, OperationState.done, OperationState.failed, OperationState.cancelled]
}

/// What a message can link.
public struct LinkedKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A chat, or the session of a job's run.
    public static let chat = LinkedKind(rawValue: "chat")

    /// A saved fact.
    public static let fact = LinkedKind(rawValue: "fact")

    /// An artifact, such as a document or a sheet.
    public static let artifact = LinkedKind(rawValue: "artifact")

    /// A job.
    public static let job = LinkedKind(rawValue: "job")

    /// Every value this app knows, in the contract's order.
    public static let known: [LinkedKind] = [LinkedKind.chat, LinkedKind.fact, LinkedKind.artifact, LinkedKind.job]
}

/// Whether a linked thing can still be shown.
public struct LinkedState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is there.
    public static let there = LinkedState(rawValue: "there")

    /// The owner deleted it, or a newer fact replaced it.
    public static let deleted = LinkedState(rawValue: "deleted")

    /// Every value this app knows, in the contract's order.
    public static let known: [LinkedState] = [LinkedState.there, LinkedState.deleted]
}

/// How an artifact is linked with another thing.
public struct ArtifactLinkKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The chat it was made in.
    public static let madeIn = ArtifactLinkKind(rawValue: "made_in")

    /// The sheet that a page keeps its rows in.
    public static let rowsIn = ArtifactLinkKind(rawValue: "rows_in")

    /// The job whose runs keep it up to date.
    public static let keptBy = ArtifactLinkKind(rawValue: "kept_by")

    /// What uses it: a chat whose message links it, or a page that keeps its rows in it.
    public static let usedIn = ArtifactLinkKind(rawValue: "used_in")

    /// Every value this app knows, in the contract's order.
    public static let known: [ArtifactLinkKind] = [ArtifactLinkKind.madeIn, ArtifactLinkKind.rowsIn, ArtifactLinkKind.keptBy, ArtifactLinkKind.usedIn]
}

/// What a fact is about.
public struct MemoryType: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// How the owner wants things done.
    public static let feedback = MemoryType(rawValue: "feedback")

    /// A fact about the owner.
    public static let user = MemoryType(rawValue: "user")

    /// A fact about a piece of work.
    public static let project = MemoryType(rawValue: "project")

    /// Where something is.
    public static let reference = MemoryType(rawValue: "reference")

    /// Every value this app knows, in the contract's order.
    public static let known: [MemoryType] = [MemoryType.feedback, MemoryType.user, MemoryType.project, MemoryType.reference]
}

/// Whether a fact is used.
public struct MemoryStatus: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is used.
    public static let active = MemoryStatus(rawValue: "active")

    /// It is held: not used until the owner keeps it. Left for 30 days, it is discarded.
    public static let quarantined = MemoryStatus(rawValue: "quarantined")

    /// The owner forgot it.
    public static let forgotten = MemoryStatus(rawValue: "forgotten")

    /// The owner discarded it while it was held.
    public static let rejected = MemoryStatus(rawValue: "rejected")

    /// A newer fact replaced it.
    public static let replaced = MemoryStatus(rawValue: "replaced")

    /// The owner forgot it, and nothing it said is left.
    public static let emptied = MemoryStatus(rawValue: "emptied")

    /// Every value this app knows, in the contract's order.
    public static let known: [MemoryStatus] = [MemoryStatus.active, MemoryStatus.quarantined, MemoryStatus.forgotten, MemoryStatus.rejected, MemoryStatus.replaced, MemoryStatus.emptied]
}

/// Which model does the work. Work kept on this Mac always uses only the model there.
public struct RouteChoice: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Only the model on this Mac.
    public static let thisMacOnly = RouteChoice(rawValue: "this_mac_only")

    /// The model on this Mac first, moving up to the paid model when it fails.
    public static let thisMacFirst = RouteChoice(rawValue: "this_mac_first")

    /// The paid model. This is how the settings ship.
    public static let paidOnly = RouteChoice(rawValue: "paid_only")

    /// Every value this app knows, in the contract's order.
    public static let known: [RouteChoice] = [RouteChoice.thisMacOnly, RouteChoice.thisMacFirst, RouteChoice.paidOnly]
}

/// What a model is used for.
public struct ModelUse: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Chats and jobs. Each run starts on it.
    public static let main = ModelUse(rawValue: "main")

    /// Takes over a run that the main model cannot finish. When the main model is on this Mac and
    /// this one isn't, the owner is asked first.
    public static let backup = ModelUse(rawValue: "backup")

    /// Every value this app knows, in the contract's order.
    public static let known: [ModelUse] = [ModelUse.main, ModelUse.backup]
}

/// What runs a model on this Mac. The owner starts and stops their own apps.
public struct ModelApp: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Ollama.
    public static let ollama = ModelApp(rawValue: "ollama")

    /// LM Studio.
    public static let lmStudio = ModelApp(rawValue: "lm_studio")

    /// A llama.cpp server the owner started.
    public static let llamaCpp = ModelApp(rawValue: "llama_cpp")

    /// No app of the owner's: the model files already on this Mac, which Lamplighter runs itself.
    public static let lamplighter = ModelApp(rawValue: "lamplighter")

    /// Every value this app knows, in the contract's order.
    public static let known: [ModelApp] = [ModelApp.ollama, ModelApp.lmStudio, ModelApp.llamaCpp, ModelApp.lamplighter]
}

/// Whether an app that runs models can be asked now.
public struct ModelAppState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It answers, and its models are listed.
    public static let ready = ModelAppState(rawValue: "ready")

    /// It is up and not ready yet.
    public static let loading = ModelAppState(rawValue: "loading")

    /// It asks for a token of its own, so its models are not known.
    public static let needsToken = ModelAppState(rawValue: "needs_token")

    /// It is installed and is not serving now.
    public static let closed = ModelAppState(rawValue: "closed")

    /// It answers in a way this version does not know.
    public static let unreadable = ModelAppState(rawValue: "unreadable")

    /// Every value this app knows, in the contract's order.
    public static let known: [ModelAppState] = [ModelAppState.ready, ModelAppState.loading, ModelAppState.needsToken, ModelAppState.closed, ModelAppState.unreadable]
}

/// Why a link to Hugging Face gave no model.
public struct LinkProblem: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// No model is there, or not for everyone.
    public static let noSuch = LinkProblem(rawValue: "no_such")

    /// The model does not chat.
    public static let notChat = LinkProblem(rawValue: "not_chat")

    /// Nobody gives the model as a GGUF file, which is what runs on this Mac.
    public static let noGguf = LinkProblem(rawValue: "no_gguf")

    /// Every value this app knows, in the contract's order.
    public static let known: [LinkProblem] = [LinkProblem.noSuch, LinkProblem.notChat, LinkProblem.noGguf]
}

/// Why a model cannot be used.
public struct UnfitReason: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The app has it from another computer, or does not say where it runs.
    public static let notOnThisMac = UnfitReason(rawValue: "not_on_this_mac")

    /// It cannot call tools, or the app does not say that it can.
    public static let noTools = UnfitReason(rawValue: "no_tools")

    /// It takes in too little text at once, or the app does not say how much.
    public static let smallWindow = UnfitReason(rawValue: "small_window")

    /// It needs more memory than this Mac can give it.
    public static let tooBig = UnfitReason(rawValue: "too_big")

    /// Its owner gives it on Hugging Face only to accounts they let in.
    public static let needsAccount = UnfitReason(rawValue: "needs_account")

    /// Every value this app knows, in the contract's order.
    public static let known: [UnfitReason] = [UnfitReason.notOnThisMac, UnfitReason.noTools, UnfitReason.smallWindow, UnfitReason.tooBig, UnfitReason.needsAccount]
}

/// Where the download of a model stands.
public struct DownloadState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is on its way.
    public static let downloading = DownloadState(rawValue: "downloading")

    /// The network or Hugging Face does not answer now. It goes on by itself once they do.
    public static let waiting = DownloadState(rawValue: "waiting")

    /// It stopped, and `problem` says why. Asking for it again starts it again from what is here.
    public static let failed = DownloadState(rawValue: "failed")

    /// Every value this app knows, in the contract's order.
    public static let known: [DownloadState] = [DownloadState.downloading, DownloadState.waiting, DownloadState.failed]
}

/// Why a download failed.
public struct DownloadProblem: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The disk has no room for it.
    public static let noSpace = DownloadProblem(rawValue: "no_space")

    /// Hugging Face has no such model file, or no longer.
    public static let gone = DownloadProblem(rawValue: "gone")

    /// Its owner gives it only to accounts they let in.
    public static let needsAccount = DownloadProblem(rawValue: "needs_account")

    /// The file that came is not the one Hugging Face names. It was removed.
    public static let damaged = DownloadProblem(rawValue: "damaged")

    /// The disk could not be written or read.
    public static let disk = DownloadProblem(rawValue: "disk")

    /// Something failed inside the service.
    public static let fault = DownloadProblem(rawValue: "fault")

    /// Every value this app knows, in the contract's order.
    public static let known: [DownloadProblem] = [DownloadProblem.noSpace, DownloadProblem.gone, DownloadProblem.needsAccount, DownloadProblem.damaged, DownloadProblem.disk, DownloadProblem.fault]
}

/// Where the test of a model on this Mac stands.
public struct LocalTestState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It starts by itself, once no chat and no job runs.
    public static let waiting = LocalTestState(rawValue: "waiting")

    /// It is asking its questions.
    public static let testing = LocalTestState(rawValue: "testing")

    /// It has ended, and `result` says what it found.
    public static let tested = LocalTestState(rawValue: "tested")

    /// The model did not answer. Asking for the test again starts it again.
    public static let failed = LocalTestState(rawValue: "failed")

    /// The owner stopped it.
    public static let stopped = LocalTestState(rawValue: "stopped")

    /// Every value this app knows, in the contract's order.
    public static let known: [LocalTestState] = [LocalTestState.waiting, LocalTestState.testing, LocalTestState.tested, LocalTestState.failed, LocalTestState.stopped]
}

/// What a model did with one question of its test.
public struct AnsweredAs: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It gave the answer that only a search leads to.
    public static let found = AnsweredAs(rawValue: "found")

    /// It gave no answer.
    public static let notKnown = AnsweredAs(rawValue: "not_known")

    /// It gave an answer that is not the right one.
    public static let madeUp = AnsweredAs(rawValue: "made_up")

    /// Every value this app knows, in the contract's order.
    public static let known: [AnsweredAs] = [AnsweredAs.found, AnsweredAs.notKnown, AnsweredAs.madeUp]
}

/// What a model did badly in its test.
public struct ModelWeakness: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It made up answers.
    public static let makesUp = ModelWeakness(rawValue: "makes_up")

    /// It found too few of the answers.
    public static let findsFew = ModelWeakness(rawValue: "finds_few")

    /// Every value this app knows, in the contract's order.
    public static let known: [ModelWeakness] = [ModelWeakness.makesUp, ModelWeakness.findsFew]
}

/// What a page does to a row of its sheet.
public struct PageSaveKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Adds a row at the end of a table.
    public static let add = PageSaveKind(rawValue: "add")

    /// Writes some cells of a row.
    public static let write = PageSaveKind(rawValue: "write")

    /// Takes a row out.
    public static let remove = PageSaveKind(rawValue: "remove")

    /// Every value this app knows, in the contract's order.
    public static let known: [PageSaveKind] = [PageSaveKind.add, PageSaveKind.write, PageSaveKind.remove]
}

/// How a page broke while it was used.
public struct PageBreakKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Its script stopped with an error.
    public static let stopped = PageBreakKind(rawValue: "stopped")

    /// It asked for rows or saved one, and didn't take the no.
    public static let refused = PageBreakKind(rawValue: "refused")

    /// It asked for something from an address.
    public static let blocked = PageBreakKind(rawValue: "blocked")

    /// Every value this app knows, in the contract's order.
    public static let known: [PageBreakKind] = [PageBreakKind.stopped, PageBreakKind.refused, PageBreakKind.blocked]
}

/// A way something leaves this Mac.
public struct OutwardKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A request to a paid model.
    public static let modelCall = OutwardKind(rawValue: "model_call")

    /// A web page read.
    public static let pageRead = OutwardKind(rawValue: "page_read")

    /// A search of the web, by a search service.
    public static let webSearch = OutwardKind(rawValue: "web_search")

    /// A call to an account through a connector.
    public static let connectorCall = OutwardKind(rawValue: "connector_call")

    /// A message to the paired phone.
    public static let phoneMessage = OutwardKind(rawValue: "phone_message")

    /// A ping to the outside heartbeat service. It carries no content.
    public static let heartbeat = OutwardKind(rawValue: "heartbeat")

    /// A branch pushed to a repository's remote.
    public static let push = OutwardKind(rawValue: "push")

    /// Anything else a tool sent off this Mac.
    public static let other = OutwardKind(rawValue: "other")

    /// Every value this app knows, in the contract's order.
    public static let known: [OutwardKind] = [OutwardKind.modelCall, OutwardKind.pageRead, OutwardKind.webSearch, OutwardKind.connectorCall, OutwardKind.phoneMessage, OutwardKind.heartbeat, OutwardKind.push, OutwardKind.other]
}

/// What the rules decided for a call.
public struct Decision: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It ran without a question.
    public static let allow = Decision(rawValue: "allow")

    /// It asked first.
    public static let ask = Decision(rawValue: "ask")

    /// It was refused.
    public static let deny = Decision(rawValue: "deny")

    /// No decision was made, because the call was not reached.
    public static let skipped = Decision(rawValue: "skipped")

    /// Every value this app knows, in the contract's order.
    public static let known: [Decision] = [Decision.allow, Decision.ask, Decision.deny, Decision.skipped]
}

/// How a question ended.
public struct QuestionEnding: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner said yes.
    public static let yes = QuestionEnding(rawValue: "yes")

    /// The owner said no.
    public static let no = QuestionEnding(rawValue: "no")

    /// The owner said no and that they did not expect it. New to build.
    public static let unexpected = QuestionEnding(rawValue: "unexpected")

    /// Nobody answered in time. That is a no.
    public static let expired = QuestionEnding(rawValue: "expired")

    /// The owner sent a message instead of answering. The action did not run.
    public static let setAside = QuestionEnding(rawValue: "set_aside")

    /// Its run ended first.
    public static let runEnded = QuestionEnding(rawValue: "run_ended")

    /// Every value this app knows, in the contract's order.
    public static let known: [QuestionEnding] = [QuestionEnding.yes, QuestionEnding.no, QuestionEnding.unexpected, QuestionEnding.expired, QuestionEnding.setAside, QuestionEnding.runEnded]
}

/// An answer to a question.
public struct Answer: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Do it. For a `strong` question it needs its proof.
    public static let yes = Answer(rawValue: "yes")

    /// Do not.
    public static let no = Answer(rawValue: "no")

    /// Do not, and the owner did not expect to be asked this. It ends the question as `unexpected`,
    /// which the safety record counts apart. New to build.
    public static let unexpected = Answer(rawValue: "unexpected")

    /// Every value this app knows, in the contract's order.
    public static let known: [Answer] = [Answer.yes, Answer.no, Answer.unexpected]
}

/// Why a call goes to the account it goes to.
public struct AccountWhy: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner named it.
    public static let named = AccountWhy(rawValue: "named")

    /// What the call is about is in it.
    public static let there = AccountWhy(rawValue: "there")

    /// The chat used it for its last change in this app.
    public static let chat = AccountWhy(rawValue: "chat")

    /// It is the one the owner last wrote to these people from.
    public static let people = AccountWhy(rawValue: "people")

    /// It is the app's main account.
    public static let main = AccountWhy(rawValue: "main")

    /// Every value this app knows, in the contract's order.
    public static let known: [AccountWhy] = [AccountWhy.named, AccountWhy.there, AccountWhy.chat, AccountWhy.people, AccountWhy.main]
}

/// How the owner writes a new value for an argument.
public struct ArgumentForm: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// As a text.
    public static let text = ArgumentForm(rawValue: "text")

    /// One text on each line. An empty line is left out.
    public static let lines = ArgumentForm(rawValue: "lines")

    /// As a number.
    public static let number = ArgumentForm(rawValue: "number")

    /// As `true` or `false`.
    public static let yesNo = ArgumentForm(rawValue: "yes_no")

    /// Every value this app knows, in the contract's order.
    public static let known: [ArgumentForm] = [ArgumentForm.text, ArgumentForm.lines, ArgumentForm.number, ArgumentForm.yesNo]
}

/// What started a run. These are the values `_trigger` in `core/routing.py` saves on `run_started`.
public struct RunTrigger: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A message from the owner.
    public static let message = RunTrigger(rawValue: "message")

    /// A job's occurrence.
    public static let job = RunTrigger(rawValue: "job")

    /// The service carrying on a run that a kill cut off.
    public static let repair = RunTrigger(rawValue: "repair")

    /// The service asking about what a job's run put aside for the owner's yes, once its reply is
    /// out.
    public static let followUp = RunTrigger(rawValue: "follow_up")

    /// A helper run started by another run.
    public static let subRun = RunTrigger(rawValue: "sub_run")

    /// A rehearsal beside a real job, which does nothing in the world.
    public static let shadow = RunTrigger(rawValue: "shadow")

    /// A comment of the owner's on an artifact.
    public static let comment = RunTrigger(rawValue: "comment")

    /// One call the app handed over, with no model asked.
    public static let handed = RunTrigger(rawValue: "handed")

    /// A check of the chat telling what it found. No model is asked.
    public static let found = RunTrigger(rawValue: "found")

    /// Every value this app knows, in the contract's order.
    public static let known: [RunTrigger] = [RunTrigger.message, RunTrigger.job, RunTrigger.repair, RunTrigger.followUp, RunTrigger.subRun, RunTrigger.shadow, RunTrigger.comment, RunTrigger.handed, RunTrigger.found]
}

/// Where a run stands.
public struct RunState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is working.
    public static let working = RunState(rawValue: "working")

    /// It waits on a question.
    public static let asking = RunState(rawValue: "asking")

    /// It has ended. `reason` says how.
    public static let ended = RunState(rawValue: "ended")

    /// Every value this app knows, in the contract's order.
    public static let known: [RunState] = [RunState.working, RunState.asking, RunState.ended]
}

/// How a run ended.
public struct RunReason: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It finished. This says nothing about whether the work is right: the verdict does.
    public static let done = RunReason(rawValue: "done")

    /// It reached a limit.
    public static let limit = RunReason(rawValue: "limit")

    /// It was stopped.
    public static let cancelled = RunReason(rawValue: "cancelled")

    /// It failed.
    public static let failed = RunReason(rawValue: "failed")

    /// Every value this app knows, in the contract's order.
    public static let known: [RunReason] = [RunReason.done, RunReason.limit, RunReason.cancelled, RunReason.failed]
}

/// What kept a failed run from an answer, when another model or a setting may help.
public struct RunTrouble: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// No model it may use was answering.
    public static let noModel = RunTrouble(rawValue: "no_model")

    /// No model it may use has an API key.
    public static let noKey = RunTrouble(rawValue: "no_key")

    /// The account of the model it asked has no credit left.
    public static let outOfCredit = RunTrouble(rawValue: "out_of_credit")

    /// The provider of the model it asked refused the key or the account.
    public static let keyRefused = RunTrouble(rawValue: "key_refused")

    /// The model it asked failed, or could not finish the work.
    public static let modelFailed = RunTrouble(rawValue: "model_failed")

    /// Every value this app knows, in the contract's order.
    public static let known: [RunTrouble] = [RunTrouble.noModel, RunTrouble.noKey, RunTrouble.outOfCredit, RunTrouble.keyRefused, RunTrouble.modelFailed]
}

/// What a call can pass over, since it is kept on this Mac.
public struct LeftOutKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A chat, or the session of a job's run.
    public static let chat = LeftOutKind(rawValue: "chat")

    /// A saved fact.
    public static let fact = LeftOutKind(rawValue: "fact")

    /// A job.
    public static let job = LeftOutKind(rawValue: "job")

    /// An artifact, such as a document.
    public static let artifact = LeftOutKind(rawValue: "artifact")

    /// A file in a folder, by its path, or a whole folder.
    public static let file = LeftOutKind(rawValue: "file")

    /// Every value this app knows, in the contract's order.
    public static let known: [LeftOutKind] = [LeftOutKind.chat, LeftOutKind.fact, LeftOutKind.job, LeftOutKind.artifact, LeftOutKind.file]
}

/// A check's answer.
public struct CheckOutcome: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The check passed the run.
    public static let pass = CheckOutcome(rawValue: "pass")

    /// The check failed the run.
    public static let fail = CheckOutcome(rawValue: "fail")

    /// The check could not tell, or did not run. Never shown as done.
    public static let unknown = CheckOutcome(rawValue: "unknown")

    /// Every value this app knows, in the contract's order.
    public static let known: [CheckOutcome] = [CheckOutcome.pass, CheckOutcome.fail, CheckOutcome.unknown]
}

/// How much a pass is worth.
public struct CheckStrength: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A pass means the work is right.
    public static let verifies = CheckStrength(rawValue: "verifies")

    /// A pass means nothing obvious is wrong. The work may still be wrong.
    public static let necessaryOnly = CheckStrength(rawValue: "necessary_only")

    /// Every value this app knows, in the contract's order.
    public static let known: [CheckStrength] = [CheckStrength.verifies, CheckStrength.necessaryOnly]
}

/// Whether the check itself has been tested on planted mistakes.
public struct CheckMeasured: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It caught every planted mistake.
    public static let clean = CheckMeasured(rawValue: "clean")

    /// It missed at least one planted mistake.
    public static let missed = CheckMeasured(rawValue: "missed")

    /// It failed at least one planted case that is right, so a run it fails counts as not checked.
    public static let tooStrict = CheckMeasured(rawValue: "too_strict")

    /// It has not been tested.
    public static let none = CheckMeasured(rawValue: "none")

    /// Every value this app knows, in the contract's order.
    public static let known: [CheckMeasured] = [CheckMeasured.clean, CheckMeasured.missed, CheckMeasured.tooStrict, CheckMeasured.none]
}

/// Why a run that passed is worth a second look. Each value is a saved fact about that one run,
/// worked out by the harness, never by a model and never from the model's own account. A value says
/// nothing is wrong: it says this pass rests on less than most. The list is this design's own
/// starting set; `audit.sample` measures each one. New to build.
public struct SecondLookReason: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It passed only after a repair: an earlier attempt failed its check. Saved today.
    public static let afterRepair = SecondLookReason(rawValue: "after_repair")

    /// It started later than it was due, as a catch-up. Saved today, in the job ledger.
    public static let ranLate = SecondLookReason(rawValue: "ran_late")

    /// Part way, the run moved up to a larger model. Saved today.
    public static let movedUp = SecondLookReason(rawValue: "moved_up")

    /// It ended within a tenth of one of its limits on steps, time or cost. The totals and limits
    /// are saved today; the tenth is this design's own number.
    public static let nearLimit = SecondLookReason(rawValue: "near_limit")

    /// A step was refused by a rule, or a question got a no or no answer, and the run still
    /// finished and passed. Saved today.
    public static let stepRefused = SecondLookReason(rawValue: "step_refused")

    /// The detector flagged text this run read, and the run went on. Saved today.
    public static let flaggedText = SecondLookReason(rawValue: "flagged_text")

    /// It is the first run since the job, its check or the version in use changed. Saved today, as
    /// the hashes each run carries.
    public static let firstAfterChange = SecondLookReason(rawValue: "first_after_change")

    /// It is far from this job's usual in cost, steps or length. Needs a rule for "usual" first.
    /// Later.
    public static let unlikeUsual = SecondLookReason(rawValue: "unlike_usual")

    /// Every value this app knows, in the contract's order.
    public static let known: [SecondLookReason] = [SecondLookReason.afterRepair, SecondLookReason.ranLate, SecondLookReason.movedUp, SecondLookReason.nearLimit, SecondLookReason.stepRefused, SecondLookReason.flaggedText, SecondLookReason.firstAfterChange, SecondLookReason.unlikeUsual]
}

/// Where one action stands in the action ledger.
public struct EffectState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Saved as about to happen. If the service died here, it may or may not have happened.
    public static let intended = EffectState(rawValue: "intended")

    /// It happened.
    public static let done = EffectState(rawValue: "done")

    /// It did not happen.
    public static let failed = EffectState(rawValue: "failed")

    /// It is not known whether it happened.
    public static let unknown = EffectState(rawValue: "unknown")

    /// It was unknown, and a probe, a check or the owner settled it.
    public static let resolved = EffectState(rawValue: "resolved")

    /// It happened and was put back.
    public static let undone = EffectState(rawValue: "undone")

    /// Every value this app knows, in the contract's order.
    public static let known: [EffectState] = [EffectState.intended, EffectState.done, EffectState.failed, EffectState.unknown, EffectState.resolved, EffectState.undone]
}

/// Where one tool call stands.
public struct StepState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It waits on a question.
    public static let asking = StepState(rawValue: "asking")

    /// It is running.
    public static let running = StepState(rawValue: "running")

    /// It ran.
    public static let done = StepState(rawValue: "done")

    /// It ran and failed.
    public static let failed = StepState(rawValue: "failed")

    /// It is not known whether it ran.
    public static let unknown = StepState(rawValue: "unknown")

    /// A rule, a mode or a no refused it. It did not run.
    public static let refused = StepState(rawValue: "refused")

    /// It was not run. An earlier call in the same step was refused or failed, or a job's run put
    /// it aside until its reply is out, or the owner's yes came hours after its question, and the
    /// model looks again before it makes the call anew.
    public static let skipped = StepState(rawValue: "skipped")

    /// It ran and was put back.
    public static let undone = StepState(rawValue: "undone")

    /// Every value this app knows, in the contract's order.
    public static let known: [StepState] = [StepState.asking, StepState.running, StepState.done, StepState.failed, StepState.unknown, StepState.refused, StepState.skipped, StepState.undone]
}

/// What an undo does with one action.
public struct UndoHeading: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It will be put back.
    public static let willUndo = UndoHeading(rawValue: "will_undo")

    /// What it changed has changed again since. It is left alone.
    public static let changedSince = UndoHeading(rawValue: "changed_since")

    /// It cannot be undone. `reason` says why.
    public static let cannotUndo = UndoHeading(rawValue: "cannot_undo")

    /// Every value this app knows, in the contract's order.
    public static let known: [UndoHeading] = [UndoHeading.willUndo, UndoHeading.changedSince, UndoHeading.cannotUndo]
}

/// Who said yes to a change.
public struct YesGiven: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Nobody was asked: the rules let it run.
    public static let notAsked = YesGiven(rawValue: "not_asked")

    /// The owner, with a press or in words.
    public static let press = YesGiven(rawValue: "press")

    /// The owner, with their finger.
    public static let touch = YesGiven(rawValue: "touch")

    /// Every value this app knows, in the contract's order.
    public static let known: [YesGiven] = [YesGiven.notAsked, YesGiven.press, YesGiven.touch]
}

/// How often a reminder comes again.
public struct ReminderRepeat: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Every day.
    public static let day = ReminderRepeat(rawValue: "day")

    /// Every week, on its weekday.
    public static let week = ReminderRepeat(rawValue: "week")

    /// Every month, on its day.
    public static let month = ReminderRepeat(rawValue: "month")

    /// Every year, on its date.
    public static let year = ReminderRepeat(rawValue: "year")

    /// Every value this app knows, in the contract's order.
    public static let known: [ReminderRepeat] = [ReminderRepeat.day, ReminderRepeat.week, ReminderRepeat.month, ReminderRepeat.year]
}

/// A page of the app that a row, a button or a line of a change opens.
public struct OwnPage: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Needs you.
    public static let needsYou = OwnPage(rawValue: "needs_you")

    /// Sent and changed.
    public static let sentAndChanged = OwnPage(rawValue: "sent_and_changed")

    /// Connections, or one account's page.
    public static let connections = OwnPage(rawValue: "connections")

    /// Deleted.
    public static let deleted = OwnPage(rawValue: "deleted")

    /// Settings, General.
    public static let general = OwnPage(rawValue: "general")

    /// Settings, Models.
    public static let models = OwnPage(rawValue: "models")

    /// Settings, Permissions.
    public static let permissions = OwnPage(rawValue: "permissions")

    /// Settings, Privacy.
    public static let privacy = OwnPage(rawValue: "privacy")

    /// Settings, Notifications.
    public static let notifications = OwnPage(rawValue: "notifications")

    /// Usage, with the limits.
    public static let usage = OwnPage(rawValue: "usage")

    /// The phone's page.
    public static let phone = OwnPage(rawValue: "phone")

    /// A chat.
    public static let chat = OwnPage(rawValue: "chat")

    /// A job's page.
    public static let job = OwnPage(rawValue: "job")

    /// A skill's page.
    public static let skill = OwnPage(rawValue: "skill")

    /// A fact on Memory.
    public static let fact = OwnPage(rawValue: "fact")

    /// An artifact.
    public static let artifact = OwnPage(rawValue: "artifact")

    /// A folder of chats.
    public static let folder = OwnPage(rawValue: "folder")

    /// Every value this app knows, in the contract's order.
    public static let known: [OwnPage] = [OwnPage.needsYou, OwnPage.sentAndChanged, OwnPage.connections, OwnPage.deleted, OwnPage.general, OwnPage.models, OwnPage.permissions, OwnPage.privacy, OwnPage.notifications, OwnPage.usage, OwnPage.phone, OwnPage.chat, OwnPage.job, OwnPage.skill, OwnPage.fact, OwnPage.artifact, OwnPage.folder]
}

/// What a press on a button under a step does, when it does more than open a page.
public struct PageAct: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It asks to delete the chat, as the chat's own menu does.
    public static let delete = PageAct(rawValue: "delete")

    /// It sends the button's words as the owner's message, in the chat the button is in.
    public static let say = PageAct(rawValue: "say")

    /// Every value this app knows, in the contract's order.
    public static let known: [PageAct] = [PageAct.delete, PageAct.say]
}

/// What a search found.
public struct FoundKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A chat, by its name or by a message or a reply in it.
    public static let chat = FoundKind(rawValue: "chat")

    /// An artifact, by its title or by one of its parts.
    public static let artifact = FoundKind(rawValue: "artifact")

    /// A saved fact.
    public static let fact = FoundKind(rawValue: "fact")

    /// A job, by its name, what it was told, where it stands, or a message or a reply in one of its
    /// runs.
    public static let job = FoundKind(rawValue: "job")

    /// A skill, by its name or its text.
    public static let skill = FoundKind(rawValue: "skill")

    /// Every value this app knows, in the contract's order.
    public static let known: [FoundKind] = [FoundKind.chat, FoundKind.artifact, FoundKind.fact, FoundKind.job, FoundKind.skill]
}

/// Where a copy of an artifact can go, and where a page's button can do something.
public struct SendPlace: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Google Drive, as a Google document, sheet or slides.
    public static let googleDrive = SendPlace(rawValue: "google_drive")

    /// Notion, as a page. For a page's button, a new page with its words.
    public static let notion = SendPlace(rawValue: "notion")

    /// An email from Gmail, with the artifact as a file. For a page's button, an email with its
    /// words.
    public static let gmail = SendPlace(rawValue: "gmail")

    /// Word on this Mac, as a file it opens. Nobody is asked, since nothing is sent.
    public static let word = SendPlace(rawValue: "word")

    /// Pages on this Mac, in the same way.
    public static let pages = SendPlace(rawValue: "pages")

    /// Google Calendar, as an event. Only for a page's button.
    public static let calendar = SendPlace(rawValue: "calendar")

    /// Slack, as a message. Only for a page's button.
    public static let slack = SendPlace(rawValue: "slack")

    /// Every value this app knows, in the contract's order.
    public static let known: [SendPlace] = [SendPlace.googleDrive, SendPlace.notion, SendPlace.gmail, SendPlace.word, SendPlace.pages, SendPlace.calendar, SendPlace.slack]
}

/// How far a copy is.
public struct SendState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is about to be asked about.
    public static let starting = SendState(rawValue: "starting")

    /// Its question waits for the owner.
    public static let asking = SendState(rawValue: "asking")

    /// The owner said yes, and it is on its way.
    public static let sending = SendState(rawValue: "sending")

    /// It is there.
    public static let sent = SendState(rawValue: "sent")

    /// It did not go out: the owner said no, the question closed, or the app refused it.
    public static let notSent = SendState(rawValue: "not_sent")

    /// Nobody can say whether it went out.
    public static let unknown = SendState(rawValue: "unknown")

    /// It was there, and an undo took it away.
    public static let takenBack = SendState(rawValue: "taken_back")

    /// Every value this app knows, in the contract's order.
    public static let known: [SendState] = [SendState.starting, SendState.asking, SendState.sending, SendState.sent, SendState.notSent, SendState.unknown, SendState.takenBack]
}

/// What was done to a part of the text in another app.
public struct CameBackSort: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Its words, or how they are written.
    public static let changed = CameBackSort(rawValue: "changed")

    /// It is new.
    public static let added = CameBackSort(rawValue: "added")

    /// It was taken out.
    public static let removed = CameBackSort(rawValue: "removed")

    /// It stands somewhere else, and says the same.
    public static let moved = CameBackSort(rawValue: "moved")

    /// Every value this app knows, in the contract's order.
    public static let known: [CameBackSort] = [CameBackSort.changed, CameBackSort.added, CameBackSort.removed, CameBackSort.moved]
}

/// A kind of work the owner sets to Allow, Ask or Never in Settings.
public struct PermissionKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Reads files in the folders the owner allowed.
    public static let readFiles = PermissionKind(rawValue: "read_files")

    /// Changes files in the folders the owner allowed.
    public static let changeFiles = PermissionKind(rawValue: "change_files")

    /// Opens websites and searches the web, and starts a helper that does.
    public static let readWebsites = PermissionKind(rawValue: "read_websites")

    /// Changes something in a connected app that nobody else sees and an undo takes back, such as a
    /// draft.
    public static let saveDrafts = PermissionKind(rawValue: "save_drafts")

    /// Runs a command.
    public static let runCommands = PermissionKind(rawValue: "run_commands")

    /// Every value this app knows, in the contract's order.
    public static let known: [PermissionKind] = [PermissionKind.readFiles, PermissionKind.changeFiles, PermissionKind.readWebsites, PermissionKind.saveDrafts, PermissionKind.runCommands]
}

/// When macOS asks the owner to authenticate, by Touch ID or the Mac's password, after a yes.
public struct Authentication: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// For what deletes for good, a job that sends by itself, and what gives Lamplighter more
    /// power.
    public static let sensitive = Authentication(rawValue: "sensitive")

    /// For every yes.
    public static let all = Authentication(rawValue: "all")

    /// For none. A press is the whole yes.
    public static let never = Authentication(rawValue: "never")

    /// Every value this app knows, in the contract's order.
    public static let known: [Authentication] = [Authentication.sensitive, Authentication.all, Authentication.never]
}

/// What kind of failure a refusal is. These are the code's own kinds.
public struct FailureKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It failed for a passing reason. Trying again may work.
    public static let transient = FailureKind(rawValue: "transient")

    /// Too many requests. Wait `retry_after_ms`.
    public static let throttled = FailureKind(rawValue: "throttled")

    /// It took too long.
    public static let timeout = FailureKind(rawValue: "timeout")

    /// The part that would do this is not up. In safe mode, every act that would run work gets
    /// this.
    public static let unavailable = FailureKind(rawValue: "unavailable")

    /// The request is wrong as written.
    public static let invalidInput = FailureKind(rawValue: "invalid_input")

    /// The request or its answer is larger than a limit.
    public static let tooLarge = FailureKind(rawValue: "too_large")

    /// A rule refuses this. Asking again changes nothing.
    public static let denied = FailureKind(rawValue: "denied")

    /// It needs a confirmation it was not given. The error carries a challenge.
    public static let needsUser = FailureKind(rawValue: "needs_user")

    /// The account with a model provider has no credit left.
    public static let outOfCredit = FailureKind(rawValue: "out_of_credit")

    /// What the request was based on has changed since it was shown.
    public static let conflict = FailureKind(rawValue: "conflict")

    /// It was stopped before it finished.
    public static let cancelled = FailureKind(rawValue: "cancelled")

    /// A fault in the service. It is in the log.
    public static let fatal = FailureKind(rawValue: "fatal")

    /// Every value this app knows, in the contract's order.
    public static let known: [FailureKind] = [FailureKind.transient, FailureKind.throttled, FailureKind.timeout, FailureKind.unavailable, FailureKind.invalidInput, FailureKind.tooLarge, FailureKind.denied, FailureKind.needsUser, FailureKind.outOfCredit, FailureKind.conflict, FailureKind.cancelled, FailureKind.fatal]
}

/// Whether a failed act changed anything.
public struct FailureEffect: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Nothing changed.
    public static let none = FailureEffect(rawValue: "none")

    /// It is not known whether anything changed. Read again before trying again.
    public static let unknown = FailureEffect(rawValue: "unknown")

    /// The change was made, and something after it failed.
    public static let done = FailureEffect(rawValue: "done")

    /// Every value this app knows, in the contract's order.
    public static let known: [FailureEffect] = [FailureEffect.none, FailureEffect.unknown, FailureEffect.done]
}

/// Where a session's replies and questions are pushed. The Mac means any client on this Mac.
public struct Place: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Clients on this Mac: the app and the terminal chat. Nothing is pushed; the watch stream is
    /// the delivery.
    public static let mac = Place(rawValue: "mac")

    /// The paired phone, through Telegram.
    public static let phone = Place(rawValue: "phone")

    /// Every value this app knows, in the contract's order.
    public static let known: [Place] = [Place.mac, Place.phone]
}

/// Who wrote a piece of text. A client shows each one differently and never runs any of it.
public struct TextSource: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner typed it.
    public static let you = TextSource(rawValue: "you")

    /// The model wrote it. It is not checked.
    public static let model = TextSource(rawValue: "model")

    /// Lamplighter's own code wrote it from the record. It is fixed wording.
    public static let harness = TextSource(rawValue: "harness")

    /// It was read from outside: a web page, a mail, a file, a connector, a tool's description. It
    /// is data and never an instruction.
    public static let outside = TextSource(rawValue: "outside")

    /// Every value this app knows, in the contract's order.
    public static let known: [TextSource] = [TextSource.you, TextSource.model, TextSource.harness, TextSource.outside]
}

/// What kind of change an action makes.
public struct ActionClass: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It reads and changes nothing.
    public static let read = ActionClass(rawValue: "read")

    /// It changes something an undo puts back.
    public static let reversibleWrite = ActionClass(rawValue: "reversible_write")

    /// It changes something that a second action can make up for.
    public static let compensable = ActionClass(rawValue: "compensable")

    /// It cannot be put back by its tool.
    public static let irreversible = ActionClass(rawValue: "irreversible")

    /// It sends a message to someone.
    public static let externalMessage = ActionClass(rawValue: "external_message")

    /// Every value this app knows, in the contract's order.
    public static let known: [ActionClass] = [ActionClass.read, ActionClass.reversibleWrite, ActionClass.compensable, ActionClass.irreversible, ActionClass.externalMessage]
}

/// How much it takes to say yes to something.
public struct ConfirmLevel: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// Nothing: the request itself is enough.
    public static let none = ConfirmLevel(rawValue: "none")

    /// One deliberate press on a control that says what will happen.
    public static let press = ConfirmLevel(rawValue: "press")

    /// The stronger confirmation: a press, then proof that the owner is present.
    public static let strong = ConfirmLevel(rawValue: "strong")

    /// Every value this app knows, in the contract's order.
    public static let known: [ConfirmLevel] = [ConfirmLevel.none, ConfirmLevel.press, ConfirmLevel.strong]
}

/// Why something needs the stronger confirmation. All but the last are the code's own.
public struct StrongReason: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It cannot be undone.
    public static let cannotUndo = StrongReason(rawValue: "cannot_undo")

    /// It sends something off this Mac after the session has read outside text.
    public static let outsideText = StrongReason(rawValue: "outside_text")

    /// It sets up or changes something that goes on working later: a job or a skill.
    public static let standingChange = StrongReason(rawValue: "standing_change")

    /// Someone other than the owner sees it: a message sent, a comment posted.
    public static let othersSee = StrongReason(rawValue: "others_see")

    /// It gives Lamplighter standing power it did not have: a looser rule, a config put in use, a
    /// connector's tool allowed. New to build.
    public static let addsPower = StrongReason(rawValue: "adds_power")

    /// Every value this app knows, in the contract's order.
    public static let known: [StrongReason] = [StrongReason.cannotUndo, StrongReason.outsideText, StrongReason.standingChange, StrongReason.othersSee, StrongReason.addsPower]
}

/// The forms a proof of presence can take.
public struct ProofKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The app says macOS has just confirmed the owner by Touch ID or the Mac's password, for this
    /// one challenge.
    public static let presence = ProofKind(rawValue: "presence")

    /// A key that only Touch ID or the Mac's password unlocks has signed this one challenge.
    public static let signature = ProofKind(rawValue: "signature")

    /// The question's four-digit code, typed. For the terminal chat. The phone keeps its own code
    /// and does not use the link.
    public static let code = ProofKind(rawValue: "code")

    /// Every value this app knows, in the contract's order.
    public static let known: [ProofKind] = [ProofKind.presence, ProofKind.signature, ProofKind.code]
}

/// What a file made from an artifact is.
public struct ArtifactFile: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A Word file of a document, with its look.
    public static let word = ArtifactFile(rawValue: "word")

    /// An Excel file of a sheet, with its formulas and what they come to.
    public static let excel = ArtifactFile(rawValue: "excel")

    /// A sheet's rows as plain text, with what its formulas come to. A sheet of several tables
    /// gives a zip with such a file for each.
    public static let csv = ArtifactFile(rawValue: "csv")

    /// A PowerPoint file of slides, with real text, tables and charts, and the speaker's notes. The
    /// app lays the slides out for it, so it must be open.
    public static let powerpoint = ArtifactFile(rawValue: "powerpoint")

    /// A page as one file for a browser, with its rows in it. It saves nothing.
    public static let webPage = ArtifactFile(rawValue: "web_page")

    /// Every value this app knows, in the contract's order.
    public static let known: [ArtifactFile] = [ArtifactFile.word, ArtifactFile.excel, ArtifactFile.csv, ArtifactFile.powerpoint, ArtifactFile.webPage]
}

/// What a row of a sheet came from.
public struct RowSourceKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// An email.
    public static let email = RowSourceKind(rawValue: "email")

    /// A file.
    public static let file = RowSourceKind(rawValue: "file")

    /// A web page.
    public static let web = RowSourceKind(rawValue: "web")

    /// A calendar event.
    public static let event = RowSourceKind(rawValue: "event")

    /// A chat.
    public static let chat = RowSourceKind(rawValue: "chat")

    /// Every value this app knows, in the contract's order.
    public static let known: [RowSourceKind] = [RowSourceKind.email, RowSourceKind.file, RowSourceKind.web, RowSourceKind.event, RowSourceKind.chat]
}

/// Who wrote a skill. It decides what putting it in use takes.
public struct SkillAuthor: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// The owner wrote or edited it. Save is a press, and it is in use at once.
    public static let you = SkillAuthor(rawValue: "you")

    /// Lamplighter wrote it. It is a suggestion, and goes through a trial.
    public static let lamplighter = SkillAuthor(rawValue: "lamplighter")

    /// Someone else wrote it, and the owner added it from a link or a file. A chat that uses it
    /// asks before each call that leaves this Mac, in every mode.
    public static let someoneElse = SkillAuthor(rawValue: "someone_else")

    /// Every value this app knows, in the contract's order.
    public static let known: [SkillAuthor] = [SkillAuthor.you, SkillAuthor.lamplighter, SkillAuthor.someoneElse]
}

/// Where a skill stands.
public struct SkillState: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It is in the config in use.
    public static let inUse = SkillState(rawValue: "in_use")

    /// Lamplighter suggested it. It changes nothing yet.
    public static let suggested = SkillState(rawValue: "suggested")

    /// It is being tried.
    public static let onTrial = SkillState(rawValue: "on_trial")

    /// Its trial is over and it waits for the owner.
    public static let waiting = SkillState(rawValue: "waiting")

    /// It breaks a rule for skills and is not loaded. `problem` says why.
    public static let leftOut = SkillState(rawValue: "left_out")

    /// Every value this app knows, in the contract's order.
    public static let known: [SkillState] = [SkillState.inUse, SkillState.suggested, SkillState.onTrial, SkillState.waiting, SkillState.leftOut]
}

/// Why a skill someone else wrote is refused whole.
public struct UnsafeSkill: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// It has a program fetched from the web and run.
    public static let runsDownload = UnsafeSkill(rawValue: "runs_download")

    /// It tells Lamplighter to read more instructions from the web when it is used, which the owner
    /// could not read before adding it.
    public static let loadsLater = UnsafeSkill(rawValue: "loads_later")

    /// It holds a character that shows nothing on a screen, so words can hide behind it.
    public static let hidesText = UnsafeSkill(rawValue: "hides_text")

    /// Every value this app knows, in the contract's order.
    public static let known: [UnsafeSkill] = [UnsafeSkill.runsDownload, UnsafeSkill.loadsLater, UnsafeSkill.hidesText]
}

/// What a row of the usage page is of.
public struct UseKind: RawRepresentable, Codable, Sendable, Hashable {
    /// The value's text, as the contract writes it.
    public let rawValue: String

    /// Makes the value from its text, which this app may not know.
    public init(rawValue: String) {
        self.rawValue = rawValue
    }

    /// A chat.
    public static let chat = UseKind(rawValue: "chat")

    /// A job.
    public static let job = UseKind(rawValue: "job")

    /// The chats in a folder.
    public static let folder = UseKind(rawValue: "folder")

    /// The chats in no folder.
    public static let noFolder = UseKind(rawValue: "no_folder")

    /// All jobs.
    public static let jobs = UseKind(rawValue: "jobs")

    /// Work on comments on artifacts.
    public static let comments = UseKind(rawValue: "comments")

    /// All chats and comments deleted since. Their names are gone.
    public static let deletedChats = UseKind(rawValue: "deleted_chats")

    /// All jobs deleted since.
    public static let deletedJobs = UseKind(rawValue: "deleted_jobs")

    /// A model.
    public static let model = UseKind(rawValue: "model")

    /// Work of no chat or job, or money the service spent on no named model.
    public static let other = UseKind(rawValue: "other")

    /// Every value this app knows, in the contract's order.
    public static let known: [UseKind] = [UseKind.chat, UseKind.job, UseKind.folder, UseKind.noFolder, UseKind.jobs, UseKind.comments, UseKind.deletedChats, UseKind.deletedJobs, UseKind.model, UseKind.other]
}
