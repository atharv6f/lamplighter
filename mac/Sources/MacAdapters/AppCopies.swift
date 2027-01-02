// Copies of the app on this Mac: the number of one, opening one in the place of
// the app that runs, and ending the others that run.

import AppKit
import Foundation

/// The number a copy of the app says it has.
func versionNumber(of app: URL) -> Int? {
    says("CFBundleVersion", app).flatMap { Int($0) }
}

/// The id an app says it has, which every version of one app shares.
func bundleId(of app: URL) -> String? { says("CFBundleIdentifier", app) }

// Read from the file itself, since `Bundle` remembers what was at a place before.
private func says(_ key: String, _ app: URL) -> String? {
    let info = app.appending(path: "Contents/Info.plist").path
    guard let bytes = FileManager.default.contents(atPath: info),
        let plain = try? PropertyListSerialization.propertyList(from: bytes, format: nil)
    else { return nil }
    return (plain as? [String: Any])?[key] as? String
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

/// Ends every other copy of this app that runs, which a moved one would find in
/// its way.
@MainActor func endOtherCopies() async {
    let own = NSRunningApplication.current
    guard let id = own.bundleIdentifier else { return }
    let others = NSRunningApplication.runningApplications(withBundleIdentifier: id)
        .filter { $0 != own }
    others.forEach { $0.terminate() }
    for _ in 0..<50 where others.contains(where: { !$0.isTerminated }) {
        try? await Task.sleep(for: .milliseconds(100))
    }
}
