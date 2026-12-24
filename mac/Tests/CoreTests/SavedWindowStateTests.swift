// macOS writes what a window held to disk, to put it back at the next start,
// unless the window says not to. Both apps' windows say not to, and each
// opens at every start, whatever the last run left. This test reads their
// `main` files to check it, since no test here can start the owner's app.

import Foundation
import Testing

/// The text of an app's `main` file, by its path inside the package.
private func appFile(_ path: String) throws -> String {
    try String(contentsOf: packageFolder.appendingPathComponent(path), encoding: .utf8)
}

/// The scenes that open a window: a line that starts with one.
private func windowScenes(in text: String) -> Int {
    text.split(separator: "\n")
        .map { $0.trimmingCharacters(in: .whitespaces) }
        .filter { $0.hasPrefix("Window(") || $0.hasPrefix("WindowGroup(") }
        .count
}

@Test(arguments: ["App/LamplighterApp.swift", "TrialApp/TrialApp.swift"])
func everyWindowOfAnAppKeepsNoSavedState(path: String) throws {
    let text = try appFile(path)
    let windows = windowScenes(in: text)
    let turnedOff = text.components(separatedBy: ".restorationBehavior(.disabled)").count - 1
    #expect(windows > 0, "\(path) has no window")
    #expect(turnedOff == windows, "\(path)")
}

@Test(arguments: ["App/LamplighterApp.swift", "TrialApp/TrialApp.swift"])
func everyWindowOfAnAppOpensAtEachStart(path: String) throws {
    let text = try appFile(path)
    let opens = text.components(separatedBy: ".defaultLaunchBehavior(.presented)").count - 1
    #expect(opens == windowScenes(in: text), "\(path)")
}
