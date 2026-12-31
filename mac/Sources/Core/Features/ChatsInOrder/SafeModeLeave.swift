// "Leave safe mode" on the band. With messages kept, it opens the page that
// lists them, since running or setting them aside is the owner's choice. With
// none kept there is nothing to choose, so the press itself leaves.

import LinkRecords
import Observation

/// The press of the band of safe mode.
@MainActor @Observable public final class SafeModeLeave {
    /// Whether a press is leaving safe mode now.
    public private(set) var leaving = false

    /// Nothing pressed yet.
    public init() {}

    /// Leaves safe mode when the status says that no message is kept, and
    /// opens the page otherwise. The act says that no message was seen, so
    /// the service refuses it when one came in since. The page is opened then
    /// too, and after any other press that didn't leave: it says how things
    /// are now, and offers the act again.
    public func press(acts: ActRunner?, store: Store, navigation: Navigation) async {
        guard !leaving else { return }
        guard let acts, store.status?.safeMode?.keptMessages == 0 else {
            navigation.openTop(.leaveSafeMode)
            return
        }
        leaving = true
        defer { leaving = false }
        let control = acts.control(for: Calls.serviceResume)
        await control.press(ServiceResumeParams(setAside: [], seen: []))
        guard control.result == nil else { return }
        // The page has an act of its own, so this one isn't sent again.
        control.leave()
        navigation.openTop(.leaveSafeMode)
    }
}
