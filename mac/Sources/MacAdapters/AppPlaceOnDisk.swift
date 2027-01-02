// Where the app that runs lies on this Mac's disk, and moving it into the
// Applications folder or to the Trash.

import AppKit
import Foundation
import Ports

/// The place of an installed app.
public struct AppPlaceOnDisk: AppPlace {
    private let app: URL
    /// The Applications folders, the one to move to first.
    private let folders: [URL]
    private let endTheOthers: @Sendable () async -> Void
    private let open: @Sendable (URL) async -> Bool

    /// The place of the app that runs.
    public init() {
        self.init(
            app: Bundle.main.bundleURL,
            folders: [
                URL(fileURLWithPath: "/Applications"),
                URL.homeDirectory.appending(path: "Applications"),
            ], endTheOthers: { await endOtherCopies() }, open: { await openInstead($0) })
    }

    /// With everything replaced that is this Mac's, for a test.
    init(
        app: URL, folders: [URL], endTheOthers: @escaping @Sendable () async -> Void,
        open: @escaping @Sendable (URL) async -> Bool
    ) {
        self.app = app
        self.folders = folders
        self.endTheOthers = endTheOthers
        self.open = open
    }

    /// By its path. The one macOS shows a downloaded app under is elsewhere.
    public func isInApplications() -> Bool {
        let path = app.standardizedFileURL.path
        return folders.contains { path.hasPrefix($0.path + "/") }
    }

    /// Copies, checks the copy, and puts it in place at once.
    public func moveToApplications() async -> Bool {
        guard let folder = folderToWrite() else { return false }
        let place = folder.appending(path: "Lamplighter.app")
        // Another app that happens to have this name is the owner's to move.
        let isTaken = FileManager.default.fileExists(atPath: place.path)
        guard !isTaken || bundleId(of: place) == bundleId(of: app) else { return false }
        await endTheOthers()
        // Dragged in by hand an older one is no newer one's replacement.
        if await isNewer(place) { return await open(place) }
        guard await putCopy(at: place) else { return false }
        return await open(place)
    }

    /// Moves it there by macOS, so the owner can put it back.
    @MainActor public func moveToTrash() async -> Bool {
        guard (try? await NSWorkspace.shared.recycle([app])) != nil else { return false }
        NSApp.terminate(nil)
        return true
    }

    /// The Mac's own folder for an owner who may write to it, and otherwise the
    /// one in their home folder.
    private func folderToWrite() -> URL? {
        let files = FileManager.default
        if let open = folders.first(where: { files.isWritableFile(atPath: $0.path) }) {
            return open
        }
        guard let last = folders.last else { return nil }
        let made: Void? = try? files.createDirectory(at: last, withIntermediateDirectories: true)
        return made == nil ? nil : last
    }

    private func isNewer(_ other: URL) async -> Bool {
        guard let theirs = versionNumber(of: other), let ours = versionNumber(of: app) else {
            return false
        }
        guard theirs > ours else { return false }
        return await hasSigner(of: app, other)
    }

    private func putCopy(at place: URL) async -> Bool {
        let files = FileManager.default
        guard
            let beside = try? files.url(
                for: .itemReplacementDirectory, in: .userDomainMask,
                appropriateFor: place.deletingLastPathComponent(), create: true)
        else { return false }
        defer { try? files.removeItem(at: beside) }
        let fresh = beside.appending(path: place.lastPathComponent)
        do {
            try files.copyItem(at: app, to: fresh)
            // The owner let this app open. Its copy is checked to be the same
            // one before macOS is told not to ask about it again.
            guard await hasSigner(of: app, fresh) else { return false }
            takeOffDownloadMark(fresh)
            if files.fileExists(atPath: place.path) {
                _ = try files.replaceItemAt(place, withItemAt: fresh)
            } else {
                try files.moveItem(at: fresh, to: place)
            }
        } catch { return false }
        return true
    }

    /// With the mark macOS would run the app from a hidden place again.
    private func takeOffDownloadMark(_ app: URL) {
        let inside = FileManager.default.enumerator(atPath: app.path)?.compactMap { $0 as? String }
        for path in [app.path] + (inside ?? []).map({ app.path + "/" + $0 }) {
            removexattr(path, "com.apple.quarantine", XATTR_NOFOLLOW)
        }
    }
}
