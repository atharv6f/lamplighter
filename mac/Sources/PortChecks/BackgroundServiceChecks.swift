// The checks every `BackgroundService` passes: the Mac's and the one in memory
// alike.

import Ports
import Testing

/// Runs every check of `BackgroundService`. It leaves the service off.
public func checkBackgroundService(_ service: any BackgroundService) async {
    let on = await service.turnOn()
    #expect(await service.state() == on)
    let off = await service.turnOff()
    #expect(await service.state() == off)
    // What the owner turned off is theirs to turn on.
    #expect(off == (on == .turnedOffInSettings ? .turnedOffInSettings : .off))
}
