// What the owner presses on the developer settings page: the app's switch
// for Developer in the side menu, a new port for the trace viewer, and the
// two things the page opens outside the app.

import LinkRecords
import Observation
import Ports

/// The developer page's presses, kept while the page is open.
@MainActor @Observable public final class SetDeveloperPresses {
    /// What the owner typed in the port's field, before it is sent.
    public var typedPort = ""
    /// What came of the last press that opened something.
    public private(set) var lastOpening: Opening?
    /// The act that sets the port. None on a source that takes no act.
    public let port: ActControl<SettingsSetParams, SettingsSetReturns>?
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private let opener: (any Opener)?

    /// The presses of a page drawn from a source with this act runner. With
    /// no opener, as in the trial app and in pictures, nothing opens.
    public init(acts: ActRunner?, switches: AppSwitches, opener: (any Opener)?) {
        port = acts?.control(for: Calls.settingsSet)
        self.switches = switches
        self.opener = opener
    }

    /// The owner flipped "Show Developer in the side menu". It changes
    /// nothing in the service.
    public func showDeveloper(_ on: Bool) {
        switches.set(.showDeveloper, to: on)
    }

    /// The owner sent the port typed, with the settings' mark as the page
    /// drew it. A port that is not a whole number from 1 to 65,535 is not
    /// sent. The field empties once the service took it.
    public func sendPort(shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool) async {
        guard let port, let typed = SetDeveloperPort.port(typedPort) else { return }
        await port.press(
            SettingsSetParams(tracePort: typed, rev: shownRev), stillAsShown: stillAsShown)
        if port.state == .done {
            typedPort = ""
        }
    }

    /// Whether the page can open anything outside the app.
    public var canOpen: Bool { opener != nil }

    /// The owner pressed "Open Phoenix".
    public func openViewer(_ address: TraceAddress) async {
        guard let opener else { return }
        lastOpening = await opener.open(address)
    }

    /// The owner pressed "Show in Finder".
    public func showSettingsFile() async {
        guard let opener else { return }
        lastOpening = await opener.showSettingsFile()
    }
}
