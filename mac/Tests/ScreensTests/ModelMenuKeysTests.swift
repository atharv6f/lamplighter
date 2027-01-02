// Down and Return pick a model from the menu beside the send button when the
// list is short, in the menu alone and where a new chat's page draws it.

import AppKit
import LinkRecords
import SwiftUI
import Testing

@testable import Core
@testable import Design
@testable import Screens

/// What the keys picked.
@MainActor private final class Picked {
    var model: ModelPick?
}

private let menu = AnswerMenu(
    model: RecordText("Made-up model one"),
    list: ModelPickList(
        groups: [
            ModelPickGroup(
                title: nil,
                rows: ["one", "two"].map { name in
                    ModelPickRow(
                        name: RecordText("Made-up model " + name),
                        place: .words(ModelPickWords.onThisMac), away: nil,
                        isChosen: name == "one", pick: .named(name))
                })
        ], isLong: false),
    canPick: true, standardName: "one", levels: [.quick, .normal],
    how: HowAnswered(thinking: .normal, answers: .normal), forNewChats: nil)

@MainActor private func openMenu(into picked: Picked) -> some View {
    AnswerMenuList(
        menu: menu, typed: .constant(""),
        actions: AnswerMenuActions(
            pick: { picked.model = $0 }, think: { _ in }, answer: { _ in },
            useForNewChats: { _ in }),
        close: {})
}

/// The page of a new chat, whose message box takes the keyboard as it opens.
private struct NewChatPage: View {
    let picked: Picked

    var body: some View {
        HomeCentre {
            Composer(
                "Message", prompt: "Made up", text: .constant(""), onReturn: {},
                controls: { EmptyView() },
                send: {
                    Text(verbatim: "Made-up model one").menuOverPage(isOpen: true) {
                        openMenu(into: picked)
                    }
                })
        }
        .composerTakesTheKeyboard()
    }
}

@MainActor private func watch(under view: NSView?) -> MenuWatchView? {
    guard let view else { return nil }
    if let watch = view as? MenuWatchView { return watch }
    for inner in view.subviews {
        if let found = watch(under: inner) { return found }
    }
    return nil
}

/// Gives the page a while to draw what changed.
@MainActor private func settle(_ window: NSWindow) async throws {
    for _ in 0..<25 {
        window.contentView?.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
}

/// Presses Down twice and Return, and says which model that picked.
@MainActor private func pickedByKeys(_ page: some View, _ picked: Picked) async throws -> ModelPick?
{
    let window = NSWindow(
        contentRect: CGRect(x: -5000, y: -5000, width: 1160, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page)
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }
    try await settle(window)
    for _ in 0..<2 {
        let keys = try #require(watch(under: window.contentView), "The menu is not there")
        #expect(
            keys.takes(MenuWatchView.down, inWindow: window.windowNumber),
            "Down went to \(String(describing: window.firstResponder))")
        try await settle(window)
    }
    let keys = try #require(watch(under: window.contentView))
    #expect(keys.press != nil, "No entry is highlighted")
    #expect(keys.takes(MenuWatchView.returnKey, inWindow: window.windowNumber))
    return picked.model
}

@MainActor @Test func theKeysPickAModelInTheMenu() async throws {
    let picked = Picked()
    #expect(try await pickedByKeys(openMenu(into: picked), picked) == .named("two"))
}

@MainActor @Test func theKeysPickAModelOnANewChatsPage() async throws {
    let picked = Picked()
    #expect(try await pickedByKeys(NewChatPage(picked: picked), picked) == .named("two"))
}
