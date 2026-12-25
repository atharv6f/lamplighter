// The opener against its port's checks, with what it hands to macOS caught
// before it reaches a browser or Finder.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

/// What the opener handed on, in order, as the checks name it.
private actor HandedOn {
    var seen: [String] = []

    func take(_ handing: WorkspaceOpener.Handing) -> Bool {
        switch handing {
        case .browser(let text): seen.append(text)
        case .finder(let path): seen.append(path)
        case .thisApp: seen.append("this app")
        }
        return true
    }
}

@Test func theOpenerPassesTheOpenerChecks() async {
    let handed = HandedOn()
    let file = "/Users/made-up/Lamplighter/lamplighter.toml"
    let opener = WorkspaceOpener(settingsFile: file) { await handed.take($0) }
    await checkOpener(opener, settingsFile: file) { await handed.seen }
}

@Test func aRefusalFromMacOSIsNotOpened() async {
    let opener = WorkspaceOpener(settingsFile: "/made-up") { _ in false }
    #expect(await opener.showSettingsFile() == .notOpened)
    #expect(await opener.openThisAppAgain() == .notOpened)
    #expect(await opener.open(TraceAddress(port: 6006, path: "/")) == .notOpened)
}

@Test @MainActor func aSettingsFileThatIsNotThereIsNotShown() async {
    let missing = FileManager.default.temporaryDirectory
        .appendingPathComponent("made-up-\(UUID().uuidString).toml").path
    #expect(await WorkspaceOpener.toWorkspace(.finder(missing)) == false)
}
