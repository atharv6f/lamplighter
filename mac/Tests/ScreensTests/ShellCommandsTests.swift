// The app's menu items open their pages in the window's shell, bringing the
// window forward first; and a selectable text drawn bigger keeps its words
// and grows its type and lines by the same share.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@MainActor @Test func aMenuItemBringsTheWindowForwardAndOpensItsPage() {
    let navigation = Navigation(top: .jobs)
    var broughtForward = 0
    let commands = ShellCommands(
        navigation: { navigation }, needsYouFirst: { nil },
        bringForward: { broughtForward += 1 }, textScale: .constant(1))
    commands.open(.search)
    #expect(navigation.isSearching)
    #expect(broughtForward == 1)
}

/// The first thing that needs the owner, which a test puts there.
@MainActor private final class FirstThing {
    var page: Route?
}

@MainActor @Test func theFirstThingThatNeedsYouOpensOnlyWhileThereIsOne() {
    let navigation = Navigation(top: .memory)
    let needsYou = FirstThing()
    var broughtForward = 0
    let commands = ShellCommands(
        navigation: { navigation }, needsYouFirst: { needsYou.page },
        bringForward: { broughtForward += 1 }, textScale: .constant(1))
    commands.openWhatNeedsYou()
    #expect(navigation.current == .memory)
    let window = ChatsInOrderWindow.of(navigation, local: [:])
    #expect(window.list == .chats)
    needsYou.page = .job(JobId(rawValue: "j1"))
    commands.openWhatNeedsYou()
    #expect(navigation.current == .job(JobId(rawValue: "j1")))
    #expect(broughtForward == 2)
    // The rest is listed beside it.
    #expect(window.list == .needsYou)
}

@MainActor @Test func biggerTextKeepsItsWordsAndGrowsItsTypeAndLines() throws {
    let shown = ShownText([.shown("Made-up words")], role: .lead)
    let bigger = shown.drawn.atTextScale(1.5)
    #expect(bigger.string == shown.drawn.string)
    let before = try #require(shown.drawn.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)
    let after = try #require(bigger.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)
    #expect(after.pointSize == before.pointSize * 1.5)
    let lines = try #require(
        bigger.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)
    let canvas = try #require(
        shown.drawn.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)
    #expect(lines.minimumLineHeight == canvas.minimumLineHeight * 1.5)
    #expect(shown.drawn.atTextScale(1).isEqual(to: shown.drawn))
}
