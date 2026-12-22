// The repositories page and the form that adds or changes one. The page
// lists each repository with its folder, where a push goes and how a change
// is judged. The form starts from the folder the owner picks: the service
// reads it (`repo.look`) and says its default branch, its remote and its
// name on GitHub, and saving sends the repository with the mark of the list
// the owner saw (`repo.save`), which the service confirms.

import Foundation
import LinkRecords
import Observation
import Words

/// What the repositories page shows.
public enum ReposState: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The repositories, in the service's order.
    case rows([RepoRow])
}

/// One repository's row.
public struct RepoRow: Sendable, Equatable, Identifiable {
    /// Its name, which opens its form.
    public let name: String
    /// Its folder, where a push goes and how a change is judged.
    public let line: [MemoryPiece]

    /// The name names the row.
    public var id: String { name }
}

/// What the app knows of the token a push signs in with, from
/// `secret.list`: kept in the Keychain, not kept, or not known. Nil is a
/// service that does not list its secrets.
public func pushTokenLine(_ secrets: ReadState<SecretListReturns>?) -> AppWords {
    guard let secrets else { return ConnectionsWords.pushTokenNotKnown }
    switch secrets {
    case .notAsked, .loading: return "Loading"
    case .failed: return ReadWords.couldNotRead
    case .loaded(let answer):
        let kept = answer.secrets.contains {
            $0.name == SettingsSecret.githubGit.rawValue && $0.set
        }
        return kept ? ConnectionsWords.pushTokenKept : ConnectionsWords.pushTokenNotKept
    }
}

/// Builds the repositories page.
public func reposState(_ read: ReadState<RepoListReturns>) -> ReposState {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer): return .rows(answer.repos.map(repoRow))
    }
}

private func repoRow(_ repo: Repo) -> RepoRow {
    var line: [MemoryPiece] = [.words("In "), .record(RecordText(repo.path)), .words(".")]
    if repo.remote == nil {
        line.append(.words(" No remote, so nothing can be pushed or reviewed."))
    } else if let github = repo.github {
        line += [.words(" Pushes to "), .record(RecordText(github)), .words(" on GitHub.")]
    } else {
        line.append(.words(" Not on GitHub, so it cannot be reviewed."))
    }
    if repo.testCommand.isEmpty {
        line.append(.words(" No tests named."))
    } else {
        line += [
            .words(" Judged by "),
            .record(RecordText(repo.testCommand.joined(separator: " "), look: .mono)),
            .words("."),
        ]
    }
    return RepoRow(name: repo.name, line: line)
}

/// The form that adds a repository or changes one: what the owner typed
/// and picked, and the acts that read the folder and save it.
@MainActor @Observable public final class RepoForm {
    /// The repository being changed, or nil for a new one.
    public let editing: String?
    /// The folder the owner picked.
    public private(set) var folder: String?
    /// The repository the service found in the folder.
    public private(set) var looked: Repo?
    /// Why the folder cannot be used, in the service's words, when it
    /// cannot.
    public private(set) var problem: MarkedText?
    /// Whether the folder could not be read at all.
    public private(set) var couldNotLook = false
    /// "Name". A repository the owner has keeps its own: the service saves
    /// by name, so a new one would add a second repository, not rename it.
    public var name = ""
    /// "Remote", which a push goes to; empty for none.
    public var remote = ""
    /// The test command, as one line of words.
    public var testCommand = ""
    /// How long the tests may take, in minutes.
    public var testMinutes = 15
    /// "Add repository" or "Save".
    public let save: ActControl<RepoSaveParams, RepoSaveReturns>?
    @ObservationIgnored private let loader: ReadLoader

    /// The form for a new repository, or for the one named, through the
    /// act runner of the source that drew it.
    public init(editing: String?, loader: ReadLoader, acts: ActRunner?) {
        self.editing = editing
        self.loader = loader
        save = acts?.control(for: Calls.repoSave)
    }

    /// The choices for how long the tests may take, in minutes.
    public static let minuteChoices = [5, 15, 30, 60]

    /// Fills the form from the repository it changes, once the list has
    /// come. Fields the owner already typed in are kept.
    public func start(from repo: Repo) {
        guard folder == nil else { return }
        folder = repo.path
        looked = repo
        name = repo.name
        remote = repo.remote ?? ""
        testCommand = repo.testCommand.joined(separator: " ")
        testMinutes = max(1, repo.testSeconds / 60)
    }

    /// The owner picked a folder in the file panel: the service reads it,
    /// and what it found fills the fields the owner has not typed in.
    public func picked(_ path: String) async {
        await loader.open(Calls.repoLook, RepoLookParams(path: path))
        defer { loader.close(Calls.repoLook, RepoLookParams(path: path)) }
        filled(from: path)
    }

    /// Fills the form from the service's read of the folder, once that
    /// read has come: the folder, what is wrong with it, and the fields the
    /// owner has not typed in.
    public func filled(from path: String) {
        folder = path
        looked = nil
        problem = nil
        couldNotLook = false
        guard case .loaded(let answer) = loader.state(Calls.repoLook, RepoLookParams(path: path))
        else {
            couldNotLook = true
            return
        }
        looked = answer.repo
        problem = answer.problem
        guard let repo = answer.repo else { return }
        if name.isEmpty { name = repo.name }
        if remote.isEmpty { remote = repo.remote ?? "" }
        if testCommand.isEmpty { testCommand = repo.testCommand.joined(separator: " ") }
    }

    /// The repository as the form would save it, or nil while the folder
    /// is not a repository or the name is empty.
    public var repo: Repo? {
        guard let folder, let looked,
            name.contains(where: { !$0.isWhitespace })
        else { return nil }
        let remote = remote.trimmingCharacters(in: .whitespaces)
        // The words are split at spaces: an argument with a space in it
        // cannot be typed here, which the page says.
        let command = testCommand.split(whereSeparator: \.isWhitespace).map(String.init)
        return Repo(
            name: editing ?? name.trimmingCharacters(in: .whitespaces), path: folder,
            defaultBranch: looked.defaultBranch, remote: remote.isEmpty ? nil : remote,
            github: remote == (looked.remote ?? "") ? looked.github : nil,
            testCommand: command, testSeconds: testMinutes * 60)
    }

    /// Why the form cannot be saved yet, said beside its greyed save. Nil
    /// when it can be, and when the folder's own line under it already says
    /// what is wrong.
    public var notReadyBecause: AppWords? {
        guard repo == nil else { return nil }
        if folder == nil { return ConnectionsWords.chooseTheFolderFirst }
        guard looked != nil else { return nil }
        return ConnectionsWords.giveItAName
    }

    /// The owner pressed "Add repository": the repository goes with the
    /// mark of the list the page drew, so a change since is refused.
    public func saveIt(shown rev: Rev) async {
        guard let save, let repo else { return }
        await save.press(RepoSaveParams(repo: repo, rev: rev))
    }
}

/// The repositories page's presses.
@MainActor @Observable public final class ReposActs {
    /// "Remove" of each repository, made at its first press.
    public private(set) var removals: [String: ActControl<RepoRemoveParams, RepoRemoveReturns>] =
        [:]
    @ObservationIgnored private let acts: ActRunner?

    /// The presses, through the act runner of the source that drew the
    /// page.
    public init(acts: ActRunner?) {
        self.acts = acts
    }

    /// The owner pressed "Remove" on a repository's row.
    public func remove(_ name: String) async {
        guard let control = removal(name) else { return }
        await control.press(RepoRemoveParams(name: name))
    }

    /// "Remove" of one repository, or nil on a source with no act runner.
    public func removal(_ name: String) -> ActControl<RepoRemoveParams, RepoRemoveReturns>? {
        if let made = removals[name] { return made }
        guard let acts else { return nil }
        let control = acts.control(for: Calls.repoRemove)
        removals[name] = control
        return control
    }

    /// The page closed: each act's answer is let go.
    public func closed() {
        for control in removals.values { control.leave() }
    }
}
