// A chat's title gives way to its window: the page is never wider than the
// window it is in, however long the first message was.

import AppKit
import Core
import Design
import SwiftUI
import Testing

@testable import Screens

@MainActor @Test func aLongTitleNeverMakesThePageWiderThanItsWindow() {
    _ = Typefaces.load()
    let long = String(repeating: "made-up words ", count: 12)
    let page = ChatPage(
        rows: [TalkRow(id: "reply", view: Text(verbatim: "Made-up reply"))],
        toEndWords: "Jump to latest"
    ) {
        RecordTextView(RecordText(long), role: .chatTitle)
    } note: {
        Text(verbatim: "Has read outside text")
    } controls: {
        IconButton(.more, "More") {}
    } composer: {
        Color.clear.frame(height: 80)
    }
    let window = CGSize(width: 500, height: 400)
    let host = NSHostingController(rootView: page)
    #expect(host.sizeThatFits(in: window).width <= window.width)
}
