// Opening the app at login, through macOS's own list of login items.

import Foundation
import Ports
import ServiceManagement

/// The app as one of the Mac's login items.
///
/// macOS keeps the list by an app's bundle, so a copy made outside an app, as
/// in a test, answers "not possible" and asks macOS nothing.
public struct ServiceLoginItem: LoginItem {
    private let isApp: Bool

    /// The login item of the app that runs.
    public init() {
        isApp = Bundle.main.bundleURL.pathExtension == "app"
    }

    /// What macOS says now.
    public func state() async -> LoginItemState {
        guard isApp else { return .notPossible }
        switch SMAppService.mainApp.status {
        case .enabled: return .opens
        case .requiresApproval: return .waitsForSystemSettings
        // An app that never asked is one macOS did not find.
        case .notRegistered, .notFound: return .doesNotOpen
        @unknown default: return .notPossible
        }
    }

    /// Asks macOS, then reads what it says.
    public func set(_ opens: Bool) async -> LoginItemState {
        guard isApp else { return .notPossible }
        do {
            if opens {
                try SMAppService.mainApp.register()
            } else {
                try await SMAppService.mainApp.unregister()
            }
        } catch {
            // macOS refused, or still waits for the owner. Its own state
            // says which.
        }
        return await state()
    }
}
