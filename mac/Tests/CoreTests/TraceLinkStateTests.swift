// A trace's address opens the viewer only when it passes its check against
// the source's own trace port; otherwise it is shown as text.

import Core
import Ports
import TestKit
import Testing

@Test func anAddressThatPassesIsOfferedToOpen() {
    let state = TraceLinkState(address: "http://127.0.0.1:6006/projects/made-up", tracePort: 6006)
    #expect(state.checked == TraceAddress(port: 6006, path: "/projects/made-up"))
    #expect(state.shown == RecordText("http://127.0.0.1:6006/projects/made-up", look: .mono))
}

@Test func anAddressOnAnotherPortIsShownAsTextOnly() {
    let state = TraceLinkState(address: "http://127.0.0.1:6007/projects/made-up", tracePort: 6006)
    #expect(state.checked == nil)
    #expect(state.shown.look == .mono)
}

@Test func anOpenSaysWhetherMacOSOpenedItAndAFailedAddressIsNeverHandedOver() async {
    let state = TraceLinkState(address: "http://127.0.0.1:6006/", tracePort: 6006)
    let opens = OpenList(settingsFile: "/made-up/lamplighter.toml")
    #expect(await state.opened(by: opens))
    #expect(await opens.opened == ["http://127.0.0.1:6006/"])
    let refuses = OpenList(settingsFile: "/made-up/lamplighter.toml", opening: .notOpened)
    #expect(await !state.opened(by: refuses))
    let other = TraceLinkState(address: "http://127.0.0.1:6007/", tracePort: 6006)
    #expect(await !other.opened(by: opens))
    #expect(await opens.opened == ["http://127.0.0.1:6006/"])
}
