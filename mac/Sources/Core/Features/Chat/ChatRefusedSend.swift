// What stands above a chat's composer after the service refused a message:
// the lines the table of answers gives any refused act, the fault line
// included, and, at the day's cap, the way to raise it. The composer draws
// its own refusal, so without this it showed the message alone.

import LinkRecords

/// The lines above the composer after a refused send.
public struct ChatRefusedSend: Sendable, Equatable {
    /// The lead, the message, the fault line and the presses, as under any
    /// control whose act was refused.
    public let after: ActAfter
    /// Whether the day's cap refused the message and nothing was saved, so
    /// "Raise today's cap" stands under it, where the gate opens the usage
    /// settings. A message saved before its run ended at the cap is drawn
    /// by its run, whose ending offers the same.
    public let offersTheCap: Bool
}

/// The reason the service gives a message refused at the day's cap.
private let capReached = "cap_reached"

/// The lines above the composer for a send's refusal.
func chatRefusedSend(_ refused: ActRefusal) -> ChatRefusedSend {
    let savedNothing = refused.refusal?.effect == FailureEffect.none
    return ChatRefusedSend(
        after: refusedAfter(refused),
        offersTheCap: refused.refusal?.reason == capReached && savedNothing)
}
