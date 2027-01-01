// A picture of each screen and each state that has a fixture: the whole
// window drawn from the fixture's records put straight into a store, at the
// size of the canvas's picture. A new fixture gets its picture here with no
// new code, but for the states the UI test pictures.

import AppKit
import Core
import Foundation
import Screens
import SwiftUI
import TestKit
import Testing

/// The fixtures' folder, beside the gallery's.
private let fixturesFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // GalleryTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()  // Gallery
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

/// The fixtures in one of the folders, by name.
private func fixtures(in folder: String) -> [String] {
    let names = try? FileManager.default.contentsOfDirectory(
        atPath: fixturesFolder.appendingPathComponent(folder).path)
    return (names ?? []).filter { $0.hasSuffix(".json") }.sorted()
}

@MainActor private func expectWindow(
    _ file: String, in folder: String, look: NSAppearance.Name = .aqua, savedIn saved: String
) throws {
    let fixture = try Fixture(
        contentsOf: fixturesFolder.appendingPathComponent(folder).appendingPathComponent(file))
    let window = ShellWindow.picture(of: fixture.pictureFrame())
        .frame(height: CGFloat(fixture.app.height))
    // Named by the file, so a second state of one screen ("Memory.open")
    // keeps a picture of its own beside the screen's ("Memory").
    let name = URL(fileURLWithPath: file).deletingPathExtension().lastPathComponent
    expectPicture(of: window, width: CGFloat(fixture.app.width), look: look, named: name, in: saved)
}

@MainActor @Test(arguments: fixtures(in: "screens")) func aPictureOfEachScreen(_ file: String)
    throws
{
    try expectWindow(file, in: "screens", savedIn: "screens")
}

/// The screens pictured in the dark look too: between them they draw every
/// block, card, band and kind of text the app has.
private let alsoDark = [
    "Main.json", "Chat.json", "ChatAsk.json", "ChatCode.json", "Jobs.json", "Job.json",
    "Memory.json", "Skills.json", "Connections.json", "SetGeneral.json", "SetPermissions.json",
    "SetUsage.json", "MenuBar.json", "FirstModel.json", "Tour.json",
]

@MainActor @Test(arguments: alsoDark) func aPictureOfTheDarkLook(_ file: String) throws {
    try expectWindow(file, in: "screens", look: .darkAqua, savedIn: "dark")
}

/// A menu wider than a narrow page draws itself narrower and stays inside it.
@MainActor @Test func aPictureOfTheUsageCalendarInANarrowWindow() throws {
    let fixture = try Fixture(
        contentsOf: fixturesFolder.appendingPathComponent("screens/SetUsage.calendar.json"))
    let window = ShellWindow.picture(of: fixture.pictureFrame()).frame(height: 900)
    // The window can hardly be made narrower: its page and side menu need 720.
    expectPicture(of: window, width: 740, named: "SetUsage-calendar, narrow", in: "states")
}

/// The usage page with a name longer than its row in one of its lists: the
/// numbers of every row stay under their columns.
@MainActor
@Test(arguments: [
    ("SetUsage", "Fix the date test", 1440, "long chat, wide"),
    ("SetUsage", "Fix the date test", 740, "long chat"),
    ("SetUsage.byFolder", "House", 740, "long folder"),
    ("SetUsage.sixMonths", "Claude Opus 5.6", 740, "long model"),
])
func aPictureOfALongNameOnTheUsagePage(file: String, name: String, width: Int, picture: String)
    throws
{
    let long = "Compare the garden shed prices from three made-up shops, with delivery and taxes"
    let text = try String(
        contentsOf: fixturesFolder.appendingPathComponent("screens/\(file).json"), encoding: .utf8)
    let named = text.replacingOccurrences(of: "\"\(name)\"", with: "\"\(long)\"")
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(named.utf8))
    let window = ShellWindow.picture(of: fixture.pictureFrame()).frame(height: 900)
    expectPicture(
        of: window, width: CGFloat(width), named: "SetUsage, \(picture)", in: "states")
}

/// The states that show only with a read or a press in flight, which a store
/// alone cannot hold, so the gallery cannot picture them. The UI test drives
/// the trial app to those it can reach and keeps their pictures.
private let notFromAStore: Set<String> = [
    "loading.json", "read_failed.json", "act_refused.json", "act_not_confirmed.json",
    "challenge_card.json",
]

@MainActor @Test(arguments: fixtures(in: "states").filter { !notFromAStore.contains($0) })
func aPictureOfEachState(_ file: String)
    throws
{
    try expectWindow(file, in: "states", savedIn: "states")
}
