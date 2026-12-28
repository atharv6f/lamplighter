// Signing in to a ChatGPT plan: the browser's step first, then the service
// told and its check read, "Cancel" while the browser is open, and what is
// said once. Then where the plan shows: a chat that uses it, the accounts
// and the lists of models.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let taken = Secret(name: "chatgpt", set: true, works: true)

@MainActor private final class PlanRig {
    let acts = ActRig(capabilities: ["link", "secrets"])
    let steps: SettingsStepRig
    let switches = AppSwitches(settings: SettingsTable())
    let presses: PlanSignInPresses

    init(_ program: ScriptedProgram = output(#"{"ok": true}"# + "\n")) {
        steps = SettingsStepRig(program)
        presses = PlanSignInPresses(
            acts: acts.runner, steps: steps.runner, source: .main, switches: switches)
    }

    /// Signs in while the service answers that it was told, with what its
    /// check found.
    func signIn(found: Secret) async {
        let farEnd = await acts.link.connect()
        async let signedIn: Void = presses.signIn()
        let line = await sentCall(farEnd)
        #expect(line["method"] == .string("secret.took"))
        guard case .object(let params) = line["params"] else { return }
        #expect(params["name"] == .string("chatgpt"))
        #expect(presses.stage == .checking)
        await farEnd.write(resultLine(callNumber(line), SecretTookReturns(secret: found, atPos: 5)))
        await signedIn
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFirstSignInSaysThatThePlanIsInUse() async {
    let rig = PlanRig()
    #expect(rig.presses.stage == .ready)
    await rig.signIn(found: taken)
    #expect(await rig.steps.argumentLists == [["chatgpt", "sign-in"]])
    #expect(rig.presses.stage == .welcome)
    #expect(!rig.switches.value(of: .sawPlanWelcome))
    rig.presses.gotIt()
    #expect(rig.presses.stage == .added)
    #expect(rig.switches.value(of: .sawPlanWelcome))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLaterSignInSaysItNoMore() async {
    let rig = PlanRig()
    rig.switches.set(.sawPlanWelcome, to: true)
    await rig.signIn(found: taken)
    #expect(rig.presses.stage == .added)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSignInTheServiceCannotUseIsNoAccount() async {
    let rig = PlanRig()
    await rig.signIn(found: Secret(name: "chatgpt", set: true, works: false))
    #expect(rig.presses.stage == .notUsable)
    // "Got it" has nothing to close here.
    rig.presses.gotIt()
    #expect(rig.presses.stage == .notUsable)
    #expect(!rig.switches.value(of: .sawPlanWelcome))
}

@MainActor @Test(.timeLimit(.minutes(1))) func cancelStopsTheSignInAndIsNoFailure() async {
    let rig = PlanRig(.hangs)
    async let signedIn: Void = rig.presses.signIn()
    while await rig.steps.commands.starts.isEmpty { await Task.yield() }
    #expect(rig.presses.stage == .inBrowser)
    // A second press while the browser is open opens no other page.
    await rig.presses.signIn()
    #expect(await rig.steps.commands.starts.count == 1)
    while rig.presses.stage == .inBrowser {
        await rig.presses.cancel()
        await Task.yield()
    }
    await signedIn
    #expect(rig.presses.stage == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSignInThatFailedSaysWhyAndCanBeTriedAgain() async {
    let rig = PlanRig(
        output(#"{"ok": false, "reason": "not_signed_in", "message": "Made up."}"# + "\n"))
    await rig.presses.signIn()
    guard case .failed(let outcome) = rig.presses.stage else {
        Issue.record("it ended as \(rig.presses.stage)")
        return
    }
    #expect(outcome.saying == .message(RecordText("Made up.")))
    // "Cancel" closed nothing: the failure stays.
    await rig.presses.cancel()
    #expect(rig.presses.stage == .failed(outcome))
    await rig.presses.signIn()
    #expect(await rig.steps.commands.starts.count == 2)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatWasNotToldIsToldByTheControl() async {
    let rig = PlanRig()
    // Not connected, so the call cannot be sent.
    await rig.presses.signIn()
    #expect(rig.presses.stage == .notTold)
    let farEnd = await rig.acts.link.connect()
    async let told: Void = rig.presses.tellNow()
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), SecretTookReturns(secret: taken, atPos: 5)))
    await told
    #expect(rig.presses.stage == .welcome)
    // The browser was opened once.
    #expect(await rig.steps.commands.starts.count == 1)
}

@MainActor @Test func aPictureStaysAtItsStageAndRunsNothing() async {
    let presses = PlanSignInPresses(
        acts: nil, steps: nil, source: .main, switches: AppSwitches(settings: SettingsTable()))
    await presses.signIn()
    #expect(presses.stage == .ready)
}

// Where the plan shows.

@Test func theUsagePageIsThePlansWhileTheMainModelIsItsOwn() {
    let models = ModelsMadeUp.models([ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid")
    #expect(
        planUsagePage(
            ModelsMadeUp.sources(models, providers: [ModelsMadeUp.plan(model: "paid")]))
            == ModelsMadeUp.usagePage)
    // Signed in, with another account's model in use.
    let other = ModelsMadeUp.provider(
        "openai", [ProviderModel(name: "x", label: "X", model: "paid")])
    #expect(
        planUsagePage(ModelsMadeUp.sources(models, providers: [other, ModelsMadeUp.plan()]))
            == nil)
    #expect(planUsagePage(ModelsMadeUp.sources(ModelsMadeUp.models([]))) == nil)
}

@Test func aListKeepsThePlansModelsApartFromTheKeys() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
        providers: [
            ModelsMadeUp.provider("openai", ModelsMadeUp.priced(1)), ModelsMadeUp.plan(),
        ])
    let list = modelPickList(for: .main, from: sources, typed: "")
    #expect(list.groups.map(\.title).prefix(2) == [.words("OpenAI"), .words(ModelPickWords.plan)])
    #expect(list.groups[1].rows.map(\.pick) == [.ofAccount("chatgpt", "plan-1")])
    #expect(list.groups[1].rows[0].input == nil)
    // Both names of it find it.
    for typed in ["openai plan 1", "chatgpt"] {
        #expect(
            names(modelPickList(for: .main, from: sources, typed: typed)) == [["Made-Up Plan 1"]])
    }
}
