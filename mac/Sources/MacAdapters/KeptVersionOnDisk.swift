// The last version of the app that worked, kept on this Mac's disk, and the
// record of which versions worked.

import AppKit
import Foundation
import Ports
import Security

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
            folder: URL.applicationSupportDirectory.appending(path: "Lamplighter"),
            app: Bundle.main.bundleURL, number: number, open: { await Self.openInstead($0) })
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
        guard Self.number(of: kept) != number else { return }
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

    /// Checks the kept app, puts it in this one's place and opens it.
    public func goBack(to number: Int) async {
        guard Self.number(of: kept) == number, hasOurSigner(kept) else { return }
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
            _ = try files.replaceItemAt(app, withItemAt: fresh)
        } catch { return }
        await open(app)
    }

    /// The number a copy of the app says it has.
    private static func number(of app: URL) -> Int? {
        let info = app.appending(path: "Contents/Info.plist").path
        guard let bytes = FileManager.default.contents(atPath: info),
            let plain = try? PropertyListSerialization.propertyList(from: bytes, format: nil)
        else { return nil }
        return ((plain as? [String: Any])?["CFBundleVersion"] as? String).flatMap { Int($0) }
    }

    /// Whether the copy is whole and has the signer of the app in place, which
    /// is what that app asks of anything that claims to be it.
    private func hasOurSigner(_ copy: URL) -> Bool {
        var ours: SecStaticCode?
        var asked: SecRequirement?
        var theirs: SecStaticCode?
        guard SecStaticCodeCreateWithPath(app as CFURL, [], &ours) == errSecSuccess, let ours,
            SecCodeCopyDesignatedRequirement(ours, [], &asked) == errSecSuccess, let asked,
            SecStaticCodeCreateWithPath(copy as CFURL, [], &theirs) == errSecSuccess,
            let theirs
        else { return false }
        let whole = SecCSFlags(
            rawValue: kSecCSStrictValidate | kSecCSCheckAllArchitectures | kSecCSCheckNestedCode)
        return SecStaticCodeCheckValidity(theirs, whole, asked) == errSecSuccess
    }

    @MainActor private static func openInstead(_ app: URL) async {
        let configuration = NSWorkspace.OpenConfiguration()
        // Without it macOS brings this copy, which still runs, to the front.
        configuration.createsNewApplicationInstance = true
        guard
            (try? await NSWorkspace.shared.openApplication(at: app, configuration: configuration))
                != nil
        else { return }
        NSApp.terminate(nil)
    }
}
