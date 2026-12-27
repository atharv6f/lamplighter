// The offer to do the same again every week, as one line under the reply: what
// would be done, why it is offered, and the two answers.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The offer's line, with its yes and its no.
struct KeepGoingView: View {
    let offer: KeepGoingRow
    let session: SessionId
    /// The chat's sends, which the yes goes through. None on the reader.
    let sends: ChatSends?
    let context: ScreenContext
    @State private var decline: ActControl<SessionDeclineOfferParams, SessionDeclineOfferReturns>?

    init(offer: KeepGoingRow, session: SessionId, sends: ChatSends?, context: ScreenContext) {
        self.offer = offer
        self.session = session
        self.sends = sends
        self.context = context
        _decline = State(initialValue: context.acts?.control(for: Calls.sessionDeclineOffer))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ComposerNote {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    IconView(.clock, size: .size14)
                    title
                }
                Phrase(offer.why, .note)
            } actions: {
                Button(KeepGoingWords.no.text) { sayNo() }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(decline == nil)
                Button(KeepGoingWords.yes.text) {
                    guard let sends else { return }
                    Task { await sends.send(offer.yes.text, to: offer.id) }
                }
                .buttonStyle(.canvas(.ink, height: .small))
                .disabled(sends == nil)
            }
            if let decline {
                PageActAfter(control: decline, zone: context.zone) { sayNo() }
            }
        }
    }

    private var title: some View {
        HStack(alignment: .firstTextBaseline, spacing: 0) {
            Phrase(offer.title, .itemTitle)
            if let until = offer.until {
                MarkedTextView(inRow: until, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
            }
            Phrase(KeepGoingWords.mark, .itemTitle)
        }
    }

    private func sayNo() {
        guard let decline else { return }
        Task {
            await decline.press(SessionDeclineOfferParams(session: session, offer: offer.id))
        }
    }
}
