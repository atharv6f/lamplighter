// A shell's place in the window: the top route, the pages opened from it,
// "Back", and leaving a chat the service deleted.

import LinkRecords
import Testing

@testable import Core

private let chat = SessionId(rawValue: "made-up-session")
private let other = SessionId(rawValue: "another-made-up-session")
private let run = RunId(rawValue: "made-up-run")

@MainActor @Test func backWalksThePagesOpenedFromTheTopRoute() {
    let navigation = Navigation()
    #expect(navigation.current == .home)
    #expect(!navigation.canGoBack)
    navigation.openTop(.settings(.general))
    navigation.open(.settings(.protections))
    navigation.open(.settings(.signedConfirmation))
    #expect(navigation.current == .settings(.signedConfirmation))
    navigation.back()
    #expect(navigation.current == .settings(.protections))
    navigation.back()
    #expect(navigation.current == .settings(.general))
    #expect(!navigation.canGoBack)
    navigation.back()
    #expect(navigation.current == .settings(.general))
}

@MainActor @Test func aTopRouteForgetsThePagesOpenedBefore() {
    let navigation = Navigation()
    navigation.open(.chat(chat))
    navigation.openTop(.jobs)
    #expect(navigation.trail == [.jobs])
}

@MainActor @Test func theSearchOpensOverThePageAndClosingItLeavesThePageAsItWas() {
    let navigation = Navigation(top: .jobs)
    navigation.open(.chat(chat))
    let moves = navigation.moves
    navigation.openTop(.search)
    #expect(navigation.isSearching)
    #expect(navigation.trail == [.jobs, .chat(chat)])
    navigation.closeSearch()
    #expect(!navigation.isSearching)
    // No move: a page drawn anew on each would lose what was typed in it.
    #expect(navigation.moves == moves)
}

@MainActor @Test func whatIsOpenedFromTheSearchTakesItsPlace() {
    let navigation = Navigation(top: .search)
    #expect(navigation.isSearching && navigation.trail == [.home])
    navigation.open(.chat(chat))
    #expect(!navigation.isSearching)
    navigation.back()
    #expect(navigation.trail == [.home] && !navigation.isSearching)
}

@MainActor @Test func whatTheSearchFindsOverTheSettingsLeavesThem() {
    let navigation = Navigation(top: .jobs)
    navigation.openTop(.settings(.privacy))
    navigation.openTop(.search)
    navigation.open(.chat(chat))
    // The page beside the chat list, not one opened from the settings.
    #expect(navigation.settingsOpenedFrom == nil)
    #expect(navigation.trail == [.jobs, .chat(chat)])
    // A page of the settings stays among them.
    navigation.openTop(.settings(.privacy))
    navigation.openTop(.search)
    navigation.open(.settings(.usage))
    #expect(navigation.trail == [.settings(.privacy), .settings(.usage)])
    navigation.leaveSettings()
    #expect(navigation.trail == [.jobs, .chat(chat)])
}

@MainActor @Test func aDeletedChatAnywhereInTheTrailSendsTheShellHome() {
    let navigation = Navigation(top: .chat(chat))
    navigation.open(.runChanges(chat, run))
    navigation.open(.settings(.general))
    navigation.sessionDeleted(chat)
    #expect(navigation.trail == [.home])
    #expect(navigation.leftADeletedChat)
    navigation.open(.jobs)
    #expect(!navigation.leftADeletedChat)
}

@MainActor @Test func anotherChatsDeletionLeavesTheShellWhereItIs() {
    let navigation = Navigation(top: .chat(chat))
    navigation.sessionDeleted(other)
    #expect(navigation.trail == [.chat(chat)])
    #expect(!navigation.leftADeletedChat)
}

@MainActor @Test func everyMoveIsCountedAlsoToTheRouteShown() {
    let navigation = Navigation()
    navigation.openTop(.home)
    #expect(navigation.moves == 1)
    navigation.open(.jobs)
    navigation.back()
    #expect(navigation.moves == 3)
    // Nowhere to go back to: no move.
    navigation.back()
    #expect(navigation.moves == 3)
    navigation.sessionDeleted(chat)
    #expect(navigation.moves == 3)
    navigation.open(.chat(chat))
    navigation.sessionDeleted(chat)
    #expect(navigation.moves == 5)
}

@Test func eachRouteThatShowsASessionNamesIt() {
    let item = ItemId(rawValue: "made-up-item")
    for route: Route in [
        .chat(chat), .runStep(chat, run, item), .runChanges(chat, run), .runDetails(chat, run),
        .undoPlan(chat, run), .artifact(chat, ArtifactId(rawValue: "a-00000000000a")),
    ] {
        #expect(route.session == chat, "\(route)")
    }
    #expect(Route.home.session == nil)
}

@MainActor @Test func aPageOpenedFromASettingsPageKeepsTheSettingsAndNamesIt() {
    let navigation = Navigation(top: .settings(.privacy))
    #expect(navigation.settingsOpenedFrom == nil)
    navigation.open(.keepHere)
    #expect(navigation.settingsOpenedFrom == .privacy)
    #expect(navigation.settingsOpenedFrom?.entry.words == "Privacy")
    // A settings page opened from another is a settings page itself.
    navigation.back()
    navigation.open(.settings(.secrets))
    #expect(navigation.settingsOpenedFrom == nil)
    // Opened from the status page, it is not under the settings.
    let fromStatus = Navigation(top: .status)
    fromStatus.open(.keepHere)
    #expect(fromStatus.settingsOpenedFrom == nil)
}

@MainActor @Test func leavingTheSettingsGoesBackToThePageTheyWereOpenedOver() {
    let navigation = Navigation()
    navigation.openTop(.chat(chat))
    navigation.open(.runDetails(chat, run))
    navigation.openTop(.settings(.general))
    // Through other pages of the settings, and one opened from them.
    navigation.openTop(.settings(.privacy))
    navigation.open(.keepHere)
    navigation.openTop(.settings(.models))
    navigation.leaveSettings()
    #expect(navigation.trail == [.chat(chat), .runDetails(chat, run)])

    // A page of the settings that a chat's own link opened.
    navigation.back()
    navigation.open(.settings(.usage))
    navigation.openTop(.settings(.models))
    navigation.leaveSettings()
    #expect(navigation.trail == [.chat(chat)])
}

@MainActor @Test func leavingTheSettingsGoesHomeWhenThePageUnderThemIsGone() {
    let navigation = Navigation()
    navigation.openTop(.chat(chat))
    navigation.openTop(.settings(.general))
    navigation.sessionDeleted(chat)
    #expect(navigation.current == .settings(.general))
    navigation.leaveSettings()
    #expect(navigation.trail == [.home])
    // A shell that starts in the settings has no page under them.
    let inside = Navigation(top: .settings(.general))
    inside.leaveSettings()
    #expect(inside.trail == [.home])
}

@MainActor @Test func whatHasTheWholeWindowGivesItBackOnTheNextPage() {
    let navigation = Navigation()
    navigation.open(.chat(chat))
    navigation.fillWindow()
    #expect(navigation.fillsWindow)
    navigation.showChat()
    #expect(!navigation.fillsWindow)
    navigation.fillWindow()
    navigation.openTop(.jobs)
    #expect(!navigation.fillsWindow)
}
