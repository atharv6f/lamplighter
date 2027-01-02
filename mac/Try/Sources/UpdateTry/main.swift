// Temporary: an app that updates itself again and again, with the real parts.
import AppKit
import AppUpdating
@testable import Core
import Foundation
import MacAdapters
import Ports

let number = Int(Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "") ?? 0

func say(_ text: String) {
    let file = URL.homeDirectory.appending(path: "update-try.log")
    let line = "\(Date().formatted(.iso8601)) \(number) \(text)\n"
    if !FileManager.default.fileExists(atPath: file.path) {
        FileManager.default.createFile(atPath: file.path, contents: nil)
    }
    if let handle = try? FileHandle(forWritingTo: file) {
        _ = try? handle.seekToEnd()
        try? handle.write(contentsOf: Data(line.utf8))
        try? handle.close()
    }
}

@MainActor final class Delegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ note: Notification) {
        Task { await go() }
    }

    func go() async {
        say("opened")
        let agent = AgentInApp(
            plistName: "io.github.atharv6f.lamplighter.service.plist", version: number)
        let settings = DefaultsSettings(suite: nil)
        let clock = SystemClock()
        let service = InstalledService(agent: agent, settings: settings, clock: clock)
        say("agent before \(await agent.state())")
        // The try before this one took the agent out behind macOS's back.
        if number == 9 { _ = await agent.turnOff() }
        await service.look()
        say("agent after \(await agent.state())")
        let kept = KeptVersionOnDisk(number: number)
        let updates = AppUpdates(
            number: number, updater: SparkleUpdater.ofThisApp(), kept: kept, service: service,
            switches: AppSwitches(settings: settings), clock: clock,
            moment: {
                UpdateMoment(
                    awaySeconds: 9999, working: false, hasUnsent: false, nextJobSeconds: nil)
            })
        await updates.seeWhetherThisVersionWorks()
        say("works: \(await kept.record()) went back \(updates.wentBack) \(updates.cannotGoBack)")
        await updates.look()
        for _ in 0..<5 where updates.stage == .didNotLook {
            say("did not look")
            try? await Task.sleep(for: .seconds(5))
            await updates.look()
        }
        say("look \(updates.stage)")
        await updates.installNow()
        say("still here \(updates.stage), agent \(await agent.state())")
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = Delegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
