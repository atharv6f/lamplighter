// The lines at the foot of the window for an answer that waits a few seconds
// before it is sent, each with "Undo". A yes that waited and was not sent stays
// there, and says so, until the owner puts it away. They take a row of their
// own under the page, so they never cover a card or the message box.

import Core
import Design
import SwiftUI
import Words

/// The lines for the yeses of one source that wait.
struct HeldSendsView: View {
    let held: HeldSends

    var body: some View {
        VStack(spacing: Space.related) {
            ForEach(held.all) { HeldSendLine(send: $0, held: held) }
        }
        .frame(maxWidth: PageWidth.regular.rawValue)
        .padding(.horizontal, Space.parts)
        .padding(.bottom, held.all.isEmpty ? 0 : Space.inCard)
        .frame(maxWidth: .infinity)
        .background(Palette.bg)
        // The window closed, or shows another source or a page of its own:
        // nobody sees the Undo any more, so nothing that waits is sent.
        .onDisappear { held.stopAll() }
    }
}

/// One of them: what goes out with "Undo", or that it was not sent with "OK".
private struct HeldSendLine: View {
    let send: HeldSend
    let held: HeldSends

    var body: some View {
        HStack(spacing: Space.blocks) {
            IconView(icon, size: .size16).foregroundStyle(Palette.ink3)
            FlowRow(spacing: Space.inControl) {
                Phrase(send.notSent ?? send.words, .result)
                if send.notSent == nil, let to = send.to {
                    Phrase(HeldWords.to, .result)
                    MarkedTextView(inRow: to, role: .result, outsideLabel: ShellWords.fromOutside)
                }
            }
            if send.notSent == nil {
                Button(HeldWords.undo.text) { held.undo(send.id) }
                    .buttonStyle(.canvas(.soft, height: .small))
            } else {
                Button(HeldWords.close.text) { held.seen(send.id) }
                    .buttonStyle(.canvas(.soft, height: .small))
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .contain)
        .onChange(of: send.notSent, initial: true) {
            // Its few seconds would pass before VoiceOver came to it.
            AccessibilityNotification.Announcement((send.notSent ?? send.words).text).post()
        }
    }

    private var icon: Icon {
        send.notSent != nil || send.words == HeldWords.notSent ? .close : .sendOut
    }
}
