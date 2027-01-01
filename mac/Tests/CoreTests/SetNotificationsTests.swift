// The notifications page: each thing the owner may be told of has its switch,
// and "This Mac" stays off unless macOS allows notifications.

import Ports
import TestKit
import Testing

@testable import Core

@MainActor private struct NotificationsRig {
    let switches = AppSwitches(settings: SettingsTable())
    let presses: SetNotificationsPresses

    init(macOSSays answer: NotificationPermission) {
        presses = SetNotificationsPresses(
            switches: switches,
            alerting: Alerting(
                loader: LoaderRig().loader, notifier: NotificationList(ownerAnswers: answer),
                switches: switches, ids: CountingIds(), open: { _ in }))
    }

    var shown: SetNotificationsState {
        setNotificationsState(switches: switches, presses: presses)
    }
}

@MainActor @Test func eachThingToldHasItsOwnSwitch() {
    let rig = NotificationsRig(macOSSays: .allowed)
    #expect(rig.shown.tellMeWhen.map(\.on) == [true, true, true, true])
    rig.presses.tell(.tellJobNews, false)
    #expect(rig.shown.tellMeWhen.filter { !$0.on }.map(\.setting) == [.tellJobNews])
    // Every kind that can be turned off has its row.
    #expect(
        Set(rig.shown.tellMeWhen.map(\.setting)) == Set(AlertKind.allCases.compactMap(\.setting)))
}

@MainActor @Test func thisMacStaysOffWhenMacOSDoesNotAllowNotifications() async {
    let rig = NotificationsRig(macOSSays: .refused)
    await rig.presses.thisMac(true)
    #expect(!rig.shown.thisMac)
    #expect(rig.shown.note == SetNotificationsWords.refused(.refused))
}

@MainActor @Test func thisMacTurnsOnWhenMacOSAllowsItAndOffAtOnce() async {
    let rig = NotificationsRig(macOSSays: .allowed)
    await rig.presses.thisMac(true)
    #expect(rig.shown.thisMac)
    #expect(rig.shown.note == nil)
    await rig.presses.thisMac(false)
    #expect(!rig.shown.thisMac)
}

@MainActor @Test func anAppThatRaisesNoNotificationsSaysSo() async {
    let switches = AppSwitches(settings: SettingsTable())
    let presses = SetNotificationsPresses(switches: switches, alerting: nil)
    await presses.thisMac(true)
    let shown = setNotificationsState(switches: switches, presses: presses)
    #expect(!shown.thisMac)
    #expect(shown.note == SetNotificationsWords.refused(.notPossible))
}

/// A notifier whose owner answers only when the test says.
private actor AnswersWhenTold: Notifier {
    private let answers = Mailbox<NotificationPermission>()
    private(set) var asked = false

    func askPermission() async -> NotificationPermission {
        asked = true
        return await answers.take() ?? .notPossible
    }

    func answer(_ permission: NotificationPermission) async {
        await answers.put(permission)
    }

    func show(_ text: NotificationText, token: String) -> NotificationShowing { .notAllowed }
    func takeBack(token: String) {}
    func nextClick() async -> String? { nil }
}

@MainActor @Test(.timeLimit(.minutes(1))) func whileMacOSAsksThePageSaysWhereToAnswer() async {
    let notifier = AnswersWhenTold()
    let switches = AppSwitches(settings: SettingsTable())
    let alerting = Alerting(
        loader: LoaderRig().loader, notifier: notifier, switches: switches, ids: CountingIds(),
        open: { _ in })
    let presses = SetNotificationsPresses(switches: switches, alerting: alerting)
    async let pressed: Void = presses.thisMac(true)
    for _ in 0..<1000 where await !notifier.asked {
        try? await Task.sleep(for: .milliseconds(5))
    }
    #expect(
        setNotificationsState(switches: switches, presses: presses).note
            == SetNotificationsWords.asking)
    await notifier.answer(.allowed)
    await pressed
    let shown = setNotificationsState(switches: switches, presses: presses)
    #expect(shown.thisMac)
    #expect(shown.note == nil)
}
