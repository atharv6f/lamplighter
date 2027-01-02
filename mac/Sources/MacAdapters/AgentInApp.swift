// The service as an agent inside the app, which macOS runs for it.

import Foundation
import Ports
import ServiceManagement

/// The agent whose file the app carries in `Contents/Library/LaunchAgents`.
public struct AgentInApp: BackgroundService {
    private let plistName: String
    private let version: Int
    /// The name the version is kept under that last gave the agent to macOS,
    /// which macOS itself doesn't tell.
    private static let givenBy = "serviceGivenByVersion"

    /// The agent with the file of this name, in the version of the app with
    /// this number.
    public init(plistName: String, version: Int) {
        self.plistName = plistName
        self.version = version
    }

    // Made at each use: `SMAppService` is not safe to share between tasks.
    private var agent: SMAppService { .agent(plistName: plistName) }

    /// What macOS says now.
    public func state() async -> BackgroundServiceState {
        switch agent.status {
        case .enabled:
            UserDefaults.standard.integer(forKey: Self.givenBy) == version
                ? .on : .ofAnotherVersion
        case .requiresApproval: .turnedOffInSettings
        // An agent that was never given to macOS is one it did not find.
        case .notRegistered, .notFound: .off
        @unknown default: .off
        }
    }

    /// Asks macOS, then reads what it says.
    public func turnOn() async -> BackgroundServiceState {
        do {
            try agent.register()
            UserDefaults.standard.set(version, forKey: Self.givenBy)
        } catch {
            // The state says which: the owner's own no, or one that passes.
        }
        return await state()
    }

    /// Asks macOS, which answers once the service has ended.
    public func turnOff() async -> BackgroundServiceState {
        try? await agent.unregister()
        return await state()
    }

    /// Opens System Settings at the login items.
    public func openSystemSettings() async {
        SMAppService.openSystemSettingsLoginItems()
    }
}
