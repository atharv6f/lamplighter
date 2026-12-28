// The one line under a reply that offers to do the same again every week. It
// comes from the service, once, after the owner asked the same on three weeks.
// A yes is a message of theirs, and the job it leads to asks on its own card.

import LinkRecords
import Words

/// An offer to keep going, as the chat draws it.
public struct KeepGoingRow: Sendable, Equatable {
    /// The offer's id, which both answers name.
    public let id: ItemId
    /// "Keep doing this every Friday", and " until " when something ends it.
    public let title: AppWords
    /// What ends it.
    public let until: MarkedText?
    /// "You've asked on 3 Fridays".
    public let why: AppWords
    /// The message that says yes.
    public let yes: MarkedText

    /// Nil for a day of the week this app does not know.
    init?(_ offer: RepeatOffer) {
        guard let day = weekdays.first(where: { $0.text == offer.weekday }) else { return nil }
        id = offer.id
        title = "Keep doing this every " + day + (offer.until == nil ? "" : " until ")
        until = offer.until
        why = "You've asked on " + countWords(offer.times) + " " + day + "s"
        yes = offer.yes
    }
}

/// The words of the two answers.
public enum KeepGoingWords {
    /// The yes.
    public static let yes: AppWords = "Keep going with this"
    /// The no, after which the same is not offered again.
    public static let no: AppWords = "Not now"
    /// After the title.
    public static let mark: AppWords = "?"
}

private let weekdays: [AppWords] = [
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
]

/// The offer's row, last in the chat. None once a message of the owner's is on
/// its way, or while a run works.
func keepGoingRow(_ input: ChatRowsInput) -> [ChatRow] {
    guard let offer = input.session.offer, input.session.state == .idle,
        input.sends.isEmpty, input.waiting.isEmpty, let row = KeepGoingRow(offer)
    else { return [] }
    return [.keepGoing(row)]
}
