// Where one act is, as the control that sent it draws it.

import LinkRecords

/// The state of a control's act.
public enum ActState: Sendable, Equatable {
    /// Nothing was pressed yet.
    case ready
    /// The act is on its way, and no answer has come.
    case sending
    /// The service asks the owner to confirm, with this challenge.
    case confirming(Challenge)
    /// The Mac's check asks the owner for a proof: Touch ID, the Mac's
    /// password, or a touch for this Mac's key.
    case proving
    /// The owner said yes, and it waits a few seconds in which they can take
    /// it back. Nothing has left the app.
    case held
    /// No answer came: the link dropped, or 30 seconds passed. Whether the
    /// service saved the act is not known.
    case notConfirmed
    /// The service did it. The client had applied the answer first.
    case done
    /// The service refused, or its answer could not be read.
    case refused(ActRefusal)
    /// The act ended with nothing more to send, for the reason given.
    case ended(ActEnd)

    /// Whether the screen reads its reads again, so the owner sees what is
    /// true: after an act was forgotten with no answer, and after a refusal
    /// whose table entry says so.
    public var screenReadsAgain: Bool {
        switch self {
        case .ended(.forgotten): true
        case .refused(let refusal):
            switch refusal.shows {
            case .changedSinceShown, .readAgainAndMessage, .notKnownWhetherDone, .doneThenFailed:
                true
            case .message, .messageAndTryAgain, .startAgain, .workGoingOn, .didNotWork: false
            }
        case .ready, .sending, .confirming, .proving, .held, .notConfirmed, .done, .ended: false
        }
    }

    /// Whether somebody else changed the same thing since it was shown, and
    /// nothing was saved.
    var foundItChanged: Bool {
        guard case .refused(let refusal) = self else { return false }
        return refusal.refusal?.reason == "changed_since_shown"
    }

    /// Whether the act is at an end, so the control takes a new press.
    public var isAtAnEnd: Bool {
        switch self {
        case .ready, .done, .refused, .ended: true
        case .sending, .confirming, .proving, .held, .notConfirmed: false
        }
    }
}

/// Why an act ended without an answer of its own.
public enum ActEnd: Sendable, Equatable {
    /// Nothing was sent: the act may not be sent now.
    case notSent
    /// The owner cancelled the challenge, or took a yes back in the seconds
    /// it waited.
    case cancelled
    /// The owner left the page.
    case left
    /// The challenge, or the strong question, ran out by the app's clock.
    case ranOut
    /// The link dropped while the Mac's check asked for a proof, or while
    /// the yes waited.
    case linkDropped
    /// The record under the card changed while the Mac's check asked for a
    /// proof, or while the yes waited.
    case recordChanged
    /// The act was forgotten with no answer: the owner pressed "See what was
    /// saved", or "Try again" was offered for its whole time. The screen
    /// reads its reads again, so the owner sees what is true.
    case forgotten
}

/// A refusal, with what its screen does with it.
public struct ActRefusal: Sendable, Equatable {
    /// The service's refusal. Nil when the answer could not be read.
    public let refusal: ErrorData?
    /// What the screen shows, from the table of answers.
    public let shows: RefusalShows
    /// Whether the refusal's kind is `fatal`, so the screen adds the line
    /// that Lamplighter hit a fault.
    public let isFault: Bool
}

/// What a screen shows for a refusal its own call does not draw in its own
/// way.
public enum RefusalShows: Sendable, Equatable {
    /// The message, and nothing to press.
    case message
    /// The message and "Try again", which is a new press.
    case messageAndTryAgain
    /// The screen reads its reads again and shows the message above the new
    /// state. Nothing is sent again.
    case changedSinceShown
    /// The screen reads its reads again and shows the message.
    case readAgainAndMessage
    /// The message. The owner starts again from the first press.
    case startAgain
    /// The message, which names the chats at work, with a control that
    /// opens the working chat and "Try again".
    case workGoingOn
    /// "This did not work", with the message. The runner logged a fault of
    /// the app's own.
    case didNotWork
    /// The screen reads its reads again, then says it is not known whether
    /// this happened, with the message when there is one.
    case notKnownWhetherDone
    /// The screen reads its reads again, then shows the message: the change
    /// was made and something after it failed.
    case doneThenFailed
}
