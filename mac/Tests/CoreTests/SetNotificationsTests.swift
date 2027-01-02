// The notifications page: each thing the owner may be told of is a setting of the
// service, and "This Mac" stays off unless macOS allows notifications.

import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

@MainActor private struct NotificationsRig {
    let switches = AppSwitches(settings: SettingsTable())
    let presses: SetNotificationsPresses

    init(macOSSays answer: NotificationPermission) {
        presses = SetNotificationsPresses(
            acts: nil,
            alerting: Alerting(
                loader: LoaderRig().loader, notifier: NotificationList(ownerAnswers: answer),
                switches: switches, settings: { .loading }, ids: CountingIds(), open: { _ in }))
    }

    var shown: SetNotificationsState { page(switches: switches, presses: presses) }
}

private func settings(tellJobNews: Bool?) -> OwnerSettings {
    OwnerSettings(
        defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
        noticesToPhone: true, traceViewerUp: false, dayFollowsZone: false, tellQuestions: true,
        tellJobTrouble: true, tellJobNews: tellJobNews, tellLongAnswers: true)
}

@MainActor private func page(
    settings: OwnerSettings? = nil, switches: AppSwitches, presses: SetNotificationsPresses
) -> SetNotificationsState {
    setNotificationsState(settings: settings, flip: .yes, switches: switches, presses: presses)
}

@MainActor @Test func eachThingToldHasItsOwnSwitch() {
    let rig = NotificationsRig(macOSSays: .allowed)
    func rows(_ settings: OwnerSettings?) -> [SetNotificationsRow] {
        page(settings: settings, switches: rig.switches, presses: rig.presses).tellMeWhen
    }
    // A switch is never drawn before the service said how it stands.
    #expect(rows(nil).isEmpty)
    #expect(rows(settings(tellJobNews: nil)).map(\.on) == [true, true, true, true])
    #expect(rows(settings(tellJobNews: false)).filter { !$0.on }.map(\.kind) == [.jobNews])
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [
        (AlertKind.question, "tell_questions"), (.jobTrouble, "tell_job_trouble"),
        (.jobNews, "tell_job_news"), (.longAnswer, "tell_long_answers"),
    ])
func aSwitchIsSentAloneWithTheMark(_ kind: AlertKind, _ field: String) async {
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetNotificationsPresses(acts: rig.runner, alerting: nil)
    async let flipped: Void = presses.tell(
        kind, false, shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("settings.set"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params[field] == .bool(false) && params["rev"] == .string("made-up-rev"))
    #expect(params.keys.filter { $0.hasPrefix("tell_") } == [field])
    let done = SettingsSetReturns(
        settings: settings(tellJobNews: true), atPos: 4)
    await farEnd.write(resultLine(callNumber(line), done))
    await flipped
    #expect(presses.telling?.state == .done)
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
    let presses = SetNotificationsPresses(acts: nil, alerting: nil)
    await presses.thisMac(true)
    let shown = page(switches: switches, presses: presses)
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
        loader: LoaderRig().loader, notifier: notifier, switches: switches, settings: { .loading },
        ids: CountingIds(), open: { _ in })
    let presses = SetNotificationsPresses(acts: nil, alerting: alerting)
    async let pressed: Void = presses.thisMac(true)
    for _ in 0..<1000 where await !notifier.asked {
        try? await Task.sleep(for: .milliseconds(5))
    }
    #expect(
        page(switches: switches, presses: presses).note
            == SetNotificationsWords.asking)
    await notifier.answer(.allowed)
    await pressed
    let shown = page(switches: switches, presses: presses)
    #expect(shown.thisMac)
    #expect(shown.note == nil)
}
