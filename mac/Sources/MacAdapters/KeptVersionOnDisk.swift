// The last version of the app that worked, kept on this Mac's disk, and the
// record of which versions worked.

import Foundation
import Ports

/// Reads the record the service writes in `~/Library/Application Support`, and
/// keeps a copy of the app beside it.
public struct KeptVersionOnDisk: KeptVersion {
    private let folder: URL
    private let app: URL
    private let number: Int
    private let open: @Sendable (URL) async -> Void

    /// The kept version of the app that runs, with its number.
    public init(number: Int) {
        self.init(
            folder: URL.applicationSupportDirectory.appending(path: "Lamplighter-handtest"),
            app: Bundle.main.bundleURL, number: number, open: { _ = await openInstead($0) })
    }

    /// With the folder, the app and what opens it replaced, for a test.
    init(
        folder: URL, app: URL, number: Int, open: @escaping @Sendable (URL) async -> Void
    ) {
        self.folder = folder
        self.app = app
        self.number = number
        self.open = open
    }

    // With no ".app" at its end it is no second Lamplighter for Spotlight or
    // for a click on a notification.
    private var kept: URL { folder.appending(path: "last-good-app") }

    /// What the record says now.
    public func record() async -> VersionRecord {
        VersionRecord(accepted: firstNumber(in: "accepted"), failed: firstNumber(in: "failed"))
    }

    private func firstNumber(in name: String) -> Int? {
        let bytes = FileManager.default.contents(atPath: folder.appending(path: name).path)
        let text = bytes.map { String(decoding: $0, as: UTF8.self) }
        return text?.split(whereSeparator: \.isWhitespace).first.flatMap { Int($0) }
    }

    /// Copies the app. On the Mac's own disk format the copy shares its blocks,
    /// so it takes a moment and no room.
    public func keepThisApp() async {
        guard versionNumber(of: kept) != number else { return }
        let files = FileManager.default
        let fresh = folder.appending(path: "last-good-app.new")
        try? files.removeItem(at: fresh)
        do {
            try files.copyItem(at: app, to: fresh)
            if files.fileExists(atPath: kept.path) {
                _ = try files.replaceItemAt(kept, withItemAt: fresh)
            } else {
                try files.moveItem(at: fresh, to: kept)
            }
        } catch {
            try? files.removeItem(at: fresh)
        }
    }

    /// Copies the kept app, checks the copy, puts it in this one's place and opens it.
    public func goBack(to number: Int) async {
        let files = FileManager.default
        // Beside the app, since only within one disk can the two change places
        // at once.
        guard
            let beside = try? files.url(
                for: .itemReplacementDirectory, in: .userDomainMask, appropriateFor: app,
                create: true)
        else { return }
        defer { try? files.removeItem(at: beside) }
        let fresh = beside.appending(path: app.lastPathComponent)
        do {
            try files.copyItem(at: kept, to: fresh)
            // The copy is what goes in place, so the copy is what is checked.
            guard versionNumber(of: fresh) == number, await hasSigner(of: app, fresh) else {
                return
            }
            _ = try files.replaceItemAt(app, withItemAt: fresh)
        } catch { return }
        await open(app)
    }
}
