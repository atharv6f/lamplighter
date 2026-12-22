// "Review a pull request" from the home page, as "MainReview" draws it. It
// sends `code.review` with the pull request's number, needs no message, and
// opens the new chat once the service saved it; a start that did not go
// keeps what was typed.

import Foundation
import LinkRecords
import Observation
import Words

/// The names of what only the questions area's views hold, in a screen's
/// `local`.
public enum QuestionsLocalNames {
    /// The pull request number typed in "Review a pull request".
    public static let pullTyped = "questions.pull"
    /// Whether the list of repositories in the home page's composer is drawn
    /// open.
    public static let reposOpen = "questions.repos_open"
    /// The repositories picked there.
    public static let reposPicked = "questions.repos_picked"
    /// Whether a chat's list of modes is drawn open.
    public static let modeOpen = "questions.mode_open"
}

/// The names a home start of this area is chosen by.
public enum QuestionsStartNames {
    /// "Review a pull request".
    public static let review = "questions.review"
}

/// "Review a pull request": the repository, the pull request's number, and
/// the branch it is compared with.
@MainActor @Observable public final class QuestionsReviewStart {
    /// The pull request's number as typed.
    public var pullTyped = ""
    /// The branch the change is compared with. Nil: the repository's default
    /// branch.
    public var against: String?
    @ObservationIgnored private var picked: String?
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<CodeReviewParams, CodeReviewReturns>?
    @ObservationIgnored private let navigation: Navigation

    /// The start of the source whose act runner this is.
    public init(acts: ActRunner?, navigation: Navigation) {
        control = acts?.control(for: Calls.codeReview)
        self.navigation = navigation
    }

    /// The repository reviewed: the one picked while it is still listed,
    /// otherwise the first listed.
    public func repo(in repos: [Repo]) -> Repo? {
        repos.first { $0.name == picked } ?? repos.first
    }

    /// Picks a repository. The branch compared with goes back to its
    /// default.
    public func pickRepo(_ name: String) {
        picked = name
        against = nil
    }

    /// The pull request's number, when what was typed is one: digits only,
    /// above zero.
    public var pull: Int? {
        let typed = pullTyped.trimmingCharacters(in: .whitespaces)
        guard !typed.isEmpty, typed.allSatisfy(\.isASCIIDigit), let number = Int(typed), number > 0
        else { return nil }
        return number
    }

    /// Whether the review can start: a repository, and a number.
    public func canStart(repos: [Repo]) -> Bool {
        repo(in: repos) != nil && pull != nil
    }

    /// Starts the review, and opens its chat once it is saved.
    public func start(repos: [Repo]) async {
        guard let control, let repo = repo(in: repos), let pull else { return }
        await control.press(CodeReviewParams(repo: repo.name, pull: pull, base: against))
        openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        await control?.tryAgain()
        openIfStarted()
    }

    private func openIfStarted() {
        guard let session = control?.result?.session else { return }
        pullTyped = ""
        against = nil
        navigation.open(.chat(session.id))
    }
}

extension Character {
    /// Whether it is one of the ten ASCII digits, and no other kind of digit.
    fileprivate var isASCIIDigit: Bool { ("0"..."9").contains(self) }
}

/// The words of a review's start.
public enum QuestionsStartWords {
    /// The pill under the home page's composer, and the title of its start.
    public static let review: AppWords = "Review a pull request"
    /// Under the title: what a review sends out.
    public static let reviewLead: AppWords = "Nothing is posted on GitHub unless you ask"
    /// The row of the repository in the review's form.
    public static let repository: AppWords = "Repository"
    /// The row of the pull request's number.
    public static let pullRequest: AppWords = "Pull request"
    /// What VoiceOver calls that field, and the words in it while empty.
    public static let pullNumber: AppWords = "Pull request number"
    /// The row of the branch the change is compared with.
    public static let against: AppWords = "Against"
    /// Over the list of branches to compare with.
    public static let compareWith: AppWords = "Compare the change with"
    /// The repository's default branch, before its name.
    public static let defaultBranch: AppWords = "Its default branch,"
    /// The field for another branch or commit.
    public static let branchOrCommit: AppWords = "A branch or a commit"
    /// Takes what was typed in that field.
    public static let use: AppWords = "Use it"
    /// The review's button.
    public static let startReview: AppWords = "Start the review"
}
