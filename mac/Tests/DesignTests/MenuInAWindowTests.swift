// A menu is seen whole in a real window wherever its control stands: under a
// short talk or the end of a long one, in the card over a chat's message box,
// and in the foot of another page. Under a short talk it opens close to its
// control, near the top of the page.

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

/// Where the whole menu of a page shows in its window, from the foot up, or nil
/// when it is not there or a part of it is cut off. The window is never shown,
/// and the menu is given a while to come to its place.
@MainActor private func placeOfTheWholeMenu(_ page: some View) async throws -> CGRect? {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 800, height: 700), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page)
    for _ in 0..<50 {
        window.contentView?.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    guard let menu = entries(under: window.contentView) else { return nil }
    let place = menu.convert(menu.bounds, to: nil)
    // AppKit doesn't say that a scroll view cuts off what runs out of it.
    let cut = menu.enclosingScrollView.map { $0.convert($0.bounds, to: nil) } ?? .infinite
    let inWindow = CGRect(x: 0, y: 0, width: 800, height: 700)
    let room = inWindow.intersection(cut).insetBy(dx: -1, dy: -1)
    return abs(place.height - 190) < 0.5 && room.contains(place) ? place : nil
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
    #expect(try await placeOfTheWholeMenu(MadeUpChatPage(rows: rows, isInTheCard: false)) != nil)
}

@MainActor @Test func aMenuInTheCardOverTheMessageBoxIsSeenWhole() async throws {
    #expect(try await placeOfTheWholeMenu(MadeUpChatPage(rows: 2, isInTheCard: true)) != nil)
}

@MainActor @Test func aMenuInTheFootOfAPageIsSeenWhole() async throws {
    let page = PlacePage("Made-up page", foot: { OpenControl() }) {
        Text(verbatim: "Made-up row")
    }
    #expect(try await placeOfTheWholeMenu(page) != nil)
}

/// The head of the page takes about 60 points, the room over the talk 24, and
/// the menu opens 40 under the top of its control.
@MainActor @Test func aShortTalkStartsUnderTheHead() async throws {
    let menu = try #require(
        try await placeOfTheWholeMenu(MadeUpChatPage(rows: 0, isInTheCard: false)))
    #expect(700 - menu.maxY < 160)
}
