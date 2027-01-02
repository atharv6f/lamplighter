// The way through the set-up: each step in turn, a set-up left part way going
// on at the first step not done, and the end.

import TestKit
import Testing

@testable import Core

@MainActor private final class WayRig {
    let settings = SettingsTable()
    let navigation = Navigation(top: .setUp(.welcome))
    lazy var way = SetUpWay(navigation: navigation, switches: AppSwitches(settings: settings))
    var here: Route { navigation.current }
}

@MainActor @Test func eachStepFollowsTheOneBefore() {
    let rig = WayRig()
    rig.way.begin()
    #expect(rig.here == .setUp(.checkMac))
    rig.way.pass(.checkMac)
    #expect(rig.here == .setUp(.chooseModel))
    rig.way.pass(.chooseModel)
    #expect(rig.here == .setUp(.connectApps))
    rig.way.pass(.connectApps)
    #expect(rig.here == .setUp(.ready))
}

@MainActor @Test func aModelThatWasFoundLeavesNoneToChoose() {
    let rig = WayRig()
    rig.way.begin()
    rig.way.pass(.checkMac, .chooseModel)
    #expect(rig.here == .setUp(.connectApps))
}

@MainActor @Test func aSetUpLeftPartWayGoesOnWhereItWas() {
    let rig = WayRig()
    rig.way.begin()
    rig.way.pass(.checkMac)
    rig.way.pass(.chooseModel)
    // The next run of the app, with what this Mac kept.
    let navigation = Navigation(top: .home)
    let next = SetUpWay(navigation: navigation, switches: AppSwitches(settings: rig.settings))
    #expect(next.isUnderWay)
    next.goOn()
    #expect(navigation.current == .setUp(.connectApps))
    // One begun afresh has every step ahead again.
    next.begin()
    #expect(navigation.current == .setUp(.checkMac))
}

@MainActor @Test func theEndIsTheTourOrANewChat() {
    let rig = WayRig()
    rig.way.begin()
    rig.way.finish(showingAround: true)
    #expect(rig.here == .tour(.chat))
    #expect(!rig.way.isUnderWay)
    rig.way.begin()
    rig.way.finish(showingAround: false)
    #expect(rig.here == .home)
}

@MainActor @Test func aStepAskedForLongAfterTheSetUpEndsAtHome() {
    let rig = WayRig()
    rig.navigation.openTop(.setUp(.chooseModel))
    rig.way.pass(.chooseModel)
    #expect(rig.here == .home)
    #expect(!rig.settings.value(of: .setUpPastModel))
}

@MainActor @Test func outsideTheSetUpTheLookForAModelIsFollowedByTheChoice() {
    let rig = WayRig()
    rig.navigation.openTop(.setUp(.checkMac))
    rig.way.pass(.checkMac)
    #expect(rig.here == .setUp(.chooseModel))
    // A model that was found leaves nothing to choose.
    rig.navigation.openTop(.setUp(.checkMac))
    rig.way.pass(.checkMac, .chooseModel)
    #expect(rig.here == .home)
}

@MainActor @Test func aModelPassedOverCanStillBeTaken() {
    let rig = WayRig()
    rig.way.begin()
    rig.way.pass(.checkMac)
    rig.way.lookForModelAgain()
    #expect(rig.here == .setUp(.checkMac))
    // A set-up left here goes on here, not at the step after.
    #expect(!rig.settings.value(of: .setUpPastCheck))
    rig.way.pass(.checkMac, .chooseModel)
    #expect(rig.here == .setUp(.connectApps))
}

@MainActor @Test func aSkippedModelIsRememberedAndTheSetUpGoesOn() {
    let rig = WayRig()
    rig.way.begin()
    rig.way.pass(.checkMac)
    #expect(!rig.settings.value(of: .skippedModel))
    rig.way.skipModel()
    #expect(rig.here == .setUp(.connectApps))
    #expect(rig.settings.value(of: .skippedModel))
}

@MainActor @Test func aPageOpenedFromAStepIsStillInTheSetUp() {
    let rig = WayRig()
    rig.navigation.openTop(.setUp(.connectApps))
    rig.navigation.open(.addAccount(service: "slack"))
    #expect(rig.here == .addAccount(service: "slack"))
    #expect(rig.navigation.isInSetUp)
    rig.navigation.openTop(.connections)
    #expect(!rig.navigation.isInSetUp)
}
