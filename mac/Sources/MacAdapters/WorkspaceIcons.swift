// The icons of the apps on this Mac, as Finder shows them.

import AppKit
import Foundation
import Ports

/// Finds an app and its icon through macOS's workspace.
public struct WorkspaceIcons: AppIcons {
    /// How many pixels wide the picture is: enough for the biggest tile on a
    /// screen with two pixels to a point.
    private static let side: CGFloat = 128

    /// The icons of this Mac's apps.
    public init() {}

    /// The app's icon, as a PNG.
    @MainActor public func icon(ofApp bundleIdentifier: String) -> Data? {
        let workspace = NSWorkspace.shared
        guard let app = workspace.urlForApplication(withBundleIdentifier: bundleIdentifier)
        else { return nil }
        var place = NSRect(x: 0, y: 0, width: Self.side, height: Self.side)
        let icon = workspace.icon(forFile: app.path)
            .cgImage(forProposedRect: &place, context: nil, hints: nil)
        return icon.flatMap {
            NSBitmapImageRep(cgImage: $0).representation(using: .png, properties: [:])
        }
    }
}
