// The checks every `Opener` passes: the Mac's and the list alike.

import Ports
import Testing

/// Runs every check of `Opener`. `handedOn` gives what reached macOS so far,
/// in order: an address as the browser got it, the settings file by its path,
/// and the app itself as "this app".
public func checkOpener(
    _ opener: any Opener, settingsFile: String, handedOn: () async -> [String]
) async {
    let address = TraceAddress(port: 6006, path: "/projects/made-up?view=spans&page=2")
    let page = WebAddress(text: "https://example.invalid/guide?part=2", host: "example.invalid")
    #expect(await opener.open(address) == .opened)
    #expect(await opener.openWebPage(page) == .opened)
    #expect(await opener.showSettingsFile() == .opened)
    #expect(await opener.openThisAppAgain() == .opened)
    #expect(
        await handedOn() == [
            "http://127.0.0.1:6006/projects/made-up?view=spans&page=2",
            "https://example.invalid/guide?part=2", settingsFile, "this app",
        ])
}
