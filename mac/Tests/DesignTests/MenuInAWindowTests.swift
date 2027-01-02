// A menu is seen whole in a real window wherever its control stands: under a
// short talk or the end of a long one, in the card over a chat's message box,
// and in the foot of another page.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// What the made-up menu holds: a view of AppKit's, which can say how much of
/// itself is not cut off.
private final class MadeUpEntriesView: NSView {}

private struct MadeUpEntries: NSViewRepresentable {
    func makeNSView(context: Context) -> MadeUpEntriesView { MadeUpEntriesView() }
    func updateNSView(_ view: MadeUpEntriesView, context: Context) {}
}

/// A control whose menu is open.
private struct OpenControl: View {
    var body: some View {
        Text(verbatim: "Made-up control").frame(height: 32)
            .menuOverPage(isOpen: true, edge: .leading) {
                MadeUpEntries().frame(width: 200, height: 190)
            }
    }
}

/// A chat with so many rows over its control, which stands under the newest of
/// them or in the card over the message box.
private struct MadeUpChatPage: View {
    let rows: Int
    let isInTheCard: Bool

    var body: some View {
        ScrollViewReader { proxy in
            ChatPage(scroll: proxy, toEndWords: "Jump to latest") {
                Text(verbatim: "Made-up chat")
            } controls: {
                EmptyView()
            } talk: {
                ForEach(0..<rows, id: \.self) { Text(verbatim: "Made-up row \($0)") }
                if !isInTheCard { OpenControl() }
            } above: {
                if isInTheCard { OpenControl() }
            } composer: {
                Color.clear.frame(height: 100)
            }
        }
    }
}

/// Opens a page in a window that is never shown, and waits for its menu to be
/// there whole. The menu is given a while to come to its place.
@MainActor private func showsTheWholeMenu(_ page: some View) async throws -> Bool {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 800, height: 700), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page)
    for _ in 0..<50 {
        window.contentView?.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    guard let menu = entries(under: window.contentView) else { return false }
    let seen = menu.convert(menu.visibleRect, to: nil)
    return menu.bounds.height == 190 && seen.height >= 189
        && CGRect(x: 0, y: 0, width: 800, height: 700).insetBy(dx: -1, dy: -1).contains(seen)
}

@MainActor private func entries(under view: NSView?) -> MadeUpEntriesView? {
    guard let view else { return nil }
    if let menu = view as? MadeUpEntriesView { return menu }
    for inner in view.subviews {
        if let menu = entries(under: inner) { return menu }
    }
    return nil
}

/// The talk is shorter than its window, fills it nearly, or is longer.
@MainActor @Test(arguments: [0, 1, 4, 8, 9, 10, 11, 12, 40])
func aMenuUnderAnAnswerIsSeenWhole(rows: Int) async throws {
    #expect(try await showsTheWholeMenu(MadeUpChatPage(rows: rows, isInTheCard: false)))
}

@MainActor @Test func aMenuInTheCardOverTheMessageBoxIsSeenWhole() async throws {
    #expect(try await showsTheWholeMenu(MadeUpChatPage(rows: 2, isInTheCard: true)))
}

@MainActor @Test func aMenuInTheFootOfAPageIsSeenWhole() async throws {
    let page = PlacePage("Made-up page", foot: { OpenControl() }) {
        Text(verbatim: "Made-up row")
    }
    #expect(try await showsTheWholeMenu(page))
}
