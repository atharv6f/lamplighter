// The picture of the card a reply's pressed link shows: its host, the whole
// address, Copy address and Open in browser. The address is made up.

import Core
import Design
import SwiftUI
import TestKit
import Testing

@testable import Screens

@Test @MainActor func aLinksCard() {
    let card = LinkCard(
        host: "docs.example.invalid",
        address: "https://docs.example.invalid/library/reading-dates.html#day-first",
        opener: WebPageOpener(OpenList(settingsFile: "/made-up/lamplighter.toml"))
    ) {}
    expectPicture(of: whitePage { card }, named: "LinkCard", in: "blocks")
}
