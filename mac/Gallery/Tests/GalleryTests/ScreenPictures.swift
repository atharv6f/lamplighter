// A picture of each screen and each state that has a fixture: the whole
// window drawn from the fixture's records put straight into a store, at the
// size of the canvas's picture. A new fixture gets its picture here with no
// new code, but for the states the UI test pictures.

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

@MainActor private func expectWindow(_ file: String, in folder: String) throws {
    let fixture = try Fixture(
        contentsOf: fixturesFolder.appendingPathComponent(folder).appendingPathComponent(file))
    let window = ShellWindow.picture(of: fixture.pictureFrame())
        .frame(height: CGFloat(fixture.app.height))
    // Named by the file, so a second state of one screen ("Memory.open")
    // keeps a picture of its own beside the screen's ("Memory").
    let name = URL(fileURLWithPath: file).deletingPathExtension().lastPathComponent
    expectPicture(of: window, width: CGFloat(fixture.app.width), named: name, in: folder)
}

@MainActor @Test(arguments: fixtures(in: "screens")) func aPictureOfEachScreen(_ file: String)
    throws
{
    try expectWindow(file, in: "screens")
}

/// A menu wider than a narrow page draws itself narrower and stays inside it.
@MainActor @Test func aPictureOfTheUsageCalendarInANarrowWindow() throws {
    let fixture = try Fixture(
        contentsOf: fixturesFolder.appendingPathComponent("screens/SetUsage.calendar.json"))
    let window = ShellWindow.picture(of: fixture.pictureFrame()).frame(height: 900)
    // The window can hardly be made narrower: its page and side menu need 720.
    expectPicture(of: window, width: 740, named: "SetUsage-calendar, narrow", in: "states")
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
    try expectWindow(file, in: "states")
}
