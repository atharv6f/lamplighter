// The port for the icons of other companies' apps on this Mac.

import Foundation

/// Gives the icon of an app the owner has installed.
///
/// What a caller can rely on:
/// - `icon(ofApp:)` gives the icon macOS shows for the app with that bundle
///   identifier, as a PNG, or nil when the app is not on this Mac.
/// - It only reads: it opens no app and connects to nothing.
public protocol AppIcons: Sendable {
    /// The app's icon, as a PNG.
    @MainActor func icon(ofApp bundleIdentifier: String) -> Data?
}
