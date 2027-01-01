// Handing a file to the Mac's own share menu and to its email app. Neither sends
// anything by itself: the owner picks who gets it, in the app that opens.

import AppKit
import Core
import SwiftUI

/// The files handed over. The app that gets one may read it a while after, so
/// each stays for some time.
enum SharedFiles {
    /// How long one stays at least.
    private static let kept: TimeInterval = 3600

    /// Writes the file where only this user's apps can read it. Nil when it can't.
    static func put(_ file: FileToSave) -> URL? {
        guard case .data(let data) = file.holds else { return nil }
        let files = FileManager.default
        let all = files.temporaryDirectory.appending(path: "shared", directoryHint: .isDirectory)
        letGoOfOld(in: all)
        let folder = all.appending(path: UUID().uuidString, directoryHint: .isDirectory)
        let place = folder.appending(path: file.name, directoryHint: .notDirectory)
        // A name with a slash or two dots would write somewhere else.
        guard place.deletingLastPathComponent().standardizedFileURL == folder.standardizedFileURL
        else { return nil }
        do {
            try files.createDirectory(
                at: folder, withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700])
            try data.write(to: place, options: .withoutOverwriting)
        } catch { return nil }
        return place
    }

    private static func letGoOfOld(in all: URL) {
        let files = FileManager.default
        let folders =
            (try? files.contentsOfDirectory(
                at: all, includingPropertiesForKeys: [.creationDateKey])) ?? []
        for folder in folders {
            let made = try? folder.resourceValues(forKeys: [.creationDateKey]).creationDate
            if let made, made.timeIntervalSinceNow < -kept { try? files.removeItem(at: folder) }
        }
    }
}

/// Opens the owner's email app with a new email that holds a file. They write to
/// whom, and send it there. It says whether there is an app that takes it.
@MainActor func openInMail(_ file: FileToSave, subject: String) -> Bool {
    guard let service = NSSharingService(named: .composeEmail), let url = SharedFiles.put(file),
        service.canPerform(withItems: [url])
    else { return false }
    service.subject = subject
    service.perform(withItems: [url])
    return true
}

/// The place in the window that the share menu opens at.
@MainActor final class ShareAnchor {
    fileprivate weak var view: NSView?
    /// Held while its menu is open.
    private var picker: NSSharingServicePicker?

    /// Opens the share menu for a file.
    func share(_ file: URL) {
        guard let view else { return }
        let picker = NSSharingServicePicker(items: [file])
        self.picker = picker
        picker.show(relativeTo: view.bounds, of: view, preferredEdge: .minY)
    }
}

/// A view with no look of its own, for the share menu to open at.
struct ShareAnchorView: NSViewRepresentable {
    let anchor: ShareAnchor

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        anchor.view = view
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {}
}
