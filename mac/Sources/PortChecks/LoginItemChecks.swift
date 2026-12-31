// The checks every `LoginItem` passes: the Mac's and the one in memory alike.

import Ports
import Testing

/// Runs every check of `LoginItem`. It leaves the app not opening at login.
public func checkLoginItem(_ item: any LoginItem) async {
    let on = await item.set(true)
    #expect(await item.state() == on)
    #expect(on != .doesNotOpen)
    let off = await item.set(false)
    #expect(await item.state() == off)
    // A Mac that cannot do it says so both ways.
    #expect(off == (on == .notPossible ? .notPossible : .doesNotOpen))
}
