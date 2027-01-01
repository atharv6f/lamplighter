// The words of checks: small jobs that only read and tell the owner, each in the
// chat it was set up in.

import Words

/// The words of a check's card, its row in the chat and its list.
public enum CheckWords {
    /// Over the list at the foot of the page of jobs.
    public static let checks: AppWords = "Checks"
    /// Under a check's name in its chat.
    public static let alsoInJobs: AppWords = "Also in Jobs, with your other checks"
    /// In the list, while a check has said nothing.
    public static let nothingYet: AppWords = "Nothing yet"
    /// The title of the card that asks about a new check.
    public static let startThis: AppWords = "Start this check?"
    /// The yes to a new check.
    public static let start: AppWords = "Start"
    /// The yes to a change that turns one back on.
    public static let turnOn: AppWords = "Turn on"
    /// The yes to any other change of one.
    public static let change: AppWords = "Update"
    /// The yes to a change that ends one.
    public static let end: AppWords = "End it"
    /// Stops a check until the owner says so.
    public static let pause: AppWords = "Pause"
    /// Lets it go on.
    public static let resume: AppWords = "Resume"
    /// Lets one that has ended go on.
    public static let startAgain: AppWords = "Start it again"
    /// A check that is paused with no day to go on again.
    public static let paused: AppWords = "Paused"
    /// A check that is over.
    public static let ended: AppWords = "Finished"
    /// The question once what ends a check has come.
    public static let looksFinished: AppWords = "This looks finished"
    /// Has it go on all the same.
    public static let keepGoing: AppWords = "Keep going"
    /// Beside how often it would have told the owner.
    public static let lastMonth: AppWords = "Last month"
    /// Sends the word the owner wrote in place of one on the card.
    public static let save: AppWords = "Save"
    /// The no to each of them. It closes a field of the card again, too.
    public static let cancel: AppWords = "Cancel"
    /// Before the address behind the name of a sender or a page.
    public static let address: AppWords = "Its address: "
    /// Over the field, before the word it stands for.
    public static let insteadOf: AppWords = "Instead of "
    /// On the page of a job that is a check, which has no page.
    public static let livesInAChat: AppWords = "This check lives in the chat where you set it up."
    /// Opens that chat.
    public static let openItsChat: AppWords = "Open its chat"

    /// In the question before chats that have checks are deleted.
    static func stop(_ checks: Int, with chats: Int) -> AppWords {
        switch (checks, chats) {
        case (1, 1): "Its check stops too."
        case (_, 1): "Its checks stop too."
        case (1, _): "A check in them stops too."
        default: "The checks in them stop too."
        }
    }

    /// What the press that turns a check off or on says.
    public static func turn(_ power: CheckPower) -> AppWords {
        switch power {
        case .on: pause
        case .paused: resume
        case .ended: startAgain
        }
    }

    /// How often a check would have told the owner last month.
    public static func wouldHaveTold(_ times: Int) -> AppWords {
        switch times {
        case 0: "It would have told you nothing"
        case 1: "It would have told you once"
        case 2: "It would have told you twice"
        default: "It would have told you " + countWords(times) + " times"
        }
    }
}
