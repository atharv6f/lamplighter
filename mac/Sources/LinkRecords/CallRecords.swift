// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// One artifact with its look and its parts, or those of one of its tabs, as it is now or as it was
/// at a version. A long one comes in pieces: ask again with the `version` and the `tab` of the
/// first answer and its `next_offset`, and join the pieces of `parts`. A deleted artifact is
/// `no_such`.
public struct ArtifactGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version to give. Left out, the newest.
    public let version: Int?

    /// The tab to give, by its id. Left out, or when it isn't there, the first one.
    public let tab: PartId?

    /// Where to start in the text of the parts, in Unicode code points. Left out, at its start.
    public let offset: Int?

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int? = nil, tab: PartId? = nil, offset: Int? = nil) {
        self.artifact = artifact
        self.version = version
        self.tab = tab
        self.offset = offset
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case tab
        case offset
    }
}

/// One artifact with its look and its parts, or those of one of its tabs, as it is now or as it was
/// at a version. A long one comes in pieces: ask again with the `version` and the `tab` of the
/// first answer and its `next_offset`, and join the pieces of `parts`. A deleted artifact is
/// `no_such`.
public struct ArtifactGetReturns: Codable, Sendable, Equatable {
    /// What it is now.
    public let artifact: Artifact

    /// The version given.
    public let version: Int

    /// The look at that version.
    public let look: ArtifactLook

    /// Its tabs at that version, in their order. None when it has no tabs.
    public let tabs: [ArtifactTab]

    /// The tab given. Null for an artifact without tabs.
    public let tab: PartId?

    /// A piece of the parts as JSON text. The parts of a tab are given as those of an artifact
    /// without tabs. Whole, it is a list in reading order, each part before the parts under it. A
    /// part has `id`, `kind`, `parent` (an id, or null at the top), `name`, `settings` and `body`.
    public let parts: String

    /// Where the next piece starts. Null at the end.
    public let nextOffset: Int?

    /// The mark of the `artifacts` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(artifact: Artifact, version: Int, look: ArtifactLook, tabs: [ArtifactTab], tab: PartId? = nil, parts: String, nextOffset: Int? = nil, rev: Rev, atPos: Pos) {
        self.artifact = artifact
        self.version = version
        self.look = look
        self.tabs = tabs
        self.tab = tab
        self.parts = parts
        self.nextOffset = nextOffset
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case look
        case tabs
        case tab
        case parts
        case nextOffset = "next_offset"
        case rev
        case atPos = "at_pos"
    }
}

/// Save changes made in the app as the artifact's next version, all of them or none. Two cells of
/// one row can be written at once from two places.
public struct ArtifactChangeParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version the owner was shown. Changes to other parts since then don't matter.
    public let version: Int

    /// The changes, made one after another.
    public let changes: [ArtifactChangeAsked]

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int, changes: [ArtifactChangeAsked]) {
        self.artifact = artifact
        self.version = version
        self.changes = changes
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case changes
    }
}

/// Save changes made in the app as the artifact's next version, all of them or none. Two cells of
/// one row can be written at once from two places.
public struct ArtifactChangeReturns: Codable, Sendable, Equatable {
    /// The version that holds the changes. The one shown, when they change nothing.
    public let version: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, atPos: Pos) {
        self.version = version
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case atPos = "at_pos"
    }
}

/// Give an artifact one of the looks that all are offered, as its next version. Its words stay as
/// they are.
public struct ArtifactLookParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version the owner was shown.
    public let version: Int

    /// The look.
    public let look: OfferedLook

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int, look: OfferedLook) {
        self.artifact = artifact
        self.version = version
        self.look = look
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case look
    }
}

/// Give an artifact one of the looks that all are offered, as its next version. Its words stay as
/// they are.
public struct ArtifactLookReturns: Codable, Sendable, Equatable {
    /// The version that has the look. The one shown, when it had it already.
    public let version: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, atPos: Pos) {
        self.version = version
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case atPos = "at_pos"
    }
}

/// When the rows of a sheet, or of the sheet a page shows, were last looked up in the owner's
/// accounts by a job's run or by `artifact.update_now`.
public struct ArtifactLookUpParams: Codable, Sendable, Equatable {
    /// Which sheet or page.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// When the rows of a sheet, or of the sheet a page shows, were last looked up in the owner's
/// accounts by a job's run or by `artifact.update_now`.
public struct ArtifactLookUpReturns: Codable, Sendable, Equatable {
    /// When. The oldest, when several look-ups fill it. Null when no run filled it with a look-up,
    /// so there is nothing to look up again.
    public let lookedAt: Time?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(lookedAt: Time? = nil, atPos: Pos) {
        self.lookedAt = lookedAt
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case lookedAt = "looked_at"
        case atPos = "at_pos"
    }
}

/// Make the last look-ups that filled a sheet, or the sheet a page shows, once more, and write what
/// they find now. Each is the very read a job's run made. No model is asked, and what the owner
/// typed by hand stays. All of it is written, or nothing is.
public struct ArtifactUpdateNowParams: Codable, Sendable, Equatable {
    /// Which sheet or page.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// Make the last look-ups that filled a sheet, or the sheet a page shows, once more, and write what
/// they find now. Each is the very read a job's run made. No model is asked, and what the owner
/// typed by hand stays. All of it is written, or nothing is.
public struct ArtifactUpdateNowReturns: Codable, Sendable, Equatable {
    /// The sheet's version that holds it. The one before, when nothing was new.
    public let version: Int

    /// Whether a row changed.
    public let changed: Bool

    /// When it was looked up.
    public let lookedAt: Time

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, changed: Bool, lookedAt: Time, atPos: Pos) {
        self.version = version
        self.changed = changed
        self.lookedAt = lookedAt
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case changed
        case lookedAt = "looked_at"
        case atPos = "at_pos"
    }
}

/// The comments on an artifact. When they are too many for one answer, the oldest that were kept or
/// undone are left out first. A deleted artifact is `no_such`.
public struct ArtifactCommentsParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// The comments on an artifact. When they are too many for one answer, the oldest that were kept or
/// undone are left out first. A deleted artifact is `no_such`.
public struct ArtifactCommentsReturns: Codable, Sendable, Equatable {
    /// The comments, oldest first.
    public let comments: [Comment]

    /// The mark of the `comments` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comments: [Comment], rev: Rev, atPos: Pos) {
        self.comments = comments
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comments
        case rev
        case atPos = "at_pos"
    }
}

/// The comments shown in a chat, but those on a deleted artifact. A client sets them among the
/// messages by their times. When they are too many for one answer, the oldest that were kept or
/// undone are left out first.
public struct SessionCommentsParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// The comments shown in a chat, but those on a deleted artifact. A client sets them among the
/// messages by their times. When they are too many for one answer, the oldest that were kept or
/// undone are left out first.
public struct SessionCommentsReturns: Codable, Sendable, Equatable {
    /// The comments, oldest first.
    public let comments: [Comment]

    /// The mark of the `comments` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comments: [Comment], rev: Rev, atPos: Pos) {
        self.comments = comments
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comments
        case rev
        case atPos = "at_pos"
    }
}

/// Say what to change in an artifact, or ask about it. It is saved before the call returns, and
/// answered by a helper of its own beside the chat. In safe mode it waits. The same comment sent
/// again is saved once.
public struct ArtifactCommentParams: Codable, Sendable, Equatable {
    /// Its id, made by the client.
    public let comment: CommentId

    /// What it is on.
    public let artifact: ArtifactId

    /// The part it is on. Null for all of it.
    public let part: PartId?

    /// The version you were shown.
    public let version: Int

    /// The words it is about.
    public let marked: MarkedWords?

    /// What you say.
    public let text: String

    /// The chat it is shown in.
    public let session: SessionId?

    /// Whether you wrote it in the chat, or at the part itself.
    public let writtenInChat: Bool

    /// Makes the record from its fields.
    public init(comment: CommentId, artifact: ArtifactId, part: PartId? = nil, version: Int, marked: MarkedWords? = nil, text: String, session: SessionId? = nil, writtenInChat: Bool) {
        self.comment = comment
        self.artifact = artifact
        self.part = part
        self.version = version
        self.marked = marked
        self.text = text
        self.session = session
        self.writtenInChat = writtenInChat
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case artifact
        case part
        case version
        case marked
        case text
        case session
        case writtenInChat = "written_in_chat"
    }
}

/// Say what to change in an artifact, or ask about it. It is saved before the call returns, and
/// answered by a helper of its own beside the chat. In safe mode it waits. The same comment sent
/// again is saved once.
public struct ArtifactCommentReturns: Codable, Sendable, Equatable {
    /// The comment as it now is.
    public let comment: Comment

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comment: Comment, atPos: Pos) {
        self.comment = comment
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case atPos = "at_pos"
    }
}

/// Say more under a comment that has its answer. The same helper goes on with it.
public struct ArtifactCommentReplyParams: Codable, Sendable, Equatable {
    /// Which.
    public let comment: CommentId

    /// The number of the last line you were shown.
    public let after: Int

    /// What you say.
    public let text: String

    /// Makes the record from its fields.
    public init(comment: CommentId, after: Int, text: String) {
        self.comment = comment
        self.after = after
        self.text = text
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case after
        case text
    }
}

/// Say more under a comment that has its answer. The same helper goes on with it.
public struct ArtifactCommentReplyReturns: Codable, Sendable, Equatable {
    /// The comment as it now is.
    public let comment: Comment

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comment: Comment, atPos: Pos) {
        self.comment = comment
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case atPos = "at_pos"
    }
}

/// Keep what a comment changed, or put its answer away.
public struct ArtifactCommentKeepParams: Codable, Sendable, Equatable {
    /// Which.
    public let comment: CommentId

    /// The number of the last line you were shown.
    public let after: Int

    /// Makes the record from its fields.
    public init(comment: CommentId, after: Int) {
        self.comment = comment
        self.after = after
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case after
    }
}

/// Keep what a comment changed, or put its answer away.
public struct ArtifactCommentKeepReturns: Codable, Sendable, Equatable {
    /// The comment as it now is.
    public let comment: Comment

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comment: Comment, atPos: Pos) {
        self.comment = comment
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case atPos = "at_pos"
    }
}

/// Take back all that a comment changed, in one new version. When something in the same place
/// changed later, nothing is taken back and `changed_up_to` says so: ask, and send it again as
/// `up_to` to lose that too.
public struct ArtifactCommentUndoParams: Codable, Sendable, Equatable {
    /// Which.
    public let comment: CommentId

    /// The number of the last line you were shown.
    public let after: Int

    /// The version up to which later changes in the same places may be lost: `changed_up_to` of the
    /// answer before.
    public let upTo: Int?

    /// Makes the record from its fields.
    public init(comment: CommentId, after: Int, upTo: Int? = nil) {
        self.comment = comment
        self.after = after
        self.upTo = upTo
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case after
        case upTo = "up_to"
    }
}

/// Take back all that a comment changed, in one new version. When something in the same place
/// changed later, nothing is taken back and `changed_up_to` says so: ask, and send it again as
/// `up_to` to lose that too.
public struct ArtifactCommentUndoReturns: Codable, Sendable, Equatable {
    /// The comment as it now is.
    public let comment: Comment

    /// Set when nothing was taken back, since something in the same place changed later. The
    /// artifact's version then.
    public let changedUpTo: Int?

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comment: Comment, changedUpTo: Int? = nil, atPos: Pos) {
        self.comment = comment
        self.changedUpTo = changedUpTo
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comment
        case changedUpTo = "changed_up_to"
        case atPos = "at_pos"
    }
}

/// Delete a comment, answered or not. Its helper stops, and what it changed stays in the artifact.
/// It is kept for 30 days, and `deleted.bring_back` puts it back.
public struct ArtifactCommentDeleteParams: Codable, Sendable, Equatable {
    /// Which.
    public let comment: CommentId

    /// Makes the record from its fields.
    public init(comment: CommentId) {
        self.comment = comment
    }

    private enum CodingKeys: String, CodingKey {
        case comment
    }
}

/// Delete a comment, answered or not. Its helper stops, and what it changed stays in the artifact.
/// It is kept for 30 days, and `deleted.bring_back` puts it back.
public struct ArtifactCommentDeleteReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Everything Lamplighter made that is not deleted, the newest change first. With words it gives
/// what `search.find` finds, those with the words in the title first.
public struct ArtifactAllParams: Codable, Sendable, Equatable {
    /// Only these. Left out, all.
    public let type: ArtifactType?

    /// What to look for, at most 256 characters. Left out, everything.
    public let words: String?

    /// From the last page's `next`. Left out for the first page.
    public let cursor: Cursor?

    /// How many. Left out, 200, the most.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(type: ArtifactType? = nil, words: String? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.type = type
        self.words = words
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case type
        case words
        case cursor
        case limit
    }
}

/// Everything Lamplighter made that is not deleted, the newest change first. With words it gives
/// what `search.find` finds, those with the words in the title first.
public struct ArtifactAllReturns: Codable, Sendable, Equatable {
    /// A page of the list.
    public let artifacts: [ListedArtifact]

    /// Where the next page starts. Null at the end.
    public let next: Cursor?

    /// The mark of the `artifacts` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(artifacts: [ListedArtifact], next: Cursor? = nil, rev: Rev, atPos: Pos) {
        self.artifacts = artifacts
        self.next = next
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case artifacts
        case next
        case rev
        case atPos = "at_pos"
    }
}

/// The artifacts made in the chats filed in a folder, the newest change first.
public struct ArtifactListParams: Codable, Sendable, Equatable {
    /// Which folder.
    public let folder: FolderId

    /// Makes the record from its fields.
    public init(folder: FolderId) {
        self.folder = folder
    }

    private enum CodingKeys: String, CodingKey {
        case folder
    }
}

/// The artifacts made in the chats filed in a folder, the newest change first.
public struct ArtifactListReturns: Codable, Sendable, Equatable {
    /// The artifacts. Deleted ones are left out.
    public let artifacts: [FolderArtifact]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(artifacts: [FolderArtifact], atPos: Pos) {
        self.artifacts = artifacts
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case artifacts
        case atPos = "at_pos"
    }
}

/// The artifacts made in a chat, the newest change first. A chat that made none has an empty list,
/// and so has one that is deleted.
public struct ArtifactOfChatParams: Codable, Sendable, Equatable {
    /// Which chat.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// The artifacts made in a chat, the newest change first. A chat that made none has an empty list,
/// and so has one that is deleted.
public struct ArtifactOfChatReturns: Codable, Sendable, Equatable {
    /// The artifacts. Deleted ones are left out.
    public let artifacts: [FolderArtifact]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(artifacts: [FolderArtifact], atPos: Pos) {
        self.artifacts = artifacts
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case artifacts
        case atPos = "at_pos"
    }
}

/// The versions of an artifact, the newest first. What the owner changed by hand within ten minutes
/// is given once, as it was at the end. Of a very long list the newest 200 are given, and the first
/// version. A deleted artifact is `no_such`.
public struct ArtifactVersionsParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// The versions of an artifact, the newest first. What the owner changed by hand within ten minutes
/// is given once, as it was at the end. Of a very long list the newest 200 are given, and the first
/// version. A deleted artifact is `no_such`.
public struct ArtifactVersionsReturns: Codable, Sendable, Equatable {
    /// The versions. `artifact.get` gives any of them whole.
    public let versions: [ArtifactVersion]

    /// Whether going back leaves the rows as they are now: so it is with a page, and with a sheet a
    /// job keeps up to date. Of such a sheet the versions that changed only rows are left out, but
    /// for the newest.
    public let rowsStay: Bool

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(versions: [ArtifactVersion], rowsStay: Bool, atPos: Pos) {
        self.versions = versions
        self.rowsStay = rowsStay
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case versions
        case rowsStay = "rows_stay"
        case atPos = "at_pos"
    }
}

/// Put an earlier version back exactly, look included, as the artifact's next version. Every
/// version in between is kept, and the title stays. When `artifact.versions` said `rows_stay`, only
/// the layout goes back.
public struct ArtifactGoBackParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version to put back.
    public let to: Int

    /// The newest version the owner was shown. A later change that going back would lose refuses
    /// it.
    public let version: Int

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, to: Int, version: Int) {
        self.artifact = artifact
        self.to = to
        self.version = version
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case to
        case version
    }
}

/// Put an earlier version back exactly, look included, as the artifact's next version. Every
/// version in between is kept, and the title stays. When `artifact.versions` said `rows_stay`, only
/// the layout goes back.
public struct ArtifactGoBackReturns: Codable, Sendable, Equatable {
    /// The version that says it again. The one before, when it said that already.
    public let version: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, atPos: Pos) {
        self.version = version
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case atPos = "at_pos"
    }
}

/// Give an artifact another title, as its next version. What links it, such as a page that keeps
/// its rows in it, goes by its id and stays linked.
public struct ArtifactRenameParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The title the owner was shown. Another one there now refuses it.
    public let before: String

    /// The new title.
    public let title: String

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, before: String, title: String) {
        self.artifact = artifact
        self.before = before
        self.title = title
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case before
        case title
    }
}

/// Give an artifact another title, as its next version. What links it, such as a page that keeps
/// its rows in it, goes by its id and stays linked.
public struct ArtifactRenameReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Delete an artifact with every version of it and its comments. It is kept for 30 days, and
/// `deleted.bring_back` puts it back. `run_open` while the owner is asked about sending it out.
public struct ArtifactDeleteParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// Delete an artifact with every version of it and its comments. It is kept for 30 days, and
/// `deleted.bring_back` puts it back. `run_open` while the owner is asked about sending it out.
public struct ArtifactDeleteReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Say that a message to the owner has been shown on this Mac. A client sends it for every message
/// it draws that carries an `out_id`. The first receipt marks the outbox row sent when the row's
/// place is the Mac. A later one, or one for a row whose place is the phone, changes nothing.
public struct DeliveryShownParams: Codable, Sendable, Equatable {
    /// The message shown.
    public let outId: OutId

    /// Makes the record from its fields.
    public init(outId: OutId) {
        self.outId = outId
    }

    private enum CodingKeys: String, CodingKey {
        case outId = "out_id"
    }
}

/// Say that a message to the owner has been shown on this Mac. A client sends it for every message
/// it draws that carries an `out_id`. The first receipt marks the outbox row sent when the row's
/// place is the Mac. A later one, or one for a row whose place is the phone, changes nothing.
public struct DeliveryShownReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Everything that needs the owner now, worked out in one place so that the home line, the menu
/// bar, the side menu and each page always agree.
public struct AttentionListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Everything that needs the owner now, worked out in one place so that the home line, the menu
/// bar, the side menu and each page always agree.
public struct AttentionListReturns: Codable, Sendable, Equatable {
    /// Oldest first.
    public let entries: [AttentionEntry]

    /// The mark of the `attention` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(entries: [AttentionEntry], rev: Rev, atPos: Pos) {
        self.entries = entries
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case entries
        case rev
        case atPos = "at_pos"
    }
}

/// Put one thing that needs the owner off until a time. It stays in the list with that time on it.
/// It is back sooner if the same thing happens again. An open question still closes at its own
/// time.
public struct AttentionPutOffParams: Codable, Sendable, Equatable {
    /// The entry's id.
    public let entry: String

    /// When it is back. A time to come.
    public let until: Time

    /// Makes the record from its fields.
    public init(entry: String, until: Time) {
        self.entry = entry
        self.until = until
    }

    private enum CodingKeys: String, CodingKey {
        case entry
        case until
    }
}

/// Put one thing that needs the owner off until a time. It stays in the list with that time on it.
/// It is back sooner if the same thing happens again. An open question still closes at its own
/// time.
public struct AttentionPutOffReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Bring back now one thing that was put off. Nothing changes when it was not.
public struct AttentionBringBackParams: Codable, Sendable, Equatable {
    /// The entry's id.
    public let entry: String

    /// Makes the record from its fields.
    public init(entry: String) {
        self.entry = entry
    }

    private enum CodingKeys: String, CodingKey {
        case entry
    }
}

/// Bring back now one thing that was put off. Nothing changes when it was not.
public struct AttentionBringBackReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The service's notices, newest first. New ones also arrive on the stream.
public struct NoticeListParams: Codable, Sendable, Equatable {
    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(cursor: Cursor? = nil, limit: Int? = nil) {
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case cursor
        case limit
    }
}

/// The service's notices, newest first. New ones also arrive on the stream.
public struct NoticeListReturns: Codable, Sendable, Equatable {
    /// The page.
    public let notices: [Notice]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(notices: [Notice], next: Cursor? = nil, atPos: Pos) {
        self.notices = notices
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case notices
        case next
        case atPos = "at_pos"
    }
}

/// Sessions, newest activity first. Every channel's sessions are in it.
public struct SessionListParams: Codable, Sendable, Equatable {
    /// Only these kinds. Left out: chats, coding sessions and reviews.
    public let kinds: [SessionKind]?

    /// Only this folder.
    public let folder: FolderId?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(kinds: [SessionKind]? = nil, folder: FolderId? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.kinds = kinds
        self.folder = folder
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case kinds
        case folder
        case cursor
        case limit
    }
}

/// Sessions, newest activity first. Every channel's sessions are in it.
public struct SessionListReturns: Codable, Sendable, Equatable {
    /// The page.
    public let sessions: [Session]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(sessions: [Session], next: Cursor? = nil, atPos: Pos) {
        self.sessions = sessions
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case sessions
        case next
        case atPos = "at_pos"
    }
}

/// One session's summary.
public struct SessionGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// One session's summary.
public struct SessionGetReturns: Codable, Sendable, Equatable {
    /// The session.
    public let session: Session

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// A page of a session's timeline, with the runs its items belong to. Newest page first; `before`
/// walks back.
public struct SessionTimelineParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Give the page that ends before this.
    public let before: Cursor?

    /// Or: give the page that holds this item, for opening a search hit or a step.
    public let around: ItemId?

    /// How many items.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(session: SessionId, before: Cursor? = nil, around: ItemId? = nil, limit: Int? = nil) {
        self.session = session
        self.before = before
        self.around = around
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case before
        case around
        case limit
    }
}

/// A page of a session's timeline, with the runs its items belong to. Newest page first; `before`
/// walks back.
public struct SessionTimelineReturns: Codable, Sendable, Equatable {
    /// Oldest first within the page.
    public let items: [Item]

    /// The runs these items belong to.
    public let runs: [Run]

    /// Pass as `before` for the page before this one. Null at the start of the session.
    public let earlier: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(items: [Item], runs: [Run], earlier: Cursor? = nil, atPos: Pos) {
        self.items = items
        self.runs = runs
        self.earlier = earlier
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case items
        case runs
        case earlier
        case atPos = "at_pos"
    }
}

/// Start a chat with its first message. The session and the message are saved together, so there is
/// never an empty session.
public struct SessionStartParams: Codable, Sendable, Equatable {
    /// The first message.
    public let text: String

    /// Its permission mode. Left out: the owner's default.
    public let mode: PermissionMode?

    /// The folder to file it in.
    public let folder: FolderId?

    /// A skill the owner picked for this message.
    public let skill: SkillName?

    /// The ids of the images to send with it, in order, each as `image.add` gave it in
    /// `image.blob.id`.
    public let images: [String]?

    /// The ids of the files to send with it, in order, each as `file.add` gave it in
    /// `file.blob.id`.
    public let files: [String]?

    /// The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`: a chat, a
    /// saved fact or a job. The model is told what each says now. One that is not there any more is
    /// `no_such`. One that is kept on this Mac, in a session whose model isn't on it, needs
    /// `send_out`.
    public let links: [String]?

    /// The name in the settings of the model that answers it, as `session.set_model` sets one. Left
    /// out: the main model.
    public let model: String?

    /// How much its model thinks. Left out: the owner's default.
    public let thinking: Thinking?

    /// How long its answers are. Left out: the owner's default.
    public let answers: AnswerStyle?

    /// What was open where the owner typed the message. The model is told it. One that is not there
    /// any more is `no_such`, and no chat is made. One that is kept on this Mac needs `send_out`
    /// when the chat's model isn't on it.
    public let about: OpenThing?

    /// The owner's yes to send what the message links or is about to a model that isn't on this
    /// Mac. Left out, one that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(text: String, mode: PermissionMode? = nil, folder: FolderId? = nil, skill: SkillName? = nil, images: [String]? = nil, files: [String]? = nil, links: [String]? = nil, model: String? = nil, thinking: Thinking? = nil, answers: AnswerStyle? = nil, about: OpenThing? = nil, sendOut: Bool? = nil) {
        self.text = text
        self.mode = mode
        self.folder = folder
        self.skill = skill
        self.images = images
        self.files = files
        self.links = links
        self.model = model
        self.thinking = thinking
        self.answers = answers
        self.about = about
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case mode
        case folder
        case skill
        case images
        case files
        case links
        case model
        case thinking
        case answers
        case about
        case sendOut = "send_out"
    }
}

/// Start a chat with its first message. The session and the message are saved together, so there is
/// never an empty session.
public struct SessionStartReturns: Codable, Sendable, Equatable {
    /// The new session.
    public let session: Session

    /// The saved message.
    public let message: ItemId

    /// True in safe mode: the message is saved and nothing will run until safe mode ends.
    public let kept: Bool

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, message: ItemId, kept: Bool, atPos: Pos) {
        self.session = session
        self.message = message
        self.kept = kept
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case message
        case kept
        case atPos = "at_pos"
    }
}

/// Send a message to a session. It is saved before the call returns. Sent while a run is open, it
/// joins that run or starts the next, as today. Sent while a question is open, it sets the question
/// aside.
public struct SessionSendParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The message.
    public let text: String

    /// A skill the owner picked for this message.
    public let skill: SkillName?

    /// The ids of the images to send with it, in order, each as `image.add` gave it in
    /// `image.blob.id`.
    public let images: [String]?

    /// The ids of the files to send with it, in order, each as `file.add` gave it in
    /// `file.blob.id`.
    public let files: [String]?

    /// The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`: a chat, a
    /// saved fact or a job. The model is told what each says now. One that is not there any more is
    /// `no_such`. One that is kept on this Mac, in a session whose model isn't on it, needs
    /// `send_out`.
    public let links: [String]?

    /// The message this one is sent in place of, when the owner changed it: one that started a run
    /// and is not in an earlier version. A run that is open is stopped, and all from that message
    /// on becomes an earlier version. It stays about the same thing. `images` and `files` may name
    /// that message's own. Refused with nothing saved at the day's limit, or when a session kept on
    /// this Mac has no model there that answers.
    public let replaces: ItemId?

    /// How this message is answered, in place of what the chat is set to, which stays as it is.
    /// Only with `replaces`, to have a message answered again in another way. A model that isn't on
    /// this Mac, for a chat kept on it, needs `send_out`, and the chat isn't kept on this Mac from
    /// then on.
    public let once: AnswerOnce?

    /// The choice, or the offer, this message answers by a press. `text` is then one of the
    /// choice's answers, or "Skip this one.", or the offer's `yes`, and nothing is attached.
    /// Refused with nothing saved when it is closed, or when a press for it already waits.
    public let answers: ItemId?

    /// The owner's yes to send what the message links to a model that isn't on this Mac. Left out,
    /// one that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// The answers marked, each word for word, for a choice that takes several. Given with
    /// `answers`. `text` is then what the owner typed beside them, and may be empty.
    public let picked: [String]?

    /// Makes the record from its fields.
    public init(session: SessionId, text: String, skill: SkillName? = nil, images: [String]? = nil, files: [String]? = nil, links: [String]? = nil, replaces: ItemId? = nil, once: AnswerOnce? = nil, answers: ItemId? = nil, sendOut: Bool? = nil, picked: [String]? = nil) {
        self.session = session
        self.text = text
        self.skill = skill
        self.images = images
        self.files = files
        self.links = links
        self.replaces = replaces
        self.once = once
        self.answers = answers
        self.sendOut = sendOut
        self.picked = picked
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case text
        case skill
        case images
        case files
        case links
        case replaces
        case once
        case answers
        case sendOut = "send_out"
        case picked
    }
}

/// Send a message to a session. It is saved before the call returns. Sent while a run is open, it
/// joins that run or starts the next, as today. Sent while a question is open, it sets the question
/// aside.
public struct SessionSendReturns: Codable, Sendable, Equatable {
    /// The saved message.
    public let message: ItemId

    /// True in safe mode.
    public let kept: Bool

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(message: ItemId, kept: Bool, atPos: Pos) {
        self.message = message
        self.kept = kept
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case message
        case kept
        case atPos = "at_pos"
    }
}

/// Say no to the offer under a chat's newest reply. It goes away, and the same thing is not offered
/// again.
public struct SessionDeclineOfferParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The offer.
    public let offer: ItemId

    /// Makes the record from its fields.
    public init(session: SessionId, offer: ItemId) {
        self.session = session
        self.offer = offer
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case offer
    }
}

/// Say no to the offer under a chat's newest reply. It goes away, and the same thing is not offered
/// again.
public struct SessionDeclineOfferReturns: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Add an image, in pieces small enough for one line each. The last piece opens it and makes the
/// picture the model will see. Nothing else is changed: the image is part of a chat only once a
/// message names it. An image not sent within an hour may have to be added again.
public struct ImageAddParams: Codable, Sendable, Equatable {
    /// An id the client makes for this image, the same for each of its pieces.
    public let upload: String

    /// The size of the whole file, in bytes.
    public let size: Int

    /// Where this piece starts, in bytes. The pieces are sent in order, and one at 0 starts the
    /// image over.
    public let offset: Int

    /// The piece.
    public let base64: String

    /// Makes the record from its fields.
    public init(upload: String, size: Int, offset: Int, base64: String) {
        self.upload = upload
        self.size = size
        self.offset = offset
        self.base64 = base64
    }

    private enum CodingKeys: String, CodingKey {
        case upload
        case size
        case offset
        case base64
    }
}

/// Add an image, in pieces small enough for one line each. The last piece opens it and makes the
/// picture the model will see. Nothing else is changed: the image is part of a chat only once a
/// message names it. An image not sent within an hour may have to be added again.
public struct ImageAddReturns: Codable, Sendable, Equatable {
    /// How many bytes of it are here now.
    public let received: Int

    /// The image, once every piece is here.
    public let image: MessageImage?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(received: Int, image: MessageImage? = nil, atPos: Pos) {
        self.received = received
        self.image = image
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case received
        case image
        case atPos = "at_pos"
    }
}

/// Add a PDF or a text file, in pieces small enough for one line each. What it is goes by its
/// bytes. The last piece opens it and reads its text. Nothing else is changed: the file is part of
/// a chat only once a message names it. A file not sent within an hour may have to be added again.
public struct FileAddParams: Codable, Sendable, Equatable {
    /// An id the client makes for this file, the same for each of its pieces.
    public let upload: String

    /// The file's name.
    public let name: String

    /// The size of the whole file, in bytes.
    public let size: Int

    /// Where this piece starts, in bytes. The pieces are sent in order, and one at 0 starts the
    /// file over.
    public let offset: Int

    /// The piece.
    public let base64: String

    /// Makes the record from its fields.
    public init(upload: String, name: String, size: Int, offset: Int, base64: String) {
        self.upload = upload
        self.name = name
        self.size = size
        self.offset = offset
        self.base64 = base64
    }

    private enum CodingKeys: String, CodingKey {
        case upload
        case name
        case size
        case offset
        case base64
    }
}

/// Add a PDF or a text file, in pieces small enough for one line each. What it is goes by its
/// bytes. The last piece opens it and reads its text. Nothing else is changed: the file is part of
/// a chat only once a message names it. A file not sent within an hour may have to be added again.
public struct FileAddReturns: Codable, Sendable, Equatable {
    /// How many bytes of it are here now.
    public let received: Int

    /// The file, once every piece is here and it was read.
    public let file: MessageFile?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(received: Int, file: MessageFile? = nil, atPos: Pos) {
        self.received = received
        self.file = file
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case received
        case file
        case atPos = "at_pos"
    }
}

/// Stop a session's open run. It ends as `cancelled`, and what it had already done stays in the
/// record.
public struct SessionStopParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The run the owner saw working. A stop that arrives after that run ended stops nothing.
    public let run: RunId

    /// Makes the record from its fields.
    public init(session: SessionId, run: RunId) {
        self.session = session
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case run
    }
}

/// Stop a session's open run. It ends as `cancelled`, and what it had already done stays in the
/// record.
public struct SessionStopReturns: Codable, Sendable, Equatable {
    /// False when that run had already ended.
    public let stopped: Bool

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(stopped: Bool, atPos: Pos) {
        self.stopped = stopped
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case stopped
        case atPos = "at_pos"
    }
}

/// Every message that is saved and has not started a run, oldest first. In safe mode these are the
/// kept messages, shown before leaving it so that a stale request is a choice and not a surprise.
public struct SessionWaitingParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Every message that is saved and has not started a run, oldest first. In safe mode these are the
/// kept messages, shown before leaving it so that a stale request is a choice and not a surprise.
public struct SessionWaitingReturns: Codable, Sendable, Equatable {
    /// The waiting messages.
    public let messages: [WaitingMessage]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(messages: [WaitingMessage], atPos: Pos) {
        self.messages = messages
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case messages
        case atPos = "at_pos"
    }
}

/// Take back a message that no run has read yet, such as one kept in safe mode, or one sent while a
/// run is open, which the run reads before its next model call. The session's record keeps that it
/// was sent and taken back, and it will not run.
public struct SessionTakeBackParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The waiting message.
    public let message: ItemId

    /// Makes the record from its fields.
    public init(session: SessionId, message: ItemId) {
        self.session = session
        self.message = message
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case message
    }
}

/// Take back a message that no run has read yet, such as one kept in safe mode, or one sent while a
/// run is open, which the run reads before its next model call. The session's record keeps that it
/// was sent and taken back, and it will not run.
public struct SessionTakeBackReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Change a session's permission mode. The change is saved in the session's record.
public struct SessionSetModeParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The new mode.
    public let mode: PermissionMode

    /// Makes the record from its fields.
    public init(session: SessionId, mode: PermissionMode) {
        self.session = session
        self.mode = mode
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case mode
    }
}

/// Change a session's permission mode. The change is saved in the session's record.
public struct SessionSetModeReturns: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Move where a session's replies and questions are pushed: "Carry this on here". The move is
/// saved, so it survives a restart.
public struct SessionMoveParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The new reply place.
    public let to: Place

    /// Makes the record from its fields.
    public init(session: SessionId, to: Place) {
        self.session = session
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case to
    }
}

/// Move where a session's replies and questions are pushed: "Carry this on here". The move is
/// saved, so it survives a restart.
public struct SessionMoveReturns: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Set the model that answers a chat, from its next message on. The backup model still takes over
/// when it cannot finish, but never from a model on this Mac to one that isn't.
public struct SessionSetModelParams: Codable, Sendable, Equatable {
    /// Which. Only a chat.
    public let session: SessionId

    /// The model's name in the settings. Null for the main model.
    public let model: String?

    /// The owner's yes to send the whole chat to a model that isn't on this Mac. Left out, one that
    /// needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(session: SessionId, model: String? = nil, sendOut: Bool? = nil) {
        self.session = session
        self.model = model
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case model
        case sendOut = "send_out"
    }
}

/// Set the model that answers a chat, from its next message on. The backup model still takes over
/// when it cannot finish, but never from a model on this Mac to one that isn't.
public struct SessionSetModelReturns: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Set how much the model of a chat thinks, or how long its answers are, from its next message on.
/// It may be set while a run is open, which goes on as it began.
public struct SessionSetAnsweringParams: Codable, Sendable, Equatable {
    /// Which. One the owner sends messages to.
    public let session: SessionId

    /// How much its model thinks. Left out: as it is.
    public let thinking: Thinking?

    /// How long its answers are. Left out: as they are.
    public let answers: AnswerStyle?

    /// Makes the record from its fields.
    public init(session: SessionId, thinking: Thinking? = nil, answers: AnswerStyle? = nil) {
        self.session = session
        self.thinking = thinking
        self.answers = answers
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case thinking
        case answers
    }
}

/// Set how much the model of a chat thinks, or how long its answers are, from its next message on.
/// It may be set while a run is open, which goes on as it began.
public struct SessionSetAnsweringReturns: Codable, Sendable, Equatable {
    /// The session as it now is.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Give a session a name, or take its name away.
public struct SessionRenameParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The name. Null takes it away.
    public let name: String?

    /// Makes the record from its fields.
    public init(session: SessionId, name: String? = nil) {
        self.session = session
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case name
    }
}

/// Give a session a name, or take its name away.
public struct SessionRenameReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// File a session in a folder, or take it out of its folder. A folder only groups: it changes
/// nothing about what a session may do.
public struct SessionFileParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The folder. Null takes it out.
    public let folder: FolderId?

    /// Makes the record from its fields.
    public init(session: SessionId, folder: FolderId? = nil) {
        self.session = session
        self.folder = folder
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case folder
    }
}

/// File a session in a folder, or take it out of its folder. A folder only groups: it changes
/// nothing about what a session may do.
public struct SessionFileReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Write a session's saved data to a folder on this Mac. Nothing leaves the Mac.
public struct SessionExportParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The folder to write in, chosen by the owner in a file panel.
    public let to: String

    /// Makes the record from its fields.
    public init(session: SessionId, to: String) {
        self.session = session
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case to
    }
}

/// Write a session's saved data to a folder on this Mac. Nothing leaves the Mac.
public struct SessionExportReturns: Codable, Sendable, Equatable {
    /// What was written.
    public let path: String

    /// How many events it holds.
    public let events: Int

    /// Its size.
    public let bytes: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(path: String, events: Int, bytes: Int, atPos: Pos) {
        self.path = path
        self.events = events
        self.bytes = bytes
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case path
        case events
        case bytes
        case atPos = "at_pos"
    }
}

/// Delete a session. It is kept for 30 days, and `deleted.bring_back` puts it back whole. It takes
/// power from nobody, so it is a press on a control that says so.
public struct SessionDeleteParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The session's `newest_pos` as the owner saw it. A session that has moved on since is not
    /// deleted.
    public let expect: Pos

    /// Makes the record from its fields.
    public init(session: SessionId, expect: Pos) {
        self.session = session
        self.expect = expect
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case expect
    }
}

/// Delete a session. It is kept for 30 days, and `deleted.bring_back` puts it back whole. It takes
/// power from nobody, so it is a press on a control that says so.
public struct SessionDeleteReturns: Codable, Sendable, Equatable {
    /// How many events it held.
    public let events: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(events: Int, atPos: Pos) {
        self.events = events
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case events
        case atPos = "at_pos"
    }
}

/// Leave safe mode. The owner has seen what waits (`session.waiting`); the messages named in
/// `set_aside` are taken back and the rest run.
public struct ServiceResumeParams: Codable, Sendable, Equatable {
    /// Waiting messages not to run.
    public let setAside: [ItemId]

    /// Every waiting message the owner was shown. If another has arrived since, nothing runs and
    /// the list is shown again.
    public let seen: [ItemId]

    /// Makes the record from its fields.
    public init(setAside: [ItemId], seen: [ItemId]) {
        self.setAside = setAside
        self.seen = seen
    }

    private enum CodingKeys: String, CodingKey {
        case setAside = "set_aside"
        case seen
    }
}

/// Leave safe mode. The owner has seen what waits (`session.waiting`); the messages named in
/// `set_aside` are taken back and the rest run.
public struct ServiceResumeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Start a coding session on one repository or several, in a new copy, with its first message.
public struct CodeStartParams: Codable, Sendable, Equatable {
    /// The repositories, each by its name from `repo.list`, or by the name the settings give it.
    /// With several, the copy holds each one in a folder of its own.
    public let repos: [String]

    /// The branch or commit to start from, for one repository. Left out: the default branch, which
    /// several always start from.
    public let base: String?

    /// The first message.
    public let text: String

    /// Its permission mode.
    public let mode: PermissionMode?

    /// A skill the owner picked for this message.
    public let skill: SkillName?

    /// The ids of the images to send with it, in order, each as `image.add` gave it in
    /// `image.blob.id`.
    public let images: [String]?

    /// The ids of the files to send with it, in order, each as `file.add` gave it in
    /// `file.blob.id`.
    public let files: [String]?

    /// The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`: a chat, a
    /// saved fact or a job. The model is told what each says now. One that is not there any more is
    /// `no_such`. One that is kept on this Mac, in a session whose model isn't on it, needs
    /// `send_out`.
    public let links: [String]?

    /// The name in the settings of the model that answers it, as `session.set_model` sets one. Left
    /// out: the main model.
    public let model: String?

    /// How much its model thinks. Left out: the owner's default.
    public let thinking: Thinking?

    /// How long its answers are. Left out: the owner's default.
    public let answers: AnswerStyle?

    /// The owner's yes to send what the message links to a model that isn't on this Mac. Left out,
    /// one that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(repos: [String], base: String? = nil, text: String, mode: PermissionMode? = nil, skill: SkillName? = nil, images: [String]? = nil, files: [String]? = nil, links: [String]? = nil, model: String? = nil, thinking: Thinking? = nil, answers: AnswerStyle? = nil, sendOut: Bool? = nil) {
        self.repos = repos
        self.base = base
        self.text = text
        self.mode = mode
        self.skill = skill
        self.images = images
        self.files = files
        self.links = links
        self.model = model
        self.thinking = thinking
        self.answers = answers
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case repos
        case base
        case text
        case mode
        case skill
        case images
        case files
        case links
        case model
        case thinking
        case answers
        case sendOut = "send_out"
    }
}

/// Start a coding session on one repository or several, in a new copy, with its first message.
public struct CodeStartReturns: Codable, Sendable, Equatable {
    /// The new session.
    public let session: Session

    /// The saved message.
    public let message: ItemId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, message: ItemId, atPos: Pos) {
        self.session = session
        self.message = message
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case message
        case atPos = "at_pos"
    }
}

/// Start a review of one pull request, or of a branch against a base. It needs no message.
public struct CodeReviewParams: Codable, Sendable, Equatable {
    /// The repository's name.
    public let repo: String

    /// The pull request's number.
    public let pull: Int?

    /// Or: the base to compare the branch with.
    public let base: String?

    /// Makes the record from its fields.
    public init(repo: String, pull: Int? = nil, base: String? = nil) {
        self.repo = repo
        self.pull = pull
        self.base = base
    }

    private enum CodingKeys: String, CodingKey {
        case repo
        case pull
        case base
    }
}

/// Start a review of one pull request, or of a branch against a base. It needs no message.
public struct CodeReviewReturns: Codable, Sendable, Equatable {
    /// The new session.
    public let session: Session

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Start a new coding session in a copy from before.
public struct CodeCarryOnParams: Codable, Sendable, Equatable {
    /// The copy.
    public let workspace: WorkspaceId

    /// The first message.
    public let text: String

    /// The owner's yes to send all that is in the copy to a model that isn't on this Mac. Left out,
    /// one that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(workspace: WorkspaceId, text: String, sendOut: Bool? = nil) {
        self.workspace = workspace
        self.text = text
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case workspace
        case text
        case sendOut = "send_out"
    }
}

/// Start a new coding session in a copy from before.
public struct CodeCarryOnReturns: Codable, Sendable, Equatable {
    /// The new session.
    public let session: Session

    /// The saved message.
    public let message: ItemId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: Session, message: ItemId, atPos: Pos) {
        self.session = session
        self.message = message
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case message
        case atPos = "at_pos"
    }
}

/// The working copies, each with the session that holds it.
public struct CopyListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The working copies, each with the session that holds it.
public struct CopyListReturns: Codable, Sendable, Equatable {
    /// Newest first.
    public let copies: [Copy]

    /// False in safe mode and while the service is still reading the runs a kill left open:
    /// `held_by` is then not known, and no copy can be discarded.
    public let holdersKnown: Bool

    /// The mark of the `copies` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(copies: [Copy], holdersKnown: Bool, rev: Rev, atPos: Pos) {
        self.copies = copies
        self.holdersKnown = holdersKnown
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case copies
        case holdersKnown = "holders_known"
        case rev
        case atPos = "at_pos"
    }
}

/// A copy's change against its base: each file, and the change's text.
public struct CopyChangesParams: Codable, Sendable, Equatable {
    /// Which.
    public let workspace: WorkspaceId

    /// Makes the record from its fields.
    public init(workspace: WorkspaceId) {
        self.workspace = workspace
    }

    private enum CodingKeys: String, CodingKey {
        case workspace
    }
}

/// A copy's change against its base: each file, and the change's text.
public struct CopyChangesReturns: Codable, Sendable, Equatable {
    /// The copy.
    public let copy: Copy

    /// The commit the change is read at. `copy.discard` passes it back.
    public let commit: String?

    /// Each changed path.
    public let files: [ChangedFile]

    /// Lines added in all.
    public let added: Int

    /// Lines removed in all.
    public let removed: Int

    /// The change as a diff. It is cut when long; the whole is a blob.
    public let text: MarkedText

    /// Why the change could not be read, when it could not.
    public let problem: MarkedText?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(copy: Copy, commit: String? = nil, files: [ChangedFile], added: Int, removed: Int, text: MarkedText, problem: MarkedText? = nil, atPos: Pos) {
        self.copy = copy
        self.commit = commit
        self.files = files
        self.added = added
        self.removed = removed
        self.text = text
        self.problem = problem
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case copy
        case commit
        case files
        case added
        case removed
        case text
        case problem
        case atPos = "at_pos"
    }
}

/// Discard a copy and everything in it that was not pushed. The owner sees what is removed and
/// types the copy's name again; the service compares the name. It cannot be undone. It is refused
/// in safe mode, as today, because the service has not read which runs hold which copy.
public struct CopyDiscardParams: Codable, Sendable, Equatable {
    /// Which.
    public let workspace: WorkspaceId

    /// The commit the owner was shown. A copy that has moved on is not discarded.
    public let commit: String?

    /// The copy's name as the owner typed it.
    public let nameTyped: String

    /// Makes the record from its fields.
    public init(workspace: WorkspaceId, commit: String? = nil, nameTyped: String) {
        self.workspace = workspace
        self.commit = commit
        self.nameTyped = nameTyped
    }

    private enum CodingKeys: String, CodingKey {
        case workspace
        case commit
        case nameTyped = "name_typed"
    }
}

/// Discard a copy and everything in it that was not pushed. The owner sees what is removed and
/// types the copy's name again; the service compares the name. It cannot be undone. It is refused
/// in safe mode, as today, because the service has not read which runs hold which copy.
public struct CopyDiscardReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The repositories the owner's GitHub account lets Lamplighter reach, the one changed last first.
/// GitHub is asked at each read, so one picked for the sign-in since shows.
public struct RepoListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The repositories the owner's GitHub account lets Lamplighter reach, the one changed last first.
/// GitHub is asked at each read, so one picked for the sign-in since shows.
public struct RepoListReturns: Codable, Sendable, Equatable {
    /// Whether GitHub is connected. When it is not, there are no repositories.
    public let connected: Bool

    /// The repositories.
    public let repos: [Repo]

    /// Why the list could not be read, when it could not, or why no chat can work in a repository
    /// now.
    public let problem: MarkedText?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(connected: Bool, repos: [Repo], problem: MarkedText? = nil, atPos: Pos) {
        self.connected = connected
        self.repos = repos
        self.problem = problem
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case connected
        case repos
        case problem
        case atPos = "at_pos"
    }
}

/// The connector servers and whether each can be used.
public struct ConnectorListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The connector servers and whether each can be used.
public struct ConnectorListReturns: Codable, Sendable, Equatable {
    /// The connectors.
    public let connectors: [Connector]

    /// The accounts Lamplighter knows how to connect to, in the order to show them.
    public let offered: [OfferedConnector]?

    /// The mark of the `connectors` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(connectors: [Connector], offered: [OfferedConnector]? = nil, rev: Rev, atPos: Pos) {
        self.connectors = connectors
        self.offered = offered
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case connectors
        case offered
        case rev
        case atPos = "at_pos"
    }
}

/// One connector tool by tool, with every line that is new or changed since the copy the owner
/// approved.
public struct ConnectorGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let server: String

    /// Makes the record from its fields.
    public init(server: String) {
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case server
    }
}

/// One connector tool by tool, with every line that is new or changed since the copy the owner
/// approved.
public struct ConnectorGetReturns: Codable, Sendable, Equatable {
    /// The connector.
    public let connector: Connector

    /// Its tools.
    public let tools: [ConnectorTool]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(connector: Connector, tools: [ConnectorTool], atPos: Pos) {
        self.connector = connector
        self.tools = tools
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case connector
        case tools
        case atPos = "at_pos"
    }
}

/// Add an account of an app Lamplighter offers. It is used by no run until the owner signs in and
/// approves its tools. One added before that was never signed in to or approved is given again, so
/// a repeat adds no second one.
public struct ConnectorAddParams: Codable, Sendable, Equatable {
    /// Which app, from `connector.list`'s `offered`.
    public let service: String

    /// Makes the record from its fields.
    public init(service: String) {
        self.service = service
    }

    private enum CodingKeys: String, CodingKey {
        case service
    }
}

/// Add an account of an app Lamplighter offers. It is used by no run until the owner signs in and
/// approves its tools. One added before that was never signed in to or approved is given again, so
/// a repeat adds no second one.
public struct ConnectorAddReturns: Codable, Sendable, Equatable {
    /// The new account's id.
    public let server: String

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(server: String, atPos: Pos) {
        self.server = server
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case server
        case atPos = "at_pos"
    }
}

/// Approve a connector's tools exactly as they were shown. The connector is used from the next run,
/// with no restart. A chat that asked for the app carries on by itself.
public struct ConnectorApproveParams: Codable, Sendable, Equatable {
    /// Which.
    public let server: String

    /// The tools as the owner saw them.
    public let toolsHash: Hash

    /// The owner's answers. A tool that is left out stays as it is, and one that is new since an
    /// earlier approval is never used.
    public let answers: [ToolAnswer]?

    /// What the owner calls the account. Left out, it keeps the name `connector.get` showed.
    public let name: String?

    /// The job whose ask for the app this answers. It gets each tool of the account that is not
    /// answered with never, and then runs once, now.
    public let job: JobId?

    /// Makes the record from its fields.
    public init(server: String, toolsHash: Hash, answers: [ToolAnswer]? = nil, name: String? = nil, job: JobId? = nil) {
        self.server = server
        self.toolsHash = toolsHash
        self.answers = answers
        self.name = name
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case server
        case toolsHash = "tools_hash"
        case answers
        case name
        case job
    }
}

/// Approve a connector's tools exactly as they were shown. The connector is used from the next run,
/// with no restart. A chat that asked for the app carries on by itself.
public struct ConnectorApproveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Say what a run may do with tools of an account: use them without asking, use them after asking,
/// or never use them.
public struct ConnectorSetAnswersParams: Codable, Sendable, Equatable {
    /// Which account.
    public let server: String

    /// The answers. A tool that is left out stays as it is.
    public let answers: [ToolAnswer]

    /// Makes the record from its fields.
    public init(server: String, answers: [ToolAnswer]) {
        self.server = server
        self.answers = answers
    }

    private enum CodingKeys: String, CodingKey {
        case server
        case answers
    }
}

/// Say what a run may do with tools of an account: use them without asking, use them after asking,
/// or never use them.
public struct ConnectorSetAnswersReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Change what an account is called, how it is marked, when it is used, or make it the app's main
/// one. The main account is one that is used when it fits: when it stops being so, the oldest that
/// is takes its place.
public struct ConnectorChangeParams: Codable, Sendable, Equatable {
    /// Which account.
    public let server: String

    /// What to call it. No two accounts of one app have the same name.
    public let name: String?

    /// When it is used.
    public let use: AccountUse?

    /// True makes it the app's main account.
    public let main: Bool?

    /// The picture that marks it.
    public let symbol: AccountSymbol?

    /// The colour of its mark.
    public let colour: AccountColour?

    /// Makes the record from its fields.
    public init(server: String, name: String? = nil, use: AccountUse? = nil, main: Bool? = nil, symbol: AccountSymbol? = nil, colour: AccountColour? = nil) {
        self.server = server
        self.name = name
        self.use = use
        self.main = main
        self.symbol = symbol
        self.colour = colour
    }

    private enum CodingKeys: String, CodingKey {
        case server
        case name
        case use
        case main
        case symbol
        case colour
    }
}

/// Change what an account is called, how it is marked, when it is used, or make it the app's main
/// one. The main account is one that is used when it fits: when it stops being so, the oldest that
/// is takes its place.
public struct ConnectorChangeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Check that a connector's sign-in works, by one harmless call to its server. Also call it after
/// the owner has signed in, so that the service reads the new sign-in from the Keychain.
public struct ConnectorCheckParams: Codable, Sendable, Equatable {
    /// Which.
    public let server: String

    /// Makes the record from its fields.
    public init(server: String) {
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case server
    }
}

/// Check that a connector's sign-in works, by one harmless call to its server. Also call it after
/// the owner has signed in, so that the service reads the new sign-in from the Keychain.
public struct ConnectorCheckReturns: Codable, Sendable, Equatable {
    /// The connector as it now stands.
    public let connector: Connector

    /// What the check found.
    public let line: MarkedText

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(connector: Connector, line: MarkedText, atPos: Pos) {
        self.connector = connector
        self.line = line
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case connector
        case line
        case atPos = "at_pos"
    }
}

/// Sign a connector out. Its sign-in is removed from the Keychain.
public struct ConnectorSignOutParams: Codable, Sendable, Equatable {
    /// Which.
    public let server: String

    /// Makes the record from its fields.
    public init(server: String) {
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case server
    }
}

/// Sign a connector out. Its sign-in is removed from the Keychain.
public struct ConnectorSignOutReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Disconnect a connector: it is signed out, its approval is dropped, and it leaves the list. Its
/// file is set aside, not deleted.
public struct ConnectorRemoveParams: Codable, Sendable, Equatable {
    /// Which.
    public let server: String

    /// Makes the record from its fields.
    public init(server: String) {
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case server
    }
}

/// Disconnect a connector: it is signed out, its approval is dropped, and it leaves the list. Its
/// file is set aside, not deleted.
public struct ConnectorRemoveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The web sites the browser may read, and which are signed in.
public struct SiteListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The web sites the browser may read, and which are signed in.
public struct SiteListReturns: Codable, Sendable, Equatable {
    /// The sites.
    public let sites: [Site]

    /// The mark of the `sites` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(sites: [Site], rev: Rev, atPos: Pos) {
        self.sites = sites
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case sites
        case rev
        case atPos = "at_pos"
    }
}

/// Remove a site's saved sign-in.
public struct SiteSignOutParams: Codable, Sendable, Equatable {
    /// Which.
    public let host: String

    /// Makes the record from its fields.
    public init(host: String) {
        self.host = host
    }

    private enum CodingKeys: String, CodingKey {
        case host
    }
}

/// Remove a site's saved sign-in.
public struct SiteSignOutReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Say that the owner has just signed in to a site in the sign-in window, so that the service reads
/// the saved sign-in again.
public struct SiteTookSignInParams: Codable, Sendable, Equatable {
    /// Which.
    public let host: String

    /// Makes the record from its fields.
    public init(host: String) {
        self.host = host
    }

    private enum CodingKeys: String, CodingKey {
        case host
    }
}

/// Say that the owner has just signed in to a site in the sign-in window, so that the service reads
/// the saved sign-in again.
public struct SiteTookSignInReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Everything deleted that can come back, the newest first. After 30 days a thing is emptied and is
/// here no more.
public struct DeletedListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Everything deleted that can come back, the newest first. After 30 days a thing is emptied and is
/// here no more.
public struct DeletedListReturns: Codable, Sendable, Equatable {
    /// The things.
    public let things: [DeletedThing]

    /// The mark of the `deleted` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(things: [DeletedThing], rev: Rev, atPos: Pos) {
        self.things = things
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case things
        case rev
        case atPos = "at_pos"
    }
}

/// Put a deleted thing back where it was, with its id and everything it held. A chat whose folder
/// is gone comes back in no folder. A job comes back on or paused, as it was, and the times it
/// missed are not made up for.
public struct DeletedBringBackParams: Codable, Sendable, Equatable {
    /// What it is.
    public let thingKind: DeletedKind

    /// Which.
    public let id: String

    /// Makes the record from its fields.
    public init(thingKind: DeletedKind, id: String) {
        self.thingKind = thingKind
        self.id = id
    }

    private enum CodingKeys: String, CodingKey {
        case thingKind = "thing_kind"
        case id
    }
}

/// Put a deleted thing back where it was, with its id and everything it held. A chat whose folder
/// is gone comes back in no folder. A job comes back on or paused, as it was, and the times it
/// missed are not made up for.
public struct DeletedBringBackReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Empty everything in the list now. It cannot be undone. A list that changed since the owner saw
/// it is not emptied.
public struct DeletedEmptyParams: Codable, Sendable, Equatable {
    /// The `rev` of the list as the owner saw it.
    public let expect: Rev

    /// Makes the record from its fields.
    public init(expect: Rev) {
        self.expect = expect
    }

    private enum CodingKeys: String, CodingKey {
        case expect
    }
}

/// Empty everything in the list now. It cannot be undone. A list that changed since the owner saw
/// it is not emptied.
public struct DeletedEmptyReturns: Codable, Sendable, Equatable {
    /// How many things were emptied.
    public let emptied: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(emptied: Int, atPos: Pos) {
        self.emptied = emptied
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case emptied
        case atPos = "at_pos"
    }
}

/// Events of the log as saved, in order.
public struct RecordEventsParams: Codable, Sendable, Equatable {
    /// Only this session's.
    public let session: SessionId?

    /// Only this run's.
    public let run: RunId?

    /// Only events after this place.
    public let after: Pos?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(session: SessionId? = nil, run: RunId? = nil, after: Pos? = nil, limit: Int? = nil) {
        self.session = session
        self.run = run
        self.after = after
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case run
        case after
        case limit
    }
}

/// Events of the log as saved, in order.
public struct RecordEventsReturns: Codable, Sendable, Equatable {
    /// In `pos` order.
    public let events: [SavedEvent]

    /// Whether there are more after the last one given.
    public let more: Bool

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(events: [SavedEvent], more: Bool, atPos: Pos) {
        self.events = events
        self.more = more
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case events
        case more
        case atPos = "at_pos"
    }
}

/// The exact text a model was sent at one step, built from the event log as saved, with what
/// trimming removed. The text of a chat kept on this Mac is shown too: this page never leaves the
/// Mac.
public struct RecordSentParams: Codable, Sendable, Equatable {
    /// The run.
    public let run: RunId

    /// Which model call of the run, from 1.
    public let step: Int

    /// Makes the record from its fields.
    public init(run: RunId, step: Int) {
        self.run = run
        self.step = step
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case step
    }
}

/// The exact text a model was sent at one step, built from the event log as saved, with what
/// trimming removed. The text of a chat kept on this Mac is shown too: this page never leaves the
/// Mac.
public struct RecordSentReturns: Codable, Sendable, Equatable {
    /// The model it was sent to.
    public let model: String

    /// What was sent, in order.
    public let parts: [SentPart]

    /// The tools offered.
    public let tools: [String]

    /// What was cut from the conversation before this call, one line a cut.
    public let removed: [MarkedText]

    /// The config in use.
    public let config: ConfigId

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(model: String, parts: [SentPart], tools: [String], removed: [MarkedText], config: ConfigId, atPos: Pos) {
        self.model = model
        self.parts = parts
        self.tools = tools
        self.removed = removed
        self.config = config
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case parts
        case tools
        case removed
        case config
        case atPos = "at_pos"
    }
}

/// The safety record: every allow, ask and deny with its rule, every question with how it ended,
/// what the detector flagged, and every change of a mode.
public struct RecordDecisionsParams: Codable, Sendable, Equatable {
    /// From this moment.
    public let from: Time?

    /// Up to this moment.
    public let to: Time?

    /// Only this rule's.
    public let rule: String?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(from: Time? = nil, to: Time? = nil, rule: String? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.from = from
        self.to = to
        self.rule = rule
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case from
        case to
        case rule
        case cursor
        case limit
    }
}

/// The safety record: every allow, ask and deny with its rule, every question with how it ended,
/// what the detector flagged, and every change of a mode.
public struct RecordDecisionsReturns: Codable, Sendable, Equatable {
    /// The page, newest first.
    public let rows: [DecisionRow]

    /// How many decisions each rule made in the period.
    public let byRule: [String: Int]

    /// How many questions ended each way.
    public let byEnding: [String: Int]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(rows: [DecisionRow], byRule: [String: Int], byEnding: [String: Int], next: Cursor? = nil, atPos: Pos) {
        self.rows = rows
        self.byRule = byRule
        self.byEnding = byEnding
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case rows
        case byRule = "by_rule"
        case byEnding = "by_ending"
        case next
        case atPos = "at_pos"
    }
}

/// The address of one run's trace, or of one call in it, in the trace viewer on this Mac. The app
/// opens it; it draws no trace itself.
public struct RecordTraceParams: Codable, Sendable, Equatable {
    /// Which.
    public let run: RunId

    /// Which model call of the run, from 1, to open that call. Not with `item`.
    public let step: Int?

    /// The tool call's `StepItem`, to open that call. Not with `step`.
    public let item: ItemId?

    /// Makes the record from its fields.
    public init(run: RunId, step: Int? = nil, item: ItemId? = nil) {
        self.run = run
        self.step = step
        self.item = item
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case step
        case item
    }
}

/// The address of one run's trace, or of one call in it, in the trace viewer on this Mac. The app
/// opens it; it draws no trace itself.
public struct RecordTraceReturns: Codable, Sendable, Equatable {
    /// The address, always on 127.0.0.1. Null when there is none.
    public let address: String?

    /// Why there is none: traces are off, the viewer is down, or what was asked for is not sent yet
    /// or was deleted in the viewer.
    public let whyNot: MarkedText?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(address: String? = nil, whyNot: MarkedText? = nil, atPos: Pos) {
        self.address = address
        self.whyNot = whyNot
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case address
        case whyNot = "why_not"
        case atPos = "at_pos"
    }
}

/// The address of the page that shows a whole chat in the trace viewer on this Mac: every turn of
/// it, with its helpers' work. The app opens it; it draws no trace itself.
public struct SessionTraceParams: Codable, Sendable, Equatable {
    /// Which chat, or which run of a job.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// The address of the page that shows a whole chat in the trace viewer on this Mac: every turn of
/// it, with its helpers' work. The app opens it; it draws no trace itself.
public struct SessionTraceReturns: Codable, Sendable, Equatable {
    /// The address, always on 127.0.0.1. Null when there is none.
    public let address: String?

    /// Why there is none: traces are off, the viewer is down, or nothing of the chat is sent yet,
    /// or its newest turn was deleted in the viewer.
    public let whyNot: MarkedText?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(address: String? = nil, whyNot: MarkedText? = nil, atPos: Pos) {
        self.address = address
        self.whyNot = whyNot
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case address
        case whyNot = "why_not"
        case atPos = "at_pos"
    }
}

/// The day's report: one UTC day counted from the log.
public struct RecordDayParams: Codable, Sendable, Equatable {
    /// The UTC day.
    public let day: Day

    /// Makes the record from its fields.
    public init(day: Day) {
        self.day = day
    }

    private enum CodingKeys: String, CodingKey {
        case day
    }
}

/// The day's report: one UTC day counted from the log.
public struct RecordDayReturns: Codable, Sendable, Equatable {
    /// One row a model.
    public let models: [ModelDay]

    /// The day's runs.
    public let runs: [Run]

    /// Verdicts by outcome.
    public let checks: [String: Int]

    /// Model calls with no saved reply. The provider may have billed them. They are in no sum.
    public let noReplyCalls: Int

    /// The report as the harness words it, line by line.
    public let lines: [MarkedText]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(models: [ModelDay], runs: [Run], checks: [String: Int], noReplyCalls: Int, lines: [MarkedText], atPos: Pos) {
        self.models = models
        self.runs = runs
        self.checks = checks
        self.noReplyCalls = noReplyCalls
        self.lines = lines
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case models
        case runs
        case checks
        case noReplyCalls = "no_reply_calls"
        case lines
        case atPos = "at_pos"
    }
}

/// How the machinery ran: the cache's share, speed per model, runs ended for repeating themselves,
/// cuts of older text, the store's sizes and the programs launchd runs.
public struct MachineryGetParams: Codable, Sendable, Equatable {
    /// How many days back. Left out: 7.
    public let days: Int?

    /// Makes the record from its fields.
    public init(days: Int? = nil) {
        self.days = days
    }

    private enum CodingKeys: String, CodingKey {
        case days
    }
}

/// How the machinery ran: the cache's share, speed per model, runs ended for repeating themselves,
/// cuts of older text, the store's sizes and the programs launchd runs.
public struct MachineryGetReturns: Codable, Sendable, Equatable {
    /// The share of sent tokens read from the provider's cache, in parts per million.
    public let cachePpm: Int?

    /// Totals a model over the period.
    public let models: [ModelDay]

    /// Runs ended for repeating themselves.
    public let repeats: Int

    /// Times older text was cut or summarised.
    public let cuts: Int

    /// The model on this Mac: the wait for its first word now.
    public let firstWordSeconds: Double?

    /// The same when it was first measured. New to build.
    public let firstWordSecondsAtFirst: Double?

    /// The store's sizes.
    public let sizes: [StoreSize]

    /// The programs launchd runs.
    public let agents: [Agent]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(cachePpm: Int? = nil, models: [ModelDay], repeats: Int, cuts: Int, firstWordSeconds: Double? = nil, firstWordSecondsAtFirst: Double? = nil, sizes: [StoreSize], agents: [Agent], atPos: Pos) {
        self.cachePpm = cachePpm
        self.models = models
        self.repeats = repeats
        self.cuts = cuts
        self.firstWordSeconds = firstWordSeconds
        self.firstWordSecondsAtFirst = firstWordSecondsAtFirst
        self.sizes = sizes
        self.agents = agents
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case cachePpm = "cache_ppm"
        case models
        case repeats
        case cuts
        case firstWordSeconds = "first_word_seconds"
        case firstWordSecondsAtFirst = "first_word_seconds_at_first"
        case sizes
        case agents
        case atPos = "at_pos"
    }
}

/// Find the first step where two runs differ, and what differs between their configs.
public struct RecordCompareParams: Codable, Sendable, Equatable {
    /// One run.
    public let first: RunId

    /// The other.
    public let second: RunId

    /// Makes the record from its fields.
    public init(first: RunId, second: RunId) {
        self.first = first
        self.second = second
    }

    private enum CodingKeys: String, CodingKey {
        case first
        case second
    }
}

/// Find the first step where two runs differ, and what differs between their configs.
public struct RecordCompareReturns: Codable, Sendable, Equatable {
    /// Where they differ.
    public let difference: RunDifference

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(difference: RunDifference, atPos: Pos) {
        self.difference = difference
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case difference
        case atPos = "at_pos"
    }
}

/// Find the first stored config at which a job's check began to fail, from its saved runs.
public struct RecordFirstFailureParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// Find the first stored config at which a job's check began to fail, from its saved runs.
public struct RecordFirstFailureReturns: Codable, Sendable, Equatable {
    /// The first config under which its check failed. Null when it never failed.
    public let config: ConfigId?

    /// The last config under which it passed.
    public let before: ConfigId?

    /// The first run that failed.
    public let failedRun: RunId?

    /// The last run that passed.
    public let passedRun: RunId?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(config: ConfigId? = nil, before: ConfigId? = nil, failedRun: RunId? = nil, passedRun: RunId? = nil, atPos: Pos) {
        self.config = config
        self.before = before
        self.failedRun = failedRun
        self.passedRun = passedRun
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case config
        case before
        case failedRun = "failed_run"
        case passedRun = "passed_run"
        case atPos = "at_pos"
    }
}

/// Send one saved request to the model again and show what it answers. One call, and no tool is
/// run.
public struct RerunAskAgainParams: Codable, Sendable, Equatable {
    /// The run.
    public let run: RunId

    /// Which model call of the run, from 1.
    public let step: Int

    /// Makes the record from its fields.
    public init(run: RunId, step: Int) {
        self.run = run
        self.step = step
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case step
    }
}

/// Send one saved request to the model again and show what it answers. One call, and no tool is
/// run.
public struct RerunAskAgainReturns: Codable, Sendable, Equatable {
    /// The call.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Run again from one step, as a rehearsal: it reads the web and accounts, and every change is
/// refused. It never runs on the trial copy, which would move data between stores.
public struct RerunFromStepParams: Codable, Sendable, Equatable {
    /// The run.
    public let run: RunId

    /// The model call to start again from.
    public let step: Int

    /// Makes the record from its fields.
    public init(run: RunId, step: Int) {
        self.run = run
        self.step = step
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case step
    }
}

/// Run again from one step, as a rehearsal: it reads the web and accounts, and every change is
/// refused. It never runs on the trial copy, which would move data between stores.
public struct RerunFromStepReturns: Codable, Sendable, Equatable {
    /// The rehearsal.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Start a short run of the kill tests on the trial copy: the service is killed at each write and
/// must carry on with nothing lost and nothing done twice.
public struct SelftestKillParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Start a short run of the kill tests on the trial copy: the service is killed at each write and
/// must carry on with nothing lost and nothing done twice.
public struct SelftestKillReturns: Codable, Sendable, Equatable {
    /// The run.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The connection points: each thing the core calls, with the part that fills it now.
public struct SelftestPointsParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The connection points: each thing the core calls, with the part that fills it now.
public struct SelftestPointsReturns: Codable, Sendable, Equatable {
    /// The points.
    public let points: [ConnectionPoint]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(points: [ConnectionPoint], atPos: Pos) {
        self.points = points
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case points
        case atPos = "at_pos"
    }
}

/// Run a connection point's tests against the owner's own part, and say which promise it breaks. It
/// runs on the trial copy.
public struct SelftestPartParams: Codable, Sendable, Equatable {
    /// The connection point.
    public let point: String

    /// The owner's part: the path of its Python module, chosen in a file panel.
    public let part: String

    /// Makes the record from its fields.
    public init(point: String, part: String) {
        self.point = point
        self.part = part
    }

    private enum CodingKeys: String, CodingKey {
        case point
        case part
    }
}

/// Run a connection point's tests against the owner's own part, and say which promise it breaks. It
/// runs on the trial copy.
public struct SelftestPartReturns: Codable, Sendable, Equatable {
    /// The run.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The folders opened, by path.
public struct DiskFolderListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The folders opened, by path.
public struct DiskFolderListReturns: Codable, Sendable, Equatable {
    /// The folders.
    public let folders: [DiskFolder]

    /// The mark of the `disk_folders` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(folders: [DiskFolder], rev: Rev, atPos: Pos) {
        self.folders = folders
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case folders
        case rev
        case atPos = "at_pos"
    }
}

/// Close a folder, with each open folder it lies in and each open one inside it, so nothing in it
/// can be reached. It is closed for the next step of a run that is going, too. Nothing in the
/// folder changes, and what was changed there can be undone again once it is open to change.
public struct DiskFolderCloseParams: Codable, Sendable, Equatable {
    /// Its whole path, as the list gives it.
    public let path: String

    /// Makes the record from its fields.
    public init(path: String) {
        self.path = path
    }

    private enum CodingKeys: String, CodingKey {
        case path
    }
}

/// Close a folder, with each open folder it lies in and each open one inside it, so nothing in it
/// can be reached. It is closed for the next step of a run that is going, too. Nothing in the
/// folder changes, and what was changed there can be undone again once it is open to change.
public struct DiskFolderCloseReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Save what was typed into a document in the app as its next version, all of it or none.
public struct DocumentTypeParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version it was typed into. Changes to other parts since then don't matter.
    public let version: Int

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// What was typed, at most once for each part or cell.
    public let typed: [DocumentTyped]

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int, tab: PartId? = nil, typed: [DocumentTyped]) {
        self.artifact = artifact
        self.version = version
        self.tab = tab
        self.typed = typed
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case tab
        case typed
    }
}

/// Save what was typed into a document in the app as its next version, all of it or none.
public struct DocumentTypeReturns: Codable, Sendable, Equatable {
    /// The version that holds it. The one it was typed into, when it changes nothing.
    public let version: Int

    /// The ids of the new parts, one for each `add`, in the order given.
    public let added: [String]

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, added: [String], atPos: Pos) {
        self.version = version
        self.added = added
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case added
        case atPos = "at_pos"
    }
}

/// The folders, in the owner's order.
public struct FolderListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The folders, in the owner's order.
public struct FolderListReturns: Codable, Sendable, Equatable {
    /// The folders.
    public let folders: [Folder]

    /// The mark of the `folders` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(folders: [Folder], rev: Rev, atPos: Pos) {
        self.folders = folders
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case folders
        case rev
        case atPos = "at_pos"
    }
}

/// Make a folder.
public struct FolderCreateParams: Codable, Sendable, Equatable {
    /// Its name.
    public let name: String

    /// Makes the record from its fields.
    public init(name: String) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Make a folder.
public struct FolderCreateReturns: Codable, Sendable, Equatable {
    /// The new folder.
    public let folder: Folder

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(folder: Folder, atPos: Pos) {
        self.folder = folder
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case folder
        case atPos = "at_pos"
    }
}

/// Rename a folder.
public struct FolderRenameParams: Codable, Sendable, Equatable {
    /// Which.
    public let folder: FolderId

    /// The new name.
    public let name: String

    /// Makes the record from its fields.
    public init(folder: FolderId, name: String) {
        self.folder = folder
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case folder
        case name
    }
}

/// Rename a folder.
public struct FolderRenameReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Delete a folder. Its sessions are kept and no longer filed. It is kept for 30 days, and
/// `deleted.bring_back` puts it back with the sessions it held.
public struct FolderRemoveParams: Codable, Sendable, Equatable {
    /// Which.
    public let folder: FolderId

    /// Makes the record from its fields.
    public init(folder: FolderId) {
        self.folder = folder
    }

    private enum CodingKeys: String, CodingKey {
        case folder
    }
}

/// Delete a folder. Its sessions are kept and no longer filed. It is kept for 30 days, and
/// `deleted.bring_back` puts it back with the sessions it held.
public struct FolderRemoveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The candidates: the one in rollout first, then the suggested, then the ended.
public struct CandidateListParams: Codable, Sendable, Equatable {
    /// Also the withdrawn and the reverted.
    public let ended: Bool?

    /// Makes the record from its fields.
    public init(ended: Bool? = nil) {
        self.ended = ended
    }

    private enum CodingKeys: String, CodingKey {
        case ended
    }
}

/// The candidates: the one in rollout first, then the suggested, then the ended.
public struct CandidateListReturns: Codable, Sendable, Equatable {
    /// The candidates.
    public let candidates: [Candidate]

    /// The mark of the `improvement` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(candidates: [Candidate], rev: Rev, atPos: Pos) {
        self.candidates = candidates
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case candidates
        case rev
        case atPos = "at_pos"
    }
}

/// One candidate with all its evidence, shown before anything is done: the change in full, each
/// gate decision, and each stage's report.
public struct CandidateGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let candidate: ConfigId

    /// Makes the record from its fields.
    public init(candidate: ConfigId) {
        self.candidate = candidate
    }

    private enum CodingKeys: String, CodingKey {
        case candidate
    }
}

/// One candidate with all its evidence, shown before anything is done: the change in full, each
/// gate decision, and each stage's report.
public struct CandidateGetReturns: Codable, Sendable, Equatable {
    /// The candidate.
    public let candidate: Candidate

    /// The text it replaces. Null for something new.
    public let before: MarkedText?

    /// The text it puts in.
    public let after: MarkedText

    /// The gate's decisions.
    public let gate: [GateDecision]

    /// Each stage's report, oldest first.
    public let reports: [StageReport]

    /// Every move of its stage, with who approved it.
    public let moves: [Move]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(candidate: Candidate, before: MarkedText? = nil, after: MarkedText, gate: [GateDecision], reports: [StageReport], moves: [Move], atPos: Pos) {
        self.candidate = candidate
        self.before = before
        self.after = after
        self.gate = gate
        self.reports = reports
        self.moves = moves
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case candidate
        case before
        case after
        case gate
        case reports
        case moves
        case atPos = "at_pos"
    }
}

/// Start a candidate's trial: the gate on both sets of tasks, then its rollout. It spends from the
/// loop's monthly limits.
public struct CandidateTryParams: Codable, Sendable, Equatable {
    /// Which.
    public let candidate: ConfigId

    /// The candidate as the owner saw it.
    public let candidateRev: Rev

    /// Makes the record from its fields.
    public init(candidate: ConfigId, candidateRev: Rev) {
        self.candidate = candidate
        self.candidateRev = candidateRev
    }

    private enum CodingKeys: String, CodingKey {
        case candidate
        case candidateRev = "candidate_rev"
    }
}

/// Start a candidate's trial: the gate on both sets of tasks, then its rollout. It spends from the
/// loop's monthly limits.
public struct CandidateTryReturns: Codable, Sendable, Equatable {
    /// The gate's run.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Put a candidate in use. `not_measured` puts one in use without its trial: a separate, named
/// choice whose challenge says "Not measured".
public struct CandidatePromoteParams: Codable, Sendable, Equatable {
    /// Which.
    public let candidate: ConfigId

    /// The candidate as the owner saw it, evidence and all.
    public let candidateRev: Rev

    /// True to skip the trial.
    public let notMeasured: Bool

    /// Makes the record from its fields.
    public init(candidate: ConfigId, candidateRev: Rev, notMeasured: Bool) {
        self.candidate = candidate
        self.candidateRev = candidateRev
        self.notMeasured = notMeasured
    }

    private enum CodingKeys: String, CodingKey {
        case candidate
        case candidateRev = "candidate_rev"
        case notMeasured = "not_measured"
    }
}

/// Put a candidate in use. `not_measured` puts one in use without its trial: a separate, named
/// choice whose challenge says "Not measured".
public struct CandidatePromoteReturns: Codable, Sendable, Equatable {
    /// The config now in use.
    public let active: ConfigId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(active: ConfigId, atPos: Pos) {
        self.active = active
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case active
        case atPos = "at_pos"
    }
}

/// Put a candidate away: one that waits for its trial, or the one in its rollout, which stops its
/// wait too. It takes power away, so it is a press.
public struct CandidateWithdrawParams: Codable, Sendable, Equatable {
    /// Which.
    public let candidate: ConfigId

    /// Makes the record from its fields.
    public init(candidate: ConfigId) {
        self.candidate = candidate
    }

    private enum CodingKeys: String, CodingKey {
        case candidate
    }
}

/// Put a candidate away: one that waits for its trial, or the one in its rollout, which stops its
/// wait too. It takes power away, so it is a press.
public struct CandidateWithdrawReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The loop at a glance: the config in use, the candidate in rollout, the limits, the wait and
/// every move so far.
public struct ImprovementGetParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The loop at a glance: the config in use, the candidate in rollout, the limits, the wait and
/// every move so far.
public struct ImprovementGetReturns: Codable, Sendable, Equatable {
    /// The config in use.
    public let active: ConfigId?

    /// The config a going-back would put in use.
    public let goBackTo: ConfigId?

    /// The one candidate in rollout.
    public let inRollout: Candidate?

    /// The monthly limits.
    public let limits: LoopLimits

    /// The wait.
    public let wait: WaitRule

    /// Every move, newest first.
    public let moves: [Move]

    /// The mark of the `improvement` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(active: ConfigId? = nil, goBackTo: ConfigId? = nil, inRollout: Candidate? = nil, limits: LoopLimits, wait: WaitRule, moves: [Move], rev: Rev, atPos: Pos) {
        self.active = active
        self.goBackTo = goBackTo
        self.inRollout = inRollout
        self.limits = limits
        self.wait = wait
        self.moves = moves
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case active
        case goBackTo = "go_back_to"
        case inRollout = "in_rollout"
        case limits
        case wait
        case moves
        case rev
        case atPos = "at_pos"
    }
}

/// Go back to the version before the one in use. The one left is out of use for good.
public struct ImprovementGoBackParams: Codable, Sendable, Equatable {
    /// The version to go back to, as `improvement.get` named it.
    public let to: ConfigId

    /// Makes the record from its fields.
    public init(to: ConfigId) {
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case to
    }
}

/// Go back to the version before the one in use. The one left is out of use for good.
public struct ImprovementGoBackReturns: Codable, Sendable, Equatable {
    /// The config now in use.
    public let active: ConfigId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(active: ConfigId, atPos: Pos) {
        self.active = active
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case active
        case atPos = "at_pos"
    }
}

/// Change the loop's own settings: the wait, the monthly limits, and running trials only while idle
/// and on power.
public struct ImprovementSetParams: Codable, Sendable, Equatable {
    /// Switch the wait on or off.
    public let waitOn: Bool?

    /// The month's limit in dollars.
    public let monthCost: Money?

    /// The month's limit on machine time.
    public let machineHours: Int?

    /// Run trials only while the Mac is on power and idle.
    public let onlyIdleOnPower: Bool?

    /// Makes the record from its fields.
    public init(waitOn: Bool? = nil, monthCost: Money? = nil, machineHours: Int? = nil, onlyIdleOnPower: Bool? = nil) {
        self.waitOn = waitOn
        self.monthCost = monthCost
        self.machineHours = machineHours
        self.onlyIdleOnPower = onlyIdleOnPower
    }

    private enum CodingKeys: String, CodingKey {
        case waitOn = "wait_on"
        case monthCost = "month_cost"
        case machineHours = "machine_hours"
        case onlyIdleOnPower = "only_idle_on_power"
    }
}

/// Change the loop's own settings: the wait, the monthly limits, and running trials only while idle
/// and on power.
public struct ImprovementSetReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The stored versions, newest use first, and how the owner's draft stands.
public struct ConfigListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The stored versions, newest use first, and how the owner's draft stands.
public struct ConfigListReturns: Codable, Sendable, Equatable {
    /// The versions.
    public let configs: [StoredConfig]

    /// Whether the owner's draft differs from the config in use.
    public let draftDiffers: Bool

    /// Why the draft could not be put in use, when it could not.
    public let draftProblem: MarkedText?

    /// The hash of the draft as it stands.
    public let draftHash: Hash?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(configs: [StoredConfig], draftDiffers: Bool, draftProblem: MarkedText? = nil, draftHash: Hash? = nil, atPos: Pos) {
        self.configs = configs
        self.draftDiffers = draftDiffers
        self.draftProblem = draftProblem
        self.draftHash = draftHash
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case configs
        case draftDiffers = "draft_differs"
        case draftProblem = "draft_problem"
        case draftHash = "draft_hash"
        case atPos = "at_pos"
    }
}

/// The difference between two versions, part by part. `draft` names the owner's draft.
public struct ConfigDiffParams: Codable, Sendable, Equatable {
    /// A config id, or `draft`.
    public let from: String

    /// A config id, or `draft`.
    public let to: String

    /// Makes the record from its fields.
    public init(from: String, to: String) {
        self.from = from
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case from
        case to
    }
}

/// The difference between two versions, part by part. `draft` names the owner's draft.
public struct ConfigDiffReturns: Codable, Sendable, Equatable {
    /// The parts that differ.
    public let parts: [ConfigPart]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(parts: [ConfigPart], atPos: Pos) {
        self.parts = parts
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case parts
        case atPos = "at_pos"
    }
}

/// Store the owner's draft and put it in use. The record keeps that the owner did it by hand.
public struct ConfigUseDraftParams: Codable, Sendable, Equatable {
    /// The draft as the owner saw its difference.
    public let draftHash: Hash

    /// The owner's note for the record.
    public let reason: String?

    /// Makes the record from its fields.
    public init(draftHash: Hash, reason: String? = nil) {
        self.draftHash = draftHash
        self.reason = reason
    }

    private enum CodingKeys: String, CodingKey {
        case draftHash = "draft_hash"
        case reason
    }
}

/// Store the owner's draft and put it in use. The record keeps that the owner did it by hand.
public struct ConfigUseDraftReturns: Codable, Sendable, Equatable {
    /// The config now in use.
    public let active: ConfigId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(active: ConfigId, atPos: Pos) {
        self.active = active
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case active
        case atPos = "at_pos"
    }
}

/// The book of experiments, newest first.
public struct ExperimentListParams: Codable, Sendable, Equatable {
    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(cursor: Cursor? = nil, limit: Int? = nil) {
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case cursor
        case limit
    }
}

/// The book of experiments, newest first.
public struct ExperimentListReturns: Codable, Sendable, Equatable {
    /// The page.
    public let experiments: [Experiment]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(experiments: [Experiment], next: Cursor? = nil, atPos: Pos) {
        self.experiments = experiments
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case experiments
        case next
        case atPos = "at_pos"
    }
}

/// One experiment in full: every row the book has for it, and each task that changed.
public struct ExperimentGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let experiment: String

    /// Makes the record from its fields.
    public init(experiment: String) {
        self.experiment = experiment
    }

    private enum CodingKeys: String, CodingKey {
        case experiment
    }
}

/// One experiment in full: every row the book has for it, and each task that changed.
public struct ExperimentGetReturns: Codable, Sendable, Equatable {
    /// The experiment.
    public let experiment: Experiment

    /// The book's rows for it, as saved, for the Developer page.
    public let rows: [Json]

    /// Each task whose result changed.
    public let changedTasks: [ChangedTask]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(experiment: Experiment, rows: [Json], changedTasks: [ChangedTask], atPos: Pos) {
        self.experiment = experiment
        self.rows = rows
        self.changedTasks = changedTasks
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case experiment
        case rows
        case changedTasks = "changed_tasks"
        case atPos = "at_pos"
    }
}

/// The five columns of Activity, read at one moment so that they agree. A card is never moved by a
/// client: the record moves it.
public struct ActivityBoardParams: Codable, Sendable, Equatable {
    /// The owner's day to show.
    public let day: Day

    /// Makes the record from its fields.
    public init(day: Day) {
        self.day = day
    }

    private enum CodingKeys: String, CodingKey {
        case day
    }
}

/// The five columns of Activity, read at one moment so that they agree. A card is never moved by a
/// client: the record moves it.
public struct ActivityBoardReturns: Codable, Sendable, Equatable {
    /// Each job's next time, soonest first, however far off, with any time the owner skipped before
    /// it. It is the time the job's own `next_due` gives. It is about now, whatever the day asked:
    /// a client shows it only on today.
    public let upNext: [DueTime]

    /// What is running now.
    public let running: [Working]

    /// What needs the owner, questions first.
    public let needsYou: [AttentionEntry]

    /// Runs of the day whose check passed. A run that failed, was stopped or could not be checked
    /// is never in here.
    public let done: [Run]

    /// Each time a job was due and did not run, with the reason.
    public let didNotRun: [Occurrence]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(upNext: [DueTime], running: [Working], needsYou: [AttentionEntry], done: [Run], didNotRun: [Occurrence], atPos: Pos) {
        self.upNext = upNext
        self.running = running
        self.needsYou = needsYou
        self.done = done
        self.didNotRun = didNotRun
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case upNext = "up_next"
        case running
        case needsYou = "needs_you"
        case done
        case didNotRun = "did_not_run"
        case atPos = "at_pos"
    }
}

/// The jobs in force, and any draft not yet saved.
public struct JobListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The jobs in force, and any draft not yet saved.
public struct JobListReturns: Codable, Sendable, Equatable {
    /// The job set up first comes first.
    public let jobs: [Job]

    /// Drafts the owner has not confirmed yet.
    public let drafts: [JobDraft]

    /// The mark of the `jobs` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(jobs: [Job], drafts: [JobDraft], rev: Rev, atPos: Pos) {
        self.jobs = jobs
        self.drafts = drafts
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case jobs
        case drafts
        case rev
        case atPos = "at_pos"
    }
}

/// One job.
public struct JobGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// One job.
public struct JobGetReturns: Codable, Sendable, Equatable {
    /// The job.
    public let job: Job

    /// Its next few due times.
    public let upcoming: [DueTime]

    /// For a paused job: what turning it back on would do. Null for a job that is on.
    public let ifResumed: ResumeFacts?

    /// The page or sheet it keeps up to date. Null for a job that keeps none, and once that is
    /// deleted.
    public let kept: ListedArtifact?

    /// The last change of how it is set up, which `job.put_back` takes back. Null when nothing of
    /// it was changed since it was made.
    public let lastChange: JobLastChange?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(job: Job, upcoming: [DueTime], ifResumed: ResumeFacts? = nil, kept: ListedArtifact? = nil, lastChange: JobLastChange? = nil, atPos: Pos) {
        self.job = job
        self.upcoming = upcoming
        self.ifResumed = ifResumed
        self.kept = kept
        self.lastChange = lastChange
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case upcoming
        case ifResumed = "if_resumed"
        case kept
        case lastChange = "last_change"
        case atPos = "at_pos"
    }
}

/// What each job last came to: the newest of its times that is over and was not skipped, for a page
/// that shows every job once. A job with no such time has none here. A run the owner marked seen
/// says so in its `seen`.
public struct JobNewestParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// What each job last came to: the newest of its times that is over and was not skipped, for a page
/// that shows every job once. A job with no such time has none here. A run the owner marked seen
/// says so in its `seen`.
public struct JobNewestReturns: Codable, Sendable, Equatable {
    /// At most one for each job, in the order of `job.list`.
    public let occurrences: [Occurrence]

    /// The run of each of them that had one.
    public let runs: [Run]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(occurrences: [Occurrence], runs: [Run], atPos: Pos) {
        self.occurrences = occurrences
        self.runs = runs
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case occurrences
        case runs
        case atPos = "at_pos"
    }
}

/// Occurrences from the run ledger, newest first: one row for every time a job was due, whether or
/// not it ran.
public struct JobRunsParams: Codable, Sendable, Equatable {
    /// Only this job's.
    public let job: JobId?

    /// Only these states.
    public let states: [OccurrenceState]?

    /// Due at or after this.
    public let from: Time?

    /// Due before this.
    public let to: Time?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(job: JobId? = nil, states: [OccurrenceState]? = nil, from: Time? = nil, to: Time? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.job = job
        self.states = states
        self.from = from
        self.to = to
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case states
        case from
        case to
        case cursor
        case limit
    }
}

/// Occurrences from the run ledger, newest first: one row for every time a job was due, whether or
/// not it ran.
public struct JobRunsReturns: Codable, Sendable, Equatable {
    /// The page.
    public let occurrences: [Occurrence]

    /// The last run of each occurrence that ran.
    public let runs: [Run]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The mark of the `job_runs` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(occurrences: [Occurrence], runs: [Run], next: Cursor? = nil, rev: Rev, atPos: Pos) {
        self.occurrences = occurrences
        self.runs = runs
        self.next = next
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case occurrences
        case runs
        case next
        case rev
        case atPos = "at_pos"
    }
}

/// One day, hour by hour: what was due and how it went, what is running, and what is still to come.
public struct JobDayParams: Codable, Sendable, Equatable {
    /// The owner's day.
    public let day: Day

    /// Makes the record from its fields.
    public init(day: Day) {
        self.day = day
    }

    private enum CodingKeys: String, CodingKey {
        case day
    }
}

/// One day, hour by hour: what was due and how it went, what is running, and what is still to come.
public struct JobDayReturns: Codable, Sendable, Equatable {
    /// Every occurrence due on the day.
    public let occurrences: [Occurrence]

    /// What is still due on the day.
    public let upcoming: [DueTime]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(occurrences: [Occurrence], upcoming: [DueTime], atPos: Pos) {
        self.occurrences = occurrences
        self.upcoming = upcoming
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case occurrences
        case upcoming
        case atPos = "at_pos"
    }
}

/// What a job's runs used, added up, so that limits can be fitted to them.
public struct JobUseParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// How many of its newest runs to add up.
    public let runs: Int?

    /// Makes the record from its fields.
    public init(job: JobId, runs: Int? = nil) {
        self.job = job
        self.runs = runs
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case runs
    }
}

/// What a job's runs used, added up, so that limits can be fitted to them.
public struct JobUseReturns: Codable, Sendable, Equatable {
    /// How many runs were added up.
    public let counted: Int

    /// The most any one run used.
    public let most: RunUse

    /// What the middle run used.
    public let typical: RunUse

    /// Runs whose cost has no price and is in no sum.
    public let unpriced: Int

    /// First looks taken.
    public let firstLooks: Int

    /// Occurrences skipped because nothing was new.
    public let nothingNew: Int

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(counted: Int, most: RunUse, typical: RunUse, unpriced: Int, firstLooks: Int, nothingNew: Int, atPos: Pos) {
        self.counted = counted
        self.most = most
        self.typical = typical
        self.unpriced = unpriced
        self.firstLooks = firstLooks
        self.nothingNew = nothingNew
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case counted
        case most
        case typical
        case unpriced
        case firstLooks = "first_looks"
        case nothingNew = "nothing_new"
        case atPos = "at_pos"
    }
}

/// Run a job now, once, beside its schedule. It is a new row in the run ledger and counts towards
/// the day's limits.
public struct JobRunNowParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// Run a job now, once, beside its schedule. It is a new row in the run ledger and counts towards
/// the day's limits.
public struct JobRunNowReturns: Codable, Sendable, Equatable {
    /// The new occurrence.
    public let occurrence: Occurrence

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(occurrence: Occurrence, atPos: Pos) {
        self.occurrence = occurrence
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case occurrence
        case atPos = "at_pos"
    }
}

/// Skip one due time of a job. The ledger records it as skipped by the owner.
public struct JobSkipParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The due time to skip, as shown.
    public let at: Time

    /// Makes the record from its fields.
    public init(job: JobId, at: Time) {
        self.job = job
        self.at = at
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case at
    }
}

/// Skip one due time of a job. The ledger records it as skipped by the owner.
public struct JobSkipReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Give a job an account that is connected already, for an app its run asked for. The job gets each
/// of its tools that is not answered with never, and then runs once, now.
public struct JobUseAccountParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The account, by its connector's name.
    public let server: String

    /// Makes the record from its fields.
    public init(job: JobId, server: String) {
        self.job = job
        self.server = server
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case server
    }
}

/// Give a job an account that is connected already, for an app its run asked for. The job gets each
/// of its tools that is not answered with never, and then runs once, now.
public struct JobUseAccountReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Have a job go on without an app its run asked for. Its runs are told so, and it asks for that
/// app no more. It gives the job nothing, so it is a press.
public struct JobGoWithoutParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The app, by its name in the code.
    public let service: String

    /// Makes the record from its fields.
    public init(job: JobId, service: String) {
        self.job = job
        self.service = service
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case service
    }
}

/// Have a job go on without an app its run asked for. Its runs are told so, and it asks for that
/// app no more. It gives the job nothing, so it is a press.
public struct JobGoWithoutReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Pause a job. It takes power away, so it is a press.
public struct JobPauseParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The local day it goes on again by itself, as 2027-01-04. Left out, it stays paused.
    public let until: String?

    /// Makes the record from its fields.
    public init(job: JobId, until: String? = nil) {
        self.job = job
        self.until = until
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case until
    }
}

/// Pause a job. It takes power away, so it is a press.
public struct JobPauseReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// End a job. It starts no more, and its runs and all it made stay. It takes power away, so it is a
/// press.
public struct JobEndParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// End a job. It starts no more, and its runs and all it made stay. It takes power away, so it is a
/// press.
public struct JobEndReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Keep a job going after a run said that it is over. The same words are not brought up again. It
/// gives the job no power, so it is a press.
public struct JobKeepOnParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The words that end the job, as its run said that they hold. When the job ends by other words
    /// since, nothing is saved.
    public let words: String

    /// Makes the record from its fields.
    public init(job: JobId, words: String) {
        self.job = job
        self.words = words
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case words
    }
}

/// Keep a job going after a run said that it is over. The same words are not brought up again. It
/// gives the job no power, so it is a press.
public struct JobKeepOnReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Give a job the model its runs answer with, from the next one on. A run going on keeps the one it
/// has.
public struct JobUseModelParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// A model of the settings, by its name. An empty text for the main one.
    public let model: String

    /// The owner's yes to send what the job has read and written so far to a model that isn't on
    /// this Mac. Left out, a change that needs it is refused as `goes_out`.
    public let sendOut: Bool?

    /// Makes the record from its fields.
    public init(job: JobId, model: String, sendOut: Bool? = nil) {
        self.job = job
        self.model = model
        self.sendOut = sendOut
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case model
        case sendOut = "send_out"
    }
}

/// Give a job the model its runs answer with, from the next one on. A run going on keeps the one it
/// has.
public struct JobUseModelReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Put a job back as it was before its last change. That is a change too, so doing it again puts
/// the newer setup back. Whether the job is paused or over stays as it is.
public struct JobPutBackParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The job as the owner saw it.
    public let jobHash: Hash

    /// Makes the record from its fields.
    public init(job: JobId, jobHash: Hash) {
        self.job = job
        self.jobHash = jobHash
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case jobHash = "job_hash"
    }
}

/// Put a job back as it was before its last change. That is a change too, so doing it again puts
/// the newer setup back. Whether the job is paused or over stays as it is.
public struct JobPutBackReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Lay out a job's page: where each part stands, and what it is called.
public struct JobArrangeParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The job as the owner saw it.
    public let jobHash: Hash

    /// The whole layout. Null for the one a new job has.
    public let layout: JobLayout?

    /// Makes the record from its fields.
    public init(job: JobId, jobHash: Hash, layout: JobLayout? = nil) {
        self.job = job
        self.jobHash = jobHash
        self.layout = layout
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case jobHash = "job_hash"
        case layout
    }
}

/// Lay out a job's page: where each part stands, and what it is called.
public struct JobArrangeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Take back one thing the owner told a job after its brief. `job.put_back` tells it again.
public struct JobUntellParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The job as the owner saw it.
    public let jobHash: Hash

    /// The line of `told`, from 1. Line 0 is the brief, which a job can't be without.
    public let line: Int

    /// Makes the record from its fields.
    public init(job: JobId, jobHash: Hash, line: Int) {
        self.job = job
        self.jobHash = jobHash
        self.line = line
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case jobHash = "job_hash"
        case line
    }
}

/// Take back one thing the owner told a job after its brief. `job.put_back` tells it again.
public struct JobUntellReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Turn a job that is paused or has ended back on.
public struct JobResumeParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// The job as the owner saw it.
    public let jobHash: Hash

    /// Makes the record from its fields.
    public init(job: JobId, jobHash: Hash) {
        self.job = job
        self.jobHash = jobHash
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case jobHash = "job_hash"
    }
}

/// Turn a job that is paused or has ended back on.
public struct JobResumeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Turn a check that is paused or has ended back on. A check only reads and tells the owner, so it
/// is a press. Any other job takes `job.resume`.
public struct JobWatchAgainParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// Turn a check that is paused or has ended back on. A check only reads and tells the owner, so it
/// is a press. Any other job takes `job.resume`.
public struct JobWatchAgainReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Delete a job. It can be brought back for 30 days, with `deleted.bring_back`. Its past runs stay
/// in the record, and its id is never used again.
public struct JobRemoveParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Delete the page or sheet it keeps up to date too. That can be brought back for 30 days as
    /// well, and comes back with the job.
    public let withPage: Bool?

    /// Makes the record from its fields.
    public init(job: JobId, withPage: Bool? = nil) {
        self.job = job
        self.withPage = withPage
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case withPage = "with_page"
    }
}

/// Delete a job. It can be brought back for 30 days, with `deleted.bring_back`. Its past runs stay
/// in the record, and its id is never used again.
public struct JobRemoveReturns: Codable, Sendable, Equatable {
    /// True when the page was to go too and couldn't. It is as it was, and the job is deleted.
    public let pageStays: Bool?

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(pageStays: Bool? = nil, atPos: Pos) {
        self.pageStays = pageStays
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case pageStays = "page_stays"
        case atPos = "at_pos"
    }
}

/// Draft a new job or a change to one from a form. The service drafts the check and tries it on
/// planted cases, which takes a while, so this starts an operation. A change that leaves the job's
/// words alone keeps the job's check, unless the form asks for a new one, and its draft is ready at
/// once. Nothing is in force until the draft is saved.
public struct JobDraftParams: Codable, Sendable, Equatable {
    /// The form.
    public let form: JobForm

    /// Makes the record from its fields.
    public init(form: JobForm) {
        self.form = form
    }

    private enum CodingKeys: String, CodingKey {
        case form
    }
}

/// Draft a new job or a change to one from a form. The service drafts the check and tries it on
/// planted cases, which takes a while, so this starts an operation. A change that leaves the job's
/// words alone keeps the job's check, unless the form asks for a new one, and its draft is ready at
/// once. Nothing is in force until the draft is saved.
public struct JobDraftReturns: Codable, Sendable, Equatable {
    /// The drafting.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Put a draft in force, exactly as it was shown. A job cannot be saved without a check.
public struct JobSaveParams: Codable, Sendable, Equatable {
    /// The draft.
    public let draft: String

    /// The draft as the owner saw it.
    public let draftHash: Hash

    /// Makes the record from its fields.
    public init(draft: String, draftHash: Hash) {
        self.draft = draft
        self.draftHash = draftHash
    }

    private enum CodingKeys: String, CodingKey {
        case draft
        case draftHash = "draft_hash"
    }
}

/// Put a draft in force, exactly as it was shown. A job cannot be saved without a check.
public struct JobSaveReturns: Codable, Sendable, Equatable {
    /// The job now in force.
    public let job: Job

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(job: Job, atPos: Pos) {
        self.job = job
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case atPos = "at_pos"
    }
}

/// Throw a draft away.
public struct JobDiscardDraftParams: Codable, Sendable, Equatable {
    /// The draft.
    public let draft: String

    /// Makes the record from its fields.
    public init(draft: String) {
        self.draft = draft
    }

    private enum CodingKeys: String, CodingKey {
        case draft
    }
}

/// Throw a draft away.
public struct JobDiscardDraftReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// One check, with what its last try caught.
public struct CheckGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let check: String

    /// Makes the record from its fields.
    public init(check: String) {
        self.check = check
    }

    private enum CodingKeys: String, CodingKey {
        case check
    }
}

/// One check, with what its last try caught.
public struct CheckGetReturns: Codable, Sendable, Equatable {
    /// The check.
    public let check: Check

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(check: Check, atPos: Pos) {
        self.check = check
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case check
        case atPos = "at_pos"
    }
}

/// Try a check on its planted cases again. It changes what the check counts as, never the check.
public struct CheckTryParams: Codable, Sendable, Equatable {
    /// Which.
    public let check: String

    /// Makes the record from its fields.
    public init(check: String) {
        self.check = check
    }

    private enum CodingKeys: String, CodingKey {
        case check
    }
}

/// Try a check on its planted cases again. It changes what the check counts as, never the check.
public struct CheckTryReturns: Codable, Sendable, Equatable {
    /// The try.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The week's fixed sample of 10 runs that passed, and the rates from every label so far.
public struct AuditSampleParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The week's fixed sample of 10 runs that passed, and the rates from every label so far.
public struct AuditSampleReturns: Codable, Sendable, Equatable {
    /// The week the sample is for.
    public let weekOf: Day

    /// The sample.
    public let runs: [AuditRun]

    /// One row a check.
    public let rates: [AuditRate]

    /// For each reason a pass was marked worth a second look, how often such passes were wrong, and
    /// the same for passes with no mark. New to build.
    public let secondLook: [SecondLookRate]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(weekOf: Day, runs: [AuditRun], rates: [AuditRate], secondLook: [SecondLookRate], atPos: Pos) {
        self.weekOf = weekOf
        self.runs = runs
        self.rates = rates
        self.secondLook = secondLook
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case weekOf = "week_of"
        case runs
        case rates
        case secondLook = "second_look"
        case atPos = "at_pos"
    }
}

/// Label a run right or wrong. A label is given once and never changed. Labelling a run that could
/// not be checked also takes it out of what needs the owner.
public struct AuditLabelParams: Codable, Sendable, Equatable {
    /// Which.
    public let run: RunId

    /// `right` or `wrong`.
    public let label: String

    /// Makes the record from its fields.
    public init(run: RunId, label: String) {
        self.run = run
        self.label = label
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case label
    }
}

/// Label a run right or wrong. A label is given once and never changed. Labelling a run that could
/// not be checked also takes it out of what needs the owner.
public struct AuditLabelReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Rehearse a job once. It reads the web and the job's accounts as the job would, and every change
/// is refused. It uses a model and counts towards the day's limits.
public struct JobRehearseParams: Codable, Sendable, Equatable {
    /// Which.
    public let job: JobId

    /// Makes the record from its fields.
    public init(job: JobId) {
        self.job = job
    }

    private enum CodingKeys: String, CodingKey {
        case job
    }
}

/// Rehearse a job once. It reads the web and the job's accounts as the job would, and every change
/// is refused. It uses a model and counts towards the day's limits.
public struct JobRehearseReturns: Codable, Sendable, Equatable {
    /// The rehearsal.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The secrets by name, and whether each is set.
public struct SecretListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The secrets by name, and whether each is set.
public struct SecretListReturns: Codable, Sendable, Equatable {
    /// The secrets.
    public let secrets: [Secret]

    /// The mark of the `secrets` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(secrets: [Secret], rev: Rev, atPos: Pos) {
        self.secrets = secrets
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case secrets
        case rev
        case atPos = "at_pos"
    }
}

/// Say that a secret was just put in the Keychain or taken out of it, by name. The service reads it
/// again and checks it. The value is not in this call.
public struct SecretTookParams: Codable, Sendable, Equatable {
    /// The secret's name.
    public let name: String

    /// Makes the record from its fields.
    public init(name: String) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Say that a secret was just put in the Keychain or taken out of it, by name. The service reads it
/// again and checks it. The value is not in this call.
public struct SecretTookReturns: Codable, Sendable, Equatable {
    /// The secret as it now stands.
    public let secret: Secret

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(secret: Secret, atPos: Pos) {
        self.secret = secret
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case secret
        case atPos = "at_pos"
    }
}

/// Scan saved data for any form of a secret. The scan is a net: it can miss a form it does not
/// know.
public struct SecretScanParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Scan saved data for any form of a secret. The scan is a net: it can miss a form it does not
/// know.
public struct SecretScanReturns: Codable, Sendable, Equatable {
    /// The scan.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The enrolled keys, the anchors this service takes, and which proofs it takes now.
public struct KeyListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The enrolled keys, the anchors this service takes, and which proofs it takes now.
public struct KeyListReturns: Codable, Sendable, Equatable {
    /// Every enrolled key.
    public let keys: [SigningKey]

    /// The anchors this service takes a key from.
    public let anchors: [KeyAnchor]

    /// The proofs it takes now, as in `link.hello`. With a key enrolled, only `signature`.
    public let proofs: [ProofKind]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(keys: [SigningKey], anchors: [KeyAnchor], proofs: [ProofKind], atPos: Pos) {
        self.keys = keys
        self.anchors = anchors
        self.proofs = proofs
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case keys
        case anchors
        case proofs
        case atPos = "at_pos"
    }
}

/// Offer a public key for enrolment. Nothing is enrolled: the answer is a text the key must sign,
/// to prove the app really holds it. This guards against a key in the anchor that nothing can sign
/// with, which would lock the owner out. One try is open for a key at a time: a new offer of the
/// same key replaces the old one.
public struct KeyOfferParams: Codable, Sendable, Equatable {
    /// The public half of a key the app has just made, in base64.
    public let publicKey: String

    /// Makes the record from its fields.
    public init(publicKey: String) {
        self.publicKey = publicKey
    }

    private enum CodingKeys: String, CodingKey {
        case publicKey = "public_key"
    }
}

/// Offer a public key for enrolment. Nothing is enrolled: the answer is a text the key must sign,
/// to prove the app really holds it. This guards against a key in the anchor that nothing can sign
/// with, which would lock the owner out. One try is open for a key at a time: a new offer of the
/// same key replaces the old one.
public struct KeyOfferReturns: Codable, Sendable, Equatable {
    /// The text to sign.
    public let enrolment: Enrolment

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(enrolment: Enrolment, atPos: Pos) {
        self.enrolment = enrolment
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case enrolment
        case atPos = "at_pos"
    }
}

/// Take a key into use. The service checks two things: the signature over the enrolment text fits
/// the offered key, and that key is in an anchor it takes. From then on it takes only `signature`
/// for the stronger confirmation, and a saved notice says a key was enrolled. Every open `strong`
/// question comes again on the stream with its new `accepts`, so no client is left offering a proof
/// that is no longer taken.
public struct KeyEnrollParams: Codable, Sendable, Equatable {
    /// The try, from `key.offer`.
    public let enrolment: ChallengeId

    /// The key's signature over the enrolment's text, in base64.
    public let signature: String

    /// Makes the record from its fields.
    public init(enrolment: ChallengeId, signature: String) {
        self.enrolment = enrolment
        self.signature = signature
    }

    private enum CodingKeys: String, CodingKey {
        case enrolment
        case signature
    }
}

/// Take a key into use. The service checks two things: the signature over the enrolment text fits
/// the offered key, and that key is in an anchor it takes. From then on it takes only `signature`
/// for the stronger confirmation, and a saved notice says a key was enrolled. Every open `strong`
/// question comes again on the stream with its new `accepts`, so no client is left offering a proof
/// that is no longer taken.
public struct KeyEnrollReturns: Codable, Sendable, Equatable {
    /// The key, now enrolled.
    public let key: SigningKey

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(key: SigningKey, atPos: Pos) {
        self.key = key
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case key
        case atPos = "at_pos"
    }
}

/// Tell the service the anchor changed, so that it reads it again. A key that is no longer in the
/// anchor is dropped, with a saved notice. When the last key goes, the service takes `presence`
/// again: going back is possible only through the anchor, so it takes what the anchor takes. Open
/// `strong` questions come again on the stream with their new `accepts`.
public struct KeyTookParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Tell the service the anchor changed, so that it reads it again. A key that is no longer in the
/// anchor is dropped, with a saved notice. When the last key goes, the service takes `presence`
/// again: going back is possible only through the anchor, so it takes what the anchor takes. Open
/// `strong` questions come again on the stream with their new `accepts`.
public struct KeyTookReturns: Codable, Sendable, Equatable {
    /// The enrolled keys now.
    public let keys: [SigningKey]

    /// The proofs the service takes now.
    public let proofs: [ProofKind]

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(keys: [SigningKey], proofs: [ProofKind], atPos: Pos) {
        self.keys = keys
        self.proofs = proofs
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case keys
        case proofs
        case atPos = "at_pos"
    }
}

/// The first call on every connection. Nothing else is answered before it. It settles the protocol
/// version and says what this service can do.
public struct LinkHelloParams: Codable, Sendable, Equatable {
    /// The major versions of the protocol the client speaks, newest first.
    public let protocols: [Int]

    /// Who is calling.
    public let client: ClientInfo

    /// Makes the record from its fields.
    public init(protocols: [Int], client: ClientInfo) {
        self.protocols = protocols
        self.client = client
    }

    private enum CodingKeys: String, CodingKey {
        case protocols
        case client
    }
}

/// The first call on every connection. Nothing else is answered before it. It settles the protocol
/// version and says what this service can do.
public struct LinkHelloReturns: Codable, Sendable, Equatable {
    /// The major version both sides will speak.
    public let `protocol`: Int

    /// The service's minor version. A higher one only adds.
    public let minor: Int

    /// The running service, the read-only reader, or a trial copy.
    public let role: LinkRole

    /// The capabilities this service has. A client offers a feature only when its capability is
    /// listed.
    public let capabilities: [String]

    /// Sizes the client must keep to.
    public let limits: LinkLimits

    /// The owner's own settings that every screen needs.
    public let owner: OwnerFacts

    /// The proofs of presence this service takes. Once a key is enrolled, `presence` is no longer
    /// listed.
    public let proofs: [ProofKind]

    /// The revision of the service's code, as `run_started` saves it.
    public let codeRevision: String

    /// Makes the record from its fields.
    public init(`protocol`: Int, minor: Int, role: LinkRole, capabilities: [String], limits: LinkLimits, owner: OwnerFacts, proofs: [ProofKind], codeRevision: String) {
        self.`protocol` = `protocol`
        self.minor = minor
        self.role = role
        self.capabilities = capabilities
        self.limits = limits
        self.owner = owner
        self.proofs = proofs
        self.codeRevision = codeRevision
    }

    private enum CodingKeys: String, CodingKey {
        case `protocol`
        case minor
        case role
        case capabilities
        case limits
        case owner
        case proofs
        case codeRevision = "code_revision"
    }
}

/// The service's status at one moment, and the mark of every collection.
public struct StatusGetParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The service's status at one moment, and the mark of every collection.
public struct StatusGetReturns: Codable, Sendable, Equatable {
    /// The status.
    public let status: Status

    /// The mark of each collection, by its name.
    public let revs: [String: Rev]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(status: Status, revs: [String: Rev], atPos: Pos) {
        self.status = status
        self.revs = revs
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case status
        case revs
        case atPos = "at_pos"
    }
}

/// Start this connection's one stream. The answer is a snapshot. After it the service sends
/// `watch.changes` for every saved change after the client's place, then `watch.caught_up`, then
/// goes on with changes and signals as they happen.
public struct WatchOpenParams: Codable, Sendable, Equatable {
    /// The last place the client has. Left out, the stream starts from now.
    public let afterPos: Pos?

    /// Makes the record from its fields.
    public init(afterPos: Pos? = nil) {
        self.afterPos = afterPos
    }

    private enum CodingKeys: String, CodingKey {
        case afterPos = "after_pos"
    }
}

/// Start this connection's one stream. The answer is a snapshot. After it the service sends
/// `watch.changes` for every saved change after the client's place, then `watch.caught_up`, then
/// goes on with changes and signals as they happen.
public struct WatchOpenReturns: Codable, Sendable, Equatable {
    /// The newest place in the log as the snapshot was taken.
    public let headPos: Pos

    /// True when the service will not replay from `after_pos`. The client drops what it holds and
    /// reads again.
    public let startOver: Bool

    /// The status now.
    public let status: Status

    /// Every question open now.
    public let questions: [Question]

    /// Everything that needs the owner now.
    public let attention: [AttentionEntry]

    /// Every message that is saved and has not started a run.
    public let waiting: [WaitingMessage]

    /// The mark of each collection, by its name.
    public let revs: [String: Rev]

    /// Makes the record from its fields.
    public init(headPos: Pos, startOver: Bool, status: Status, questions: [Question], attention: [AttentionEntry], waiting: [WaitingMessage], revs: [String: Rev]) {
        self.headPos = headPos
        self.startOver = startOver
        self.status = status
        self.questions = questions
        self.attention = attention
        self.waiting = waiting
        self.revs = revs
    }

    private enum CodingKeys: String, CodingKey {
        case headPos = "head_pos"
        case startOver = "start_over"
        case status
        case questions
        case attention
        case waiting
        case revs
    }
}

/// Stop the stream on this connection. Calls go on working.
public struct WatchCloseParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Stop the stream on this connection. Calls go on working.
public struct WatchCloseReturns: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The long pieces of work running now, and the ones that ended lately.
public struct OperationListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The long pieces of work running now, and the ones that ended lately.
public struct OperationListReturns: Codable, Sendable, Equatable {
    /// Newest first.
    public let operations: [LinkOperation]

    /// The mark of the `operations` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operations: [LinkOperation], rev: Rev, atPos: Pos) {
        self.operations = operations
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operations
        case rev
        case atPos = "at_pos"
    }
}

/// One piece of work, with its result once it has ended.
public struct OperationGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let operation: OperationId

    /// Makes the record from its fields.
    public init(operation: OperationId) {
        self.operation = operation
    }

    private enum CodingKeys: String, CodingKey {
        case operation
    }
}

/// One piece of work, with its result once it has ended.
public struct OperationGetReturns: Codable, Sendable, Equatable {
    /// The operation.
    public let operation: LinkOperation

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Stop a piece of work. What it has saved so far stays.
public struct OperationCancelParams: Codable, Sendable, Equatable {
    /// Which.
    public let operation: OperationId

    /// Makes the record from its fields.
    public init(operation: OperationId) {
        self.operation = operation
    }

    private enum CodingKeys: String, CodingKey {
        case operation
    }
}

/// Stop a piece of work. What it has saved so far stays.
public struct OperationCancelReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Find what the owner can link, as they type its name. With no words, what changed last.
public struct LinkFindParams: Codable, Sendable, Equatable {
    /// What they typed. Each word must start a word of the name. A link finds the one thing it
    /// names.
    public let words: String

    /// The session the message goes to, which is left out itself. Left out for a new one.
    public let session: SessionId?

    /// How many. Left out: 8.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(words: String, session: SessionId? = nil, limit: Int? = nil) {
        self.words = words
        self.session = session
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case words
        case session
        case limit
    }
}

/// Find what the owner can link, as they type its name. With no words, what changed last.
public struct LinkFindReturns: Codable, Sendable, Equatable {
    /// The newest first.
    public let choices: [LinkChoice]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(choices: [LinkChoice], atPos: Pos) {
        self.choices = choices
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case choices
        case atPos = "at_pos"
    }
}

/// What a session uses, and the sessions it is used in.
public struct LinkListParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// What a session uses, and the sessions it is used in.
public struct LinkListReturns: Codable, Sendable, Equatable {
    /// What its messages link, each thing once, the newest first. Messages of an earlier version
    /// are left out.
    public let uses: [LinkInUse]

    /// The sessions whose messages link it, each once, the newest first.
    public let usedIn: [LinkInUse]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(uses: [LinkInUse], usedIn: [LinkInUse], atPos: Pos) {
        self.uses = uses
        self.usedIn = usedIn
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case uses
        case usedIn = "used_in"
        case atPos = "at_pos"
    }
}

/// What an artifact was made in, where a page's rows are, the job that keeps it up to date, and
/// what uses it. A deleted thing is left out and not counted. A page's sheet is left out too when
/// it is kept on this Mac and the page is not, since the page then has no rows of it. `no_such`
/// when no artifact has the id.
public struct ArtifactLinksParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// What an artifact was made in, where a page's rows are, the job that keeps it up to date, and
/// what uses it. A deleted thing is left out and not counted. A page's sheet is left out too when
/// it is kept on this Mac and the page is not, since the page then has no rows of it. `no_such`
/// when no artifact has the id.
public struct ArtifactLinksReturns: Codable, Sendable, Equatable {
    /// Those it was made in first, then where its rows are, then the job that keeps it, then what
    /// uses it, the newest first.
    public let links: [ArtifactLink]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(links: [ArtifactLink], atPos: Pos) {
        self.links = links
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case links
        case atPos = "at_pos"
    }
}

/// The facts, held ones first.
public struct MemoryListParams: Codable, Sendable, Equatable {
    /// Only these. Left out: active and held.
    public let statuses: [MemoryStatus]?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(statuses: [MemoryStatus]? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.statuses = statuses
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case statuses
        case cursor
        case limit
    }
}

/// The facts, held ones first.
public struct MemoryListReturns: Codable, Sendable, Equatable {
    /// The page.
    public let facts: [Fact]

    /// Facts not confirmed for 90 days, offered for another look.
    public let lookAgain: [MemoryId]

    /// The facts in use that runs looked up last, the newest first, five at most. Every page gives
    /// the same.
    public let lookedUp: [FactLookUp]

    /// A line for each file in the memory folder that could not be read.
    public let unreadable: [String]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The mark of the `memory` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(facts: [Fact], lookAgain: [MemoryId], lookedUp: [FactLookUp], unreadable: [String], next: Cursor? = nil, rev: Rev, atPos: Pos) {
        self.facts = facts
        self.lookAgain = lookAgain
        self.lookedUp = lookedUp
        self.unreadable = unreadable
        self.next = next
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case facts
        case lookAgain = "look_again"
        case lookedUp = "looked_up"
        case unreadable
        case next
        case rev
        case atPos = "at_pos"
    }
}

/// One fact, where it came from, and the runs that had it.
public struct MemoryGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let memory: MemoryId

    /// Makes the record from its fields.
    public init(memory: MemoryId) {
        self.memory = memory
    }

    private enum CodingKeys: String, CodingKey {
        case memory
    }
}

/// One fact, where it came from, and the runs that had it.
public struct MemoryGetReturns: Codable, Sendable, Equatable {
    /// The fact.
    public let fact: Fact

    /// The owner's message that holds the words the fact came from, in the chat it came from. Null
    /// when no message holds them, and for a fact the owner typed as one.
    public let saidIn: ItemId?

    /// Whether the chat it came from is there no more.
    public let chatDeleted: Bool

    /// For a fact that came after outside text, the outside text it came from.
    public let source: MarkedText?

    /// Runs that were given it at their start or looked it up, newest first.
    public let usedIn: [FactUse]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(fact: Fact, saidIn: ItemId? = nil, chatDeleted: Bool, source: MarkedText? = nil, usedIn: [FactUse], atPos: Pos) {
        self.fact = fact
        self.saidIn = saidIn
        self.chatDeleted = chatDeleted
        self.source = source
        self.usedIn = usedIn
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case saidIn = "said_in"
        case chatDeleted = "chat_deleted"
        case source
        case usedIn = "used_in"
        case atPos = "at_pos"
    }
}

/// Add a fact in the owner's own words, or change the words of one. It is used at once.
public struct MemoryAddParams: Codable, Sendable, Equatable {
    /// The fact.
    public let text: String

    /// What it is about.
    public let memoryType: MemoryType

    /// The fact these are the new words of. It goes out of use in the same act.
    public let replaces: MemoryId?

    /// Makes the record from its fields.
    public init(text: String, memoryType: MemoryType, replaces: MemoryId? = nil) {
        self.text = text
        self.memoryType = memoryType
        self.replaces = replaces
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case memoryType = "memory_type"
        case replaces
    }
}

/// Add a fact in the owner's own words, or change the words of one. It is used at once.
public struct MemoryAddReturns: Codable, Sendable, Equatable {
    /// The new fact, or the one in use that says it already.
    public let fact: Fact

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(fact: Fact, atPos: Pos) {
        self.fact = fact
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case atPos = "at_pos"
    }
}

/// Keep or discard a held fact. One that is kept stays marked as having come after outside text.
public struct MemoryDecideParams: Codable, Sendable, Equatable {
    /// Which.
    public let memory: MemoryId

    /// True keeps it, false discards it.
    public let keep: Bool

    /// The fact as the owner saw it.
    public let factRev: Rev

    /// Makes the record from its fields.
    public init(memory: MemoryId, keep: Bool, factRev: Rev) {
        self.memory = memory
        self.keep = keep
        self.factRev = factRev
    }

    private enum CodingKeys: String, CodingKey {
        case memory
        case keep
        case factRev = "fact_rev"
    }
}

/// Keep or discard a held fact. One that is kept stays marked as having come after outside text.
public struct MemoryDecideReturns: Codable, Sendable, Equatable {
    /// The fact as it now is.
    public let fact: Fact

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(fact: Fact, atPos: Pos) {
        self.fact = fact
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case atPos = "at_pos"
    }
}

/// Say a fact is still true. It sets when the fact was last confirmed.
public struct MemoryConfirmParams: Codable, Sendable, Equatable {
    /// Which.
    public let memory: MemoryId

    /// Makes the record from its fields.
    public init(memory: MemoryId) {
        self.memory = memory
    }

    private enum CodingKeys: String, CodingKey {
        case memory
    }
}

/// Say a fact is still true. It sets when the fact was last confirmed.
public struct MemoryConfirmReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Let every chat use a fact that is kept on this Mac, whatever its model. A shared fact it
/// corrects goes out of use in the same act.
public struct MemoryUseInEveryChatParams: Codable, Sendable, Equatable {
    /// The fact.
    public let memory: MemoryId

    /// The mark of the fact as shown.
    public let factRev: Rev

    /// Makes the record from its fields.
    public init(memory: MemoryId, factRev: Rev) {
        self.memory = memory
        self.factRev = factRev
    }

    private enum CodingKeys: String, CodingKey {
        case memory
        case factRev = "fact_rev"
    }
}

/// Let every chat use a fact that is kept on this Mac, whatever its model. A shared fact it
/// corrects goes out of use in the same act.
public struct MemoryUseInEveryChatReturns: Codable, Sendable, Equatable {
    /// The fact as it now is.
    public let fact: Fact

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(fact: Fact, atPos: Pos) {
        self.fact = fact
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case atPos = "at_pos"
    }
}

/// Forget a fact, or every fact that came from one session. It is no longer used. It is kept for 30
/// days, and `deleted.bring_back` puts it back in use. Then its words go, and its row stays, so the
/// record of what shaped past replies stays true.
public struct MemoryForgetParams: Codable, Sendable, Equatable {
    /// The fact.
    public let memory: MemoryId?

    /// Or: every fact from this session.
    public let session: SessionId?

    /// Makes the record from its fields.
    public init(memory: MemoryId? = nil, session: SessionId? = nil) {
        self.memory = memory
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case memory
        case session
    }
}

/// Forget a fact, or every fact that came from one session. It is no longer used. It is kept for 30
/// days, and `deleted.bring_back` puts it back in use. Then its words go, and its row stays, so the
/// record of what shaped past replies stays true.
public struct MemoryForgetReturns: Codable, Sendable, Equatable {
    /// The facts forgotten.
    public let forgotten: [MemoryId]

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(forgotten: [MemoryId], atPos: Pos) {
        self.forgotten = forgotten
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case forgotten
        case atPos = "at_pos"
    }
}

/// Undo a forget: the fact is again as it was before, in use or held. One forgotten so long ago
/// that nothing says how it was comes back held.
public struct MemoryBringBackParams: Codable, Sendable, Equatable {
    /// The fact.
    public let memory: MemoryId

    /// Makes the record from its fields.
    public init(memory: MemoryId) {
        self.memory = memory
    }

    private enum CodingKeys: String, CodingKey {
        case memory
    }
}

/// Undo a forget: the fact is again as it was before, in use or held. One forgotten so long ago
/// that nothing says how it was comes back held.
public struct MemoryBringBackReturns: Codable, Sendable, Equatable {
    /// The fact as it now is, or the one in use that says the same.
    public let fact: Fact

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(fact: Fact, atPos: Pos) {
        self.fact = fact
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case fact
        case atPos = "at_pos"
    }
}

/// Run the memory test. It works in a throwaway store, grades in code, and uses a model, so it
/// counts towards the day's limits.
public struct MemoryTestParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Run the memory test. It works in a throwaway store, grades in code, and uses a model, so it
/// counts towards the day's limits.
public struct MemoryTestReturns: Codable, Sendable, Equatable {
    /// The test.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The last memory test's result.
public struct MemoryTestLastParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The last memory test's result.
public struct MemoryTestLastReturns: Codable, Sendable, Equatable {
    /// Null when none has run.
    public let last: MemoryTestResult?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(last: MemoryTestResult? = nil, atPos: Pos) {
        self.last = last
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case last
        case atPos = "at_pos"
    }
}

/// The models, whether each answers now, and which work uses which.
public struct ModelListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The models, whether each answers now, and which work uses which.
public struct ModelListReturns: Codable, Sendable, Equatable {
    /// The models.
    public let models: [Model]

    /// Which of the three choices the routes amount to. Null when the routes were written by hand
    /// into something else.
    public let choice: RouteChoice?

    /// Each route by its name, as the list of models it tries in order.
    public let routes: [String: [String]]

    /// The name of the model that chats and jobs start on. Null while no config is in use.
    public let main: String?

    /// The name of the model that takes over when the main one cannot finish, if any.
    public let backup: String?

    /// The name of the model that answers what is kept on this Mac, if any.
    public let `private`: String?

    /// The name of the model that work starts on now: the first that can answer, in the order the
    /// runs try them. While `main` is on this Mac, only models on this Mac are tried, since what
    /// starts here never moves to a paid one by itself. Null when none can. It leaves out a chat or
    /// a job with a model of its own.
    public let answersNow: String?

    /// The name of the model on this Mac that what is kept here starts on now, and all work while
    /// "Keep all work on this Mac" is on. Null when none can answer.
    public let privateNow: String?

    /// Runs that moved up to the paid model in the last 7 days.
    public let movedUp: Int

    /// The mark of the `models` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(models: [Model], choice: RouteChoice? = nil, routes: [String: [String]], main: String? = nil, backup: String? = nil, `private`: String? = nil, answersNow: String? = nil, privateNow: String? = nil, movedUp: Int, rev: Rev, atPos: Pos) {
        self.models = models
        self.choice = choice
        self.routes = routes
        self.main = main
        self.backup = backup
        self.`private` = `private`
        self.answersNow = answersNow
        self.privateNow = privateNow
        self.movedUp = movedUp
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case models
        case choice
        case routes
        case main
        case backup
        case `private`
        case answersNow = "answers_now"
        case privateNow = "private_now"
        case movedUp = "moved_up"
        case rev
        case atPos = "at_pos"
    }
}

/// Choose which model does the work. It is a change to the config in use.
public struct ModelChooseParams: Codable, Sendable, Equatable {
    /// The choice.
    public let choice: RouteChoice

    /// The `models` mark the owner saw.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(choice: RouteChoice, rev: Rev) {
        self.choice = choice
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case choice
        case rev
    }
}

/// Choose which model does the work. It is a change to the config in use.
public struct ModelChooseReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Set the main model or the backup. It is a change to the config in use. A new main model that was
/// the backup leaves no backup.
public struct ModelAssignParams: Codable, Sendable, Equatable {
    /// The use to set.
    public let use: ModelUse

    /// The model's name in the settings. Null only for `backup`, which then has none. The backup
    /// may not be the main model: that is refused with `bad_request`.
    public let model: String?

    /// The `models` mark the owner saw.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(use: ModelUse, model: String? = nil, rev: Rev) {
        self.use = use
        self.model = model
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case use
        case model
        case rev
    }
}

/// Set the main model or the backup. It is a change to the config in use. A new main model that was
/// the backup leaves no backup.
public struct ModelAssignReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The models that other apps on this Mac offer now. The apps are asked at each read. Nothing is
/// loaded or started, and nothing leaves this Mac.
public struct ModelOnAppsParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The models that other apps on this Mac offer now. The apps are asked at each read. Nothing is
/// loaded or started, and nothing leaves this Mac.
public struct ModelOnAppsReturns: Codable, Sendable, Equatable {
    /// The apps found, in a fixed order.
    public let apps: [AppOnThisMac]

    /// The mark of the `models` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(apps: [AppOnThisMac], rev: Rev, atPos: Pos) {
        self.apps = apps
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case apps
        case rev
        case atPos = "at_pos"
    }
}

/// Set the main model or the backup to a model of an app on this Mac. The model is written into the
/// settings first, if they do not name it. It is a change to the config in use.
public struct ModelAssignFromAppParams: Codable, Sendable, Equatable {
    /// The use to set. Null only writes the model into the settings, for `session.set_model`.
    public let use: ModelUse?

    /// The app.
    public let app: ModelApp

    /// What the app calls the model, or the path of its file.
    public let name: String

    /// The `models` mark the owner saw.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(use: ModelUse? = nil, app: ModelApp, name: String, rev: Rev) {
        self.use = use
        self.app = app
        self.name = name
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case use
        case app
        case name
        case rev
    }
}

/// Set the main model or the backup to a model of an app on this Mac. The model is written into the
/// settings first, if they do not name it. It is a change to the config in use.
public struct ModelAssignFromAppReturns: Codable, Sendable, Equatable {
    /// The model's name in the settings.
    public let model: String

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(model: String, atPos: Pos) {
        self.model = model
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case atPos = "at_pos"
    }
}

/// The providers of models that an API key can be added for, and the models of each one that has a
/// key. The owner's ChatGPT plan, `chatgpt`, comes after them, and is signed in to with no key. The
/// accounts the owner added at other providers come last. Only the plan and an account added by its
/// address are asked for their models.
public struct ModelProvidersParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The providers of models that an API key can be added for, and the models of each one that has a
/// key. The owner's ChatGPT plan, `chatgpt`, comes after them, and is signed in to with no key. The
/// accounts the owner added at other providers come last. Only the plan and an account added by its
/// address are asked for their models.
public struct ModelProvidersReturns: Codable, Sendable, Equatable {
    /// The providers, in a fixed order.
    public let providers: [ModelProvider]

    /// The mark of the `models` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(providers: [ModelProvider], rev: Rev, atPos: Pos) {
        self.providers = providers
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case providers
        case rev
        case atPos = "at_pos"
    }
}

/// The other providers the owner can add an account at, by name. The list comes with the service,
/// and nothing is asked of a provider.
public struct ModelOtherProvidersParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The other providers the owner can add an account at, by name. The list comes with the service,
/// and nothing is asked of a provider.
public struct ModelOtherProvidersReturns: Codable, Sendable, Equatable {
    /// The providers, by the name to show.
    public let providers: [OtherProvider]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(providers: [OtherProvider], atPos: Pos) {
        self.providers = providers
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case providers
        case atPos = "at_pos"
    }
}

/// Set the main model or the backup to a model of a provider. The model is written into the
/// settings first, if they do not name it. It is a change to the config in use. A model of an
/// account added by its address is given one small job first, which its account may bill.
public struct ModelAssignFromProviderParams: Codable, Sendable, Equatable {
    /// The use to set. Null only writes the model into the settings, for `session.set_model`.
    public let use: ModelUse?

    /// The provider's name.
    public let provider: String

    /// What the provider calls the model.
    public let name: String

    /// The `models` mark the owner saw.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(use: ModelUse? = nil, provider: String, name: String, rev: Rev) {
        self.use = use
        self.provider = provider
        self.name = name
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case use
        case provider
        case name
        case rev
    }
}

/// Set the main model or the backup to a model of a provider. The model is written into the
/// settings first, if they do not name it. It is a change to the config in use. A model of an
/// account added by its address is given one small job first, which its account may bill.
public struct ModelAssignFromProviderReturns: Codable, Sendable, Equatable {
    /// The model's name in the settings.
    public let model: String

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(model: String, atPos: Pos) {
        self.model = model
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case atPos = "at_pos"
    }
}

/// The model to suggest for this Mac, by its memory. Nothing leaves this Mac.
public struct ModelSuggestParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The model to suggest for this Mac, by its memory. Nothing leaves this Mac.
public struct ModelSuggestReturns: Codable, Sendable, Equatable {
    /// This Mac's memory.
    public let memoryBytes: Int

    /// The least memory that any model to suggest runs well in.
    public let leastMemoryBytes: Int

    /// The model. Null when this Mac has less memory than that, and from a service that downloads
    /// no models.
    public let suggested: SuggestedModel?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(memoryBytes: Int, leastMemoryBytes: Int, suggested: SuggestedModel? = nil, atPos: Pos) {
        self.memoryBytes = memoryBytes
        self.leastMemoryBytes = leastMemoryBytes
        self.suggested = suggested
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case memoryBytes = "memory_bytes"
        case leastMemoryBytes = "least_memory_bytes"
        case suggested
        case atPos = "at_pos"
    }
}

/// Look for models to download on Hugging Face. The words are sent there. Nothing is downloaded.
public struct ModelSearchParams: Codable, Sendable, Equatable {
    /// What to look for, or a link to a model or to someone's models there. Empty gives a short
    /// list of popular models that fit this Mac.
    public let words: String

    /// Makes the record from its fields.
    public init(words: String) {
        self.words = words
    }

    private enum CodingKeys: String, CodingKey {
        case words
    }
}

/// Look for models to download on Hugging Face. The words are sent there. Nothing is downloaded.
public struct ModelSearchReturns: Codable, Sendable, Equatable {
    /// The models found, best match first.
    public let offers: [ModelOffer]

    /// Why there are none, when the words were a link.
    public let whyNone: LinkProblem?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(offers: [ModelOffer], whyNone: LinkProblem? = nil, atPos: Pos) {
        self.offers = offers
        self.whyNone = whyNone
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case offers
        case whyNone = "why_none"
        case atPos = "at_pos"
    }
}

/// The models on their way to this Mac. One that has arrived is a model of `model.on_apps`, under
/// the app `lamplighter`.
public struct ModelDownloadsParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The models on their way to this Mac. One that has arrived is a model of `model.on_apps`, under
/// the app `lamplighter`.
public struct ModelDownloadsReturns: Codable, Sendable, Equatable {
    /// In the order they were asked for.
    public let downloads: [ModelDownload]

    /// The mark of the `downloads` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(downloads: [ModelDownload], rev: Rev, atPos: Pos) {
        self.downloads = downloads
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case downloads
        case rev
        case atPos = "at_pos"
    }
}

/// Download a model. It goes on by itself after a lost network and after a restart. One that is on
/// its way, or here, is left as it is.
public struct ModelDownloadParams: Codable, Sendable, Equatable {
    /// Its repository, as the offer gives it.
    public let repo: String

    /// The path of its first file there.
    public let file: String

    /// Makes the record from its fields.
    public init(repo: String, file: String) {
        self.repo = repo
        self.file = file
    }

    private enum CodingKeys: String, CodingKey {
        case repo
        case file
    }
}

/// Download a model. It goes on by itself after a lost network and after a restart. One that is on
/// its way, or here, is left as it is.
public struct ModelDownloadReturns: Codable, Sendable, Equatable {
    /// The path its file has once it is here.
    public let name: String

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(name: String, atPos: Pos) {
        self.name = name
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case atPos = "at_pos"
    }
}

/// Stop a download and remove what is here of it.
public struct ModelCancelDownloadParams: Codable, Sendable, Equatable {
    /// The path of its file.
    public let name: String

    /// Makes the record from its fields.
    public init(name: String) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Stop a download and remove what is here of it.
public struct ModelCancelDownloadReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Delete a downloaded model from this Mac. The main model and the backup are refused with
/// `bad_request`, and so is a file that another app keeps.
public struct ModelDeleteFileParams: Codable, Sendable, Equatable {
    /// The path of its file.
    public let name: String

    /// Makes the record from its fields.
    public init(name: String) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Delete a downloaded model from this Mac. The main model and the backup are refused with
/// `bad_request`, and so is a file that another app keeps.
public struct ModelDeleteFileReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Give a model on this Mac the name the app shows for it. Its own name stays where it tells which
/// model answered: in a run's details, in the traces, and in what the model is told of itself. A
/// paid model is refused with `bad_request`.
public struct ModelRenameParams: Codable, Sendable, Equatable {
    /// The model's name in the settings.
    public let model: String

    /// The name to show, of up to 60 characters. Null shows its own name again.
    public let shownAs: String?

    /// Makes the record from its fields.
    public init(model: String, shownAs: String? = nil) {
        self.model = model
        self.shownAs = shownAs
    }

    private enum CodingKeys: String, CodingKey {
        case model
        case shownAs = "shown_as"
    }
}

/// Give a model on this Mac the name the app shows for it. Its own name stays where it tells which
/// model answered: in a run's details, in the traces, and in what the model is told of itself. A
/// paid model is refused with `bad_request`.
public struct ModelRenameReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Compare another model on this Mac with the one in use. It takes a long while and uses the Mac's
/// memory.
public struct ModelCompareParams: Codable, Sendable, Equatable {
    /// The model to try.
    public let model: String

    /// Makes the record from its fields.
    public init(model: String) {
        self.model = model
    }

    private enum CodingKeys: String, CodingKey {
        case model
    }
}

/// Compare another model on this Mac with the one in use. It takes a long while and uses the Mac's
/// memory.
public struct ModelCompareReturns: Codable, Sendable, Equatable {
    /// The comparison.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// The comparisons run so far.
public struct ModelComparedParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The comparisons run so far.
public struct ModelComparedReturns: Codable, Sendable, Equatable {
    /// Newest first.
    public let comparisons: [ModelComparison]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(comparisons: [ModelComparison], atPos: Pos) {
        self.comparisons = comparisons
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case comparisons
        case atPos = "at_pos"
    }
}

/// The tests of the models on this Mac. A model with no test yet is not in it.
public struct ModelTestsParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The tests of the models on this Mac. A model with no test yet is not in it.
public struct ModelTestsReturns: Codable, Sendable, Equatable {
    /// In no order.
    public let tests: [LocalModelTest]

    /// The mark of the `model_tests` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(tests: [LocalModelTest], rev: Rev, atPos: Pos) {
        self.tests = tests
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case tests
        case rev
        case atPos = "at_pos"
    }
}

/// Test a model on this Mac: it is asked questions that need a search, which finds pages made up
/// for the test, so nothing leaves this Mac. One is tested by itself after its download, and when
/// it is first chosen. A test under way is left as it is. The test gives way to chats and jobs, and
/// goes on after a restart from its first question.
public struct ModelTestParams: Codable, Sendable, Equatable {
    /// The app that has the model.
    public let app: ModelApp

    /// What the app calls the model, or the path of its file. For one that this repo's scripts
    /// serve, its name in the settings, with the app `lamplighter`.
    public let name: String

    /// Makes the record from its fields.
    public init(app: ModelApp, name: String) {
        self.app = app
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case app
        case name
    }
}

/// Test a model on this Mac: it is asked questions that need a search, which finds pages made up
/// for the test, so nothing leaves this Mac. One is tested by itself after its download, and when
/// it is first chosen. A test under way is left as it is. The test gives way to chats and jobs, and
/// goes on after a restart from its first question.
public struct ModelTestReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Stop the test of a model. What an earlier test showed is kept.
public struct ModelStopTestParams: Codable, Sendable, Equatable {
    /// The app that has the model.
    public let app: ModelApp

    /// What the app calls the model, or the path of its file. For one that this repo's scripts
    /// serve, its name in the settings, with the app `lamplighter`.
    public let name: String

    /// Makes the record from its fields.
    public init(app: ModelApp, name: String) {
        self.app = app
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case app
        case name
    }
}

/// Stop the test of a model. What an earlier test showed is kept.
public struct ModelStopTestReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The pages the service waits for now, the longest wait first. A page nobody lays out leaves the
/// list by itself after some seconds.
public struct PageLayoutWantedParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The pages the service waits for now, the longest wait first. A page nobody lays out leaves the
/// list by itself after some seconds.
public struct PageLayoutWantedReturns: Codable, Sendable, Equatable {
    /// The pages.
    public let wanted: [PageLayoutWanted]

    /// The mark of the `page_layouts` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(wanted: [PageLayoutWanted], rev: Rev, atPos: Pos) {
        self.wanted = wanted
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case wanted
        case rev
        case atPos = "at_pos"
    }
}

/// Tell the service where everything on a page stands. The first answer counts. One for a page
/// nobody waits for any more changes nothing.
public struct PageLayoutAnswerParams: Codable, Sendable, Equatable {
    /// Which.
    public let layout: PageLayoutId

    /// What was measured, as JSON in the form of the artifact's type. Null when the page could not
    /// be laid out, or the artifact has another version by now.
    public let found: String?

    /// Makes the record from its fields.
    public init(layout: PageLayoutId, found: String? = nil) {
        self.layout = layout
        self.found = found
    }

    private enum CodingKeys: String, CodingKey {
        case layout
        case found
    }
}

/// Tell the service where everything on a page stands. The first answer counts. One for a page
/// nobody waits for any more changes nothing.
public struct PageLayoutAnswerReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The rows a page may show: every table of the one sheet it names, with every formula worked out.
/// It comes in pieces as `artifact.get` does. `no_such` when the artifact is no page, names no
/// sheet, or names one that is gone or that a page may not show.
public struct PageRowsParams: Codable, Sendable, Equatable {
    /// Which page.
    public let page: ArtifactId

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// The version of the sheet, for the pieces after the first. Left out, the newest.
    public let version: Int?

    /// Where to start in the text of the tables, in Unicode code points. Left out, at its start.
    public let offset: Int?

    /// The version of the page that is shown, which may name another sheet than the newest does.
    /// Left out, the newest.
    public let pageVersion: Int?

    /// Makes the record from its fields.
    public init(page: ArtifactId, tab: PartId? = nil, version: Int? = nil, offset: Int? = nil, pageVersion: Int? = nil) {
        self.page = page
        self.tab = tab
        self.version = version
        self.offset = offset
        self.pageVersion = pageVersion
    }

    private enum CodingKeys: String, CodingKey {
        case page
        case tab
        case version
        case offset
        case pageVersion = "page_version"
    }
}

/// The rows a page may show: every table of the one sheet it names, with every formula worked out.
/// It comes in pieces as `artifact.get` does. `no_such` when the artifact is no page, names no
/// sheet, or names one that is gone or that a page may not show.
public struct PageRowsReturns: Codable, Sendable, Equatable {
    /// The sheet the rows are in.
    public let sheet: ArtifactId

    /// The sheet's version they are from.
    public let version: Int

    /// A piece of the tables as JSON text. Whole, it is an object with a list of rows for each
    /// table, by the table's name. A row is an object with its `id`, and a value for each column by
    /// the column's name: a number, a text, a day as 2026-01-31, true or false, or null when it is
    /// empty.
    public let tables: String

    /// Where the next piece starts. Null at the end.
    public let nextOffset: Int?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(sheet: ArtifactId, version: Int, tables: String, nextOffset: Int? = nil, atPos: Pos) {
        self.sheet = sheet
        self.version = version
        self.tables = tables
        self.nextOffset = nextOffset
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case sheet
        case version
        case tables
        case nextOffset = "next_offset"
        case atPos = "at_pos"
    }
}

/// Save a row the owner changed on a page, in the sheet the page names. It changes rows alone,
/// never a column or a formula.
public struct PageSaveParams: Codable, Sendable, Equatable {
    /// Which page.
    public let page: ArtifactId

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// The version of the sheet whose rows the page has.
    public let version: Int

    /// What to do.
    public let kind: PageSaveKind

    /// The table's name.
    public let table: String

    /// The row's id, to write or remove it.
    public let row: String?

    /// The cells to write or add, as a JSON object by the columns' names.
    public let cells: String?

    /// Makes the record from its fields.
    public init(page: ArtifactId, tab: PartId? = nil, version: Int, kind: PageSaveKind, table: String, row: String? = nil, cells: String? = nil) {
        self.page = page
        self.tab = tab
        self.version = version
        self.kind = kind
        self.table = table
        self.row = row
        self.cells = cells
    }

    private enum CodingKeys: String, CodingKey {
        case page
        case tab
        case version
        case kind
        case table
        case row
        case cells
    }
}

/// Save a row the owner changed on a page, in the sheet the page names. It changes rows alone,
/// never a column or a formula.
public struct PageSaveReturns: Codable, Sendable, Equatable {
    /// The sheet's version that holds it. The one sent, when it changes nothing.
    public let version: Int

    /// The row's id.
    public let row: String

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, row: String, atPos: Pos) {
        self.version = version
        self.row = row
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case row
        case atPos = "at_pos"
    }
}

/// Tell the service that a page broke while it was open, for the chat that mends it. It is kept
/// only while the service runs. What the error said is left out, since it can hold words of a row.
public struct PageBrokeParams: Codable, Sendable, Equatable {
    /// Which page.
    public let page: ArtifactId

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// The version that was open.
    public let version: Int

    /// How it broke.
    public let kind: PageBreakKind

    /// The line of the page's text it comes from, from 1 on. Null when nobody knows.
    public let line: Int?

    /// The name of the browser's error, such as `TypeError`. Any other name is kept as `Error`.
    public let error: String

    /// Makes the record from its fields.
    public init(page: ArtifactId, tab: PartId? = nil, version: Int, kind: PageBreakKind, line: Int? = nil, error: String) {
        self.page = page
        self.tab = tab
        self.version = version
        self.kind = kind
        self.line = line
        self.error = error
    }

    private enum CodingKeys: String, CodingKey {
        case page
        case tab
        case version
        case kind
        case line
        case error
    }
}

/// Tell the service that a page broke while it was open, for the chat that mends it. It is kept
/// only while the service runs. What the error said is left out, since it can hold words of a row.
public struct PageBrokeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The rows a page says a number on it is made from, as their sheet shows them now. A row that
/// isn't in the table is left out. `no_such` as for `page.rows`, and when the sheet has no such
/// table.
public struct PageBehindParams: Codable, Sendable, Equatable {
    /// Which page.
    public let page: ArtifactId

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// The table's name.
    public let table: String

    /// The rows' ids.
    public let rows: [String]

    /// Makes the record from its fields.
    public init(page: ArtifactId, tab: PartId? = nil, table: String, rows: [String]) {
        self.page = page
        self.tab = tab
        self.table = table
        self.rows = rows
    }

    private enum CodingKeys: String, CodingKey {
        case page
        case tab
        case table
        case rows
    }
}

/// The rows a page says a number on it is made from, as their sheet shows them now. A row that
/// isn't in the table is left out. `no_such` as for `page.rows`, and when the sheet has no such
/// table.
public struct PageBehindReturns: Codable, Sendable, Equatable {
    /// The sheet they are in.
    public let sheet: ArtifactId

    /// The sheet's title.
    public let title: String

    /// The names of the table's columns.
    public let columns: [String]

    /// The first of them in the table's order, 50 at most, with a cell for each column.
    public let rows: [RowBehind]

    /// How many of them are in the table.
    public let count: Int

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(sheet: ArtifactId, title: String, columns: [String], rows: [RowBehind], count: Int, atPos: Pos) {
        self.sheet = sheet
        self.title = title
        self.columns = columns
        self.rows = rows
        self.count = count
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case sheet
        case title
        case columns
        case rows
        case count
        case atPos = "at_pos"
    }
}

/// Pause all work but the chats: jobs, checks and coding work stop before their next step and start
/// nothing new. A request to a hosted model, a command or a message already sent is let finish.
/// Chats, a stop, an undo and an answer still work. It is saved, so it survives a restart, and
/// lasts until `work.resume`.
public struct WorkPauseParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Pause all work but the chats: jobs, checks and coding work stop before their next step and start
/// nothing new. A request to a hosted model, a command or a message already sent is let finish.
/// Chats, a stop, an undo and an answer still work. It is saved, so it survives a restart, and
/// lasts until `work.resume`.
public struct WorkPauseReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Let the paused work go on, each run from where it stopped. It allows nothing the owner had not
/// allowed before.
public struct WorkResumeParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Let the paused work go on, each run from where it stopped. It allows nothing the owner had not
/// allowed before.
public struct WorkResumeReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The phone's pairing.
public struct PhoneGetParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The phone's pairing.
public struct PhoneGetReturns: Codable, Sendable, Equatable {
    /// The pairing.
    public let phone: Phone

    /// The mark of the `phone` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(phone: Phone, rev: Rev, atPos: Pos) {
        self.phone = phone
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case phone
        case rev
        case atPos = "at_pos"
    }
}

/// Open a pairing. The owner then sends the code to the bot from their phone, and the pairing
/// closes itself. The `phone` collection changes when it does.
public struct PhonePairParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Open a pairing. The owner then sends the code to the bot from their phone, and the pairing
/// closes itself. The `phone` collection changes when it does.
public struct PhonePairReturns: Codable, Sendable, Equatable {
    /// The pairing, with its code.
    public let phone: Phone

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(phone: Phone, atPos: Pos) {
        self.phone = phone
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case phone
        case atPos = "at_pos"
    }
}

/// Unpair the phone. Sessions whose replies went to it move to the Mac.
public struct PhoneUnpairParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Unpair the phone. Sessions whose replies went to it move to the Mac.
public struct PhoneUnpairReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// What left this Mac in a period, one by one and summed by where it went.
public struct PrivacyLeftParams: Codable, Sendable, Equatable {
    /// From this moment.
    public let from: Time

    /// Up to this moment.
    public let to: Time

    /// Only these.
    public let kinds: [OutwardKind]?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(from: Time, to: Time, kinds: [OutwardKind]? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.from = from
        self.to = to
        self.kinds = kinds
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case from
        case to
        case kinds
        case cursor
        case limit
    }
}

/// What left this Mac in a period, one by one and summed by where it went.
public struct PrivacyLeftReturns: Codable, Sendable, Equatable {
    /// The page, newest first.
    public let entries: [OutwardEntry]

    /// How many in the whole period, by how it left, where it went and whether it changes something
    /// there. The most first.
    public let sums: [OutwardSum]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(entries: [OutwardEntry], sums: [OutwardSum], next: Cursor? = nil, atPos: Pos) {
        self.entries = entries
        self.sums = sums
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case entries
        case sums
        case next
        case atPos = "at_pos"
    }
}

/// Whether all work is kept on this Mac, since when, and what is held now.
public struct PrivacyKeepHereParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Whether all work is kept on this Mac, since when, and what is held now.
public struct PrivacyKeepHereReturns: Codable, Sendable, Equatable {
    /// Whether it is on.
    public let on: Bool

    /// Since when.
    public let since: Time?

    /// What waits.
    public let held: [HeldWork]

    /// A mark of exactly this list. Switching off passes it back.
    public let heldHash: Hash

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(on: Bool, since: Time? = nil, held: [HeldWork], heldHash: Hash, atPos: Pos) {
        self.on = on
        self.since = since
        self.held = held
        self.heldHash = heldHash
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case on
        case since
        case held
        case heldHash = "held_hash"
        case atPos = "at_pos"
    }
}

/// Keep all work on this Mac, or stop doing so. While it is on nothing goes to a paid model, no web
/// page is read, no account tool is used and nothing is pushed. Messages to the phone and the
/// heartbeat still go out. It is saved, so it survives a restart.
public struct PrivacySetKeepHereParams: Codable, Sendable, Equatable {
    /// On or off.
    public let on: Bool

    /// When switching off: the held work as the owner saw it, from `privacy.keep_here`.
    public let heldHash: Hash?

    /// Makes the record from its fields.
    public init(on: Bool, heldHash: Hash? = nil) {
        self.on = on
        self.heldHash = heldHash
    }

    private enum CodingKeys: String, CodingKey {
        case on
        case heldHash = "held_hash"
    }
}

/// Keep all work on this Mac, or stop doing so. While it is on nothing goes to a paid model, no web
/// page is read, no account tool is used and nothing is pushed. Messages to the phone and the
/// heartbeat still go out. It is saved, so it survives a restart.
public struct PrivacySetKeepHereReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The walls and the nets, and the threat model's own list of what they do not stop.
public struct ProtectionListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The walls and the nets, and the threat model's own list of what they do not stop.
public struct ProtectionListReturns: Codable, Sendable, Equatable {
    /// Walls first.
    public let protections: [Protection]

    /// The threat model's list "What this does not stop", entry by entry.
    public let notStopped: [MarkedText]

    /// Whether the stronger confirmation is a signature, which another program cannot give.
    public let signedConfirmation: Bool

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(protections: [Protection], notStopped: [MarkedText], signedConfirmation: Bool, atPos: Pos) {
        self.protections = protections
        self.notStopped = notStopped
        self.signedConfirmation = signedConfirmation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case protections
        case notStopped = "not_stopped"
        case signedConfirmation = "signed_confirmation"
        case atPos = "at_pos"
    }
}

/// Run a safety drill on the trial copy: planted attempts to get past each wall, to watch. Nothing
/// of the real store is touched.
public struct ProtectionDrillParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Run a safety drill on the trial copy: planted attempts to get past each wall, to watch. Nothing
/// of the real store is touched.
public struct ProtectionDrillReturns: Codable, Sendable, Equatable {
    /// The drill.
    public let operation: LinkOperation

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(operation: LinkOperation, atPos: Pos) {
        self.operation = operation
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case operation
        case atPos = "at_pos"
    }
}

/// Answer one question by its id. A yes to a `strong` question carries its proof. A no never needs
/// one. The first answer saved is the one that counts, and it closes the question when a worker
/// takes it. Most often that is within the call, and the result shows the question closed. When the
/// worker is busy with another session, the result shows the question still open with
/// `answer_waiting` set, and its ending arrives on the stream. A later answer changes nothing and
/// says so. If the question closes another way before the worker reaches the answer, because it ran
/// out or an earlier message set it aside, that ending stands and the answer is not used. In safe
/// mode nothing can act on an answer, so it is refused: a question left open by a kill is closed
/// with its run when the service next starts normally, and no answer means no. A yes may carry the
/// owner's own changes, and then what runs is the call with those in it. With `always`, the rule is
/// in force before the answer is saved. A kill in between leaves the rule and the open question,
/// and the same answer sent again ends it. The rule stays when the question closes another way
/// right after, as when a message set it aside. After the question's time no rule is added.
public struct QuestionAnswerParams: Codable, Sendable, Equatable {
    /// Which.
    public let question: QuestionId

    /// Yes, no, or "I did not expect this".
    public let answer: Answer

    /// The `shown` value of the question as the owner saw it. With `changes`, the one
    /// `question.with_changes` gave for them.
    public let shown: Hash

    /// For a yes: what the owner changed first.
    public let changes: [CallChanges]?

    /// For a yes to a `strong` question.
    public let proof: Proof?

    /// With a yes to a question whose `always` is not null: also add that rule, in force from the
    /// next run. A `signature` is then over `sign_always`, and a typed code is not taken.
    public let always: Bool?

    /// With a yes to a question whose `opens` asks for `change`: open the folder only to read. A
    /// `signature` is then over `sign_read_only`.
    public let readOnly: Bool?

    /// Makes the record from its fields.
    public init(question: QuestionId, answer: Answer, shown: Hash, changes: [CallChanges]? = nil, proof: Proof? = nil, always: Bool? = nil, readOnly: Bool? = nil) {
        self.question = question
        self.answer = answer
        self.shown = shown
        self.changes = changes
        self.proof = proof
        self.always = always
        self.readOnly = readOnly
    }

    private enum CodingKeys: String, CodingKey {
        case question
        case answer
        case shown
        case changes
        case proof
        case always
        case readOnly = "read_only"
    }
}

/// Answer one question by its id. A yes to a `strong` question carries its proof. A no never needs
/// one. The first answer saved is the one that counts, and it closes the question when a worker
/// takes it. Most often that is within the call, and the result shows the question closed. When the
/// worker is busy with another session, the result shows the question still open with
/// `answer_waiting` set, and its ending arrives on the stream. A later answer changes nothing and
/// says so. If the question closes another way before the worker reaches the answer, because it ran
/// out or an earlier message set it aside, that ending stands and the answer is not used. In safe
/// mode nothing can act on an answer, so it is refused: a question left open by a kill is closed
/// with its run when the service next starts normally, and no answer means no. A yes may carry the
/// owner's own changes, and then what runs is the call with those in it. With `always`, the rule is
/// in force before the answer is saved. A kill in between leaves the rule and the open question,
/// and the same answer sent again ends it. The rule stays when the question closes another way
/// right after, as when a message set it aside. After the question's time no rule is added.
public struct QuestionAnswerReturns: Codable, Sendable, Equatable {
    /// The question as it now is: closed, or still open with `answer_waiting` set. A repeat sent
    /// after a worker turned the answer down gives it open with `answer_waiting` null.
    public let question: Question

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(question: Question, atPos: Pos) {
        self.question = question
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case question
        case atPos = "at_pos"
    }
}

/// Check what the owner changed in an open question, and give what a yes to their version is a yes
/// to. It saves nothing.
public struct QuestionWithChangesParams: Codable, Sendable, Equatable {
    /// Which.
    public let question: QuestionId

    /// The question's own `shown` value, as the owner saw it.
    public let shown: Hash

    /// What the owner changed.
    public let changes: [CallChanges]

    /// Makes the record from its fields.
    public init(question: QuestionId, shown: Hash, changes: [CallChanges]) {
        self.question = question
        self.shown = shown
        self.changes = changes
    }

    private enum CodingKeys: String, CodingKey {
        case question
        case shown
        case changes
    }
}

/// Check what the owner changed in an open question, and give what a yes to their version is a yes
/// to. It saves nothing.
public struct QuestionWithChangesReturns: Codable, Sendable, Equatable {
    /// The hash of the owner's version. `question.answer` takes it with the same changes.
    public let shown: Hash

    /// The exact text a `signature` proof of the yes signs, when the question takes one.
    public let sign: String?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(shown: Hash, sign: String? = nil, atPos: Pos) {
        self.shown = shown
        self.sign = sign
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case shown
        case sign
        case atPos = "at_pos"
    }
}

/// Past questions with how each ended, newest first.
public struct QuestionHistoryParams: Codable, Sendable, Equatable {
    /// Only this job's.
    public let job: JobId?

    /// Where the page starts.
    public let cursor: Cursor?

    /// How many.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(job: JobId? = nil, cursor: Cursor? = nil, limit: Int? = nil) {
        self.job = job
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case job
        case cursor
        case limit
    }
}

/// Past questions with how each ended, newest first.
public struct QuestionHistoryReturns: Codable, Sendable, Equatable {
    /// The page.
    public let questions: [Question]

    /// Where the next page starts, when there is one.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(questions: [Question], next: Cursor? = nil, atPos: Pos) {
        self.questions = questions
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case questions
        case next
        case atPos = "at_pos"
    }
}

/// One run.
public struct RunGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let run: RunId

    /// Makes the record from its fields.
    public init(run: RunId) {
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case run
    }
}

/// One run.
public struct RunGetReturns: Codable, Sendable, Equatable {
    /// The run.
    public let run: Run

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(run: Run, atPos: Pos) {
        self.run = run
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case atPos = "at_pos"
    }
}

/// One step in full: the call as saved, the decision on it, and what came back.
public struct RunStepParams: Codable, Sendable, Equatable {
    /// The session.
    public let session: SessionId

    /// The step.
    public let step: ItemId

    /// Makes the record from its fields.
    public init(session: SessionId, step: ItemId) {
        self.session = session
        self.step = step
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case step
    }
}

/// One step in full: the call as saved, the decision on it, and what came back.
public struct RunStepReturns: Codable, Sendable, Equatable {
    /// The step.
    public let step: StepItem

    /// Every argument of the call, each with its marks.
    public let arguments: [Argument]

    /// For a call the owner changed before saying yes: what the model had asked for.
    public let askedArguments: [Argument]?

    /// What the tool gave back. Outside text is marked as such.
    public let result: MarkedText?

    /// Whether the tool reported a failure.
    public let resultFailed: Bool

    /// The images it gave, in order. Left out when it gave none.
    public let images: [MessageImage]?

    /// What the model wrote beside this call, in its own words. Not checked. The app shows it
    /// closed and labelled.
    public let modelWords: MarkedText?

    /// True when the provider gave a summary of the model's thinking, not the thinking.
    public let wordsAreSummary: Bool

    /// The question asked for this call, when one was.
    public let question: QuestionId?

    /// Its row in the action ledger, when it changed anything.
    public let effect: EffectId?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(step: StepItem, arguments: [Argument], askedArguments: [Argument]? = nil, result: MarkedText? = nil, resultFailed: Bool, images: [MessageImage]? = nil, modelWords: MarkedText? = nil, wordsAreSummary: Bool, question: QuestionId? = nil, effect: EffectId? = nil, atPos: Pos) {
        self.step = step
        self.arguments = arguments
        self.askedArguments = askedArguments
        self.result = result
        self.resultFailed = resultFailed
        self.images = images
        self.modelWords = modelWords
        self.wordsAreSummary = wordsAreSummary
        self.question = question
        self.effect = effect
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case step
        case arguments
        case askedArguments = "asked_arguments"
        case result
        case resultFailed = "result_failed"
        case images
        case modelWords = "model_words"
        case wordsAreSummary = "words_are_summary"
        case question
        case effect
        case atPos = "at_pos"
    }
}

/// What a run changed, from the action ledger and never from the model's words.
public struct RunChangesParams: Codable, Sendable, Equatable {
    /// Which.
    public let run: RunId

    /// Makes the record from its fields.
    public init(run: RunId) {
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case run
    }
}

/// What a run changed, from the action ledger and never from the model's words.
public struct RunChangesReturns: Codable, Sendable, Equatable {
    /// Oldest first.
    public let changes: [ActionRow]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(changes: [ActionRow], atPos: Pos) {
        self.changes = changes
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case changes
        case atPos = "at_pos"
    }
}

/// One action's changes path by path: what each was before and what it became.
public struct RunChangeParams: Codable, Sendable, Equatable {
    /// Which action.
    public let effect: EffectId

    /// Makes the record from its fields.
    public init(effect: EffectId) {
        self.effect = effect
    }

    private enum CodingKeys: String, CodingKey {
        case effect
    }
}

/// One action's changes path by path: what each was before and what it became.
public struct RunChangeReturns: Codable, Sendable, Equatable {
    /// Each path it changed.
    public let paths: [PathChange]

    /// Why the earlier state cannot be shown, when it cannot.
    public let whyNot: MarkedText?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(paths: [PathChange], whyNot: MarkedText? = nil, atPos: Pos) {
        self.paths = paths
        self.whyNot = whyNot
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case paths
        case whyNot = "why_not"
        case atPos = "at_pos"
    }
}

/// Mark runs as seen by the owner: runs that could not be checked, passes worth a second look, and
/// a job's result that was opened. An unchecked run leaves what needs the owner and still counts as
/// not checked everywhere runs are counted. A second-look pass keeps its reasons and leaves the
/// home line. It approves no action.
public struct RunMarkSeenParams: Codable, Sendable, Equatable {
    /// The runs.
    public let runs: [RunId]

    /// Makes the record from its fields.
    public init(runs: [RunId]) {
        self.runs = runs
    }

    private enum CodingKeys: String, CodingKey {
        case runs
    }
}

/// Mark runs as seen by the owner: runs that could not be checked, passes worth a second look, and
/// a job's result that was opened. An unchecked run leaves what needs the owner and still counts as
/// not checked everywhere runs are counted. A second-look pass keeps its reasons and leaves the
/// home line. It approves no action.
public struct RunMarkSeenReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Run a job's occurrence or your last message again, as a new run. A run your reply started in a
/// job's session is your message, not the job. The old run stays in the record.
public struct RunAgainParams: Codable, Sendable, Equatable {
    /// The run to do again.
    public let run: RunId

    /// True to do it with only the model on this Mac: the choice offered at the day's limit. New to
    /// build.
    public let onThisMac: Bool?

    /// Makes the record from its fields.
    public init(run: RunId, onThisMac: Bool? = nil) {
        self.run = run
        self.onThisMac = onThisMac
    }

    private enum CodingKeys: String, CodingKey {
        case run
        case onThisMac = "on_this_mac"
    }
}

/// Run a job's occurrence or your last message again, as a new run. A run your reply started in a
/// job's session is your message, not the job. The old run stays in the record.
public struct RunAgainReturns: Codable, Sendable, Equatable {
    /// The session the new run is in.
    public let session: SessionId

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(session: SessionId, atPos: Pos) {
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case atPos = "at_pos"
    }
}

/// Work out what an undo would do, without doing any of it. The plan says for every action in scope
/// whether it will be put back, has changed since, or cannot be undone, and why.
public struct UndoPlanParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Undo this run. Left out with the rest: the newest run.
    public let run: RunId?

    /// Or: undo the run at this place among the session's runs, counted from 1, as a reply's footer
    /// names it. Given with `run`, the call is refused with `bad_request`.
    public let runNumber: Int?

    /// Also every run after it.
    public let andLater: Bool?

    /// Undo only this one action.
    public let effect: EffectId?

    /// Undo everything the session did.
    public let all: Bool?

    /// Makes the record from its fields.
    public init(session: SessionId, run: RunId? = nil, runNumber: Int? = nil, andLater: Bool? = nil, effect: EffectId? = nil, all: Bool? = nil) {
        self.session = session
        self.run = run
        self.runNumber = runNumber
        self.andLater = andLater
        self.effect = effect
        self.all = all
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case run
        case runNumber = "run_number"
        case andLater = "and_later"
        case effect
        case all
    }
}

/// Work out what an undo would do, without doing any of it. The plan says for every action in scope
/// whether it will be put back, has changed since, or cannot be undone, and why.
public struct UndoPlanReturns: Codable, Sendable, Equatable {
    /// The plan.
    public let plan: UndoPlan

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(plan: UndoPlan, atPos: Pos) {
        self.plan = plan
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case plan
        case atPos = "at_pos"
    }
}

/// Do exactly the plan that was shown. If anything in its scope changed since, nothing is undone
/// and the owner is shown a new plan.
public struct UndoApplyParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// The plan the owner agreed to.
    public let planHash: Hash

    /// Makes the record from its fields.
    public init(session: SessionId, planHash: Hash) {
        self.session = session
        self.planHash = planHash
    }

    private enum CodingKeys: String, CodingKey {
        case session
        case planHash = "plan_hash"
    }
}

/// Do exactly the plan that was shown. If anything in its scope changed since, nothing is undone
/// and the owner is shown a new plan.
public struct UndoApplyReturns: Codable, Sendable, Equatable {
    /// The actions put back.
    public let undone: [EffectId]

    /// The actions it could not put back, each with its reason.
    public let left: [UndoLine]

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(undone: [EffectId], left: [UndoLine], atPos: Pos) {
        self.undone = undone
        self.left = left
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case undone
        case left
        case atPos = "at_pos"
    }
}

/// A piece of a saved body: a long tool result, a file's earlier contents, a long change.
public struct RecordBlobParams: Codable, Sendable, Equatable {
    /// Which.
    public let blob: BlobRef

    /// Where to start, in bytes.
    public let offset: Int

    /// How many bytes at most.
    public let limit: Int?

    /// True for a client that needs the bytes and not the words, as to open a file: a text comes as
    /// base64 too.
    public let asBase64: Bool?

    /// Makes the record from its fields.
    public init(blob: BlobRef, offset: Int, limit: Int? = nil, asBase64: Bool? = nil) {
        self.blob = blob
        self.offset = offset
        self.limit = limit
        self.asBase64 = asBase64
    }

    private enum CodingKeys: String, CodingKey {
        case blob
        case offset
        case limit
        case asBase64 = "as_base64"
    }
}

/// A piece of a saved body: a long tool result, a file's earlier contents, a long change.
public struct RecordBlobReturns: Codable, Sendable, Equatable {
    /// The piece, when the body is text. Its marks are worked out for this piece.
    public let text: MarkedText?

    /// The piece, when the body is not text or was asked for as base64.
    public let base64: String?

    /// Where the next piece starts. Null at the end.
    public let nextOffset: Int?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(text: MarkedText? = nil, base64: String? = nil, nextOffset: Int? = nil, atPos: Pos) {
        self.text = text
        self.base64 = base64
        self.nextOffset = nextOffset
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case base64
        case nextOffset = "next_offset"
        case atPos = "at_pos"
    }
}

/// What left this Mac, from every chat and job, newest first: what was made, sent or changed in an
/// account or on a site. A change that failed, and so changed nothing, is left out. One that was
/// put back stays.
public struct SentListParams: Codable, Sendable, Equatable {
    /// Where to go on: the `next` of the page before.
    public let cursor: Cursor?

    /// How many at most. The service gives no more than its own page.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(cursor: Cursor? = nil, limit: Int? = nil) {
        self.cursor = cursor
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case cursor
        case limit
    }
}

/// What left this Mac, from every chat and job, newest first: what was made, sent or changed in an
/// account or on a site. A change that failed, and so changed nothing, is left out. One that was
/// put back stays.
public struct SentListReturns: Codable, Sendable, Equatable {
    /// Newest first.
    public let changes: [SentChange]

    /// Where the next page starts. Null at the end.
    public let next: Cursor?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(changes: [SentChange], next: Cursor? = nil, atPos: Pos) {
        self.changes = changes
        self.next = next
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case changes
        case next
        case atPos = "at_pos"
    }
}

/// One change that left this Mac.
public struct SentGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let effect: EffectId

    /// Makes the record from its fields.
    public init(effect: EffectId) {
        self.effect = effect
    }

    private enum CodingKeys: String, CodingKey {
        case effect
    }
}

/// One change that left this Mac.
public struct SentGetReturns: Codable, Sendable, Equatable {
    /// The change.
    public let change: SentChange

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(change: SentChange, atPos: Pos) {
        self.change = change
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case change
        case atPos = "at_pos"
    }
}

/// Search what is saved on this Mac: chats, artifacts, facts, jobs and skills. Every word is in one
/// name or one text, whatever its case. In an artifact it stands at the start of a word. Nothing
/// deleted is found, and nothing about a search leaves the Mac or is saved.
public struct SearchFindParams: Codable, Sendable, Equatable {
    /// What to look for, at most 256 characters.
    public let words: String

    /// How many of each kind, at most the limit `page`. Left out, 20.
    public let limit: Int?

    /// Makes the record from its fields.
    public init(words: String, limit: Int? = nil) {
        self.words = words
        self.limit = limit
    }

    private enum CodingKeys: String, CodingKey {
        case words
        case limit
    }
}

/// Search what is saved on this Mac: chats, artifacts, facts, jobs and skills. Every word is in one
/// name or one text, whatever its case. In an artifact it stands at the start of a word. Nothing
/// deleted is found, and nothing about a search leaves the Mac or is saved.
public struct SearchFindReturns: Codable, Sendable, Equatable {
    /// Kind by kind. In each kind those found by name come first, and then the newest first.
    public let hits: [SearchHit]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(hits: [SearchHit], atPos: Pos) {
        self.hits = hits
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case hits
        case atPos = "at_pos"
    }
}

/// Send a copy of an artifact out. It makes the file and hands the call over, and no model takes
/// part. Nothing leaves this Mac before the owner says yes to the question that its session then
/// asks. For an app on this Mac it only makes the file, which the client then opens there, and asks
/// nobody. `no_such` when an artifact of this type can't go there. For a page it sends no copy: it
/// asks the owner about `what` a button on the page proposes, whose words count as outside ones.
/// `bad_change` when what it proposes isn't whole, and `run_open` while the page's last one waits
/// for an answer.
public struct ArtifactSendParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version the owner sees.
    public let version: Int

    /// Where to.
    public let place: SendPlace

    /// The account it goes to. Left out, the app's main one, and the owner can change it in the
    /// question.
    public let account: String?

    /// Who an email goes to. Only for an email, which needs one at least.
    public let people: [String]?

    /// The tab to send, by its id. An artifact with tabs is sent one tab at a time.
    public let tab: PartId?

    /// What a page's button proposes, as the JSON text of an object. Only for a page, which needs
    /// it and has no account or people beside it. For `gmail` it has `to`, `subject` and `text`.
    /// For `calendar` it has `title`, `start` and `end`, and may have `where` and `notes`. For
    /// `notion` it has `title` and `text`, and for `slack` `channel` and `text`.
    public let what: String?

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int, place: SendPlace, account: String? = nil, people: [String]? = nil, tab: PartId? = nil, what: String? = nil) {
        self.artifact = artifact
        self.version = version
        self.place = place
        self.account = account
        self.people = people
        self.tab = tab
        self.what = what
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case place
        case account
        case people
        case tab
        case what
    }
}

/// Send a copy of an artifact out. It makes the file and hands the call over, and no model takes
/// part. Nothing leaves this Mac before the owner says yes to the question that its session then
/// asks. For an app on this Mac it only makes the file, which the client then opens there, and asks
/// nobody. `no_such` when an artifact of this type can't go there. For a page it sends no copy: it
/// asks the owner about `what` a button on the page proposes, whose words count as outside ones.
/// `bad_change` when what it proposes isn't whole, and `run_open` while the page's last one waits
/// for an answer.
public struct ArtifactSendReturns: Codable, Sendable, Equatable {
    /// The copy.
    public let send: SendId

    /// The session that asks. Null when nobody is asked.
    public let session: SessionId?

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(send: SendId, session: SessionId? = nil, atPos: Pos) {
        self.send = send
        self.session = session
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case send
        case session
        case atPos = "at_pos"
    }
}

/// The copies of an artifact that the owner pressed to send out, newest first, with how far each
/// is.
public struct ArtifactSendsParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// Makes the record from its fields.
    public init(artifact: ArtifactId) {
        self.artifact = artifact
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
    }
}

/// The copies of an artifact that the owner pressed to send out, newest first, with how far each
/// is.
public struct ArtifactSendsReturns: Codable, Sendable, Equatable {
    /// Newest first.
    public let sends: [ArtifactSend]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(sends: [ArtifactSend], atPos: Pos) {
        self.sends = sends
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case sends
        case atPos = "at_pos"
    }
}

/// What was changed in a copy of a document since it was last settled. It looks into Google Drive
/// for a copy there. For one on this Mac the client adds the file with `file.add` first. Nothing is
/// changed.
public struct ArtifactCameBackParams: Codable, Sendable, Equatable {
    /// The copy.
    public let send: SendId

    /// The id of the file's bytes, as `file.add` gave it. Only for a copy on this Mac.
    public let file: String?

    /// Makes the record from its fields.
    public init(send: SendId, file: String? = nil) {
        self.send = send
        self.file = file
    }

    private enum CodingKeys: String, CodingKey {
        case send
        case file
    }
}

/// What was changed in a copy of a document since it was last settled. It looks into Google Drive
/// for a copy there. For one on this Mac the client adds the file with `file.add` first. Nothing is
/// changed.
public struct ArtifactCameBackReturns: Codable, Sendable, Equatable {
    /// What came back.
    public let came: CameBack

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(came: CameBack, atPos: Pos) {
        self.came = came
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case came
        case atPos = "at_pos"
    }
}

/// The file of a copy, in pieces small enough for one line each. Ask again with `next_offset`, and
/// join the bytes.
public struct ArtifactSentFileParams: Codable, Sendable, Equatable {
    /// The copy.
    public let send: SendId

    /// Where the piece starts, in bytes. Left out, at the file's start.
    public let offset: Int?

    /// Makes the record from its fields.
    public init(send: SendId, offset: Int? = nil) {
        self.send = send
        self.offset = offset
    }

    private enum CodingKeys: String, CodingKey {
        case send
        case offset
    }
}

/// The file of a copy, in pieces small enough for one line each. Ask again with `next_offset`, and
/// join the bytes.
public struct ArtifactSentFileReturns: Codable, Sendable, Equatable {
    /// The piece.
    public let base64: String

    /// Where the next piece starts, in bytes. Null at the end.
    public let nextOffset: Int?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(base64: String, nextOffset: Int? = nil, atPos: Pos) {
        self.base64 = base64
        self.nextOffset = nextOffset
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case base64
        case nextOffset = "next_offset"
        case atPos = "at_pos"
    }
}

/// Take changes that were made to a copy into the artifact, as one new version, and let the others
/// go. A change let go is not told of again. The copy itself is never touched.
public struct ArtifactSettleParams: Codable, Sendable, Equatable {
    /// The copy.
    public let send: SendId

    /// The id of the bytes that `artifact.came_back` compared.
    public let file: String

    /// The version it compared them with.
    public let version: Int

    /// The ids of the changes to take in. Empty lets all of them go.
    public let take: [String]

    /// Makes the record from its fields.
    public init(send: SendId, file: String, version: Int, take: [String]) {
        self.send = send
        self.file = file
        self.version = version
        self.take = take
    }

    private enum CodingKeys: String, CodingKey {
        case send
        case file
        case version
        case take
    }
}

/// Take changes that were made to a copy into the artifact, as one new version, and let the others
/// go. A change let go is not told of again. The copy itself is never touched.
public struct ArtifactSettleReturns: Codable, Sendable, Equatable {
    /// The artifact's version now.
    public let version: Int

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, atPos: Pos) {
        self.version = version
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case atPos = "at_pos"
    }
}

/// The owner's settings.
public struct SettingsGetParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The owner's settings.
public struct SettingsGetReturns: Codable, Sendable, Equatable {
    /// The settings.
    public let settings: OwnerSettings

    /// The mark of the `settings` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(settings: OwnerSettings, rev: Rev, atPos: Pos) {
        self.settings = settings
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case settings
        case rev
        case atPos = "at_pos"
    }
}

/// Change the owner's settings. Only the fields given change.
public struct SettingsSetParams: Codable, Sendable, Equatable {
    /// The time zone.
    public let zone: String?

    /// The mode a new chat starts in.
    public let defaultMode: PermissionMode?

    /// How much the model of a new chat thinks.
    public let defaultThinking: Thinking?

    /// How long the answers in a new chat are.
    public let defaultAnswers: AnswerStyle?

    /// Copy notices that need the owner to the phone.
    public let noticesToPhone: Bool?

    /// The trace viewer's port.
    public let tracePort: Int?

    /// Whether the spending day starts at the owner's midnight.
    public let dayFollowsZone: Bool?

    /// Keep the Mac from sleeping on power.
    public let stayAwake: Bool?

    /// Show a notification when a question needs the owner's answer.
    public let tellQuestions: Bool?

    /// Show a notification when a job can't do its work.
    public let tellJobTrouble: Bool?

    /// Show a notification when a job has news.
    public let tellJobNews: Bool?

    /// Show a notification when a long answer is ready.
    public let tellLongAnswers: Bool?

    /// When a yes takes the stronger confirmation.
    public let authentication: Authentication?

    /// The settings as the owner saw them.
    public let rev: Rev

    /// Makes the record from its fields.
    public init(zone: String? = nil, defaultMode: PermissionMode? = nil, defaultThinking: Thinking? = nil, defaultAnswers: AnswerStyle? = nil, noticesToPhone: Bool? = nil, tracePort: Int? = nil, dayFollowsZone: Bool? = nil, stayAwake: Bool? = nil, tellQuestions: Bool? = nil, tellJobTrouble: Bool? = nil, tellJobNews: Bool? = nil, tellLongAnswers: Bool? = nil, authentication: Authentication? = nil, rev: Rev) {
        self.zone = zone
        self.defaultMode = defaultMode
        self.defaultThinking = defaultThinking
        self.defaultAnswers = defaultAnswers
        self.noticesToPhone = noticesToPhone
        self.tracePort = tracePort
        self.dayFollowsZone = dayFollowsZone
        self.stayAwake = stayAwake
        self.tellQuestions = tellQuestions
        self.tellJobTrouble = tellJobTrouble
        self.tellJobNews = tellJobNews
        self.tellLongAnswers = tellLongAnswers
        self.authentication = authentication
        self.rev = rev
    }

    private enum CodingKeys: String, CodingKey {
        case zone
        case defaultMode = "default_mode"
        case defaultThinking = "default_thinking"
        case defaultAnswers = "default_answers"
        case noticesToPhone = "notices_to_phone"
        case tracePort = "trace_port"
        case dayFollowsZone = "day_follows_zone"
        case stayAwake = "stay_awake"
        case tellQuestions = "tell_questions"
        case tellJobTrouble = "tell_job_trouble"
        case tellJobNews = "tell_job_news"
        case tellLongAnswers = "tell_long_answers"
        case authentication
        case rev
    }
}

/// Change the owner's settings. Only the fields given change.
public struct SettingsSetReturns: Codable, Sendable, Equatable {
    /// The settings as they now are.
    public let settings: OwnerSettings

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(settings: OwnerSettings, atPos: Pos) {
        self.settings = settings
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case settings
        case atPos = "at_pos"
    }
}

/// What the owner's rules say of each kind of work, and the rules that are apart from those, such
/// as a command that is always allowed.
public struct RuleListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// What the owner's rules say of each kind of work, and the rules that are apart from those, such
/// as a command that is always allowed.
public struct RuleListReturns: Codable, Sendable, Equatable {
    /// One for each kind of work, in the order Settings shows them.
    public let permissions: [Permission]

    /// The owner's other rules, in order. A rule that Lamplighter ships with is left out while it
    /// is as shipped.
    public let rules: [Rule]

    /// The owner's draft as it stands. A change passes it back.
    public let draftHash: Hash

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(permissions: [Permission], rules: [Rule], draftHash: Hash, atPos: Pos) {
        self.permissions = permissions
        self.rules = rules
        self.draftHash = draftHash
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case permissions
        case rules
        case draftHash = "draft_hash"
        case atPos = "at_pos"
    }
}

/// Set what one kind of work may do. It is a change to the config in use: the service changes the
/// owner's draft and puts it in use in one step. If the draft already differed from the config in
/// use, the challenge lists every difference, because all of it goes in use.
public struct PermissionSetParams: Codable, Sendable, Equatable {
    /// The kind of work.
    public let kind: PermissionKind

    /// `allow`, `ask` or `deny`.
    public let decision: Decision

    /// The draft as the owner saw it.
    public let draftHash: Hash

    /// Makes the record from its fields.
    public init(kind: PermissionKind, decision: Decision, draftHash: Hash) {
        self.kind = kind
        self.decision = decision
        self.draftHash = draftHash
    }

    private enum CodingKeys: String, CodingKey {
        case kind
        case decision
        case draftHash = "draft_hash"
    }
}

/// Set what one kind of work may do. It is a change to the config in use: the service changes the
/// owner's draft and puts it in use in one step. If the draft already differed from the config in
/// use, the challenge lists every difference, because all of it goes in use.
public struct PermissionSetReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Remove one of the owner's rules.
public struct RuleRemoveParams: Codable, Sendable, Equatable {
    /// The rule.
    public let id: String

    /// The draft as the owner saw it.
    public let draftHash: Hash

    /// Makes the record from its fields.
    public init(id: String, draftHash: Hash) {
        self.id = id
        self.draftHash = draftHash
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case draftHash = "draft_hash"
    }
}

/// Remove one of the owner's rules.
public struct RuleRemoveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// The owner's standing instructions: words the model reads every time. A rule is enforced; these
/// are not.
public struct InstructionsGetParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The owner's standing instructions: words the model reads every time. A rule is enforced; these
/// are not.
public struct InstructionsGetReturns: Codable, Sendable, Equatable {
    /// The instructions, whole.
    public let text: MarkedText

    /// The owner's draft as it stands.
    public let draftHash: Hash

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(text: MarkedText, draftHash: Hash, atPos: Pos) {
        self.text = text
        self.draftHash = draftHash
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case draftHash = "draft_hash"
        case atPos = "at_pos"
    }
}

/// Save the owner's standing instructions.
public struct InstructionsSaveParams: Codable, Sendable, Equatable {
    /// The instructions.
    public let text: String

    /// The draft as the owner saw it.
    public let draftHash: Hash

    /// Makes the record from its fields.
    public init(text: String, draftHash: Hash) {
        self.text = text
        self.draftHash = draftHash
    }

    private enum CodingKeys: String, CodingKey {
        case text
        case draftHash = "draft_hash"
    }
}

/// Save the owner's standing instructions.
public struct InstructionsSaveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// What each cell, total and number of a sheet shows, worked out now. It comes in pieces as
/// `artifact.get` does. `no_such` when the artifact or the tab is no sheet.
public struct SheetValuesParams: Codable, Sendable, Equatable {
    /// Which sheet.
    public let artifact: ArtifactId

    /// The version to show. Left out, the newest.
    public let version: Int?

    /// The tab it is in, by its id. Left out when the artifact has no tabs.
    public let tab: PartId?

    /// Where to start in the text of the tables, in Unicode code points. Left out, at its start.
    public let offset: Int?

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int? = nil, tab: PartId? = nil, offset: Int? = nil) {
        self.artifact = artifact
        self.version = version
        self.tab = tab
        self.offset = offset
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case tab
        case offset
    }
}

/// What each cell, total and number of a sheet shows, worked out now. It comes in pieces as
/// `artifact.get` does. `no_such` when the artifact or the tab is no sheet.
public struct SheetValuesReturns: Codable, Sendable, Equatable {
    /// The version shown.
    public let version: Int

    /// A piece of the tables as JSON text. Whole, it is a list. A table has `id`, `name`, `note`,
    /// `columns`, `numbers`, `marks`, `rows`, `rows_left`, how many of the rows that show are not
    /// in it, `rows_hidden`, how many its filters hide, `sort` (null, or `column` and `down`) and
    /// `why_not`: null, or why its formulas couldn't be worked out, in words for the owner. What
    /// was typed is there then, and every other value is `wrong`. A column has `id`, `name`,
    /// `type`, `choices`, `right` (whether it stands on the right), `worked` (whether a formula
    /// fills it), `filter` and `total` (null, or a value, with `of`, what all rows come to, when
    /// some are hidden). A filter is null, or has one of `is` (the words a cell may say), `during`
    /// (today, this week, before this week, this month or this year) and `from` and `to`, each null
    /// or a `value` and its `text`. The rows are those that show, in the order of `sort`. A number
    /// has `id`, `name` and `value`, which is a value too. A mark colors the rows its formula is
    /// true in, and has `id`, `name`, which says what the color means, and `color`: yellow, orange,
    /// red, green or blue. A row has `id`, `cells`, a value for each column, `mark` (null, or the
    /// color the row is shown in) and `own_mark` (whether the row itself says its color, or that no
    /// mark may color it). A value has `text`, `wrong` when its formula has no answer, and `day`
    /// when it is one, as 2026-01-31.
    public let tables: String

    /// Where the next piece starts. Null at the end.
    public let nextOffset: Int?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, tables: String, nextOffset: Int? = nil, atPos: Pos) {
        self.version = version
        self.tables = tables
        self.nextOffset = nextOffset
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case tables
        case nextOffset = "next_offset"
        case atPos = "at_pos"
    }
}

/// What is behind a number of a sheet: the rows it counts, what it is worked out from, and where
/// the rows came from. `no_such` when the artifact is no sheet, or has no such number.
public struct SheetBehindParams: Codable, Sendable, Equatable {
    /// Which sheet.
    public let artifact: ArtifactId

    /// The version that is shown. Left out, the newest.
    public let version: Int?

    /// The number's id, a column's id for its total, or a cell: its row's id, a dot and its
    /// column's id.
    public let part: String

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int? = nil, part: String) {
        self.artifact = artifact
        self.version = version
        self.part = part
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case part
    }
}

/// What is behind a number of a sheet: the rows it counts, what it is worked out from, and where
/// the rows came from. `no_such` when the artifact is no sheet, or has no such number.
public struct SheetBehindReturns: Codable, Sendable, Equatable {
    /// What the number is called.
    public let name: String

    /// What it comes to.
    public let shown: String

    /// What it is worked out from. Empty for a cell that was written.
    public let parts: [PartOfNumber]

    /// Where its rows came from. Empty when nothing says so.
    public let cameFrom: [RowsCameFrom]

    /// The tab the number is in. Null for an artifact without tabs.
    public let tab: PartId?

    /// The other tabs whose rows it counts.
    public let otherTabs: [PartId]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(name: String, shown: String, parts: [PartOfNumber], cameFrom: [RowsCameFrom], tab: PartId? = nil, otherTabs: [PartId], atPos: Pos) {
        self.name = name
        self.shown = shown
        self.parts = parts
        self.cameFrom = cameFrom
        self.tab = tab
        self.otherTabs = otherTabs
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case shown
        case parts
        case cameFrom = "came_from"
        case tab
        case otherTabs = "other_tabs"
        case atPos = "at_pos"
    }
}

/// What the cells of a column of a sheet say, each once, to choose which rows show. Empty for
/// amounts and days, which are chosen by from and to. `no_such` when the artifact is no sheet, or
/// has no such column.
public struct SheetChoicesParams: Codable, Sendable, Equatable {
    /// Which sheet.
    public let artifact: ArtifactId

    /// The version that is shown. Left out, the newest.
    public let version: Int?

    /// The column's id.
    public let column: String

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int? = nil, column: String) {
        self.artifact = artifact
        self.version = version
        self.column = column
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case column
    }
}

/// What the cells of a column of a sheet say, each once, to choose which rows show. Empty for
/// amounts and days, which are chosen by from and to. `no_such` when the artifact is no sheet, or
/// has no such column.
public struct SheetChoicesReturns: Codable, Sendable, Equatable {
    /// In the order of the alphabet, 1,000 at most.
    public let choices: [ColumnChoice]

    /// How many are left out.
    public let more: Int

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(choices: [ColumnChoice], more: Int, atPos: Pos) {
        self.choices = choices
        self.more = more
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case choices
        case more
        case atPos = "at_pos"
    }
}

/// An artifact as a file, in pieces small enough for one line each. Nothing is saved on this Mac.
/// Ask again with the `version` of the first answer and its `next_offset`, and join the bytes.
/// `no_such` when what is in it can't be made into such a file.
public struct ArtifactFileParams: Codable, Sendable, Equatable {
    /// Which.
    public let artifact: ArtifactId

    /// The version to make the file from. Left out, the newest.
    public let version: Int?

    /// One tab alone, by its id. Left out, every tab that such a file can hold.
    public let tab: PartId?

    /// What file.
    public let `as`: ArtifactFile

    /// Where the piece starts, in bytes. Left out, at the file's start.
    public let offset: Int?

    /// Makes the record from its fields.
    public init(artifact: ArtifactId, version: Int? = nil, tab: PartId? = nil, `as`: ArtifactFile, offset: Int? = nil) {
        self.artifact = artifact
        self.version = version
        self.tab = tab
        self.`as` = `as`
        self.offset = offset
    }

    private enum CodingKeys: String, CodingKey {
        case artifact
        case version
        case tab
        case `as`
        case offset
    }
}

/// An artifact as a file, in pieces small enough for one line each. Nothing is saved on this Mac.
/// Ask again with the `version` of the first answer and its `next_offset`, and join the bytes.
/// `no_such` when what is in it can't be made into such a file.
public struct ArtifactFileReturns: Codable, Sendable, Equatable {
    /// The version it was made from.
    public let version: Int

    /// A name for the file, made from the title.
    public let name: String

    /// The size of the whole file, in bytes.
    public let size: Int

    /// The piece.
    public let base64: String

    /// Where the next piece starts, in bytes. Null at the end.
    public let nextOffset: Int?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(version: Int, name: String, size: Int, base64: String, nextOffset: Int? = nil, atPos: Pos) {
        self.version = version
        self.name = name
        self.size = size
        self.base64 = base64
        self.nextOffset = nextOffset
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case version
        case name
        case size
        case base64
        case nextOffset = "next_offset"
        case atPos = "at_pos"
    }
}

/// Every skill: in use, suggested, on trial, waiting, and left out.
public struct SkillListParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// Every skill: in use, suggested, on trial, waiting, and left out.
public struct SkillListReturns: Codable, Sendable, Equatable {
    /// Suggested and waiting ones first.
    public let skills: [Skill]

    /// The mark of the `skills` collection.
    public let rev: Rev

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skills: [Skill], rev: Rev, atPos: Pos) {
        self.skills = skills
        self.rev = rev
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skills
        case rev
        case atPos = "at_pos"
    }
}

/// One skill's text as the config in use holds it, so that what is read is what Lamplighter is
/// given, and its earlier texts.
public struct SkillGetParams: Codable, Sendable, Equatable {
    /// Which.
    public let name: SkillName

    /// Makes the record from its fields.
    public init(name: SkillName) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// One skill's text as the config in use holds it, so that what is read is what Lamplighter is
/// given, and its earlier texts.
public struct SkillGetReturns: Codable, Sendable, Equatable {
    /// The skill.
    public let skill: Skill

    /// Its text, whole.
    public let text: MarkedText

    /// Its other texts, which its instructions can name.
    public let files: [SkillFile]

    /// For a skill someone else wrote, the sites its texts name. Empty for any other.
    public let websites: [MarkedText]

    /// The ask in a chat that made the text in use, when one did.
    public let fromChat: SkillFromChat?

    /// Its earlier texts, newest first.
    public let versions: [SkillVersion]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, text: MarkedText, files: [SkillFile], websites: [MarkedText], fromChat: SkillFromChat? = nil, versions: [SkillVersion], atPos: Pos) {
        self.skill = skill
        self.text = text
        self.files = files
        self.websites = websites
        self.fromChat = fromChat
        self.versions = versions
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case text
        case files
        case websites
        case fromChat = "from_chat"
        case versions
        case atPos = "at_pos"
    }
}

/// Save a skill the owner wrote or edited by hand. It is in use at once, and its earlier text is
/// kept. The text is the owner's own words; one from someone else comes in by `skill.add`. An edit
/// keeps the marks of who wrote the skill, and keeps one turned off as it is.
public struct SkillSaveParams: Codable, Sendable, Equatable {
    /// The skill. A new name makes a new skill.
    public let name: SkillName

    /// Its one line.
    public let description: String

    /// Its text.
    public let text: String

    /// For an edit, the text as the owner saw it.
    public let skillRev: Rev?

    /// Makes the record from its fields.
    public init(name: SkillName, description: String, text: String, skillRev: Rev? = nil) {
        self.name = name
        self.description = description
        self.text = text
        self.skillRev = skillRev
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case description
        case text
        case skillRev = "skill_rev"
    }
}

/// Save a skill the owner wrote or edited by hand. It is in use at once, and its earlier text is
/// kept. The text is the owner's own words; one from someone else comes in by `skill.add`. An edit
/// keeps the marks of who wrote the skill, and keeps one turned off as it is.
public struct SkillSaveReturns: Codable, Sendable, Equatable {
    /// The skill as it now is.
    public let skill: Skill

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, atPos: Pos) {
        self.skill = skill
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case atPos = "at_pos"
    }
}

/// Put an earlier text of the owner's own skill back in use.
public struct SkillGoBackParams: Codable, Sendable, Equatable {
    /// Which.
    public let name: SkillName

    /// The earlier text.
    public let to: Rev

    /// Makes the record from its fields.
    public init(name: SkillName, to: Rev) {
        self.name = name
        self.to = to
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case to
    }
}

/// Put an earlier text of the owner's own skill back in use.
public struct SkillGoBackReturns: Codable, Sendable, Equatable {
    /// The skill as it now is.
    public let skill: Skill

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, atPos: Pos) {
        self.skill = skill
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case atPos = "at_pos"
    }
}

/// Turn a skill on or off. One turned off is kept, and no chat or job uses it.
public struct SkillSwitchParams: Codable, Sendable, Equatable {
    /// Which.
    public let name: SkillName

    /// Whether it is to be used.
    public let on: Bool

    /// Makes the record from its fields.
    public init(name: SkillName, on: Bool) {
        self.name = name
        self.on = on
    }

    private enum CodingKeys: String, CodingKey {
        case name
        case on
    }
}

/// Turn a skill on or off. One turned off is kept, and no chat or job uses it.
public struct SkillSwitchReturns: Codable, Sendable, Equatable {
    /// The skill as it now is.
    public let skill: Skill

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, atPos: Pos) {
        self.skill = skill
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case atPos = "at_pos"
    }
}

/// Let every model read a skill that only models on this Mac could. Chats and jobs on other models
/// use its text from then on.
public struct SkillLetOutParams: Codable, Sendable, Equatable {
    /// Which.
    public let name: SkillName

    /// Makes the record from its fields.
    public init(name: SkillName) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Let every model read a skill that only models on this Mac could. Chats and jobs on other models
/// use its text from then on.
public struct SkillLetOutReturns: Codable, Sendable, Equatable {
    /// The skill as it now is.
    public let skill: Skill

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, atPos: Pos) {
        self.skill = skill
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case atPos = "at_pos"
    }
}

/// Remove a skill from use. It takes power away, so it is a press. It is kept for 30 days, and
/// `deleted.bring_back` puts it back in use.
public struct SkillRemoveParams: Codable, Sendable, Equatable {
    /// Which.
    public let name: SkillName

    /// Makes the record from its fields.
    public init(name: SkillName) {
        self.name = name
    }

    private enum CodingKeys: String, CodingKey {
        case name
    }
}

/// Remove a skill from use. It takes power away, so it is a press. It is kept for 30 days, and
/// `deleted.bring_back` puts it back in use.
public struct SkillRemoveReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// Read the skill a link leads to, from GitHub or any public site, and say what it is. Nothing in
/// it is run, and nothing is added. The service holds what it read for a while, so that `skill.add`
/// adds the same.
public struct SkillLookLinkParams: Codable, Sendable, Equatable {
    /// The link, as pasted.
    public let link: String

    /// Makes the record from its fields.
    public init(link: String) {
        self.link = link
    }

    private enum CodingKeys: String, CodingKey {
        case link
    }
}

/// Read the skill a link leads to, from GitHub or any public site, and say what it is. Nothing in
/// it is run, and nothing is added. The service holds what it read for a while, so that `skill.add`
/// adds the same.
public struct SkillLookLinkReturns: Codable, Sendable, Equatable {
    /// The skill, when it can be added.
    public let skill: FoundSkill?

    /// Why it can't be, when it asks for something no skill may.
    public let refused: RefusedSkill?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: FoundSkill? = nil, refused: RefusedSkill? = nil, atPos: Pos) {
        self.skill = skill
        self.refused = refused
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case refused
        case atPos = "at_pos"
    }
}

/// Read the skill in a file, given in pieces small enough for one line each: a SKILL.md, or a zip
/// or .skill file that holds one. The last piece reads it, as `skill.look_link` reads a link.
public struct SkillLookFileParams: Codable, Sendable, Equatable {
    /// An id the client makes for this file, the same for each of its pieces.
    public let upload: String

    /// The file's name.
    public let name: String

    /// The size of the whole file, in bytes.
    public let size: Int

    /// Where this piece starts, in bytes. The pieces are sent in order, and one at 0 starts the
    /// file over.
    public let offset: Int

    /// The piece.
    public let base64: String

    /// Makes the record from its fields.
    public init(upload: String, name: String, size: Int, offset: Int, base64: String) {
        self.upload = upload
        self.name = name
        self.size = size
        self.offset = offset
        self.base64 = base64
    }

    private enum CodingKeys: String, CodingKey {
        case upload
        case name
        case size
        case offset
        case base64
    }
}

/// Read the skill in a file, given in pieces small enough for one line each: a SKILL.md, or a zip
/// or .skill file that holds one. The last piece reads it, as `skill.look_link` reads a link.
public struct SkillLookFileReturns: Codable, Sendable, Equatable {
    /// How many bytes of it are here now.
    public let received: Int

    /// The skill, when it can be added.
    public let skill: FoundSkill?

    /// Why it can't be, when it asks for something no skill may.
    public let refused: RefusedSkill?

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(received: Int, skill: FoundSkill? = nil, refused: RefusedSkill? = nil, atPos: Pos) {
        self.received = received
        self.skill = skill
        self.refused = refused
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case received
        case skill
        case refused
        case atPos = "at_pos"
    }
}

/// Add a skill that was looked at, and put it in use at once. Refused with `no_such` when the
/// service no longer holds it: look again.
public struct SkillAddParams: Codable, Sendable, Equatable {
    /// The mark the look gave.
    public let found: Rev

    /// Makes the record from its fields.
    public init(found: Rev) {
        self.found = found
    }

    private enum CodingKeys: String, CodingKey {
        case found
    }
}

/// Add a skill that was looked at, and put it in use at once. Refused with `no_such` when the
/// service no longer holds it: look again.
public struct SkillAddReturns: Codable, Sendable, Equatable {
    /// The skill as it now is.
    public let skill: Skill

    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(skill: Skill, atPos: Pos) {
        self.skill = skill
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case skill
        case atPos = "at_pos"
    }
}

/// The owner's limits.
public struct UsageLimitsParams: Codable, Sendable, Equatable {
    /// Makes the record from its fields.
    public init() {
    }
}

/// The owner's limits.
public struct UsageLimitsReturns: Codable, Sendable, Equatable {
    /// The limits in force now.
    public let limits: UsageLimits

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(limits: UsageLimits, atPos: Pos) {
        self.limits = limits
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case limits
        case atPos = "at_pos"
    }
}

/// What the days asked for took: the sum, each day, and each chat, job, folder and model.
public struct UsageViewParams: Codable, Sendable, Equatable {
    /// The first day. Left out: six days before the last.
    public let first: Day?

    /// The last day. Left out: today.
    public let last: Day?

    /// Only what these rows are of: any of the chats, jobs and folders, and any of the models. Left
    /// out: everything.
    public let keep: [UseKey]?

    /// Makes the record from its fields.
    public init(first: Day? = nil, last: Day? = nil, keep: [UseKey]? = nil) {
        self.first = first
        self.last = last
        self.keep = keep
    }

    private enum CodingKeys: String, CodingKey {
        case first
        case last
        case keep
    }
}

/// What the days asked for took: the sum, each day, and each chat, job, folder and model.
public struct UsageViewReturns: Codable, Sendable, Equatable {
    /// The first day counted.
    public let first: Day

    /// The last day counted.
    public let last: Day

    /// Today.
    public let today: Day

    /// What was kept took together.
    public let total: UseAmount

    /// Each day that took anything, oldest first.
    public let days: [UseDay]

    /// By chat and job, the one that cost most first, 500 at most.
    public let things: [UseRow]

    /// By folder, likewise.
    public let folders: [UseRow]

    /// By model, likewise.
    public let models: [UseRow]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(first: Day, last: Day, today: Day, total: UseAmount, days: [UseDay], things: [UseRow], folders: [UseRow], models: [UseRow], atPos: Pos) {
        self.first = first
        self.last = last
        self.today = today
        self.total = total
        self.days = days
        self.things = things
        self.folders = folders
        self.models = models
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case first
        case last
        case today
        case total
        case days
        case things
        case folders
        case models
        case atPos = "at_pos"
    }
}

/// Set the owner's limits, all of them at once: one left out is taken away. They hold from the next
/// run on, with no restart.
public struct UsageSetLimitsParams: Codable, Sendable, Equatable {
    /// The limits as they shall be.
    public let limits: UsageLimits

    /// Makes the record from its fields.
    public init(limits: UsageLimits) {
        self.limits = limits
    }

    private enum CodingKeys: String, CodingKey {
        case limits
    }
}

/// Set the owner's limits, all of them at once: one left out is taken away. They hold from the next
/// run on, with no restart.
public struct UsageSetLimitsReturns: Codable, Sendable, Equatable {
    /// The newest place in the event log once the act was saved. A client that has applied this
    /// place on the watch has seen the act's own changes.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(atPos: Pos) {
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case atPos = "at_pos"
    }
}

/// What a chat read from and took, all its answers together and each on its own.
public struct UsageChatParams: Codable, Sendable, Equatable {
    /// Which.
    public let session: SessionId

    /// Makes the record from its fields.
    public init(session: SessionId) {
        self.session = session
    }

    private enum CodingKeys: String, CodingKey {
        case session
    }
}

/// What a chat read from and took, all its answers together and each on its own.
public struct UsageChatReturns: Codable, Sendable, Equatable {
    /// What it made, in the order it did. One deleted since is left out.
    public let created: [UseCreated]

    /// Where it read from, in the order it first did.
    public let sources: [UseSource]

    /// What it took.
    public let totals: UseTotals

    /// What each answer cost, newest first, 200 at most.
    public let answers: [AnswerUse]

    /// How many older answers there are beside these.
    public let more: Int

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(created: [UseCreated], sources: [UseSource], totals: UseTotals, answers: [AnswerUse], more: Int, atPos: Pos) {
        self.created = created
        self.sources = sources
        self.totals = totals
        self.answers = answers
        self.more = more
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case created
        case sources
        case totals
        case answers
        case more
        case atPos = "at_pos"
    }
}

/// What one answer read from, what it took and where its time went.
public struct UsageAnswerParams: Codable, Sendable, Equatable {
    /// The run that gave it.
    public let run: RunId

    /// Makes the record from its fields.
    public init(run: RunId) {
        self.run = run
    }

    private enum CodingKeys: String, CodingKey {
        case run
    }
}

/// What one answer read from, what it took and where its time went.
public struct UsageAnswerReturns: Codable, Sendable, Equatable {
    /// The first words of the message it answers. Empty when it answers none.
    public let said: MarkedText

    /// What it made, in the order it did. One deleted since is left out.
    public let created: [UseCreated]

    /// Where it read from, in the order it first did.
    public let sources: [UseSource]

    /// What it took.
    public let totals: UseTotals

    /// Where its time went, the longest first.
    public let steps: [UseStep]

    /// The place in the event log this answer was read at.
    public let atPos: Pos

    /// Makes the record from its fields.
    public init(said: MarkedText, created: [UseCreated], sources: [UseSource], totals: UseTotals, steps: [UseStep], atPos: Pos) {
        self.said = said
        self.created = created
        self.sources = sources
        self.totals = totals
        self.steps = steps
        self.atPos = atPos
    }

    private enum CodingKeys: String, CodingKey {
        case said
        case created
        case sources
        case totals
        case steps
        case atPos = "at_pos"
    }
}

/// What one saved event changed. Sent in `pos` order, never skipped and never repeated on one
/// stream. A client keeps `pos` and never counts messages: a later service may send one message for
/// several events, with the newest place of them.
public struct WatchChangesParams: Codable, Sendable, Equatable {
    /// The event's place. The client keeps the newest one it has applied.
    public let pos: Pos

    /// When the event was saved.
    public let at: Time

    /// What a client must replace in what it holds. One event may change several things.
    public let changes: [Change]

    /// Makes the record from its fields.
    public init(pos: Pos, at: Time, changes: [Change]) {
        self.pos = pos
        self.at = at
        self.changes = changes
    }

    private enum CodingKeys: String, CodingKey {
        case pos
        case at
        case changes
    }
}

/// The stream has reached the newest saved event. What the client now holds is current.
public struct WatchCaughtUpParams: Codable, Sendable, Equatable {
    /// The place reached.
    public let pos: Pos

    /// Makes the record from its fields.
    public init(pos: Pos) {
        self.pos = pos
    }

    private enum CodingKeys: String, CodingKey {
        case pos
    }
}

/// Something changed that is not in the event log. A signal is not saved and may be missed. It says
/// only: read this again.
public struct WatchSignalParams: Codable, Sendable, Equatable {
    /// What changed.
    public let signal: Signal

    /// Makes the record from its fields.
    public init(signal: Signal) {
        self.signal = signal
    }

    private enum CodingKeys: String, CodingKey {
        case signal
    }
}
