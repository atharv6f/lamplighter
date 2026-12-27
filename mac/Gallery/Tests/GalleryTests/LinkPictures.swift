// A picture of the chats, jobs and saved facts linked in a draft: their chips, a
// private one and one with a long name among them, and the line that says a
// private one needs a private chat.

import Design
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

private func choice(
    _ title: String, kind: LinkedKind = .chat, isPrivate: Bool = false
) -> LinkChoice {
    LinkChoice(
        thingKind: kind, id: title, link: title, title: title,
        at: Time(text: "2026-12-09T09:00:00Z")!, private: isPrivate)
}

@MainActor private func draft(_ choices: [LinkChoice]) -> some View {
    let links = DraftLinks()
    choices.map { DraftLink($0) }.forEach(links.add)
    return Composer(
        "Message", prompt: "Reply to Lamplighter", text: .constant("What did we say about pay?"),
        onReturn: {},
        added: { DraftLinksRow(links: links) },
        note: {
            LinksStartPrivateLine(links: links)
            LinksTooManyLine(links: links)
        },
        controls: { AddButton(added: nil, picking: nil) },
        send: { SendButton(.send, "Send", tip: "Send the message") {} })
}

@Test @MainActor func theLinksInADraft() {
    let view = whitePage {
        draft([choice("Trip to Porto"), choice("Tea is green", kind: .fact)])
        draft([
            choice("A made-up secret", isPrivate: true),
            choice("A made-up name of a chat that is much too long to fit on one chip"),
        ])
        draft((1...11).map { choice("Chat \($0)") })
    }
    expectPicture(of: view, named: "LinksInADraft", in: "blocks")
}
