// The app's way out to other programs: the only place that opens anything
// outside the app. It hands a checked trace address, or a reply's checked
// web address, to the owner's browser, shows the one settings file it was
// made with in Finder, and opens the app again after an update.

import AppKit
import Foundation
import Ports

/// Opens a checked address in the owner's browser, and the settings file in
/// Finder, through macOS's workspace.
public struct WorkspaceOpener: Opener {
    private let settingsFile: String
    private let handOn: @Sendable (Handing) async -> Bool

    /// The opener, made with the one settings file it may show: the file in
    /// the checkout the app was built from.
    public init(settingsFile: String) {
        self.init(settingsFile: settingsFile) { await Self.toWorkspace($0) }
    }

    /// The opener with what hands a thing to macOS replaced, so a test sees
    /// what would be handed on without a browser opening.
    init(settingsFile: String, handOn: @escaping @Sendable (Handing) async -> Bool) {
        self.settingsFile = settingsFile
        self.handOn = handOn
    }

    /// Hands the address, as its text, to the owner's browser.
    public func open(_ address: TraceAddress) async -> Opening {
        await handOn(.browser(address.text)) ? .opened : .notOpened
    }

    /// Hands the web address, as its text, to the owner's browser.
    public func openWebPage(_ address: WebAddress) async -> Opening {
        await handOn(.browser(address.text)) ? .opened : .notOpened
    }

    /// Shows the settings file in Finder.
    public func showSettingsFile() async -> Opening {
        await handOn(.finder(settingsFile)) ? .opened : .notOpened
    }

    /// Opens the app that is in this one's place now, and ends this one.
    public func openThisAppAgain() async -> Opening {
        await handOn(.thisApp) ? .opened : .notOpened
    }

    /// What is handed to macOS: an address for the browser, a file for
    /// Finder, or this app to open again.
    enum Handing: Sendable, Equatable {
        case browser(String)
        case finder(String)
        case thisApp
    }

    /// Hands it to macOS, and says whether macOS took it. The workspace's
    /// open fails only when no program opened the address, which the port
    /// gives as "not opened".
    @MainActor static func toWorkspace(_ handing: Handing) async -> Bool {
        switch handing {
        case .browser(let text):
            guard let address = URL(string: text) else { return false }
            do {
                _ = try await NSWorkspace.shared.open(
                    address, configuration: NSWorkspace.OpenConfiguration())
                return true
            } catch {
                return false
            }
        case .finder(let path):
            guard FileManager.default.fileExists(atPath: path) else { return false }
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
            return true
        case .thisApp: return await openAgain()
        }
    }

    @MainActor private static func openAgain() async -> Bool {
        let configuration = NSWorkspace.OpenConfiguration()
        // Without it macOS brings this copy, which still runs, to the front.
        configuration.createsNewApplicationInstance = true
        do {
            _ = try await NSWorkspace.shared.openApplication(
                at: Bundle.main.bundleURL, configuration: configuration)
        } catch {
            return false
        }
        NSApp.terminate(nil)
        return true
    }
}
