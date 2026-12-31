// The words of what needs the owner: the group in the side menu, and the card
// on the page of the chat, the job or the account that waits.

import Foundation
import Words

/// The words of what needs the owner.
public enum NeedsYouWords {
    /// Over the group, and on each card.
    public static let needsYou: AppWords = "Needs you"
    /// Shows the rows past the first five.
    public static func more(_ count: Int) -> AppWords { countWords(count) + " more" }
    /// Puts a thing off until tomorrow morning.
    public static let later: AppWords = "Later"
    /// In place of the card of a thing put off, before the way to bring it
    /// back.
    public static func comesUpAgain(_ at: Date, now: Date, zone: DrawingZone) -> AppWords {
        "This comes up again " + dueInSentence(at, now: now, in: zone) + ". "
    }
    /// Brings back now a thing that was put off.
    public static let bringBack: AppWords = "Bring it back"
    /// Takes a run's card away, once the owner has seen to it.
    public static let done: AppWords = "Done"
    /// Starts a chat's failed run again.
    public static let runAgain: AppWords = "Run it again"

    /// The name of what waits in no chat, job or account.
    static let lamplighter: AppWords = "Lamplighter"
    /// A question whose words the app has not read yet.
    static let asks: AppWords = "Has a question"
    /// A chat whose last run failed.
    static let answerFailed: AppWords = "The last answer failed"
    /// A job with a failed run, which stands here also once it has run again.
    static let runFailed: AppWords = "A run failed"
    /// A job whose last run said it couldn't do its work.
    static let runUnfinished: AppWords = "The last run couldn't finish"
    /// A job whose last run said that the words which end it hold.
    static let saysItIsFinished: AppWords = "Says it's finished"
    /// An account whose tools are not used until the owner looks at them.
    static let toolsChanged: AppWords = "Look at what changed"
    /// An account whose sign-in ended.
    static let signInAgain: AppWords = "Sign in again"
    /// A message kept in safe mode.
    static let messageKept: AppWords = "Your message waits for safe mode to end"
}
