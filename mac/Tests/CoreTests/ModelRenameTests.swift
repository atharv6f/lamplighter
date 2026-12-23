// Giving a model on this Mac another name: what is sent, what an empty or an
// unchanged name does, and a model the settings do not name yet.

import LinkRecords
import TestKit
import Testing

@testable import Core

@MainActor private final class RenameRig {
    let acts = ActRig(capabilities: ["link", "models"])
    lazy var rename = ModelRename(acts: acts.runner, loader: acts.link.loader)

    /// Connects, with the models read as the page reads them.
    func connect() async -> PipeFarEnd {
        let farEnd = await acts.link.connect()
        async let opened: Void = acts.link.loader.open(Calls.modelList, ModelListParams())
        let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
        await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), models))
        await opened
        return farEnd
    }
}

private let plain = ModelNames(model: .named("local"), own: "Made-Up Local 9B", given: nil)
private let givenOne = ModelNames(model: .named("local"), own: "Made-Up Local 9B", given: "Work")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewNameIsSentAndTheFieldCloses() async {
    let rig = RenameRig()
    let farEnd = await rig.connect()
    rig.rename.begin(plain)
    #expect(rig.rename.renaming == .named("local"))
    #expect(rig.rename.typed == "Made-Up Local 9B")
    rig.rename.typed = "  Work model "
    async let saved: Void = rig.rename.save(plain)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.rename"))
    #expect(params(line)["model"] == .string("local"))
    #expect(params(line)["shown_as"] == .string("Work model"))
    #expect(rig.rename.renaming != nil)
    await farEnd.write(resultLine(callNumber(line), ModelRenameReturns(atPos: 4)))
    await saved
    #expect(rig.rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: ["", "  ", "Made-Up Local 9B"])
func anEmptyNameOrItsOwnGivesTheModelItsOwnBack(typed: String) async {
    let rig = RenameRig()
    let farEnd = await rig.connect()
    rig.rename.begin(givenOne)
    #expect(rig.rename.typed == "Work")
    rig.rename.typed = typed
    async let saved: Void = rig.rename.save(givenOne)
    let line = await sentCall(farEnd)
    #expect((params(line)["shown_as"] ?? .null) == .null)
    await farEnd.write(resultLine(callNumber(line), ModelRenameReturns(atPos: 4)))
    await saved
    #expect(rig.rename.renaming == nil)
}

@MainActor @Test(arguments: [plain, givenOne])
func theSameNameClosesTheFieldAndSendsNothing(names: ModelNames) async {
    let rig = RenameRig()
    rig.rename.begin(names)
    await rig.rename.save(names)
    #expect(rig.rename.renaming == nil)
    // A press with no service there would have ended as not sent.
    #expect(rig.rename.act?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameTheServiceRefusedStaysInTheField() async {
    let rig = RenameRig()
    let farEnd = await rig.connect()
    rig.rename.begin(plain)
    rig.rename.typed = "Work"
    async let saved: Void = rig.rename.save(plain)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await saved
    #expect(rig.rename.renaming == .named("local") && rig.rename.typed == "Work")
    rig.rename.cancel()
    #expect(rig.rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aModelTheSettingsDoNotNameIsWrittenThereFirst() async {
    let rig = RenameRig()
    let farEnd = await rig.connect()
    let names = ModelNames(model: .onThisMac(.ollama, "fits"), own: "Fits 7B", given: nil)
    rig.rename.begin(names)
    rig.rename.typed = "Work"
    async let saved: Void = rig.rename.save(names)
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("model.assign_from_app"))
    #expect((params(first)["use"] ?? .null) == .null)
    let added = ModelAssignFromAppReturns(model: "fits-7b", atPos: 4)
    await farEnd.write(resultLine(callNumber(first), added))
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("model.rename"))
    #expect(params(second)["model"] == .string("fits-7b"))
    // The row names it by its name in the settings from now on.
    #expect(rig.rename.renaming == .named("fits-7b"))
    await farEnd.write(resultLine(callNumber(second), ModelRenameReturns(atPos: 5)))
    await saved
    #expect(rig.rename.renaming == nil)
}

@MainActor @Test func aNameIsNoLongerThanTheServiceTakes() {
    let rig = RenameRig()
    rig.rename.typed = String(repeating: "x", count: 70)
    #expect(rig.rename.typed.count == 60)
}
