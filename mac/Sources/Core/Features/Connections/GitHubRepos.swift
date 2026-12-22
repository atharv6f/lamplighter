// The repositories of the owner's GitHub account, as every page that shows
// them draws them: the list a new chat picks from, the one a review picks
// from, and GitHub's own page. GitHub says which there are (`repo.list`), so
// there is none to add or set up here.

import LinkRecords
import Words

/// The GitHub account, by the name its connector has.
public let gitHubServer = "github"

/// What a page has of the repositories.
public enum GitHubRepos: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// Lamplighter gave no list.
    case failed(ReadFailure)
    /// GitHub gave none, or no chat can work in a repository now, and why.
    case problem(MarkedText)
    /// GitHub is not connected.
    case notConnected
    /// The repositories, in the service's order.
    case repos([Repo])
}

/// The repositories, from the read of them.
public func gitHubRepos(_ read: ReadState<RepoListReturns>) -> GitHubRepos {
    switch read {
    case .notAsked, .loading: .loading
    case .failed(let failure): .failed(failure)
    case .loaded(let answer):
        // A problem comes first: with one, connecting GitHub would not help.
        if let problem = answer.problem {
            .problem(problem)
        } else if answer.connected {
            .repos(answer.repos)
        } else {
            .notConnected
        }
    }
}

/// The repositories whose name holds what was typed, in any case. Nothing
/// typed is every one.
public func reposNamed(_ typed: String, in repos: [Repo]) -> [Repo] {
    let wanted = typed.lowercased().filter { !$0.isWhitespace }
    guard !wanted.isEmpty else { return repos }
    return repos.filter { $0.name.lowercased().contains(wanted) }
}

/// The repositories picked for a new chat, on its composer's chip: the names
/// of one or two, and of more the first and how many others. An owner's name
/// is left out, as on the repository's own page.
public func pickedRepos(_ names: [String]) -> [MemoryPiece] {
    guard let first = names.first else { return [.words(GitHubReposWords.repository)] }
    guard names.count > 2 else {
        return [.record(RecordText(repoNames(names)))]
    }
    return [.record(RecordText(repoNames([first]))), .words(" and \(names.count - 1) more")]
}

/// The repositories' own names, without their owners', in one line.
func repoNames(_ names: [String]) -> String {
    names.map { $0.split(separator: "/").last.map(String.init) ?? $0 }.joined(separator: ", ")
}

/// Where the owner changes which repositories their token reaches.
public let gitHubTokensPage = "https://github.com/settings/personal-access-tokens"

/// The words round the repositories.
public enum GitHubReposWords {
    /// The chip with none picked.
    public static let repository: AppWords = "Repository"
    /// Over the list on GitHub's page.
    public static let repositories: AppWords = "Repositories"
    /// In the empty search box.
    public static let search: AppWords = "Search repositories"
    /// Nothing has the name typed.
    public static let noMatches: AppWords = "No matches"
    /// The token reaches none.
    public static let none: AppWords = "No repositories yet"
    /// Opens GitHub's page of the token.
    public static let choose: AppWords = "Choose repositories on GitHub"
    /// The same, beside the list.
    public static let change: AppWords = "Change on GitHub"
    /// At the right of a repository only some people see.
    public static let isPrivate: AppWords = "Private"
    /// At the right of any other.
    public static let isPublic: AppWords = "Public"
    /// Under the list once no more can be picked.
    public static let most: AppWords = "A chat can use up to \(mostRepos) repositories"
    /// The account to connect.
    public static let gitHub: AppWords = "GitHub"
    /// Under the composer of a private chat with a repository picked.
    public static let privateCannotPush: AppWords = "Private chats can't push to GitHub"
}
