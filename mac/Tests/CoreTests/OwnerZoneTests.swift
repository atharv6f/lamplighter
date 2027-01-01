// The zone times are drawn in comes from the owner's settings, and is this
// Mac's until they are read; whether only this Mac's model works comes from the
// models, and is no until they are read.

import Core
import Foundation
import LinkRecords
import Testing

private func settings(zone: String) -> SettingsGetReturns? {
    let text = """
        {"at_pos": 1, "rev": "made-up-rev", "settings": {"day_follows_zone": true,
         "default_mode": "auto", "default_thinking": "normal", "default_answers": "normal", "notices_to_phone": false, "trace_viewer_up": false,
         "zone": "\(zone)"}}
        """
    return try? JSONDecoder().decode(SettingsGetReturns.self, from: Data(text.utf8))
}

@MainActor @Test(.timeLimit(.minutes(1))) func timesAreInTheOwnersZoneOnceTheSettingsAreRead()
    async throws
{
    let rig = LoaderRig(capabilities: ["link", "settings"])
    #expect(rig.loader.ownerZone.zone.identifier == "America/Los_Angeles")
    let farEnd = await rig.connect()
    async let opened: Void = rig.loader.open(Calls.settingsGet, SettingsGetParams())
    let read = await sentCall(farEnd)
    let answer = try #require(settings(zone: "Asia/Kolkata"))
    await farEnd.write(resultLine(callNumber(read), answer))
    await opened
    #expect(rig.loader.ownerZone.zone.identifier == "Asia/Kolkata")
}

private func models(choice: String) -> ModelListReturns? {
    let text = """
        {"at_pos": 1, "rev": "made-up-rev", "choice": "\(choice)", "models": [], "moved_up": 0,
         "routes": {}}
        """
    return try? JSONDecoder().decode(ModelListReturns.self, from: Data(text.utf8))
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyThisMacIsSaidOnceTheModelsSayIt() async throws {
    for (choice, only) in [("this_mac_only", true), ("this_mac_first", false)] {
        let rig = LoaderRig(capabilities: ["link", "models"])
        #expect(!rig.loader.onlyThisMac)
        let farEnd = await rig.connect()
        async let opened: Void = rig.loader.open(Calls.modelList, ModelListParams())
        let read = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(read), try #require(models(choice: choice))))
        await opened
        #expect(rig.loader.onlyThisMac == only)
    }
}
