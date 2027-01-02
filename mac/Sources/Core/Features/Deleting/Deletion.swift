// What every deletion has in common, whatever is deleted: a chat, a job, a
// folder, a skill, a fact or an artifact. The window asks one question for all
// of them, so the owner meets the same words and the same two buttons
// everywhere.

import LinkRecords
import Observation
import Words

/// Something the owner can delete.
public enum Deletable: Sendable, Hashable {
    /// A chat.
    case chat(SessionId)
    /// Several chats, by how many go, which ones they are, and how many of
    /// those stay since they aren't finished.
    case chats(Int, ChatGroup, staying: Int)
    /// A job.
    case job(JobId)
    /// A check, which lives in a chat.
    case check(JobId)
    /// A new job that is not saved, or a change to one.
    case jobDraft(String, isChange: Bool)
    /// A folder, with how many chats are filed in it.
    case folder(FolderId, chats: Int)
    /// A skill.
    case skill(SkillName)
    /// A fact in memory.
    case fact(MemoryId)
    /// A comment on an artifact.
    case comment(CommentId)
    /// An artifact, with its kind.
    case artifact(ArtifactId, ArtifactType)
    /// Everything deleted that could still come back.
    case everythingDeleted
}

/// Which chats are deleted together.
public enum ChatGroup: Sendable, Hashable {
    /// Those the owner ticked.
    case picked
    /// Those of one folder, which itself stays.
    case inFolder
    /// Every one.
    case all
}

/// The words that name what is deleted, under the question.
public enum DeletableName: Sendable, Equatable {
    /// A chat's name.
    case chat(SideChatName)
    /// A job's, a folder's, a skill's or an artifact's name.
    case record(RecordText)
    /// A fact or a comment, which is its own name.
    case marked(MarkedText)
    /// The app's own words, as for how many things go.
    case words(AppWords)
}

/// One deletion, from the question to the service's answer.
@MainActor public protocol Deletion: AnyObject {
    associatedtype Params: Codable & Sendable
    associatedtype Returns: Codable & Sendable
    /// What is deleted.
    var thing: Deletable { get }
    /// Its name when the owner was asked. Nil for several things that have none
    /// together.
    var name: DeletableName? { get }
    /// The chats that go with it, whose checks stop.
    var chats: [SessionId] { get }
    /// The act that deletes it.
    var control: ActControl<Params, Returns> { get }
    /// Where the deletion stands: its act's own state, unless it takes more
    /// than one.
    var state: ActState { get }
    /// Why it can't be deleted yet. Nil when it can.
    var notYet: AppWords? { get }
    /// What was to go too and is still there, once the rest is deleted. Nil when
    /// nothing is.
    var leftBehind: AppWords? { get }
    /// Whether all of it went some other way, so nothing is left to ask. False while
    /// this deletion is on its way or done, as its own answer closes the question.
    var isPointless: Bool { get }
    /// The owner said yes. Returns once the act has its answer, or none.
    func delete() async
}

extension Deletion {
    /// The chat it is, or none for anything else.
    public var chats: [SessionId] {
        if case .chat(let chat) = thing { [chat] } else { [] }
    }

    /// Its one act's state.
    public var state: ActState { control.state }

    /// Nil: one act deletes it all or nothing.
    public var leftBehind: AppWords? { nil }

    /// False: the service says so once the owner presses.
    public var isPointless: Bool { false }
}

/// A deletion whose act needs nothing but what it deletes.
@MainActor
public final class PlainDeletion<
    Params: Codable & Sendable, Returns: Codable & Sendable
>: Deletion {
    /// What is deleted.
    public let thing: Deletable
    /// Its name when the owner was asked.
    public let name: DeletableName?
    /// The act that deletes it.
    public let control: ActControl<Params, Returns>
    /// Nil: nothing has to be filled in first.
    public let notYet: AppWords? = nil
    private let params: Params

    init(
        of thing: Deletable, named name: DeletableName, by act: Call<Params, Returns>,
        _ params: Params, acts: ActRunner
    ) {
        self.thing = thing
        self.name = name
        self.params = params
        control = acts.control(for: act)
    }

    /// The owner said yes. Returns once the act has its answer, or none.
    public func delete() async {
        await control.press(params)
    }
}

/// The deletion of a check. The chat it lives in stays.
@MainActor public func deletion(
    ofCheck check: JobId, named name: RecordText, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .check(check), named: .record(name), by: Calls.jobRemove,
        JobRemoveParams(job: check), acts: acts)
}

/// The deletion of a new job, or of a change to one, that is not saved.
@MainActor public func deletion(
    ofJobDraft row: JobsDraftRow, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .jobDraft(row.draft, isChange: row.isChange), named: .record(row.name),
        by: Calls.jobDiscardDraft, JobDiscardDraftParams(draft: row.draft), acts: acts)
}

/// The deletion of a folder. Its chats are kept.
@MainActor public func deletion(
    ofFolder folder: Folder, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .folder(folder.id, chats: folder.sessions), named: .record(RecordText(folder.name)),
        by: Calls.folderRemove, FolderRemoveParams(folder: folder.id), acts: acts)
}

/// The deletion of a skill.
@MainActor public func deletion(ofSkill skill: SkillName, acts: ActRunner) -> any Deletion {
    PlainDeletion(
        of: .skill(skill), named: .record(skillName(skill)), by: Calls.skillRemove,
        SkillRemoveParams(name: skill), acts: acts)
}

/// The deletion of a fact.
@MainActor public func deletion(
    ofFact fact: MemoryId, saying text: MarkedText, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .fact(fact), named: .marked(text), by: Calls.memoryForget,
        MemoryForgetParams(memory: fact), acts: acts)
}

/// The deletion of a comment on an artifact.
@MainActor public func deletion(
    ofComment comment: CommentId, saying text: MarkedText, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .comment(comment), named: .marked(text), by: Calls.artifactCommentDelete,
        ArtifactCommentDeleteParams(comment: comment), acts: acts)
}

/// The deletion of an artifact. Its comments go and come back with it.
@MainActor public func deletion(
    ofArtifact artifact: Artifact, acts: ActRunner
) -> any Deletion {
    PlainDeletion(
        of: .artifact(artifact.id, artifact.type), named: .record(RecordText(artifact.title)),
        by: Calls.artifactDelete, ArtifactDeleteParams(artifact: artifact.id), acts: acts)
}
