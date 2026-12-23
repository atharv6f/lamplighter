// The icons of apps that are not on any Mac.

import Foundation
import Ports

/// A fake `AppIcons`: the apps on its list are installed, and no other is.
public struct IconList: AppIcons {
    private let icons: [String: Data]

    /// Makes the list, each icon by its app's bundle identifier.
    public init(_ icons: [String: Data] = [:]) {
        self.icons = icons
    }

    /// The app's icon, if it is on the list.
    @MainActor public func icon(ofApp bundleIdentifier: String) -> Data? {
        icons[bundleIdentifier]
    }
}
