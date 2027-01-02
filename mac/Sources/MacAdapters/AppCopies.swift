// A copy of the app on this Mac: its number, and opening it in the place of the
// app that runs.

import AppKit
import Foundation

/// The number a copy of the app says it has.
func versionNumber(of app: URL) -> Int? {
    let info = app.appending(path: "Contents/Info.plist").path
    guard let bytes = FileManager.default.contents(atPath: info),
        let plain = try? PropertyListSerialization.propertyList(from: bytes, format: nil)
    else { return nil }
    return ((plain as? [String: Any])?["CFBundleVersion"] as? String).flatMap { Int($0) }
}

/// Opens the app at this place, and ends this one once it is open. False when it
/// did not open.
@MainActor func openInstead(_ app: URL) async -> Bool {
    let configuration = NSWorkspace.OpenConfiguration()
    // Without it macOS brings this copy, which still runs, to the front.
    configuration.createsNewApplicationInstance = true
    guard
        (try? await NSWorkspace.shared.openApplication(at: app, configuration: configuration))
            != nil
    else { return false }
    NSApp.terminate(nil)
    return true
}
