// Pictures of a chat's parts: the question card, the line of a question that
// ended, the messages and the composer, on the page's white and
// on the dark ground. Every word is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theQuestionCard() {
    let view = whitePage {
        ApprovalCard {
            Phrase("Send email?", .askTitle)
        } menu: {
            IconView(.more, size: .size18)
        } content: {
            Phrase("To sam@example.com", .pairValue)
            Phrase("Subject: Invoices for March", .pairValue)
        } actions: {
            ApprovalButtons {
                Button("Edit") {}.buttonStyle(.canvas(.soft))
                    .padding(.leading, -Space.inCard)
            } answers: {
                Button("Don't send") {}.buttonStyle(.canvas(.line))
                Button("Send") {}.buttonStyle(.canvas(.ink))
            }
        }
        ApprovalCard {
            Phrase("Delete permanently?", .askTitle)
        } content: {
            TickRow(isOn: .constant(true)) { Phrase("Draft: Invoices for March", .pairValue) }
            TickRow(isOn: .constant(false)) { Phrase("Draft: Invoices for April", .pairValue) }
        } actions: {
            ApprovalButtons {
                Button("Cancel") {}.buttonStyle(.canvas(.line))
                Button("Delete") {}.buttonStyle(.canvas(.delete))
            }
        }
        AskedLine {
            Text(verbatim: "Send this email")
        } how: {
            Text(verbatim: "Sent at 14:02")
        }
        // An action longer than the column wraps beside its dot.
        AskedLine {
            Text(
                verbatim:
                    "Send the email to sam@example.com, ann@example.com and lee@example.com"
                    + " with the invoices for March, April and May, and the totals of each")
        } how: {
            Text(verbatim: "Sent at 14:05")
        }
    }
    expectPicture(of: view, named: "Question card", in: "blocks")
}

@Test @MainActor func theMessages() {
    let view = whitePage { talk }
    expectPicture(of: view, named: "Messages", in: "blocks")
}

@Test @MainActor func theMessagesAtNight() {
    let view = VStack(alignment: .leading, spacing: 20) { talk }
        .padding(24)
        .background(Palette.night)
        .environment(\.ground, .night)
    expectPicture(of: view, named: "Messages at night", in: "blocks")
}

@Test @MainActor func theComposer() {
    let view = whitePage {
        composers(chips: Button("site-tools") {}.buttonStyle(.chip))
    }
    expectPicture(of: view, named: "Composer", in: "blocks")
}

@Test @MainActor func theComposerAtNight() {
    // The canvas draws a chip on the day's ground only.
    let view = VStack(spacing: 20) { composers(chips: EmptyView()) }
        .padding(24)
        .background(Palette.night)
        .environment(\.ground, .night)
    expectPicture(of: view, named: "Composer at night", in: "blocks")
}

@MainActor @ViewBuilder private var talk: some View {
    OwnerMessage { Text(verbatim: "Add up the invoices for March, please.") }
    Reply {
        Text(verbatim: "The March invoices come to 121.00 across four files.")
        Text(verbatim: "I wrote the totals to totals.md.")
    }
    ProofLine((kind: .fail, words: "Failed its check")) {
        Text(verbatim: "Used the skill add-up")
    }
    AnswerCard {
        TileRow {
            Tile(.edit, .own)
        } title: {
            Phrase("totals.md", TextRole(.body, Palette.ink))
        } detail: {
            Phrase("Changed", .itemDetail)
        } trailing: {
            Button("Undo") {}.buttonStyle(.canvas(.soft))
        }
    }
}

/// The composers, with the chips given in the one that adds to a run.
@MainActor @ViewBuilder private func composers(chips: some View) -> some View {
    Composer("Message", prompt: "Reply to Lamplighter", text: .constant(""), onReturn: {}) {
        Button("Auto") {}.buttonStyle(.modeControl)
    } send: {
        SendButton(.send, "Send", tip: "Send the message") {}
    }
    Composer("Message", prompt: "Add to this while it works", text: .constant(""), onReturn: {}) {
        Button("Auto") {}.buttonStyle(.modeControl)
        chips
    } send: {
        SendButton(.stop, "Stop", tip: "Stop the work") {}
    }
    Composer(
        "Message", prompt: "Start Lamplighter to send a message", text: .constant(""), onReturn: {}
    ) {
        Button("Auto") {}.buttonStyle(.modeControl)
    } send: {
        SendButton(.send, "Send", tip: "Send the message") {}
    }
    .disabled(true)
}
