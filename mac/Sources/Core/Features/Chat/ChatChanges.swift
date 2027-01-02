// What a run changed, one action at a time, as the chat's side panel shows
// it: each action's target from the action ledger, whether it happened, and
// each path it changed with what it was before and what it became. A
// file's earlier contents and its contents after are read only when asked.

import LinkRecords
import Words

/// One action of a run, as the panel shows it.
public struct ChatChangeRow: Sendable, Equatable {
    /// Its row in the ledger.
    public let effect: EffectId
    /// What it touched, or the command line of a command.
    public let target: MarkedText
    /// Said under it when it did not plainly happen. Nil when it did.
    public let state: ShownValue?
    /// The paths it changed.
    public let paths: ChatChangePaths
}

/// The paths of one action.
public enum ChatChangePaths: Sendable, Equatable {
    /// They are being read.
    case reading
    /// They could not be read.
    case failed(ReadFailure)
    /// Each path, and why the earlier state cannot be shown when it cannot.
    case shown([ChatPathChange], whyNot: MarkedText?)
}

/// One path an action changed.
public struct ChatPathChange: Sendable, Equatable {
    /// The path, inside the work folder. Nil when it is the action's own
    /// target, so the file is not named twice.
    public let path: RecordText?
    /// What happened to it: "Changed", "New file", "Removed".
    public let what: AppWords
    /// Its contents before, when they were saved.
    public let before: BlobRef?
    /// Its contents after, when they were saved.
    public let after: BlobRef?
}

/// The run's actions from the ledger's answer, each with its paths as
/// `run.change` gave them.
@MainActor private func chatChangeRows(_ ledger: RunChangesReturns, loader: ReadLoader)
    -> [ChatChangeRow]
{
    ledger.changes.map { change in
        let target =
            change.ownChange?.line ?? change.command
            ?? nameOfTarget(change.target, of: change.tool)
        return ChatChangeRow(
            effect: change.effect, target: target,
            state: change.state == .done || change.state == .resolved
                ? nil : ChatWords.effectState.shown(change.state),
            paths: paths(
                loader.state(Calls.runChange, RunChangeParams(effect: change.effect)),
                target: target))
    }
}

/// What a run changed, as the panel shows it.
public enum ChatChangesPage: Sendable, Equatable {
    /// The ledger is being read.
    case reading
    /// It could not be read.
    case failed(ReadFailure)
    /// Each action, oldest first.
    case shown([ChatChangeRow])
}

/// The run's changes, from the ledger's read and each action's.
@MainActor public func chatChangesPage(run: RunId, loader: ReadLoader) -> ChatChangesPage {
    switch loader.state(Calls.runChanges, RunChangesParams(run: run)) {
    case .notAsked, .loading: .reading
    case .failed(let failure): .failed(failure)
    case .loaded(let ledger): .shown(chatChangeRows(ledger, loader: loader))
    }
}

/// The paths of an action. One path that the action's target already names,
/// as a file's edit names its file, is not named again.
private func paths(_ read: ReadState<RunChangeReturns>, target: MarkedText) -> ChatChangePaths {
    switch read {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let named = answer.paths.count != 1 || !samePath(target.text, answer.paths[0].path)
        return .shown(answer.paths.map { pathChange($0, named: named) }, whyNot: answer.whyNot)
    }
}

/// Whether two names are one path, one perhaps from a folder further up:
/// the ledger names a target from the work folder's parent, the change its
/// path inside the work folder.
private func samePath(_ one: String, _ other: String) -> Bool {
    one == other || one.hasSuffix("/" + other) || other.hasSuffix("/" + one)
}

private func pathChange(_ change: PathChange, named: Bool) -> ChatPathChange {
    ChatPathChange(
        path: named ? RecordText(change.path) : nil, what: pathWhat(change),
        before: change.before?.body, after: change.after?.body)
}

/// What happened to a path, by what it was and what it became.
private func pathWhat(_ change: PathChange) -> AppWords {
    switch (change.before, change.after) {
    case (nil, let after?): return ChatWords.newPath(kind: after.pathKind)
    case (_?, nil): return ChatWords.removed
    default: return ChatWords.changed
    }
}

/// A file's saved contents, read through `record.blob`, marked with the
/// source the service gives its first piece. Nil when they cannot be read
/// or are not text.
@MainActor public func chatFileContents(_ blob: BlobRef, client: LinkClient) async -> MarkedText? {
    guard client.store.facts?.offers(Calls.recordBlob.row.capability) == true else { return nil }
    let first = await client.read(Calls.recordBlob, RecordBlobParams(blob: blob, offset: 0)) {
        _ in
    }
    guard case .answered(let piece) = first, let text = piece.text else { return nil }
    guard piece.nextOffset != nil else { return text }
    // A long file: the whole of it, read piece by piece from the start.
    let cut = MarkedText(text: "", source: text.source, unseen: [], cut: true, whole: blob)
    return await readWhole(cut, client: client)
}
