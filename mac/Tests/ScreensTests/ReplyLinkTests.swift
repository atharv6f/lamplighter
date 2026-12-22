// A reply's link words carry their checked address for the card, show it
// when the pointer rests on them, and any other words carry none.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@MainActor private func drawn(_ text: String) throws -> NSAttributedString {
    let blocks = try #require(
        formattedReply(MarkedText(text: text, source: .model, unseen: [], cut: false)))
    return ShownText(run: blocks, roles: ReplyRoles.chatReply, ground: .day).drawn
}

@MainActor @Test func linkWordsCarryTheirAddressAndShowIt() throws {
    let text = try drawn("See [the guide](https://example.invalid/guide) now.")
    let words = (text.string as NSString).range(of: "the guide")
    var range = NSRange()
    let link = text.attribute(.link, at: words.location, effectiveRange: &range) as? ReplyLink
    #expect(link?.address == "https://example.invalid/guide")
    #expect(range == words)
    #expect(
        text.attribute(.toolTip, at: words.location, effectiveRange: nil) as? String
            == "https://example.invalid/guide")
    #expect(text.string == "See the guide now.")
}

@MainActor @Test func aLinkThatFailsTheCheckCarriesNothing() throws {
    let text = try drawn("See [the guide](javascript:made-up) now.")
    var linked = false
    text.enumerateAttribute(.link, in: NSRange(location: 0, length: text.length)) { value, _, _ in
        if value != nil { linked = true }
    }
    #expect(!linked)
    #expect(text.string.contains("javascript:made-up"))
}

/// The text view SwiftUI makes for a text on a page that says whether it is
/// a private chat.
@MainActor private func viewOnAPage(inPrivateChat: Bool) throws -> SelectableTextView {
    let text = ShownText([.shown("Made up")], role: .itemDetail)
    let page = NSHostingView(
        rootView: SelectableText(shown: text).environment(\.inPrivateChat, inPrivateChat))
    page.frame = CGRect(x: 0, y: 0, width: 300, height: 40)
    page.layoutSubtreeIfNeeded()
    func found(in view: NSView) -> SelectableTextView? {
        if let view = view as? SelectableTextView { return view }
        return view.subviews.lazy.compactMap(found).first
    }
    return try #require(found(in: page))
}

@MainActor @Test func aTextKnowsWhetherItsChatIsPrivate() throws {
    // Its links' card opens nothing in a private chat.
    #expect(try viewOnAPage(inPrivateChat: true).inPrivateChat)
    #expect(try !viewOnAPage(inPrivateChat: false).inPrivateChat)
}
