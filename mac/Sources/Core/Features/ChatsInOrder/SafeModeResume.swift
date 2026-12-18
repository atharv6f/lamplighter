// Leaving safe mode from the page that lists the waiting messages: "Run
// them" and "Set them aside" are one act, `service.resume`, pressed with the
// ids the page drew. Once the service has left safe mode, the page goes home.
// A refusal keeps the page, which then draws the list the store holds now.

import LinkRecords
import Observation

/// The act behind the page's two ways of leaving safe mode.
@MainActor @Observable public final class SafeModeResume {
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<ServiceResumeParams, ServiceResumeReturns>?
    /// Whether the last press set the messages aside, so only its button
    /// shows the act on its way. Nil before the first press.
    public private(set) var settingAside: Bool?
    @ObservationIgnored private let navigation: Navigation

    /// The page of the source whose act runner this is.
    public init(acts: ActRunner?, navigation: Navigation) {
        control = acts?.control(for: Calls.serviceResume)
        self.navigation = navigation
    }

    /// "Run them": every message drawn runs.
    public func runThem(_ page: SafeModeResumeState) async {
        settingAside = false
        await control?.press(page.runThem)
        goHomeIfLeft()
    }

    /// "Set them aside": every message drawn is set aside, and none runs.
    public func setThemAside(_ page: SafeModeResumeState) async {
        settingAside = true
        await control?.press(page.setThemAside)
        goHomeIfLeft()
    }

    /// The owner pressed the confirming control of the challenge's card.
    public func confirm() async {
        await control?.pressConfirming()
        goHomeIfLeft()
    }

    /// The owner pressed "Try again" on a press that had no answer.
    public func tryAgain() async {
        await control?.tryAgain()
        goHomeIfLeft()
    }

    /// "Stay in safe mode": home, still in safe mode, with nothing sent.
    public func stay() {
        control?.leave()
        navigation.openTop(.home)
    }

    /// Goes home once the service has taken the act. The safe mode band goes
    /// with the status the act changed. Home is a top page, so "Back" does
    /// not lead to a page of messages that are gone.
    private func goHomeIfLeft() {
        guard control?.result != nil else { return }
        navigation.openTop(.home)
    }
}
