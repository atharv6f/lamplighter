// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// What kind of call a call is.
public enum CallKind: String, Sendable {
    /// The first call on every connection.
    case hello
    /// A call that changes nothing.
    case read
    /// A call that changes something. It carries a request id.
    case act
    /// The call that opens or closes the stream.
    case watch
}

/// One call of the link, as the contract lists it.
public struct CallRow: Sendable, Equatable {
    /// The call's name, as sent: `session.rename`.
    public let name: String
    /// What kind of call it is.
    public let kind: CallKind
    /// The capability the service lists when it offers the call.
    public let capability: String
    /// For an act: what a yes takes, `none`, `press` or `strong`, or `service` when
    /// the service decides each time. Nil for a call that is not an act.
    public let confirm: String?
    /// For an act: what safe mode does with it, `works`, `refused` or `kept`.
    public let safeMode: String?
    /// The reasons the call may be refused with, besides those any call may give.
    public let reasons: [String]
}

/// A call, with the types of its params and its result, so a caller cannot
/// send one call's params or read another call's result.
public struct Call<Params: Codable & Sendable, Returns: Codable & Sendable>: Sendable {
    /// The call's row of the table.
    public let row: CallRow
}

/// Every call of the link.
public enum Calls {
    /// One artifact with its look and its parts, or those of one of its tabs, as it is now or as it
    /// was at a version. A long one comes in pieces: ask again with the `version` and the `tab` of
    /// the first answer and its `next_offset`, and join the pieces of `parts`. A deleted artifact
    /// is `no_such`.
    public static let artifactGet =
        Call<ArtifactGetParams, ArtifactGetReturns>(
        row: CallRow(
            name: "artifact.get",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Save changes made in the app as the artifact's next version, all of them or none. Two cells
    /// of one row can be written at once from two places.
    public static let artifactChange =
        Call<ArtifactChangeParams, ArtifactChangeReturns>(
        row: CallRow(
            name: "artifact.change",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_change", "changed_since_shown"]))

    /// Give an artifact one of the looks that all are offered, as its next version. Its words stay
    /// as they are.
    public static let artifactLook =
        Call<ArtifactLookParams, ArtifactLookReturns>(
        row: CallRow(
            name: "artifact.look",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_change", "changed_since_shown"]))

    /// When the rows of a sheet, or of the sheet a page shows, were last looked up in the owner's
    /// accounts by a job's run or by `artifact.update_now`.
    public static let artifactLookUp =
        Call<ArtifactLookUpParams, ArtifactLookUpReturns>(
        row: CallRow(
            name: "artifact.look_up",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Make the last look-ups that filled a sheet, or the sheet a page shows, once more, and write
    /// what they find now. Each is the very read a job's run made. No model is asked, and what the
    /// owner typed by hand stays. All of it is written, or nothing is.
    public static let artifactUpdateNow =
        Call<ArtifactUpdateNowParams, ArtifactUpdateNowReturns>(
        row: CallRow(
            name: "artifact.update_now",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "press",
            safeMode: "refused",
            reasons: ["look_up_failed", "changed_since_shown"]))

    /// The comments on an artifact. When they are too many for one answer, the oldest that were
    /// kept or undone are left out first. A deleted artifact is `no_such`.
    public static let artifactComments =
        Call<ArtifactCommentsParams, ArtifactCommentsReturns>(
        row: CallRow(
            name: "artifact.comments",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The comments shown in a chat, but those on a deleted artifact. A client sets them among the
    /// messages by their times. When they are too many for one answer, the oldest that were kept or
    /// undone are left out first.
    public static let sessionComments =
        Call<SessionCommentsParams, SessionCommentsReturns>(
        row: CallRow(
            name: "session.comments",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Say what to change in an artifact, or ask about it. It is saved before the call returns, and
    /// answered by a helper of its own beside the chat. In safe mode it waits. The same comment
    /// sent again is saved once.
    public static let artifactComment =
        Call<ArtifactCommentParams, ArtifactCommentReturns>(
        row: CallRow(
            name: "artifact.comment",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["session_gone"]))

    /// Say more under a comment that has its answer. The same helper goes on with it.
    public static let artifactCommentReply =
        Call<ArtifactCommentReplyParams, ArtifactCommentReplyReturns>(
        row: CallRow(
            name: "artifact.comment_reply",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Keep what a comment changed, or put its answer away.
    public static let artifactCommentKeep =
        Call<ArtifactCommentKeepParams, ArtifactCommentKeepReturns>(
        row: CallRow(
            name: "artifact.comment_keep",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Take back all that a comment changed, in one new version. When something in the same place
    /// changed later, nothing is taken back and `changed_up_to` says so: ask, and send it again as
    /// `up_to` to lose that too.
    public static let artifactCommentUndo =
        Call<ArtifactCommentUndoParams, ArtifactCommentUndoReturns>(
        row: CallRow(
            name: "artifact.comment_undo",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Delete a comment, answered or not. Its helper stops, and what it changed stays in the
    /// artifact. It is kept for 30 days, and `deleted.bring_back` puts it back.
    public static let artifactCommentDelete =
        Call<ArtifactCommentDeleteParams, ArtifactCommentDeleteReturns>(
        row: CallRow(
            name: "artifact.comment_delete",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Everything Lamplighter made that is not deleted, the newest change first. With words it
    /// gives what `search.find` finds, those with the words in the title first.
    public static let artifactAll =
        Call<ArtifactAllParams, ArtifactAllReturns>(
        row: CallRow(
            name: "artifact.all",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The artifacts made in the chats filed in a folder, the newest change first.
    public static let artifactList =
        Call<ArtifactListParams, ArtifactListReturns>(
        row: CallRow(
            name: "artifact.list",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The artifacts made in a chat, the newest change first. A chat that made none has an empty
    /// list, and so has one that is deleted.
    public static let artifactOfChat =
        Call<ArtifactOfChatParams, ArtifactOfChatReturns>(
        row: CallRow(
            name: "artifact.of_chat",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The versions of an artifact, the newest first. What the owner changed by hand within ten
    /// minutes is given once, as it was at the end. Of a very long list the newest 200 are given,
    /// and the first version. A deleted artifact is `no_such`.
    public static let artifactVersions =
        Call<ArtifactVersionsParams, ArtifactVersionsReturns>(
        row: CallRow(
            name: "artifact.versions",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Put an earlier version back exactly, look included, as the artifact's next version. Every
    /// version in between is kept, and the title stays. When `artifact.versions` said `rows_stay`,
    /// only the layout goes back.
    public static let artifactGoBack =
        Call<ArtifactGoBackParams, ArtifactGoBackReturns>(
        row: CallRow(
            name: "artifact.go_back",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Give an artifact another title, as its next version. What links it, such as a page that
    /// keeps its rows in it, goes by its id and stays linked.
    public static let artifactRename =
        Call<ArtifactRenameParams, ArtifactRenameReturns>(
        row: CallRow(
            name: "artifact.rename",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_change", "changed_since_shown"]))

    /// Delete an artifact with every version of it and its comments. It is kept for 30 days, and
    /// `deleted.bring_back` puts it back. `run_open` while the owner is asked about sending it out.
    public static let artifactDelete =
        Call<ArtifactDeleteParams, ArtifactDeleteReturns>(
        row: CallRow(
            name: "artifact.delete",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "press",
            safeMode: "works",
            reasons: ["run_open"]))

    /// Say that a message to the owner has been shown on this Mac. A client sends it for every
    /// message it draws that carries an `out_id`. The first receipt marks the outbox row sent when
    /// the row's place is the Mac. A later one, or one for a row whose place is the phone, changes
    /// nothing.
    public static let deliveryShown =
        Call<DeliveryShownParams, DeliveryShownReturns>(
        row: CallRow(
            name: "delivery.shown",
            kind: CallKind.act,
            capability: "watch",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Everything that needs the owner now, worked out in one place so that the home line, the menu
    /// bar, the side menu and each page always agree.
    public static let attentionList =
        Call<AttentionListParams, AttentionListReturns>(
        row: CallRow(
            name: "attention.list",
            kind: CallKind.read,
            capability: "watch",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Put one thing that needs the owner off until a time. It stays in the list with that time on
    /// it. It is back sooner if the same thing happens again. An open question still closes at its
    /// own time.
    public static let attentionPutOff =
        Call<AttentionPutOffParams, AttentionPutOffReturns>(
        row: CallRow(
            name: "attention.put_off",
            kind: CallKind.act,
            capability: "watch",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Bring back now one thing that was put off. Nothing changes when it was not.
    public static let attentionBringBack =
        Call<AttentionBringBackParams, AttentionBringBackReturns>(
        row: CallRow(
            name: "attention.bring_back",
            kind: CallKind.act,
            capability: "watch",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The service's notices, newest first. New ones also arrive on the stream.
    public static let noticeList =
        Call<NoticeListParams, NoticeListReturns>(
        row: CallRow(
            name: "notice.list",
            kind: CallKind.read,
            capability: "notices",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Sessions, newest activity first. Every channel's sessions are in it.
    public static let sessionList =
        Call<SessionListParams, SessionListReturns>(
        row: CallRow(
            name: "session.list",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One session's summary.
    public static let sessionGet =
        Call<SessionGetParams, SessionGetReturns>(
        row: CallRow(
            name: "session.get",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// A page of a session's timeline, with the runs its items belong to. Newest page first;
    /// `before` walks back.
    public static let sessionTimeline =
        Call<SessionTimelineParams, SessionTimelineReturns>(
        row: CallRow(
            name: "session.timeline",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Start a chat with its first message. The session and the message are saved together, so
    /// there is never an empty session.
    public static let sessionStart =
        Call<SessionStartParams, SessionStartReturns>(
        row: CallRow(
            name: "session.start",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "kept",
            reasons: ["local_model_down", "cap_reached", "no_key", "goes_out"]))

    /// Send a message to a session. It is saved before the call returns. Sent while a run is open,
    /// it joins that run or starts the next, as today. Sent while a question is open, it sets the
    /// question aside.
    public static let sessionSend =
        Call<SessionSendParams, SessionSendReturns>(
        row: CallRow(
            name: "session.send",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "kept",
            reasons: ["local_model_down", "cap_reached", "changed_since_shown", "session_gone", "not_open", "goes_out"]))

    /// Say no to the offer under a chat's newest reply. It goes away, and the same thing is not
    /// offered again.
    public static let sessionDeclineOffer =
        Call<SessionDeclineOfferParams, SessionDeclineOfferReturns>(
        row: CallRow(
            name: "session.decline_offer",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "works",
            reasons: ["not_open"]))

    /// Add an image, in pieces small enough for one line each. The last piece opens it and makes
    /// the picture the model will see. Nothing else is changed: the image is part of a chat only
    /// once a message names it. An image not sent within an hour may have to be added again.
    public static let imageAdd =
        Call<ImageAddParams, ImageAddReturns>(
        row: CallRow(
            name: "image.add",
            kind: CallKind.read,
            capability: "images",
            confirm: nil,
            safeMode: nil,
            reasons: ["bad_image"]))

    /// Add a PDF or a text file, in pieces small enough for one line each. What it is goes by its
    /// bytes. The last piece opens it and reads its text. Nothing else is changed: the file is part
    /// of a chat only once a message names it. A file not sent within an hour may have to be added
    /// again.
    public static let fileAdd =
        Call<FileAddParams, FileAddReturns>(
        row: CallRow(
            name: "file.add",
            kind: CallKind.read,
            capability: "files",
            confirm: nil,
            safeMode: nil,
            reasons: ["bad_file"]))

    /// Stop a session's open run. It ends as `cancelled`, and what it had already done stays in the
    /// record.
    public static let sessionStop =
        Call<SessionStopParams, SessionStopReturns>(
        row: CallRow(
            name: "session.stop",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Every message that is saved and has not started a run, oldest first. In safe mode these are
    /// the kept messages, shown before leaving it so that a stale request is a choice and not a
    /// surprise.
    public static let sessionWaiting =
        Call<SessionWaitingParams, SessionWaitingReturns>(
        row: CallRow(
            name: "session.waiting",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Take back a message that no run has read yet, such as one kept in safe mode, or one sent
    /// while a run is open, which the run reads before its next model call. The session's record
    /// keeps that it was sent and taken back, and it will not run.
    public static let sessionTakeBack =
        Call<SessionTakeBackParams, SessionTakeBackReturns>(
        row: CallRow(
            name: "session.take_back",
            kind: CallKind.act,
            capability: "safe_mode_messages",
            confirm: "none",
            safeMode: "works",
            reasons: ["already_running"]))

    /// Change a session's permission mode. The change is saved in the session's record.
    public static let sessionSetMode =
        Call<SessionSetModeParams, SessionSetModeReturns>(
        row: CallRow(
            name: "session.set_mode",
            kind: CallKind.act,
            capability: "modes",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed"]))

    /// Move where a session's replies and questions are pushed: "Carry this on here". The move is
    /// saved, so it survives a restart.
    public static let sessionMove =
        Call<SessionMoveParams, SessionMoveReturns>(
        row: CallRow(
            name: "session.move",
            kind: CallKind.act,
            capability: "reply_place",
            confirm: "press",
            safeMode: "works",
            reasons: ["phone_not_paired"]))

    /// Set the model that answers a chat, from its next message on. The backup model still takes
    /// over when it cannot finish, but never from a model on this Mac to one that isn't.
    public static let sessionSetModel =
        Call<SessionSetModelParams, SessionSetModelReturns>(
        row: CallRow(
            name: "session.set_model",
            kind: CallKind.act,
            capability: "chat_model",
            confirm: "press",
            safeMode: "works",
            reasons: ["run_open", "no_key", "goes_out"]))

    /// Set how much the model of a chat thinks, or how long its answers are, from its next message
    /// on. It may be set while a run is open, which goes on as it began.
    public static let sessionSetAnswering =
        Call<SessionSetAnsweringParams, SessionSetAnsweringReturns>(
        row: CallRow(
            name: "session.set_answering",
            kind: CallKind.act,
            capability: "chat_model",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Give a session a name, or take its name away.
    public static let sessionRename =
        Call<SessionRenameParams, SessionRenameReturns>(
        row: CallRow(
            name: "session.rename",
            kind: CallKind.act,
            capability: "manage_sessions",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// File a session in a folder, or take it out of its folder. A folder only groups: it changes
    /// nothing about what a session may do.
    public static let sessionFile =
        Call<SessionFileParams, SessionFileReturns>(
        row: CallRow(
            name: "session.file",
            kind: CallKind.act,
            capability: "manage_sessions",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Write a session's saved data to a folder on this Mac. Nothing leaves the Mac.
    public static let sessionExport =
        Call<SessionExportParams, SessionExportReturns>(
        row: CallRow(
            name: "session.export",
            kind: CallKind.act,
            capability: "manage_sessions",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Delete a session. It is kept for 30 days, and `deleted.bring_back` puts it back whole. It
    /// takes power from nobody, so it is a press on a control that says so.
    public static let sessionDelete =
        Call<SessionDeleteParams, SessionDeleteReturns>(
        row: CallRow(
            name: "session.delete",
            kind: CallKind.act,
            capability: "manage_sessions",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown", "run_open", "not_settled"]))

    /// Leave safe mode. The owner has seen what waits (`session.waiting`); the messages named in
    /// `set_aside` are taken back and the rest run.
    public static let serviceResume =
        Call<ServiceResumeParams, ServiceResumeReturns>(
        row: CallRow(
            name: "service.resume",
            kind: CallKind.act,
            capability: "safe_mode_messages",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown", "not_in_safe_mode"]))

    /// Start a coding session on one repository or several, in a new copy, with its first message.
    public static let codeStart =
        Call<CodeStartParams, CodeStartReturns>(
        row: CallRow(
            name: "code.start",
            kind: CallKind.act,
            capability: "coding",
            confirm: "none",
            safeMode: "refused",
            reasons: ["no_such_repo", "cap_reached", "local_model_down", "copy_problem", "no_key", "goes_out"]))

    /// Start a review of one pull request, or of a branch against a base. It needs no message.
    public static let codeReview =
        Call<CodeReviewParams, CodeReviewReturns>(
        row: CallRow(
            name: "code.review",
            kind: CallKind.act,
            capability: "coding",
            confirm: "none",
            safeMode: "refused",
            reasons: ["no_such_repo", "no_github_name", "cap_reached", "local_model_down", "copy_problem"]))

    /// Start a new coding session in a copy from before.
    public static let codeCarryOn =
        Call<CodeCarryOnParams, CodeCarryOnReturns>(
        row: CallRow(
            name: "code.carry_on",
            kind: CallKind.act,
            capability: "coding",
            confirm: "none",
            safeMode: "refused",
            reasons: ["copy_held", "goes_out", "copy_problem"]))

    /// The working copies, each with the session that holds it.
    public static let copyList =
        Call<CopyListParams, CopyListReturns>(
        row: CallRow(
            name: "copy.list",
            kind: CallKind.read,
            capability: "coding",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// A copy's change against its base: each file, and the change's text.
    public static let copyChanges =
        Call<CopyChangesParams, CopyChangesReturns>(
        row: CallRow(
            name: "copy.changes",
            kind: CallKind.read,
            capability: "coding",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Discard a copy and everything in it that was not pushed. The owner sees what is removed and
    /// types the copy's name again; the service compares the name. It cannot be undone. It is
    /// refused in safe mode, as today, because the service has not read which runs hold which copy.
    public static let copyDiscard =
        Call<CopyDiscardParams, CopyDiscardReturns>(
        row: CallRow(
            name: "copy.discard",
            kind: CallKind.act,
            capability: "coding",
            confirm: "press",
            safeMode: "refused",
            reasons: ["changed_since_shown", "copy_held", "name_differs"]))

    /// The repositories the owner's GitHub account lets Lamplighter reach, the one changed last
    /// first. GitHub is asked at each read, so one picked for the sign-in since shows.
    public static let repoList =
        Call<RepoListParams, RepoListReturns>(
        row: CallRow(
            name: "repo.list",
            kind: CallKind.read,
            capability: "coding",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The connector servers and whether each can be used.
    public static let connectorList =
        Call<ConnectorListParams, ConnectorListReturns>(
        row: CallRow(
            name: "connector.list",
            kind: CallKind.read,
            capability: "connectors",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One connector tool by tool, with every line that is new or changed since the copy the owner
    /// approved.
    public static let connectorGet =
        Call<ConnectorGetParams, ConnectorGetReturns>(
        row: CallRow(
            name: "connector.get",
            kind: CallKind.read,
            capability: "connectors",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Add an account of an app Lamplighter offers. It is used by no run until the owner signs in
    /// and approves its tools. One added before that was never signed in to or approved is given
    /// again, so a repeat adds no second one.
    public static let connectorAdd =
        Call<ConnectorAddParams, ConnectorAddReturns>(
        row: CallRow(
            name: "connector.add",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Approve a connector's tools exactly as they were shown. The connector is used from the next
    /// run, with no restart. A chat that asked for the app carries on by itself.
    public static let connectorApprove =
        Call<ConnectorApproveParams, ConnectorApproveReturns>(
        row: CallRow(
            name: "connector.approve",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "strong",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "name_taken"]))

    /// Say what a run may do with tools of an account: use them without asking, use them after
    /// asking, or never use them.
    public static let connectorSetAnswers =
        Call<ConnectorSetAnswersParams, ConnectorSetAnswersReturns>(
        row: CallRow(
            name: "connector.set_answers",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed"]))

    /// Change what an account is called, how it is marked, when it is used, or make it the app's
    /// main one. The main account is one that is used when it fits: when it stops being so, the
    /// oldest that is takes its place.
    public static let connectorChange =
        Call<ConnectorChangeParams, ConnectorChangeReturns>(
        row: CallRow(
            name: "connector.change",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "name_taken"]))

    /// Check that a connector's sign-in works, by one harmless call to its server. Also call it
    /// after the owner has signed in, so that the service reads the new sign-in from the Keychain.
    public static let connectorCheck =
        Call<ConnectorCheckParams, ConnectorCheckReturns>(
        row: CallRow(
            name: "connector.check",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Sign a connector out. Its sign-in is removed from the Keychain.
    public static let connectorSignOut =
        Call<ConnectorSignOutParams, ConnectorSignOutReturns>(
        row: CallRow(
            name: "connector.sign_out",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Disconnect a connector: it is signed out, its approval is dropped, and it leaves the list.
    /// Its file is set aside, not deleted.
    public static let connectorRemove =
        Call<ConnectorRemoveParams, ConnectorRemoveReturns>(
        row: CallRow(
            name: "connector.remove",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// The web sites the browser may read, and which are signed in.
    public static let siteList =
        Call<SiteListParams, SiteListReturns>(
        row: CallRow(
            name: "site.list",
            kind: CallKind.read,
            capability: "sites",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Remove a site's saved sign-in.
    public static let siteSignOut =
        Call<SiteSignOutParams, SiteSignOutReturns>(
        row: CallRow(
            name: "site.sign_out",
            kind: CallKind.act,
            capability: "sites",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Say that the owner has just signed in to a site in the sign-in window, so that the service
    /// reads the saved sign-in again.
    public static let siteTookSignIn =
        Call<SiteTookSignInParams, SiteTookSignInReturns>(
        row: CallRow(
            name: "site.took_sign_in",
            kind: CallKind.act,
            capability: "sites",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Everything deleted that can come back, the newest first. After 30 days a thing is emptied
    /// and is here no more.
    public static let deletedList =
        Call<DeletedListParams, DeletedListReturns>(
        row: CallRow(
            name: "deleted.list",
            kind: CallKind.read,
            capability: "deleted",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Put a deleted thing back where it was, with its id and everything it held. A chat whose
    /// folder is gone comes back in no folder. A job comes back on or paused, as it was, and the
    /// times it missed are not made up for.
    public static let deletedBringBack =
        Call<DeletedBringBackParams, DeletedBringBackReturns>(
        row: CallRow(
            name: "deleted.bring_back",
            kind: CallKind.act,
            capability: "deleted",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// Empty everything in the list now. It cannot be undone. A list that changed since the owner
    /// saw it is not emptied.
    public static let deletedEmpty =
        Call<DeletedEmptyParams, DeletedEmptyReturns>(
        row: CallRow(
            name: "deleted.empty",
            kind: CallKind.act,
            capability: "deleted",
            confirm: "strong",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// Events of the log as saved, in order.
    public static let recordEvents =
        Call<RecordEventsParams, RecordEventsReturns>(
        row: CallRow(
            name: "record.events",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The exact text a model was sent at one step, built from the event log as saved, with what
    /// trimming removed. The text of a chat kept on this Mac is shown too: this page never leaves
    /// the Mac.
    public static let recordSent =
        Call<RecordSentParams, RecordSentReturns>(
        row: CallRow(
            name: "record.sent",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The safety record: every allow, ask and deny with its rule, every question with how it
    /// ended, what the detector flagged, and every change of a mode.
    public static let recordDecisions =
        Call<RecordDecisionsParams, RecordDecisionsReturns>(
        row: CallRow(
            name: "record.decisions",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The address of one run's trace, or of one call in it, in the trace viewer on this Mac. The
    /// app opens it; it draws no trace itself.
    public static let recordTrace =
        Call<RecordTraceParams, RecordTraceReturns>(
        row: CallRow(
            name: "record.trace",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The address of the page that shows a whole chat in the trace viewer on this Mac: every turn
    /// of it, with its helpers' work. The app opens it; it draws no trace itself.
    public static let sessionTrace =
        Call<SessionTraceParams, SessionTraceReturns>(
        row: CallRow(
            name: "session.trace",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The day's report: one UTC day counted from the log.
    public static let recordDay =
        Call<RecordDayParams, RecordDayReturns>(
        row: CallRow(
            name: "record.day",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// How the machinery ran: the cache's share, speed per model, runs ended for repeating
    /// themselves, cuts of older text, the store's sizes and the programs launchd runs.
    public static let machineryGet =
        Call<MachineryGetParams, MachineryGetReturns>(
        row: CallRow(
            name: "machinery.get",
            kind: CallKind.read,
            capability: "developer",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Find the first step where two runs differ, and what differs between their configs.
    public static let recordCompare =
        Call<RecordCompareParams, RecordCompareReturns>(
        row: CallRow(
            name: "record.compare",
            kind: CallKind.read,
            capability: "reruns",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Find the first stored config at which a job's check began to fail, from its saved runs.
    public static let recordFirstFailure =
        Call<RecordFirstFailureParams, RecordFirstFailureReturns>(
        row: CallRow(
            name: "record.first_failure",
            kind: CallKind.read,
            capability: "reruns",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Send one saved request to the model again and show what it answers. One call, and no tool is
    /// run.
    public static let rerunAskAgain =
        Call<RerunAskAgainParams, RerunAskAgainReturns>(
        row: CallRow(
            name: "rerun.ask_again",
            kind: CallKind.act,
            capability: "reruns",
            confirm: "service",
            safeMode: "refused",
            reasons: ["confirmation_needed", "cap_reached", "local_model_down", "goes_out"]))

    /// Run again from one step, as a rehearsal: it reads the web and accounts, and every change is
    /// refused. It never runs on the trial copy, which would move data between stores.
    public static let rerunFromStep =
        Call<RerunFromStepParams, RerunFromStepReturns>(
        row: CallRow(
            name: "rerun.from_step",
            kind: CallKind.act,
            capability: "reruns",
            confirm: "service",
            safeMode: "refused",
            reasons: ["confirmation_needed", "cap_reached", "local_model_down"]))

    /// Start a short run of the kill tests on the trial copy: the service is killed at each write
    /// and must carry on with nothing lost and nothing done twice.
    public static let selftestKill =
        Call<SelftestKillParams, SelftestKillReturns>(
        row: CallRow(
            name: "selftest.kill",
            kind: CallKind.act,
            capability: "self_tests",
            confirm: "press",
            safeMode: "refused",
            reasons: ["no_trial_copy"]))

    /// The connection points: each thing the core calls, with the part that fills it now.
    public static let selftestPoints =
        Call<SelftestPointsParams, SelftestPointsReturns>(
        row: CallRow(
            name: "selftest.points",
            kind: CallKind.read,
            capability: "self_tests",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Run a connection point's tests against the owner's own part, and say which promise it
    /// breaks. It runs on the trial copy.
    public static let selftestPart =
        Call<SelftestPartParams, SelftestPartReturns>(
        row: CallRow(
            name: "selftest.part",
            kind: CallKind.act,
            capability: "self_tests",
            confirm: "press",
            safeMode: "refused",
            reasons: ["no_trial_copy"]))

    /// The folders opened, by path.
    public static let diskFolderList =
        Call<DiskFolderListParams, DiskFolderListReturns>(
        row: CallRow(
            name: "disk_folder.list",
            kind: CallKind.read,
            capability: "disk_folders",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Close a folder, with each open folder it lies in and each open one inside it, so nothing in
    /// it can be reached. It is closed for the next step of a run that is going, too. Nothing in
    /// the folder changes, and what was changed there can be undone again once it is open to
    /// change.
    public static let diskFolderClose =
        Call<DiskFolderCloseParams, DiskFolderCloseReturns>(
        row: CallRow(
            name: "disk_folder.close",
            kind: CallKind.act,
            capability: "disk_folders",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Save what was typed into a document in the app as its next version, all of it or none.
    public static let documentType =
        Call<DocumentTypeParams, DocumentTypeReturns>(
        row: CallRow(
            name: "document.type",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_change", "changed_since_shown"]))

    /// The folders, in the owner's order.
    public static let folderList =
        Call<FolderListParams, FolderListReturns>(
        row: CallRow(
            name: "folder.list",
            kind: CallKind.read,
            capability: "folders",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Make a folder.
    public static let folderCreate =
        Call<FolderCreateParams, FolderCreateReturns>(
        row: CallRow(
            name: "folder.create",
            kind: CallKind.act,
            capability: "folders",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Rename a folder.
    public static let folderRename =
        Call<FolderRenameParams, FolderRenameReturns>(
        row: CallRow(
            name: "folder.rename",
            kind: CallKind.act,
            capability: "folders",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Delete a folder. Its sessions are kept and no longer filed. It is kept for 30 days, and
    /// `deleted.bring_back` puts it back with the sessions it held.
    public static let folderRemove =
        Call<FolderRemoveParams, FolderRemoveReturns>(
        row: CallRow(
            name: "folder.remove",
            kind: CallKind.act,
            capability: "folders",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// The candidates: the one in rollout first, then the suggested, then the ended.
    public static let candidateList =
        Call<CandidateListParams, CandidateListReturns>(
        row: CallRow(
            name: "candidate.list",
            kind: CallKind.read,
            capability: "improvement",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One candidate with all its evidence, shown before anything is done: the change in full, each
    /// gate decision, and each stage's report.
    public static let candidateGet =
        Call<CandidateGetParams, CandidateGetReturns>(
        row: CallRow(
            name: "candidate.get",
            kind: CallKind.read,
            capability: "improvement",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Start a candidate's trial: the gate on both sets of tasks, then its rollout. It spends from
    /// the loop's monthly limits.
    public static let candidateTry =
        Call<CandidateTryParams, CandidateTryReturns>(
        row: CallRow(
            name: "candidate.try",
            kind: CallKind.act,
            capability: "improvement",
            confirm: "service",
            safeMode: "refused",
            reasons: ["confirmation_needed", "changed_since_shown", "loop_limit", "another_in_rollout"]))

    /// Put a candidate in use. `not_measured` puts one in use without its trial: a separate, named
    /// choice whose challenge says "Not measured".
    public static let candidatePromote =
        Call<CandidatePromoteParams, CandidatePromoteReturns>(
        row: CallRow(
            name: "candidate.promote",
            kind: CallKind.act,
            capability: "improvement",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "stage_not_done"]))

    /// Put a candidate away: one that waits for its trial, or the one in its rollout, which stops
    /// its wait too. It takes power away, so it is a press.
    public static let candidateWithdraw =
        Call<CandidateWithdrawParams, CandidateWithdrawReturns>(
        row: CallRow(
            name: "candidate.withdraw",
            kind: CallKind.act,
            capability: "improvement",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// The loop at a glance: the config in use, the candidate in rollout, the limits, the wait and
    /// every move so far.
    public static let improvementGet =
        Call<ImprovementGetParams, ImprovementGetReturns>(
        row: CallRow(
            name: "improvement.get",
            kind: CallKind.read,
            capability: "improvement",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Go back to the version before the one in use. The one left is out of use for good.
    public static let improvementGoBack =
        Call<ImprovementGoBackParams, ImprovementGoBackReturns>(
        row: CallRow(
            name: "improvement.go_back",
            kind: CallKind.act,
            capability: "improvement",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// Change the loop's own settings: the wait, the monthly limits, and running trials only while
    /// idle and on power.
    public static let improvementSet =
        Call<ImprovementSetParams, ImprovementSetReturns>(
        row: CallRow(
            name: "improvement.set",
            kind: CallKind.act,
            capability: "improvement",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed"]))

    /// The stored versions, newest use first, and how the owner's draft stands.
    public static let configList =
        Call<ConfigListParams, ConfigListReturns>(
        row: CallRow(
            name: "config.list",
            kind: CallKind.read,
            capability: "configs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The difference between two versions, part by part. `draft` names the owner's draft.
    public static let configDiff =
        Call<ConfigDiffParams, ConfigDiffReturns>(
        row: CallRow(
            name: "config.diff",
            kind: CallKind.read,
            capability: "configs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Store the owner's draft and put it in use. The record keeps that the owner did it by hand.
    public static let configUseDraft =
        Call<ConfigUseDraftParams, ConfigUseDraftReturns>(
        row: CallRow(
            name: "config.use_draft",
            kind: CallKind.act,
            capability: "configs",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_draft"]))

    /// The book of experiments, newest first.
    public static let experimentList =
        Call<ExperimentListParams, ExperimentListReturns>(
        row: CallRow(
            name: "experiment.list",
            kind: CallKind.read,
            capability: "experiments",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One experiment in full: every row the book has for it, and each task that changed.
    public static let experimentGet =
        Call<ExperimentGetParams, ExperimentGetReturns>(
        row: CallRow(
            name: "experiment.get",
            kind: CallKind.read,
            capability: "experiments",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The five columns of Activity, read at one moment so that they agree. A card is never moved
    /// by a client: the record moves it.
    public static let activityBoard =
        Call<ActivityBoardParams, ActivityBoardReturns>(
        row: CallRow(
            name: "activity.board",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The jobs in force, and any draft not yet saved.
    public static let jobList =
        Call<JobListParams, JobListReturns>(
        row: CallRow(
            name: "job.list",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One job.
    public static let jobGet =
        Call<JobGetParams, JobGetReturns>(
        row: CallRow(
            name: "job.get",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What each job last came to: the newest of its times that is over and was not skipped, for a
    /// page that shows every job once. A job with no such time has none here. A run the owner
    /// marked seen says so in its `seen`.
    public static let jobNewest =
        Call<JobNewestParams, JobNewestReturns>(
        row: CallRow(
            name: "job.newest",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Occurrences from the run ledger, newest first: one row for every time a job was due, whether
    /// or not it ran.
    public static let jobRuns =
        Call<JobRunsParams, JobRunsReturns>(
        row: CallRow(
            name: "job.runs",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One day, hour by hour: what was due and how it went, what is running, and what is still to
    /// come.
    public static let jobDay =
        Call<JobDayParams, JobDayReturns>(
        row: CallRow(
            name: "job.day",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What a job's runs used, added up, so that limits can be fitted to them.
    public static let jobUse =
        Call<JobUseParams, JobUseReturns>(
        row: CallRow(
            name: "job.use",
            kind: CallKind.read,
            capability: "jobs",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Run a job now, once, beside its schedule. It is a new row in the run ledger and counts
    /// towards the day's limits.
    public static let jobRunNow =
        Call<JobRunNowParams, JobRunNowReturns>(
        row: CallRow(
            name: "job.run_now",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "refused",
            reasons: ["cap_reached", "local_model_down", "job_running"]))

    /// Skip one due time of a job. The ledger records it as skipped by the owner.
    public static let jobSkip =
        Call<JobSkipParams, JobSkipReturns>(
        row: CallRow(
            name: "job.skip",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["job_running"]))

    /// Give a job an account that is connected already, for an app its run asked for. The job gets
    /// each of its tools that is not answered with never, and then runs once, now.
    public static let jobUseAccount =
        Call<JobUseAccountParams, JobUseAccountReturns>(
        row: CallRow(
            name: "job.use_account",
            kind: CallKind.act,
            capability: "connectors",
            confirm: "strong",
            safeMode: "refused",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// Have a job go on without an app its run asked for. Its runs are told so, and it asks for
    /// that app no more. It gives the job nothing, so it is a press.
    public static let jobGoWithout =
        Call<JobGoWithoutParams, JobGoWithoutReturns>(
        row: CallRow(
            name: "job.go_without",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Pause a job. It takes power away, so it is a press.
    public static let jobPause =
        Call<JobPauseParams, JobPauseReturns>(
        row: CallRow(
            name: "job.pause",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["bad_job", "changed_since_shown"]))

    /// End a job. It starts no more, and its runs and all it made stay. It takes power away, so it
    /// is a press.
    public static let jobEnd =
        Call<JobEndParams, JobEndReturns>(
        row: CallRow(
            name: "job.end",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Keep a job going after a run said that it is over. The same words are not brought up again.
    /// It gives the job no power, so it is a press.
    public static let jobKeepOn =
        Call<JobKeepOnParams, JobKeepOnReturns>(
        row: CallRow(
            name: "job.keep_on",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Give a job the model its runs answer with, from the next one on. A run going on keeps the
    /// one it has.
    public static let jobUseModel =
        Call<JobUseModelParams, JobUseModelReturns>(
        row: CallRow(
            name: "job.use_model",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["no_key", "bad_job", "goes_out", "changed_since_shown"]))

    /// Put a job back as it was before its last change. That is a change too, so doing it again
    /// puts the newer setup back. Whether the job is paused or over stays as it is.
    public static let jobPutBack =
        Call<JobPutBackParams, JobPutBackReturns>(
        row: CallRow(
            name: "job.put_back",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "no_such", "goes_out", "no_key", "bad_job"]))

    /// Lay out a job's page: where each part stands, and what it is called.
    public static let jobArrange =
        Call<JobArrangeParams, JobArrangeReturns>(
        row: CallRow(
            name: "job.arrange",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["bad_job", "changed_since_shown", "no_such"]))

    /// Take back one thing the owner told a job after its brief. `job.put_back` tells it again.
    public static let jobUntell =
        Call<JobUntellParams, JobUntellReturns>(
        row: CallRow(
            name: "job.untell",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["bad_job", "changed_since_shown", "no_such"]))

    /// Turn a job that is paused or has ended back on.
    public static let jobResume =
        Call<JobResumeParams, JobResumeReturns>(
        row: CallRow(
            name: "job.resume",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// Turn a check that is paused or has ended back on. A check only reads and tells the owner, so
    /// it is a press. Any other job takes `job.resume`.
    public static let jobWatchAgain =
        Call<JobWatchAgainParams, JobWatchAgainReturns>(
        row: CallRow(
            name: "job.watch_again",
            kind: CallKind.act,
            capability: "jobs",
            confirm: "press",
            safeMode: "works",
            reasons: ["bad_job", "changed_since_shown"]))

    /// Delete a job. It can be brought back for 30 days, with `deleted.bring_back`. Its past runs
    /// stay in the record, and its id is never used again.
    public static let jobRemove =
        Call<JobRemoveParams, JobRemoveReturns>(
        row: CallRow(
            name: "job.remove",
            kind: CallKind.act,
            capability: "job_edit",
            confirm: "press",
            safeMode: "works",
            reasons: ["job_running", "run_open", "bad_job"]))

    /// Draft a new job or a change to one from a form. The service drafts the check and tries it on
    /// planted cases, which takes a while, so this starts an operation. A change that leaves the
    /// job's words alone keeps the job's check, unless the form asks for a new one, and its draft
    /// is ready at once. Nothing is in force until the draft is saved.
    public static let jobDraft =
        Call<JobDraftParams, JobDraftReturns>(
        row: CallRow(
            name: "job.draft",
            kind: CallKind.act,
            capability: "job_edit",
            confirm: "none",
            safeMode: "refused",
            reasons: ["bad_job", "goes_out", "cap_reached", "local_model_down"]))

    /// Put a draft in force, exactly as it was shown. A job cannot be saved without a check.
    public static let jobSave =
        Call<JobSaveParams, JobSaveReturns>(
        row: CallRow(
            name: "job.save",
            kind: CallKind.act,
            capability: "job_edit",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "check_not_ready"]))

    /// Throw a draft away.
    public static let jobDiscardDraft =
        Call<JobDiscardDraftParams, JobDiscardDraftReturns>(
        row: CallRow(
            name: "job.discard_draft",
            kind: CallKind.act,
            capability: "job_edit",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// One check, with what its last try caught.
    public static let checkGet =
        Call<CheckGetParams, CheckGetReturns>(
        row: CallRow(
            name: "check.get",
            kind: CallKind.read,
            capability: "checks",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Try a check on its planted cases again. It changes what the check counts as, never the
    /// check.
    public static let checkTry =
        Call<CheckTryParams, CheckTryReturns>(
        row: CallRow(
            name: "check.try",
            kind: CallKind.act,
            capability: "checks",
            confirm: "none",
            safeMode: "refused",
            reasons: []))

    /// The week's fixed sample of 10 runs that passed, and the rates from every label so far.
    public static let auditSample =
        Call<AuditSampleParams, AuditSampleReturns>(
        row: CallRow(
            name: "audit.sample",
            kind: CallKind.read,
            capability: "audit",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Label a run right or wrong. A label is given once and never changed. Labelling a run that
    /// could not be checked also takes it out of what needs the owner.
    public static let auditLabel =
        Call<AuditLabelParams, AuditLabelReturns>(
        row: CallRow(
            name: "audit.label",
            kind: CallKind.act,
            capability: "audit",
            confirm: "press",
            safeMode: "works",
            reasons: ["already_labelled"]))

    /// Rehearse a job once. It reads the web and the job's accounts as the job would, and every
    /// change is refused. It uses a model and counts towards the day's limits.
    public static let jobRehearse =
        Call<JobRehearseParams, JobRehearseReturns>(
        row: CallRow(
            name: "job.rehearse",
            kind: CallKind.act,
            capability: "rehearsal",
            confirm: "press",
            safeMode: "refused",
            reasons: ["cap_reached", "local_model_down"]))

    /// The secrets by name, and whether each is set.
    public static let secretList =
        Call<SecretListParams, SecretListReturns>(
        row: CallRow(
            name: "secret.list",
            kind: CallKind.read,
            capability: "secrets",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Say that a secret was just put in the Keychain or taken out of it, by name. The service
    /// reads it again and checks it. The value is not in this call.
    public static let secretTook =
        Call<SecretTookParams, SecretTookReturns>(
        row: CallRow(
            name: "secret.took",
            kind: CallKind.act,
            capability: "secrets",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Scan saved data for any form of a secret. The scan is a net: it can miss a form it does not
    /// know.
    public static let secretScan =
        Call<SecretScanParams, SecretScanReturns>(
        row: CallRow(
            name: "secret.scan",
            kind: CallKind.act,
            capability: "secrets",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The enrolled keys, the anchors this service takes, and which proofs it takes now.
    public static let keyList =
        Call<KeyListParams, KeyListReturns>(
        row: CallRow(
            name: "key.list",
            kind: CallKind.read,
            capability: "signed_confirmation",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Offer a public key for enrolment. Nothing is enrolled: the answer is a text the key must
    /// sign, to prove the app really holds it. This guards against a key in the anchor that nothing
    /// can sign with, which would lock the owner out. One try is open for a key at a time: a new
    /// offer of the same key replaces the old one.
    public static let keyOffer =
        Call<KeyOfferParams, KeyOfferReturns>(
        row: CallRow(
            name: "key.offer",
            kind: CallKind.act,
            capability: "signed_confirmation",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_request"]))

    /// Take a key into use. The service checks two things: the signature over the enrolment text
    /// fits the offered key, and that key is in an anchor it takes. From then on it takes only
    /// `signature` for the stronger confirmation, and a saved notice says a key was enrolled. Every
    /// open `strong` question comes again on the stream with its new `accepts`, so no client is
    /// left offering a proof that is no longer taken.
    public static let keyEnroll =
        Call<KeyEnrollParams, KeyEnrollReturns>(
        row: CallRow(
            name: "key.enroll",
            kind: CallKind.act,
            capability: "signed_confirmation",
            confirm: "none",
            safeMode: "works",
            reasons: ["not_anchored", "proof_refused", "challenge_gone"]))

    /// Tell the service the anchor changed, so that it reads it again. A key that is no longer in
    /// the anchor is dropped, with a saved notice. When the last key goes, the service takes
    /// `presence` again: going back is possible only through the anchor, so it takes what the
    /// anchor takes. Open `strong` questions come again on the stream with their new `accepts`.
    public static let keyTook =
        Call<KeyTookParams, KeyTookReturns>(
        row: CallRow(
            name: "key.took",
            kind: CallKind.act,
            capability: "signed_confirmation",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The first call on every connection. Nothing else is answered before it. It settles the
    /// protocol version and says what this service can do.
    public static let linkHello =
        Call<LinkHelloParams, LinkHelloReturns>(
        row: CallRow(
            name: "link.hello",
            kind: CallKind.hello,
            capability: "link",
            confirm: nil,
            safeMode: nil,
            reasons: ["version_not_spoken"]))

    /// The service's status at one moment, and the mark of every collection.
    public static let statusGet =
        Call<StatusGetParams, StatusGetReturns>(
        row: CallRow(
            name: "status.get",
            kind: CallKind.read,
            capability: "link",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Start this connection's one stream. The answer is a snapshot. After it the service sends
    /// `watch.changes` for every saved change after the client's place, then `watch.caught_up`,
    /// then goes on with changes and signals as they happen.
    public static let watchOpen =
        Call<WatchOpenParams, WatchOpenReturns>(
        row: CallRow(
            name: "watch.open",
            kind: CallKind.watch,
            capability: "watch",
            confirm: nil,
            safeMode: nil,
            reasons: ["already_watching"]))

    /// Stop the stream on this connection. Calls go on working.
    public static let watchClose =
        Call<WatchCloseParams, WatchCloseReturns>(
        row: CallRow(
            name: "watch.close",
            kind: CallKind.watch,
            capability: "watch",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The long pieces of work running now, and the ones that ended lately.
    public static let operationList =
        Call<OperationListParams, OperationListReturns>(
        row: CallRow(
            name: "operation.list",
            kind: CallKind.read,
            capability: "operations",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One piece of work, with its result once it has ended.
    public static let operationGet =
        Call<OperationGetParams, OperationGetReturns>(
        row: CallRow(
            name: "operation.get",
            kind: CallKind.read,
            capability: "operations",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Stop a piece of work. What it has saved so far stays.
    public static let operationCancel =
        Call<OperationCancelParams, OperationCancelReturns>(
        row: CallRow(
            name: "operation.cancel",
            kind: CallKind.act,
            capability: "operations",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Find what the owner can link, as they type its name. With no words, what changed last.
    public static let linkFind =
        Call<LinkFindParams, LinkFindReturns>(
        row: CallRow(
            name: "link.find",
            kind: CallKind.read,
            capability: "links",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What a session uses, and the sessions it is used in.
    public static let linkList =
        Call<LinkListParams, LinkListReturns>(
        row: CallRow(
            name: "link.list",
            kind: CallKind.read,
            capability: "links",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What an artifact was made in, where a page's rows are, the job that keeps it up to date, and
    /// what uses it. A deleted thing is left out and not counted. A page's sheet is left out too
    /// when it is kept on this Mac and the page is not, since the page then has no rows of it.
    /// `no_such` when no artifact has the id.
    public static let artifactLinks =
        Call<ArtifactLinksParams, ArtifactLinksReturns>(
        row: CallRow(
            name: "artifact.links",
            kind: CallKind.read,
            capability: "links",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The facts, held ones first.
    public static let memoryList =
        Call<MemoryListParams, MemoryListReturns>(
        row: CallRow(
            name: "memory.list",
            kind: CallKind.read,
            capability: "memory",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One fact, where it came from, and the runs that had it.
    public static let memoryGet =
        Call<MemoryGetParams, MemoryGetReturns>(
        row: CallRow(
            name: "memory.get",
            kind: CallKind.read,
            capability: "memory",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Add a fact in the owner's own words, or change the words of one. It is used at once.
    public static let memoryAdd =
        Call<MemoryAddParams, MemoryAddReturns>(
        row: CallRow(
            name: "memory.add",
            kind: CallKind.act,
            capability: "memory",
            confirm: "press",
            safeMode: "works",
            reasons: ["bad_fact", "changed_since_shown"]))

    /// Keep or discard a held fact. One that is kept stays marked as having come after outside
    /// text.
    public static let memoryDecide =
        Call<MemoryDecideParams, MemoryDecideReturns>(
        row: CallRow(
            name: "memory.decide",
            kind: CallKind.act,
            capability: "memory",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Say a fact is still true. It sets when the fact was last confirmed.
    public static let memoryConfirm =
        Call<MemoryConfirmParams, MemoryConfirmReturns>(
        row: CallRow(
            name: "memory.confirm",
            kind: CallKind.act,
            capability: "memory",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Let every chat use a fact that is kept on this Mac, whatever its model. A shared fact it
    /// corrects goes out of use in the same act.
    public static let memoryUseInEveryChat =
        Call<MemoryUseInEveryChatParams, MemoryUseInEveryChatReturns>(
        row: CallRow(
            name: "memory.use_in_every_chat",
            kind: CallKind.act,
            capability: "memory",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Forget a fact, or every fact that came from one session. It is no longer used. It is kept
    /// for 30 days, and `deleted.bring_back` puts it back in use. Then its words go, and its row
    /// stays, so the record of what shaped past replies stays true.
    public static let memoryForget =
        Call<MemoryForgetParams, MemoryForgetReturns>(
        row: CallRow(
            name: "memory.forget",
            kind: CallKind.act,
            capability: "memory",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Undo a forget: the fact is again as it was before, in use or held. One forgotten so long ago
    /// that nothing says how it was comes back held.
    public static let memoryBringBack =
        Call<MemoryBringBackParams, MemoryBringBackReturns>(
        row: CallRow(
            name: "memory.bring_back",
            kind: CallKind.act,
            capability: "memory",
            confirm: "press",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Run the memory test. It works in a throwaway store, grades in code, and uses a model, so it
    /// counts towards the day's limits.
    public static let memoryTest =
        Call<MemoryTestParams, MemoryTestReturns>(
        row: CallRow(
            name: "memory.test",
            kind: CallKind.act,
            capability: "memory_test",
            confirm: "press",
            safeMode: "refused",
            reasons: ["cap_reached", "local_model_down"]))

    /// The last memory test's result.
    public static let memoryTestLast =
        Call<MemoryTestLastParams, MemoryTestLastReturns>(
        row: CallRow(
            name: "memory.test_last",
            kind: CallKind.read,
            capability: "memory_test",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The models, whether each answers now, and which work uses which.
    public static let modelList =
        Call<ModelListParams, ModelListReturns>(
        row: CallRow(
            name: "model.list",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Choose which model does the work. It is a change to the config in use.
    public static let modelChoose =
        Call<ModelChooseParams, ModelChooseReturns>(
        row: CallRow(
            name: "model.choose",
            kind: CallKind.act,
            capability: "models",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "no_key", "no_local_model"]))

    /// Set the main model or the backup. It is a change to the config in use. A new main model that
    /// was the backup leaves no backup.
    public static let modelAssign =
        Call<ModelAssignParams, ModelAssignReturns>(
        row: CallRow(
            name: "model.assign",
            kind: CallKind.act,
            capability: "models",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "no_key"]))

    /// The models that other apps on this Mac offer now. The apps are asked at each read. Nothing
    /// is loaded or started, and nothing leaves this Mac.
    public static let modelOnApps =
        Call<ModelOnAppsParams, ModelOnAppsReturns>(
        row: CallRow(
            name: "model.on_apps",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Set the main model or the backup to a model of an app on this Mac. The model is written into
    /// the settings first, if they do not name it. It is a change to the config in use.
    public static let modelAssignFromApp =
        Call<ModelAssignFromAppParams, ModelAssignFromAppReturns>(
        row: CallRow(
            name: "model.assign_from_app",
            kind: CallKind.act,
            capability: "models",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// The providers of models that an API key can be added for, and the models of each one that
    /// has a key. The owner's ChatGPT plan, `chatgpt`, comes after them, and is signed in to with
    /// no key. The accounts the owner added at other providers come last. Only the plan and an
    /// account added by its address are asked for their models.
    public static let modelProviders =
        Call<ModelProvidersParams, ModelProvidersReturns>(
        row: CallRow(
            name: "model.providers",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The other providers the owner can add an account at, by name. The list comes with the
    /// service, and nothing is asked of a provider.
    public static let modelOtherProviders =
        Call<ModelOtherProvidersParams, ModelOtherProvidersReturns>(
        row: CallRow(
            name: "model.other_providers",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Set the main model or the backup to a model of a provider. The model is written into the
    /// settings first, if they do not name it. It is a change to the config in use. A model of an
    /// account added by its address is given one small job first, which its account may bill.
    public static let modelAssignFromProvider =
        Call<ModelAssignFromProviderParams, ModelAssignFromProviderReturns>(
        row: CallRow(
            name: "model.assign_from_provider",
            kind: CallKind.act,
            capability: "models",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "no_key", "failed_try"]))

    /// The model to suggest for this Mac, by its memory. Nothing leaves this Mac.
    public static let modelSuggest =
        Call<ModelSuggestParams, ModelSuggestReturns>(
        row: CallRow(
            name: "model.suggest",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Look for models to download on Hugging Face. The words are sent there. Nothing is
    /// downloaded.
    public static let modelSearch =
        Call<ModelSearchParams, ModelSearchReturns>(
        row: CallRow(
            name: "model.search",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: ["hugging_face_down"]))

    /// The models on their way to this Mac. One that has arrived is a model of `model.on_apps`,
    /// under the app `lamplighter`.
    public static let modelDownloads =
        Call<ModelDownloadsParams, ModelDownloadsReturns>(
        row: CallRow(
            name: "model.downloads",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Download a model. It goes on by itself after a lost network and after a restart. One that is
    /// on its way, or here, is left as it is.
    public static let modelDownload =
        Call<ModelDownloadParams, ModelDownloadReturns>(
        row: CallRow(
            name: "model.download",
            kind: CallKind.act,
            capability: "models",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Stop a download and remove what is here of it.
    public static let modelCancelDownload =
        Call<ModelCancelDownloadParams, ModelCancelDownloadReturns>(
        row: CallRow(
            name: "model.cancel_download",
            kind: CallKind.act,
            capability: "models",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Delete a downloaded model from this Mac. The main model and the backup are refused with
    /// `bad_request`, and so is a file that another app keeps.
    public static let modelDeleteFile =
        Call<ModelDeleteFileParams, ModelDeleteFileReturns>(
        row: CallRow(
            name: "model.delete_file",
            kind: CallKind.act,
            capability: "models",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// Give a model on this Mac the name the app shows for it. Its own name stays where it tells
    /// which model answered: in a run's details, in the traces, and in what the model is told of
    /// itself. A paid model is refused with `bad_request`.
    public static let modelRename =
        Call<ModelRenameParams, ModelRenameReturns>(
        row: CallRow(
            name: "model.rename",
            kind: CallKind.act,
            capability: "models",
            confirm: "none",
            safeMode: "works",
            reasons: ["changed_since_shown"]))

    /// Compare another model on this Mac with the one in use. It takes a long while and uses the
    /// Mac's memory.
    public static let modelCompare =
        Call<ModelCompareParams, ModelCompareReturns>(
        row: CallRow(
            name: "model.compare",
            kind: CallKind.act,
            capability: "models",
            confirm: "press",
            safeMode: "refused",
            reasons: []))

    /// The comparisons run so far.
    public static let modelCompared =
        Call<ModelComparedParams, ModelComparedReturns>(
        row: CallRow(
            name: "model.compared",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// The tests of the models on this Mac. A model with no test yet is not in it.
    public static let modelTests =
        Call<ModelTestsParams, ModelTestsReturns>(
        row: CallRow(
            name: "model.tests",
            kind: CallKind.read,
            capability: "models",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Test a model on this Mac: it is asked questions that need a search, which finds pages made
    /// up for the test, so nothing leaves this Mac. One is tested by itself after its download, and
    /// when it is first chosen. A test under way is left as it is. The test gives way to chats and
    /// jobs, and goes on after a restart from its first question.
    public static let modelTest =
        Call<ModelTestParams, ModelTestReturns>(
        row: CallRow(
            name: "model.test",
            kind: CallKind.act,
            capability: "models",
            confirm: "none",
            safeMode: "refused",
            reasons: []))

    /// Stop the test of a model. What an earlier test showed is kept.
    public static let modelStopTest =
        Call<ModelStopTestParams, ModelStopTestReturns>(
        row: CallRow(
            name: "model.stop_test",
            kind: CallKind.act,
            capability: "models",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The pages the service waits for now, the longest wait first. A page nobody lays out leaves
    /// the list by itself after some seconds.
    public static let pageLayoutWanted =
        Call<PageLayoutWantedParams, PageLayoutWantedReturns>(
        row: CallRow(
            name: "page_layout.wanted",
            kind: CallKind.read,
            capability: "page_layouts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Tell the service where everything on a page stands. The first answer counts. One for a page
    /// nobody waits for any more changes nothing.
    public static let pageLayoutAnswer =
        Call<PageLayoutAnswerParams, PageLayoutAnswerReturns>(
        row: CallRow(
            name: "page_layout.answer",
            kind: CallKind.act,
            capability: "page_layouts",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The rows a page may show: every table of the one sheet it names, with every formula worked
    /// out. It comes in pieces as `artifact.get` does. `no_such` when the artifact is no page,
    /// names no sheet, or names one that is gone or that a page may not show.
    public static let pageRows =
        Call<PageRowsParams, PageRowsReturns>(
        row: CallRow(
            name: "page.rows",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_worked_out"]))

    /// Save a row the owner changed on a page, in the sheet the page names. It changes rows alone,
    /// never a column or a formula.
    public static let pageSave =
        Call<PageSaveParams, PageSaveReturns>(
        row: CallRow(
            name: "page.save",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_change", "changed_since_shown"]))

    /// Tell the service that a page broke while it was open, for the chat that mends it. It is kept
    /// only while the service runs. What the error said is left out, since it can hold words of a
    /// row.
    public static let pageBroke =
        Call<PageBrokeParams, PageBrokeReturns>(
        row: CallRow(
            name: "page.broke",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The rows a page says a number on it is made from, as their sheet shows them now. A row that
    /// isn't in the table is left out. `no_such` as for `page.rows`, and when the sheet has no such
    /// table.
    public static let pageBehind =
        Call<PageBehindParams, PageBehindReturns>(
        row: CallRow(
            name: "page.behind",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_worked_out"]))

    /// Pause all work but the chats: jobs, checks and coding work stop before their next step and
    /// start nothing new. A request to a hosted model, a command or a message already sent is let
    /// finish. Chats, a stop, an undo and an answer still work. It is saved, so it survives a
    /// restart, and lasts until `work.resume`.
    public static let workPause =
        Call<WorkPauseParams, WorkPauseReturns>(
        row: CallRow(
            name: "work.pause",
            kind: CallKind.act,
            capability: "pause_work",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Let the paused work go on, each run from where it stopped. It allows nothing the owner had
    /// not allowed before.
    public static let workResume =
        Call<WorkResumeParams, WorkResumeReturns>(
        row: CallRow(
            name: "work.resume",
            kind: CallKind.act,
            capability: "pause_work",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// The phone's pairing.
    public static let phoneGet =
        Call<PhoneGetParams, PhoneGetReturns>(
        row: CallRow(
            name: "phone.get",
            kind: CallKind.read,
            capability: "phone",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Open a pairing. The owner then sends the code to the bot from their phone, and the pairing
    /// closes itself. The `phone` collection changes when it does.
    public static let phonePair =
        Call<PhonePairParams, PhonePairReturns>(
        row: CallRow(
            name: "phone.pair",
            kind: CallKind.act,
            capability: "phone",
            confirm: "strong",
            safeMode: "works",
            reasons: ["confirmation_needed", "no_token"]))

    /// Unpair the phone. Sessions whose replies went to it move to the Mac.
    public static let phoneUnpair =
        Call<PhoneUnpairParams, PhoneUnpairReturns>(
        row: CallRow(
            name: "phone.unpair",
            kind: CallKind.act,
            capability: "phone",
            confirm: "press",
            safeMode: "works",
            reasons: []))

    /// What left this Mac in a period, one by one and summed by where it went.
    public static let privacyLeft =
        Call<PrivacyLeftParams, PrivacyLeftReturns>(
        row: CallRow(
            name: "privacy.left",
            kind: CallKind.read,
            capability: "privacy",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Whether all work is kept on this Mac, since when, and what is held now.
    public static let privacyKeepHere =
        Call<PrivacyKeepHereParams, PrivacyKeepHereReturns>(
        row: CallRow(
            name: "privacy.keep_here",
            kind: CallKind.read,
            capability: "privacy",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Keep all work on this Mac, or stop doing so. While it is on nothing goes to a paid model, no
    /// web page is read, no account tool is used and nothing is pushed. Messages to the phone and
    /// the heartbeat still go out. It is saved, so it survives a restart.
    public static let privacySetKeepHere =
        Call<PrivacySetKeepHereParams, PrivacySetKeepHereReturns>(
        row: CallRow(
            name: "privacy.set_keep_here",
            kind: CallKind.act,
            capability: "privacy",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// The walls and the nets, and the threat model's own list of what they do not stop.
    public static let protectionList =
        Call<ProtectionListParams, ProtectionListReturns>(
        row: CallRow(
            name: "protection.list",
            kind: CallKind.read,
            capability: "protections",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Run a safety drill on the trial copy: planted attempts to get past each wall, to watch.
    /// Nothing of the real store is touched.
    public static let protectionDrill =
        Call<ProtectionDrillParams, ProtectionDrillReturns>(
        row: CallRow(
            name: "protection.drill",
            kind: CallKind.act,
            capability: "protections",
            confirm: "press",
            safeMode: "refused",
            reasons: []))

    /// Answer one question by its id. A yes to a `strong` question carries its proof. A no never
    /// needs one. The first answer saved is the one that counts, and it closes the question when a
    /// worker takes it. Most often that is within the call, and the result shows the question
    /// closed. When the worker is busy with another session, the result shows the question still
    /// open with `answer_waiting` set, and its ending arrives on the stream. A later answer changes
    /// nothing and says so. If the question closes another way before the worker reaches the
    /// answer, because it ran out or an earlier message set it aside, that ending stands and the
    /// answer is not used. In safe mode nothing can act on an answer, so it is refused: a question
    /// left open by a kill is closed with its run when the service next starts normally, and no
    /// answer means no. A yes may carry the owner's own changes, and then what runs is the call
    /// with those in it. With `always`, the rule is in force before the answer is saved. A kill in
    /// between leaves the rule and the open question, and the same answer sent again ends it. The
    /// rule stays when the question closes another way right after, as when a message set it aside.
    /// After the question's time no rule is added.
    public static let questionAnswer =
        Call<QuestionAnswerParams, QuestionAnswerReturns>(
        row: CallRow(
            name: "question.answer",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "refused",
            reasons: ["not_open", "proof_needed", "proof_refused", "changed_since_shown", "bad_setting", "changes_do_not_fit"]))

    /// Check what the owner changed in an open question, and give what a yes to their version is a
    /// yes to. It saves nothing.
    public static let questionWithChanges =
        Call<QuestionWithChangesParams, QuestionWithChangesReturns>(
        row: CallRow(
            name: "question.with_changes",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_open", "changed_since_shown", "changes_do_not_fit"]))

    /// Past questions with how each ended, newest first.
    public static let questionHistory =
        Call<QuestionHistoryParams, QuestionHistoryReturns>(
        row: CallRow(
            name: "question.history",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One run.
    public static let runGet =
        Call<RunGetParams, RunGetReturns>(
        row: CallRow(
            name: "run.get",
            kind: CallKind.read,
            capability: "sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One step in full: the call as saved, the decision on it, and what came back.
    public static let runStep =
        Call<RunStepParams, RunStepReturns>(
        row: CallRow(
            name: "run.step",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What a run changed, from the action ledger and never from the model's words.
    public static let runChanges =
        Call<RunChangesParams, RunChangesReturns>(
        row: CallRow(
            name: "run.changes",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One action's changes path by path: what each was before and what it became.
    public static let runChange =
        Call<RunChangeParams, RunChangeReturns>(
        row: CallRow(
            name: "run.change",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Mark runs as seen by the owner: runs that could not be checked, passes worth a second look,
    /// and a job's result that was opened. An unchecked run leaves what needs the owner and still
    /// counts as not checked everywhere runs are counted. A second-look pass keeps its reasons and
    /// leaves the home line. It approves no action.
    public static let runMarkSeen =
        Call<RunMarkSeenParams, RunMarkSeenReturns>(
        row: CallRow(
            name: "run.mark_seen",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "none",
            safeMode: "works",
            reasons: []))

    /// Run a job's occurrence or your last message again, as a new run. A run your reply started in
    /// a job's session is your message, not the job. The old run stays in the record.
    public static let runAgain =
        Call<RunAgainParams, RunAgainReturns>(
        row: CallRow(
            name: "run.again",
            kind: CallKind.act,
            capability: "sessions",
            confirm: "press",
            safeMode: "refused",
            reasons: ["cap_reached", "local_model_down"]))

    /// Work out what an undo would do, without doing any of it. The plan says for every action in
    /// scope whether it will be put back, has changed since, or cannot be undone, and why.
    public static let undoPlan =
        Call<UndoPlanParams, UndoPlanReturns>(
        row: CallRow(
            name: "undo.plan",
            kind: CallKind.read,
            capability: "undo",
            confirm: nil,
            safeMode: nil,
            reasons: ["run_open"]))

    /// Do exactly the plan that was shown. If anything in its scope changed since, nothing is
    /// undone and the owner is shown a new plan.
    public static let undoApply =
        Call<UndoApplyParams, UndoApplyReturns>(
        row: CallRow(
            name: "undo.apply",
            kind: CallKind.act,
            capability: "undo",
            confirm: "service",
            safeMode: "refused",
            reasons: ["changed_since_shown", "run_open"]))

    /// A piece of a saved body: a long tool result, a file's earlier contents, a long change.
    public static let recordBlob =
        Call<RecordBlobParams, RecordBlobReturns>(
        row: CallRow(
            name: "record.blob",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What left this Mac, from every chat and job, newest first: what was made, sent or changed in
    /// an account or on a site. A change that failed, and so changed nothing, is left out. One that
    /// was put back stays.
    public static let sentList =
        Call<SentListParams, SentListReturns>(
        row: CallRow(
            name: "sent.list",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One change that left this Mac.
    public static let sentGet =
        Call<SentGetParams, SentGetReturns>(
        row: CallRow(
            name: "sent.get",
            kind: CallKind.read,
            capability: "run_record",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Search what is saved on this Mac: chats, artifacts, facts, jobs and skills. Every word is in
    /// one name or one text, whatever its case. In an artifact it stands at the start of a word.
    /// Nothing deleted is found, and nothing about a search leaves the Mac or is saved.
    public static let searchFind =
        Call<SearchFindParams, SearchFindReturns>(
        row: CallRow(
            name: "search.find",
            kind: CallKind.read,
            capability: "manage_sessions",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Send a copy of an artifact out. It makes the file and hands the call over, and no model
    /// takes part. Nothing leaves this Mac before the owner says yes to the question that its
    /// session then asks. For an app on this Mac it only makes the file, which the client then
    /// opens there, and asks nobody. `no_such` when an artifact of this type can't go there. For a
    /// page it sends no copy: it asks the owner about `what` a button on the page proposes, whose
    /// words count as outside ones. `bad_change` when what it proposes isn't whole, and `run_open`
    /// while the page's last one waits for an answer.
    public static let artifactSend =
        Call<ArtifactSendParams, ArtifactSendReturns>(
        row: CallRow(
            name: "artifact.send",
            kind: CallKind.act,
            capability: "artifacts",
            confirm: "none",
            safeMode: "refused",
            reasons: ["no_account", "all_kept_here", "not_worked_out", "bad_change", "run_open"]))

    /// The copies of an artifact that the owner pressed to send out, newest first, with how far
    /// each is.
    public static let artifactSends =
        Call<ArtifactSendsParams, ArtifactSendsReturns>(
        row: CallRow(
            name: "artifact.sends",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What was changed in a copy of a document since it was last settled. It looks into Google
    /// Drive for a copy there. For one on this Mac the client adds the file with `file.add` first.
    /// Nothing is changed.
    public static let artifactCameBack =
        Call<ArtifactCameBackParams, ArtifactCameBackReturns>(
        row: CallRow(
            name: "artifact.came_back",
            kind: CallKind.read,
            capability: "files",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_brought_back", "no_account"]))

    /// The file of a copy, in pieces small enough for one line each. Ask again with `next_offset`,
    /// and join the bytes.
    public static let artifactSentFile =
        Call<ArtifactSentFileParams, ArtifactSentFileReturns>(
        row: CallRow(
            name: "artifact.sent_file",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Take changes that were made to a copy into the artifact, as one new version, and let the
    /// others go. A change let go is not told of again. The copy itself is never touched.
    public static let artifactSettle =
        Call<ArtifactSettleParams, ArtifactSettleReturns>(
        row: CallRow(
            name: "artifact.settle",
            kind: CallKind.act,
            capability: "files",
            confirm: "none",
            safeMode: "works",
            reasons: ["changed_since_shown", "bad_change", "not_brought_back"]))

    /// The owner's settings.
    public static let settingsGet =
        Call<SettingsGetParams, SettingsGetReturns>(
        row: CallRow(
            name: "settings.get",
            kind: CallKind.read,
            capability: "settings",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Change the owner's settings. Only the fields given change.
    public static let settingsSet =
        Call<SettingsSetParams, SettingsSetReturns>(
        row: CallRow(
            name: "settings.set",
            kind: CallKind.act,
            capability: "settings",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_setting"]))

    /// What the owner's rules say of each kind of work, and the rules that are apart from those,
    /// such as a command that is always allowed.
    public static let ruleList =
        Call<RuleListParams, RuleListReturns>(
        row: CallRow(
            name: "rule.list",
            kind: CallKind.read,
            capability: "rules",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Set what one kind of work may do. It is a change to the config in use: the service changes
    /// the owner's draft and puts it in use in one step. If the draft already differed from the
    /// config in use, the challenge lists every difference, because all of it goes in use.
    public static let permissionSet =
        Call<PermissionSetParams, PermissionSetReturns>(
        row: CallRow(
            name: "permission.set",
            kind: CallKind.act,
            capability: "rules",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_setting"]))

    /// Remove one of the owner's rules.
    public static let ruleRemove =
        Call<RuleRemoveParams, RuleRemoveReturns>(
        row: CallRow(
            name: "rule.remove",
            kind: CallKind.act,
            capability: "rules",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown"]))

    /// The owner's standing instructions: words the model reads every time. A rule is enforced;
    /// these are not.
    public static let instructionsGet =
        Call<InstructionsGetParams, InstructionsGetReturns>(
        row: CallRow(
            name: "instructions.get",
            kind: CallKind.read,
            capability: "rules",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Save the owner's standing instructions.
    public static let instructionsSave =
        Call<InstructionsSaveParams, InstructionsSaveReturns>(
        row: CallRow(
            name: "instructions.save",
            kind: CallKind.act,
            capability: "rules",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_setting"]))

    /// What each cell, total and number of a sheet shows, worked out now. It comes in pieces as
    /// `artifact.get` does. `no_such` when the artifact or the tab is no sheet.
    public static let sheetValues =
        Call<SheetValuesParams, SheetValuesReturns>(
        row: CallRow(
            name: "sheet.values",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What is behind a number of a sheet: the rows it counts, what it is worked out from, and
    /// where the rows came from. `no_such` when the artifact is no sheet, or has no such number.
    public static let sheetBehind =
        Call<SheetBehindParams, SheetBehindReturns>(
        row: CallRow(
            name: "sheet.behind",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_worked_out"]))

    /// What the cells of a column of a sheet say, each once, to choose which rows show. Empty for
    /// amounts and days, which are chosen by from and to. `no_such` when the artifact is no sheet,
    /// or has no such column.
    public static let sheetChoices =
        Call<SheetChoicesParams, SheetChoicesReturns>(
        row: CallRow(
            name: "sheet.choices",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_worked_out"]))

    /// An artifact as a file, in pieces small enough for one line each. Nothing is saved on this
    /// Mac. Ask again with the `version` of the first answer and its `next_offset`, and join the
    /// bytes. `no_such` when what is in it can't be made into such a file.
    public static let artifactFile =
        Call<ArtifactFileParams, ArtifactFileReturns>(
        row: CallRow(
            name: "artifact.file",
            kind: CallKind.read,
            capability: "artifacts",
            confirm: nil,
            safeMode: nil,
            reasons: ["not_worked_out"]))

    /// Every skill: in use, suggested, on trial, waiting, and left out.
    public static let skillList =
        Call<SkillListParams, SkillListReturns>(
        row: CallRow(
            name: "skill.list",
            kind: CallKind.read,
            capability: "skills",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// One skill's text as the config in use holds it, so that what is read is what Lamplighter is
    /// given, and its earlier texts.
    public static let skillGet =
        Call<SkillGetParams, SkillGetReturns>(
        row: CallRow(
            name: "skill.get",
            kind: CallKind.read,
            capability: "skills",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Save a skill the owner wrote or edited by hand. It is in use at once, and its earlier text
    /// is kept. The text is the owner's own words; one from someone else comes in by `skill.add`.
    /// An edit keeps the marks of who wrote the skill, and keeps one turned off as it is.
    public static let skillSave =
        Call<SkillSaveParams, SkillSaveReturns>(
        row: CallRow(
            name: "skill.save",
            kind: CallKind.act,
            capability: "skills",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_skill"]))

    /// Put an earlier text of the owner's own skill back in use.
    public static let skillGoBack =
        Call<SkillGoBackParams, SkillGoBackReturns>(
        row: CallRow(
            name: "skill.go_back",
            kind: CallKind.act,
            capability: "skills",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed"]))

    /// Turn a skill on or off. One turned off is kept, and no chat or job uses it.
    public static let skillSwitch =
        Call<SkillSwitchParams, SkillSwitchReturns>(
        row: CallRow(
            name: "skill.switch",
            kind: CallKind.act,
            capability: "skills",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_skill"]))

    /// Let every model read a skill that only models on this Mac could. Chats and jobs on other
    /// models use its text from then on.
    public static let skillLetOut =
        Call<SkillLetOutParams, SkillLetOutReturns>(
        row: CallRow(
            name: "skill.let_out",
            kind: CallKind.act,
            capability: "skills",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_skill"]))

    /// Remove a skill from use. It takes power away, so it is a press. It is kept for 30 days, and
    /// `deleted.bring_back` puts it back in use.
    public static let skillRemove =
        Call<SkillRemoveParams, SkillRemoveReturns>(
        row: CallRow(
            name: "skill.remove",
            kind: CallKind.act,
            capability: "skills",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed"]))

    /// Read the skill a link leads to, from GitHub or any public site, and say what it is. Nothing
    /// in it is run, and nothing is added. The service holds what it read for a while, so that
    /// `skill.add` adds the same.
    public static let skillLookLink =
        Call<SkillLookLinkParams, SkillLookLinkReturns>(
        row: CallRow(
            name: "skill.look_link",
            kind: CallKind.read,
            capability: "skill_adding",
            confirm: nil,
            safeMode: nil,
            reasons: ["no_skill_there"]))

    /// Read the skill in a file, given in pieces small enough for one line each: a SKILL.md, or a
    /// zip or .skill file that holds one. The last piece reads it, as `skill.look_link` reads a
    /// link.
    public static let skillLookFile =
        Call<SkillLookFileParams, SkillLookFileReturns>(
        row: CallRow(
            name: "skill.look_file",
            kind: CallKind.read,
            capability: "skill_adding",
            confirm: nil,
            safeMode: nil,
            reasons: ["no_skill_there"]))

    /// Add a skill that was looked at, and put it in use at once. Refused with `no_such` when the
    /// service no longer holds it: look again.
    public static let skillAdd =
        Call<SkillAddParams, SkillAddReturns>(
        row: CallRow(
            name: "skill.add",
            kind: CallKind.act,
            capability: "skill_adding",
            confirm: "service",
            safeMode: "works",
            reasons: ["confirmation_needed", "changed_since_shown", "bad_skill", "no_such"]))

    /// The owner's limits.
    public static let usageLimits =
        Call<UsageLimitsParams, UsageLimitsReturns>(
        row: CallRow(
            name: "usage.limits",
            kind: CallKind.read,
            capability: "usage",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What the days asked for took: the sum, each day, and each chat, job, folder and model.
    public static let usageView =
        Call<UsageViewParams, UsageViewReturns>(
        row: CallRow(
            name: "usage.view",
            kind: CallKind.read,
            capability: "usage",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Set the owner's limits, all of them at once: one left out is taken away. They hold from the
    /// next run on, with no restart.
    public static let usageSetLimits =
        Call<UsageSetLimitsParams, UsageSetLimitsReturns>(
        row: CallRow(
            name: "usage.set_limits",
            kind: CallKind.act,
            capability: "usage",
            confirm: "none",
            safeMode: "works",
            reasons: ["bad_setting"]))

    /// What a chat read from and took, all its answers together and each on its own.
    public static let usageChat =
        Call<UsageChatParams, UsageChatReturns>(
        row: CallRow(
            name: "usage.chat",
            kind: CallKind.read,
            capability: "usage",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// What one answer read from, what it took and where its time went.
    public static let usageAnswer =
        Call<UsageAnswerParams, UsageAnswerReturns>(
        row: CallRow(
            name: "usage.answer",
            kind: CallKind.read,
            capability: "usage",
            confirm: nil,
            safeMode: nil,
            reasons: []))

    /// Every call's row, in the contract's order.
    public static let all: [CallRow] = [
        artifactGet.row,
        artifactChange.row,
        artifactLook.row,
        artifactLookUp.row,
        artifactUpdateNow.row,
        artifactComments.row,
        sessionComments.row,
        artifactComment.row,
        artifactCommentReply.row,
        artifactCommentKeep.row,
        artifactCommentUndo.row,
        artifactCommentDelete.row,
        artifactAll.row,
        artifactList.row,
        artifactOfChat.row,
        artifactVersions.row,
        artifactGoBack.row,
        artifactRename.row,
        artifactDelete.row,
        deliveryShown.row,
        attentionList.row,
        attentionPutOff.row,
        attentionBringBack.row,
        noticeList.row,
        sessionList.row,
        sessionGet.row,
        sessionTimeline.row,
        sessionStart.row,
        sessionSend.row,
        sessionDeclineOffer.row,
        imageAdd.row,
        fileAdd.row,
        sessionStop.row,
        sessionWaiting.row,
        sessionTakeBack.row,
        sessionSetMode.row,
        sessionMove.row,
        sessionSetModel.row,
        sessionSetAnswering.row,
        sessionRename.row,
        sessionFile.row,
        sessionExport.row,
        sessionDelete.row,
        serviceResume.row,
        codeStart.row,
        codeReview.row,
        codeCarryOn.row,
        copyList.row,
        copyChanges.row,
        copyDiscard.row,
        repoList.row,
        connectorList.row,
        connectorGet.row,
        connectorAdd.row,
        connectorApprove.row,
        connectorSetAnswers.row,
        connectorChange.row,
        connectorCheck.row,
        connectorSignOut.row,
        connectorRemove.row,
        siteList.row,
        siteSignOut.row,
        siteTookSignIn.row,
        deletedList.row,
        deletedBringBack.row,
        deletedEmpty.row,
        recordEvents.row,
        recordSent.row,
        recordDecisions.row,
        recordTrace.row,
        sessionTrace.row,
        recordDay.row,
        machineryGet.row,
        recordCompare.row,
        recordFirstFailure.row,
        rerunAskAgain.row,
        rerunFromStep.row,
        selftestKill.row,
        selftestPoints.row,
        selftestPart.row,
        diskFolderList.row,
        diskFolderClose.row,
        documentType.row,
        folderList.row,
        folderCreate.row,
        folderRename.row,
        folderRemove.row,
        candidateList.row,
        candidateGet.row,
        candidateTry.row,
        candidatePromote.row,
        candidateWithdraw.row,
        improvementGet.row,
        improvementGoBack.row,
        improvementSet.row,
        configList.row,
        configDiff.row,
        configUseDraft.row,
        experimentList.row,
        experimentGet.row,
        activityBoard.row,
        jobList.row,
        jobGet.row,
        jobNewest.row,
        jobRuns.row,
        jobDay.row,
        jobUse.row,
        jobRunNow.row,
        jobSkip.row,
        jobUseAccount.row,
        jobGoWithout.row,
        jobPause.row,
        jobEnd.row,
        jobKeepOn.row,
        jobUseModel.row,
        jobPutBack.row,
        jobArrange.row,
        jobUntell.row,
        jobResume.row,
        jobWatchAgain.row,
        jobRemove.row,
        jobDraft.row,
        jobSave.row,
        jobDiscardDraft.row,
        checkGet.row,
        checkTry.row,
        auditSample.row,
        auditLabel.row,
        jobRehearse.row,
        secretList.row,
        secretTook.row,
        secretScan.row,
        keyList.row,
        keyOffer.row,
        keyEnroll.row,
        keyTook.row,
        linkHello.row,
        statusGet.row,
        watchOpen.row,
        watchClose.row,
        operationList.row,
        operationGet.row,
        operationCancel.row,
        linkFind.row,
        linkList.row,
        artifactLinks.row,
        memoryList.row,
        memoryGet.row,
        memoryAdd.row,
        memoryDecide.row,
        memoryConfirm.row,
        memoryUseInEveryChat.row,
        memoryForget.row,
        memoryBringBack.row,
        memoryTest.row,
        memoryTestLast.row,
        modelList.row,
        modelChoose.row,
        modelAssign.row,
        modelOnApps.row,
        modelAssignFromApp.row,
        modelProviders.row,
        modelOtherProviders.row,
        modelAssignFromProvider.row,
        modelSuggest.row,
        modelSearch.row,
        modelDownloads.row,
        modelDownload.row,
        modelCancelDownload.row,
        modelDeleteFile.row,
        modelRename.row,
        modelCompare.row,
        modelCompared.row,
        modelTests.row,
        modelTest.row,
        modelStopTest.row,
        pageLayoutWanted.row,
        pageLayoutAnswer.row,
        pageRows.row,
        pageSave.row,
        pageBroke.row,
        pageBehind.row,
        workPause.row,
        workResume.row,
        phoneGet.row,
        phonePair.row,
        phoneUnpair.row,
        privacyLeft.row,
        privacyKeepHere.row,
        privacySetKeepHere.row,
        protectionList.row,
        protectionDrill.row,
        questionAnswer.row,
        questionWithChanges.row,
        questionHistory.row,
        runGet.row,
        runStep.row,
        runChanges.row,
        runChange.row,
        runMarkSeen.row,
        runAgain.row,
        undoPlan.row,
        undoApply.row,
        recordBlob.row,
        sentList.row,
        sentGet.row,
        searchFind.row,
        artifactSend.row,
        artifactSends.row,
        artifactCameBack.row,
        artifactSentFile.row,
        artifactSettle.row,
        settingsGet.row,
        settingsSet.row,
        ruleList.row,
        permissionSet.row,
        ruleRemove.row,
        instructionsGet.row,
        instructionsSave.row,
        sheetValues.row,
        sheetBehind.row,
        sheetChoices.row,
        artifactFile.row,
        skillList.row,
        skillGet.row,
        skillSave.row,
        skillGoBack.row,
        skillSwitch.row,
        skillLetOut.row,
        skillRemove.row,
        skillLookLink.row,
        skillLookFile.row,
        skillAdd.row,
        usageLimits.row,
        usageView.row,
        usageSetLimits.row,
        usageChat.row,
        usageAnswer.row,
    ]
}
