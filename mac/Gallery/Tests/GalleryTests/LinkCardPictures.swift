// Pictures of the card a reply's pressed link shows: its host, the whole
// address, Copy address and Open in browser; and in a private chat, Copy
// address alone with the line that says why. The address is made up.

import Core
import Design
import SwiftUI
import TestKit
import Testing

@testable import Screens

@MainActor private func card(isPrivate: Bool) -> some View {
    LinkCard(
        host: "docs.example.invalid",
        address: "https://docs.example.invalid/library/reading-dates.html#day-first",
        opener: WebPageOpener(OpenList(settingsFile: "/made-up/lamplighter.toml")),
        isPrivate: isPrivate
    ) {}
}

@Test @MainActor func aLinksCard() {
    expectPicture(of: whitePage { card(isPrivate: false) }, named: "LinkCard", in: "blocks")
}

@Test @MainActor func aLinksCardInAPrivateChat() {
    expectPicture(
        of: whitePage { card(isPrivate: true) }, named: "LinkCardPrivate", in: "blocks")
}
