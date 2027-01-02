// The login item and the key from any app against their ports' checks. The
// tests run in no app, where macOS keeps no login item.

import PortChecks
import Ports
import Testing

@testable import MacAdapters

@Test func outsideAnAppTheLoginItemIsNotPossible() async {
    let item = ServiceLoginItem()
    await checkLoginItem(item)
    #expect(await item.state() == .notPossible)
}

@Test func outsideAnAppThereIsNoAgentToTurnOn() async {
    await checkBackgroundService(AgentInApp(plistName: "made-up.plist", version: 1))
}

@Test(.timeLimit(.minutes(1))) func theMacsKeyPassesTheChecks() async {
    await checkAnywhereKey(await OptionSpaceKey())
}
