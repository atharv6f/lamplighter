// What a control that sent an act shows under itself once the act is past
// its press: the service's message, the app's own lead words, and which
// presses are offered next, by the table of answers. A screen that draws a
// refusal of its own call in its own way does not use it for that refusal.

import LinkRecords
import Words

/// The lines under a control after its act, and the presses they offer.
public struct ActAfter: Sendable, Equatable {
    /// The app's own words first, when the case has them.
    public let lead: AppWords?
    /// The service's message, drawn as text the app did not write.
    public let message: MarkedText?
    /// Whether the line that Lamplighter hit a fault goes under the message.
    public let fault: Bool
    /// The presses offered, in the order they are drawn.
    public let offers: [ActOffer]
    /// Whether no model is chosen yet, so a screen that can open the models
    /// offers it. What the owner typed is still in its box.
    public let needsModel: Bool

    init(
        lead: AppWords? = nil, message: MarkedText? = nil, fault: Bool = false,
        offers: [ActOffer] = [], needsModel: Bool = false
    ) {
        self.lead = lead
        self.message = message
        self.fault = fault
        self.offers = offers
        self.needsModel = needsModel
    }
}

/// A press offered after an act.
public enum ActOffer: Sendable, Hashable {
    /// "Try again" after a refusal: a new press, with a new request id.
    case pressAgain
    /// "Try again" after no answer: the same act, with the same id.
    case tryAgain
    /// "See what was saved": forget the act and read again.
    case seeWhatWasSaved
    /// Open the chat that is at work, where its Stop is.
    case openWorkingChat
}

/// The reason the service gives for a message before a first model is chosen.
private let noModel = "no_model"

/// The app's words for an act past its press.
public enum ActWords {
    /// No answer came, after the one repeat, so the owner cannot tell
    /// whether the service saved it.
    public static let notConfirmed: AppWords =
        "No answer came, so it is not known whether this was saved"
    /// Why a control is off while the window reads saved history, as it
    /// does while Lamplighter is not running.
    public static let notRunning: AppWords =
        "Lamplighter is not running, so this cannot be done from here."
    /// The tooltip of a composer's round send button.
    public static let sendTip: AppWords = "Send the message. Return does the same."
    /// The tooltip of a composer's round stop button.
    public static let stopTip: AppWords = "Stop the work going on now."
    /// A refusal the runner logged as a fault of the app's own.
    public static let didNotWork: AppWords = "This did not work"
    /// The effect of a refusal is not known.
    public static let notKnownWhetherDone: AppWords = "It is not known whether this happened"
    /// Under the message of a refusal of kind `fatal`.
    public static let fault: AppWords =
        "Lamplighter hit a fault. The Status page says where its log is."
    /// The Mac's check said it cannot give the proof.
    public static let proofNotPossible: AppWords = "This Mac cannot give that confirmation now."
    /// The challenge or the strong question ran out while it was open.
    public static let ranOut: AppWords = "The time ran out. Nothing was sent."
    /// The link dropped while the Mac's check asked for a proof.
    public static let linkDropped: AppWords = "The link dropped. Nothing was sent."
    /// The record changed while the Mac's check asked for a proof.
    public static let recordChanged: AppWords = "It changed while you confirmed. Nothing was sent."

    /// Opens the settings' models, after a message no model could answer.
    public static let chooseModel: AppWords = "Choose a model"

    /// The words of a press offered.
    public static func offer(_ offer: ActOffer) -> AppWords {
        switch offer {
        case .pressAgain, .tryAgain: "Try again"
        case .seeWhatWasSaved: "See what was saved"
        case .openWorkingChat: "Open the chat at work"
        }
    }
}

/// What the control shows under itself for its act's state, or nil when it
/// shows nothing: the act is on its way, done, or ended with nothing to say.
public func actAfter(_ state: ActState, canTryAgain: Bool, proofNotPossible: Bool) -> ActAfter? {
    switch state {
    case .notConfirmed:
        return ActAfter(
            lead: ActWords.notConfirmed,
            offers: canTryAgain ? [.tryAgain, .seeWhatWasSaved] : [.seeWhatWasSaved])
    case .refused(let refusal):
        return refusedAfter(refusal)
    case .ended(let end):
        return ended(end)
    case .ready:
        // Back at rest after the Mac's check could not give the proof.
        return proofNotPossible ? ActAfter(lead: ActWords.proofNotPossible) : nil
    case .sending, .confirming, .proving, .held, .done:
        return nil
    }
}

/// The lines under a control whose act was refused. A refusal always has
/// some: at least its message.
func refusedAfter(_ refusal: ActRefusal) -> ActAfter {
    let message = refusal.refusal?.message
    let fault = refusal.isFault
    switch refusal.shows {
    case .message, .changedSinceShown, .readAgainAndMessage, .startAgain, .doneThenFailed:
        return ActAfter(
            message: message, fault: fault, needsModel: refusal.refusal?.reason == noModel)
    case .messageAndTryAgain:
        return ActAfter(message: message, fault: fault, offers: [.pressAgain])
    case .workGoingOn:
        return ActAfter(message: message, fault: fault, offers: [.openWorkingChat, .pressAgain])
    case .didNotWork:
        return ActAfter(lead: ActWords.didNotWork, message: message, fault: fault)
    case .notKnownWhetherDone:
        return ActAfter(lead: ActWords.notKnownWhetherDone, message: message, fault: fault)
    }
}

private func ended(_ end: ActEnd) -> ActAfter? {
    switch end {
    case .ranOut: ActAfter(lead: ActWords.ranOut)
    case .linkDropped: ActAfter(lead: ActWords.linkDropped)
    case .recordChanged: ActAfter(lead: ActWords.recordChanged)
    // The owner's own doing, or the screen reads again and shows what is
    // true.
    case .notSent, .cancelled, .left, .forgotten: nil
    }
}
