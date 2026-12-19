// The two starts of a chat on a repository from the home page, as "MainCode"
// and "MainReview" draw them. Working on a repository sends `code.start` with
// the first message, or `code.carry_on` when a copy from before was picked.
// A review sends `code.review` with the pull request's number and needs no
// message. Each opens the new chat once the service saved it; a start that
// did not go keeps what was typed.

import Foundation
import LinkRecords
import Observation
import Words

/// The names of what only the questions area's views hold, in a screen's
/// `local`.
public enum QuestionsLocalNames {
    /// The pull request number typed in "Review a pull request".
    public static let pullTyped = "questions.pull"
    /// Whether a chat's list of modes is drawn open.
    public static let modeOpen = "questions.mode_open"
}

/// The names a home start of this area is chosen by.
public enum QuestionsStartNames {
    /// "Work on a repository".
    public static let code = "questions.code"
    /// "Review a pull request".
    public static let review = "questions.review"
}

/// "Work on a repository": the first message, the repository and where the
/// copy starts from, or a copy from before to carry on in.
@MainActor @Observable public final class QuestionsCodeStart {
    /// What the owner typed.
    public var draft = ""
    /// Whether the chat is private. A private coding chat cannot push, and
    /// one that is not private cannot be made private later.
    public var isPrivate = false
    /// The permission mode picked in the composer. Nil: the owner's default.
    public var mode: PermissionMode?
    /// The branch or commit the copy starts from. Nil: the repository's
    /// default branch.
    public var base: String?
    /// The copy from before to carry on in, once picked. It names its own
    /// repository and where it started, and takes no mode.
    public private(set) var copy: Copy?
    @ObservationIgnored private var picked: String?
    /// The act that starts a new copy. None on the reader, which takes no
    /// act.
    public let start: ActControl<CodeStartParams, CodeStartReturns>?
    /// The act that carries on in a copy from before. None on the reader.
    public let carryOn: ActControl<CodeCarryOnParams, CodeCarryOnReturns>?
    @ObservationIgnored private let navigation: Navigation

    /// The start of the source whose act runner this is.
    public init(acts: ActRunner?, navigation: Navigation) {
        start = acts?.control(for: Calls.codeStart)
        carryOn = acts?.control(for: Calls.codeCarryOn)
        self.navigation = navigation
    }

    /// Whether there is a message to send: a draft with more than spaces.
    public var hasMessage: Bool {
        draft.contains { !$0.isWhitespace }
    }

    /// The repository the chat works on: the one picked while it is still
    /// listed, otherwise the first listed. Nil with none listed.
    public func repo(in repos: [Repo]) -> Repo? {
        repos.first { $0.name == picked } ?? repos.first
    }

    /// Picks a repository. Where to start from goes back to its default
    /// branch, and a copy from before is let go.
    public func pickRepo(_ name: String) {
        picked = name
        base = nil
        copy = nil
    }

    /// Picks a copy from before to carry on in, or nil to start a new copy.
    /// A private copy is carried on only in a private chat.
    public func pickCopy(_ copy: Copy?) {
        self.copy = copy
        if copy?.private == true { isPrivate = true }
    }

    /// Whether the private switch is held on: a private copy was picked.
    public var privateIsHeld: Bool { copy?.private == true }

    /// Sends the draft as the first message of a chat on the repository, or
    /// in the copy picked, and opens the chat once it is saved.
    public func send(repos: [Repo]) async {
        guard hasMessage else { return }
        if let copy {
            guard let carryOn else { return }
            await carryOn.press(
                CodeCarryOnParams(workspace: copy.id, private: isPrivate, text: draft))
        } else {
            guard let start, let repo = repo(in: repos) else { return }
            await start.press(
                CodeStartParams(
                    repo: repo.name, base: base, private: isPrivate, text: draft, mode: mode))
        }
        openIfStarted()
    }

    /// The owner pressed "Try again" on a start that had no answer.
    public func tryAgain() async {
        if copy != nil {
            await carryOn?.tryAgain()
        } else {
            await start?.tryAgain()
        }
        openIfStarted()
    }

    /// Opens the new chat once the service saved it, and empties the start.
    private func openIfStarted() {
        guard let session = copy == nil ? start?.result?.session : carryOn?.result?.session
        else { return }
        draft = ""
        isPrivate = false
        mode = nil
        base = nil
        copy = nil
        navigation.open(.chat(session.id))
    }
}

/// The copies a coding chat can carry on in, newest first as listed: a
/// coding copy that is ready and that no open run works in. A review's copy
/// is read only, and a copy held by a run is refused.
public func questionsCopiesToCarryOn(_ copies: [Copy]) -> [Copy] {
    copies.filter { !$0.forReview && $0.state == .ready && $0.heldBy == nil }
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

    /// The repositories a review can read: those with a name on GitHub.
    public static func reviewable(_ repos: [Repo]) -> [Repo] {
        repos.filter { $0.github != nil }
    }

    /// The repository reviewed: the one picked while it can still be
    /// reviewed, otherwise the first that can.
    public func repo(in repos: [Repo]) -> Repo? {
        let reviewable = Self.reviewable(repos)
        return reviewable.first { $0.name == picked } ?? reviewable.first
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

    /// Whether the review can start: a repository that can be reviewed, and
    /// a number.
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

/// The words of the home page's starts on a repository.
public enum QuestionsStartWords {
    /// The pill under the home page's composer, and the title of its start.
    public static let code: AppWords = "Work on a repository"
    /// Under the title.
    public static let codeLead: AppWords =
        "Lamplighter works in a copy. Your repository is not touched, and nothing is pushed without your yes."
    /// In the empty composer. The repository's name is on its chip, since
    /// the app's words never hold a record's text.
    public static let codePrompt: AppWords = "What should change in this repository?"
    /// What VoiceOver calls the composer's field.
    public static let message: AppWords = "Message"
    /// What VoiceOver calls the round button.
    public static let send: AppWords = "Send"
    /// The private switch.
    public static let privateChat: AppWords = "Private"
    /// What VoiceOver calls the repository's chip.
    public static let repositoryChip: AppWords = "Repository"
    /// Before the branch or commit on its chip: "from main".
    public static let from: AppWords = "from"
    /// What VoiceOver calls the chip of where the copy starts.
    public static let startFromChip: AppWords = "Where the copy starts"
    /// Over the list of where the copy starts.
    public static let startFrom: AppWords = "Start the copy from"
    /// The repository's default branch, before its name.
    public static let defaultBranch: AppWords = "Its default branch,"
    /// The field for another branch or commit.
    public static let branchOrCommit: AppWords = "A branch or a commit"
    /// Takes what was typed in that field.
    public static let use: AppWords = "Use it"
    /// The link under the composer that opens the copies to carry on in.
    public static let carryOn: AppWords = "Carry on in a copy from before"
    /// The link to the review's start, and the pill and title of that start.
    public static let review: AppWords = "Review a pull request"
    /// The link to the repositories in the settings.
    public static let addRepository: AppWords = "Add a repository"
    /// Over the list of copies to carry on in.
    public static let carryOnHeading: AppWords = "Carry on in a copy"
    /// In that list with nothing in it.
    public static let noCopies: AppWords = "No copy is waiting to be carried on in."
    /// Beside a copy that has read outside text.
    public static let readOutside: AppWords = "Has read outside text"
    /// Beside a private copy.
    public static let privateCopy: AppWords = "Private"
    /// The chip of the copy being carried on in, before its name.
    public static let inCopy: AppWords = "in the copy"
    /// Leaves the copy, for a new one.
    public static let newCopy: AppWords = "Start a new copy instead"
    /// Under the composer while a private copy is picked.
    public static let privateHeld: AppWords =
        "A private copy is carried on only in a private chat."
    /// In place of the composer with no repository in the settings.
    public static let noRepositories: AppWords =
        "Lamplighter codes only in the repositories in your settings, and there are none yet."
    /// Under the title of a review.
    public static let reviewLead: AppWords =
        "A review reads the change and reports what would break. It changes nothing, and posts nothing unless you ask."
    /// The row of the repository in the review's form.
    public static let repository: AppWords = "Repository"
    /// The row of the pull request's number.
    public static let pullRequest: AppWords = "Pull request"
    /// What VoiceOver calls that field, and the words in it while empty.
    public static let pullNumber: AppWords = "Pull request number"
    /// The row of the branch the change is compared with.
    public static let against: AppWords = "Against"
    /// The line under that row's title.
    public static let againstDetail: AppWords =
        "The repository's default branch, unless you name another"
    /// Over the list of branches to compare with.
    public static let compareWith: AppWords = "Compare the change with"
    /// The review's button.
    public static let startReview: AppWords = "Start the review"
    /// In place of the form with no repository that can be reviewed.
    public static let noReviewable: AppWords =
        "A review needs a repository with its name on GitHub, and none of yours has one yet."
}
