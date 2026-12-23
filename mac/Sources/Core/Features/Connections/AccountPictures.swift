// Which accounts are drawn with the icon of their company's own app. Slack
// and Notion do not let others hand out their logos, so this app carries
// neither, and shows the icon the owner's Mac already has.

import Foundation
import Ports

/// The icons of the companies' own apps, where the owner has them.
public struct AccountPictures: Sendable {
    private let icons: any AppIcons

    /// Finds the pictures among the Mac's apps.
    public init(_ icons: any AppIcons) {
        self.icons = icons
    }

    /// The account's picture as a PNG, or nil when its company has no Mac
    /// app or the owner does not have it.
    @MainActor public func picture(of account: AccountIcon) -> Data? {
        switch account {
        case .page: icons.icon(ofApp: "notion.id")
        case .messages: icons.icon(ofApp: "com.tinyspeck.slackmacgap")
        case .mail, .calendar, .github, .other: nil
        }
    }
}
