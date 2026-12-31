// The checks every `AnywhereKey` passes that need no key pressed: the Mac's
// and the one a test presses alike.

import Ports
import Testing

/// Runs the checks of `AnywhereKey`, and gives the key back at the end.
public func checkAnywhereKey(_ key: any AnywhereKey) async {
    await key.listen(true)
    await key.listen(true)
    await key.listen(false)
    let waiting = Task { await key.nextPress() }
    waiting.cancel()
    #expect(await waiting.value == false)
}
