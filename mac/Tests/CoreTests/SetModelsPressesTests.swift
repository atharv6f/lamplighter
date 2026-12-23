// What a press on the models page sends: the act that fits where the picked
// model is, the question about an added account, a second press before a file
// or an account goes, and the last answer being the only one kept.

import LinkRecords
import TestKit
import Testing

@testable import Core

@MainActor private final class PressRig {
    let acts = ActRig(capabilities: ["link", "models", "secrets"])
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    lazy var presses = SetModelsPresses(acts: acts.runner, steps: steps.runner, source: .main)

    /// Runs a press while the far end answers its one call, and gives that
    /// call's method and params.
    func sent(
        answering answer: some Encodable,
        _ press: @escaping @MainActor (SetModelsPresses) async -> Void
    ) async -> (method: Json?, params: [String: Json]) {
        let farEnd = await acts.link.connect()
        async let pressed: Void = press(presses)
        let line = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(line), answer))
        await pressed
        guard case .object(let params) = line["params"] else { return (line["method"], [:]) }
        return (line["method"], params)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func pickingAModelSendsTheActThatFitsWhereItIs() async {
    let named = PressRig()
    named.presses.flipList(of: .main)
    let first = await named.sent(answering: ModelAssignReturns(atPos: 4)) {
        await $0.pick(.named("local"), shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    }
    #expect(first.method == .string("model.assign"))
    #expect(first.params["use"] == .string("main"))
    #expect(first.params["model"] == .string("local"))
    #expect(first.params["rev"] == .string("made-up-models-rev"))
    #expect(named.presses.last == .assign)
    #expect(named.presses.picking == nil)

    let onApp = PressRig()
    onApp.presses.flipList(of: .main)
    let second = await onApp.sent(answering: ModelAssignFromAppReturns(model: "new", atPos: 4)) {
        await $0.pick(
            .onThisMac(.ollama, "fits"), shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    }
    #expect(second.method == .string("model.assign_from_app"))
    #expect(second.params["app"] == .string("ollama"))
    #expect(second.params["name"] == .string("fits"))
    #expect(onApp.presses.last == .assignFromApp)

    let ofAccount = PressRig()
    ofAccount.presses.flipList(of: .backup)
    let third = await ofAccount.sent(
        answering: ModelAssignFromProviderReturns(model: "new", atPos: 4)
    ) {
        await $0.pick(
            .ofAccount("openai", "made-up-1"), shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    }
    #expect(third.method == .string("model.assign_from_provider"))
    #expect(third.params["use"] == .string("backup"))
    #expect(third.params["provider"] == .string("openai"))
    #expect(third.params["name"] == .string("made-up-1"))
    #expect(ofAccount.presses.last == .assignFromAccount)
}

@MainActor @Test(.timeLimit(.minutes(1))) func noneTakesTheBackupAway() async {
    let rig = PressRig()
    rig.presses.flipList(of: .backup)
    let sent = await rig.sent(answering: ModelAssignReturns(atPos: 4)) {
        await $0.pick(.none, shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    }
    #expect(sent.method == .string("model.assign"))
    #expect(sent.params["use"] == .string("backup"))
    #expect(sent.params["model"] ?? .null == .null)
}

@MainActor @Test func oneListIsOpenAtATimeAndOpensWithNothingTyped() {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    presses.flipList(of: .main)
    presses.typed = "made up"
    presses.flipList(of: .backup)
    #expect(presses.picking == .backup)
    #expect(presses.typed.isEmpty)
    presses.flipList(of: .backup)
    #expect(presses.picking == nil)
    presses.flipList(of: .main)
    presses.typed = "made up"
    presses.closeList()
    #expect(presses.picking == nil)
    #expect(presses.typed.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func switchingToAnAddedAccountsModelSetsTheMainOne()
    async
{
    let rig = PressRig()
    rig.presses.accountAdded("openai")
    let sent = await rig.sent(answering: ModelAssignFromProviderReturns(model: "new", atPos: 4)) {
        await $0.answerNewest(
            .ofAccount("openai", "made-up-1"), shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    }
    #expect(sent.params["use"] == .string("main"))
    #expect(rig.presses.added == nil)
}

@MainActor @Test func notNowSendsNothing() async {
    let rig = PressRig()
    rig.presses.accountAdded("openai")
    await rig.presses.answerNewest(nil, shownRev: ModelsMadeUp.rev, stillAsShown: { true })
    #expect(rig.presses.added == nil)
    #expect(rig.presses.last == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelIsDeletedOnlyFromItsCard() async {
    let rig = PressRig()
    await rig.presses.delete()
    #expect(rig.presses.last == nil)
    rig.presses.askDelete("made-up/old.gguf")
    rig.presses.keepFile()
    await rig.presses.delete()
    #expect(rig.presses.last == nil)
    rig.presses.askDelete("made-up/old.gguf")
    #expect(rig.presses.deleting == "made-up/old.gguf")
    let sent = await rig.sent(answering: ModelDeleteFileReturns(atPos: 4)) { await $0.delete() }
    #expect(sent.method == .string("model.delete_file"))
    #expect(sent.params["name"] == .string("made-up/old.gguf"))
    #expect(rig.presses.deleting == nil)
    #expect(rig.presses.last == .deleteFile)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDownloadIsStoppedOrStartedAgainByWhatItIs() async {
    let stopped = PressRig()
    let cancel = await stopped.sent(answering: ModelCancelDownloadReturns(atPos: 4)) {
        await $0.cancel("made-up/coming.gguf")
    }
    #expect(cancel.method == .string("model.cancel_download"))
    #expect(cancel.params["name"] == .string("made-up/coming.gguf"))
    #expect(stopped.presses.last == .cancelDownload)
    let started = PressRig()
    let again = await started.sent(
        answering: ModelDownloadReturns(name: "made-up/coming.gguf", atPos: 4)
    ) { await $0.downloadAgain(repo: "made-up/coming", file: "coming.gguf") }
    #expect(again.method == .string("model.download"))
    #expect(again.params["repo"] == .string("made-up/coming"))
    #expect(again.params["file"] == .string("coming.gguf"))
    #expect(started.presses.last == .download)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTestIsStartedAndStoppedByTheModelItIsOf() async {
    let model = ModelOnThisMac(app: .ollama, name: "small")
    let started = PressRig()
    started.presses.openTest(of: model)
    let start = await started.sent(answering: ModelTestReturns(atPos: 4)) {
        await $0.startTest(of: model)
    }
    #expect(start.method == .string("model.test"))
    #expect(start.params["app"] == .string("ollama"))
    #expect(start.params["name"] == .string("small"))
    #expect(started.presses.last == .test)
    // The results give way to the row, which says how far the test is.
    #expect(started.presses.testOpen == nil)
    let stopped = PressRig()
    let stop = await stopped.sent(answering: ModelStopTestReturns(atPos: 4)) {
        await $0.endTest(of: model)
    }
    #expect(stop.method == .string("model.stop_test"))
    #expect(stop.params["app"] == .string("ollama"))
    #expect(stop.params["name"] == .string("small"))
    #expect(stopped.presses.last == .stopTest)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountIsRemovedOnlyFromItsCardAndTold() async {
    let rig = PressRig()
    rig.presses.accountAdded("openai")
    await rig.presses.removeAccount("openai")
    #expect(await rig.steps.argumentLists.isEmpty)
    rig.presses.askRemove("openai")
    let sent = await rig.sent(
        answering: SecretTookReturns(secret: Secret(name: "openai", set: false), atPos: 5)
    ) { await $0.removeAccount("openai") }
    #expect(await rig.steps.argumentLists == [["secrets", "remove", "openai"]])
    #expect(sent.method == .string("secret.took"))
    #expect(sent.params["name"] == .string("openai"))
    // The question about its newest model goes with it.
    #expect(rig.presses.added == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountAddedAgainSaysNothingOfItsRemoval() async {
    let rig = PressRig()
    rig.presses.askRemove("openai")
    _ = await rig.sent(
        answering: SecretTookReturns(secret: Secret(name: "openai", set: false), atPos: 5)
    ) { await $0.removeAccount("openai") }
    #expect(rig.presses.account("openai").remove.stage != .atRest)
    rig.presses.accountAdded("openai")
    #expect(rig.presses.account("openai").remove.stage == .atRest)
}

@MainActor @Test(.timeLimit(.minutes(1))) func removingOneAccountKeepsTheQuestionAboutAnother()
    async
{
    let rig = PressRig()
    rig.presses.accountAdded("openai")
    rig.presses.askRemove("anthropic")
    _ = await rig.sent(
        answering: SecretTookReturns(secret: Secret(name: "anthropic", set: false), atPos: 5)
    ) { await $0.removeAccount("anthropic") }
    #expect(rig.presses.added == "openai")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPlansAccountIsSignedOutOf() async {
    let rig = PressRig()
    rig.presses.askRemove("chatgpt")
    let sent = await rig.sent(
        answering: SecretTookReturns(secret: Secret(name: "chatgpt", set: false), atPos: 5)
    ) { await $0.removeAccount("chatgpt") }
    #expect(await rig.steps.argumentLists == [["chatgpt", "sign-out"]])
    #expect(sent.method == .string("secret.took"))
    #expect(sent.params["name"] == .string("chatgpt"))
}

@MainActor @Test func anAccountsCardClosesWithTheAccountKept() {
    let rig = PressRig()
    rig.presses.askRemove("openai")
    #expect(rig.presses.account("openai").remove.stage == .asking)
    #expect(rig.presses.account("anthropic").remove.stage == .atRest)
    rig.presses.keepAccount("openai")
    #expect(rig.presses.account("openai").remove.stage == .atRest)
}
