// Uninstalling the installed app, and its move to the Applications folder: what
// is asked of macOS in which order, and what stays when a part does not work.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let app = "/Applications/Lamplighter.app"
private let front = app + "/Contents/Helpers/lamplighter"
private let notRunning =
    #"{"ok": true, "running": false, "heartbeat_at": "2026-12-09T22:10:00Z"}"#
private let works = #"{"ok": true}"#

@MainActor private final class UninstallRig {
    let settings = SettingsTable()
    let presence: ScriptedPresence
    let loginItem = LoginItemInMemory(.opens)
    let agent: AgentInMemory
    let place: PlaceInMemory
    let commands: ScriptedCommands
    let app: OwnersApp

    init(
        answers: [PresenceAnswer] = [], says: String = works, agent: AgentInMemory? = nil,
        place: PlaceInMemory = PlaceInMemory()
    ) {
        let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
        self.agent = agent ?? AgentInMemory(.on)
        self.place = place
        settings.set(.serviceRuns, to: true)
        settings.set(.showDeveloper, to: true)
        presence = ScriptedPresence(answers: answers)
        commands = ScriptedCommands(
            clock: clock,
            programs: [
                front: .exits(
                    code: says.hasPrefix(#"{"ok": true"#) ? 0 : 1, output: Array(says.utf8),
                    errorBytes: 0)
            ])
        let tree = MadeUpTree(
            userNumber: 501, home: "/Users/made-up", temporary: "/private/tmp/made-up")
        tree.add(
            PathFacts(
                path: front, kind: .file, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
        let built = BuiltWith(code: .app(CoreTests.app), appVersion: "1.5")
        app = OwnersApp(
            ports: AppPorts(
                transport: PipeTransport(listeningOn: []), clock: clock, ids: CountingIds(),
                log: LogList(), commands: commands, files: tree, presence: presence,
                signer: KeysInMemory(), events: HandFiredEvents(), settings: settings,
                notifier: NotificationList(),
                opener: OpenList(settingsFile: built.settingsFile(home: "/Users/made-up")),
                icons: IconList(), copies: CopyList(), documents: OpenedList(),
                loginItem: loginItem, anywhereKey: HandPressedKey(),
                installed: InstalledPorts(
                    number: 14, agent: self.agent, updater: nil, kept: KeptInMemory(),
                    place: place)),
            built: built)
    }

    /// The installed app always has it.
    var uninstalling: Uninstalling { app.uninstalling! }

    /// Opens the card, ticks it or not, and presses.
    func uninstall(everything: Bool) async {
        uninstalling.ask()
        uninstalling.deletesEverything = everything
        await uninstalling.confirm()
    }

    /// The words of each command that ran.
    func ran() async -> [[String]] { await commands.starts.map(\.command.arguments) }

    var failure: StepSaying? {
        if case .ended(let outcome) = uninstalling.stage { outcome.saying } else { nil }
    }
}

@MainActor @Test func uninstallingStopsTheServiceAndMovesTheAppAndDeletesNothing() async {
    let rig = UninstallRig()
    await rig.uninstall(everything: false)
    #expect(rig.uninstalling.stage == .ended(.done([:])))
    #expect(await rig.agent.state() == .off)
    #expect(!rig.settings.value(of: .serviceRuns))
    #expect(await rig.loginItem.state() == .doesNotOpen)
    #expect(await rig.place.moves == ["trash"])
    #expect(await rig.ran() == [])
    #expect(await rig.presence.reasons == [])
    #expect(rig.settings.value(of: .showDeveloper))
}

@MainActor @Test(arguments: [PresenceAnswer.confirmedByTouchID, .confirmedByPassword])
func deletingEverythingAsksWhoIsThereFirst(answer: PresenceAnswer) async {
    let rig = UninstallRig(answers: [answer])
    await rig.uninstall(everything: true)
    #expect(await rig.presence.reasons.count == 1)
    #expect(await rig.ran() == [["erase", "--delete-everything"]])
    #expect(await rig.place.moves == ["trash"])
    // The app's own switches are settings too.
    #expect(!rig.settings.value(of: .showDeveloper))
    #expect(rig.uninstalling.stage == .ended(.done([:])))
}

@MainActor @Test func anOwnerWhoSaysNoKeepsEverythingAndTheCard() async {
    let rig = UninstallRig(answers: [.cancelled])
    await rig.uninstall(everything: true)
    #expect(rig.uninstalling.stage == .asking)
    #expect(rig.uninstalling.deletesEverything)
    #expect(await rig.agent.state() == .on)
    #expect(await rig.ran() == [])
    #expect(await rig.place.moves == [])
}

@MainActor @Test func aMacThatCannotAskDeletesNothing() async {
    let rig = UninstallRig(answers: [.notPossible])
    await rig.uninstall(everything: true)
    #expect(rig.failure == .words(UninstallWords.cannotCheckOwner))
    #expect(await rig.agent.state() == .on)
    #expect(await rig.ran() == [])
}

@MainActor @Test func aServiceThatDoesNotStopKeepsTheOwnersThings() async {
    let rig = UninstallRig(
        answers: [.confirmedByTouchID], agent: AgentInMemory(.on, staysOn: true))
    await rig.uninstall(everything: true)
    #expect(rig.failure == .words(InstalledServiceWords.didNotStop))
    #expect(await rig.ran() == [])
    #expect(await rig.place.moves == [])
}

@MainActor @Test func aDeletingThatFailsSaysWhyAndKeepsTheAppToTryAgain() async {
    let rig = UninstallRig(
        answers: [.confirmedByTouchID, .confirmedByTouchID],
        says: #"{"ok": false, "reason": "keychain", "message": "The Keychain is locked."}"#)
    await rig.uninstall(everything: true)
    #expect(rig.failure == .message(RecordText("The Keychain is locked.")))
    #expect(await rig.place.moves == [])
    #expect(await rig.loginItem.state() == .opens)
    await rig.uninstall(everything: true)
    #expect(await rig.ran().count == 2)
}

@MainActor @Test func anAppThatStaysIsToBeDraggedByHand() async {
    let rig = UninstallRig(place: PlaceInMemory(works: false))
    await rig.uninstall(everything: false)
    #expect(rig.failure == .words(UninstallWords.notInTrash))
    #expect(await rig.agent.state() == .off)
}

@MainActor @Test func theTickIsOffEachTimeTheCardOpens() async {
    let rig = UninstallRig()
    rig.uninstalling.ask()
    rig.uninstalling.deletesEverything = true
    rig.uninstalling.cancel()
    #expect(rig.uninstalling.stage == .atRest)
    await rig.uninstalling.confirm()
    #expect(rig.uninstalling.stage == .atRest)
    rig.uninstalling.ask()
    #expect(!rig.uninstalling.deletesEverything)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func noReaderHoldsTheStoreUnlessTheAppStays(movesToTrash: Bool) async {
    let rig = UninstallRig(
        answers: [.confirmedByTouchID], says: notRunning,
        place: PlaceInMemory(works: movesToTrash))
    let watching = Task { await rig.app.watcher.run() }
    while rig.app.reader.state == .off, !Task.isCancelled { await Task.yield() }
    await rig.uninstall(everything: true)
    #expect(rig.app.reader.state == .off)
    if !movesToTrash {
        while rig.app.reader.state == .off, !Task.isCancelled { await Task.yield() }
    }
    watching.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReaderKeptOutDoesNotStart() async {
    let rig = UninstallRig(says: notRunning)
    await rig.app.watcher.keepReaderOut()
    let watching = Task { await rig.app.watcher.run() }
    while rig.app.watcher.state == .connecting, !Task.isCancelled { await Task.yield() }
    #expect(rig.app.reader.state == .off)
    watching.cancel()
}

@MainActor @Test func onlyAnInstalledAppDeletesEverything() {
    let clone = StepRunner(
        commandPath: "/made/up", checkoutFolder: "/made",
        commands: ScriptedCommands(clock: HandClock(startingAt: .now), programs: [:]),
        files: MadeUpTree(userNumber: 501, home: "/Users/made-up", temporary: "/tmp"),
        log: LogList(), notSetUp: { false })
    #expect(!clone.has(.erase))
    #expect(UninstallRig().app.steps.has(.erase))
}

@MainActor @Test func anAppInApplicationsHasNowhereToMove() {
    #expect(UninstallRig().app.movingIn == nil)
}

@MainActor @Test func anAppOutsideApplicationsMovesOnOnePress() async {
    let place = PlaceInMemory(inApplications: false, works: false)
    let rig = UninstallRig(place: place)
    guard let moving = rig.app.movingIn else {
        Issue.record("It does not ask to be moved.")
        return
    }
    await moving.move()
    #expect(moving.didNotMove)
    #expect(!moving.isMoving)
    await place.letMovesWork(true)
    await moving.move()
    #expect(!moving.didNotMove)
    #expect(await place.moves == ["applications", "applications"])
}
