// The bands across the top of a shell's page, drawn from the core's list, in
// the canvas's words where the canvas draws the case. Each band's control is
// handed in by the shell, moves the shell to a page, or, on the band of the
// model on this Mac, runs the step that starts it again.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the bands' controls do that the shell itself must do.
struct BandActions {
    /// Runs `service_start`, from the reader's band.
    let startService: @MainActor () -> Void
    /// Leaves the trial copy for the owner's own shell. Nil in the trial
    /// app, which has no shell of the owner's to go back to.
    let backToMine: (@MainActor () -> Void)?
    /// Tries the owner's service again at once.
    let tryAgain: @MainActor () -> Void
}

/// The bands over the page, top first.
struct ShellBands: View {
    let bands: [ShellBand]
    let zone: DrawingZone
    let navigation: Navigation
    let actions: BandActions
    /// Whether the gate opens a route: a control that leads to one it
    /// refuses is not drawn.
    let opens: (Route) -> Bool
    /// The app's step runner, nil in a picture, and the source the shell is
    /// drawn from, for "Start it again".
    let steps: StepRunner?
    let stepSource: StepSource
    /// The acts of the source, nil on the reader, and its store, for "Leave
    /// safe mode".
    let acts: ActRunner?
    let store: Store
    /// The service inside an installed app, for "Open System Settings".
    let installed: InstalledService?
    @State private var restart = ModelRestart()
    @State private var leave = SafeModeLeave()

    var body: some View {
        VStack(spacing: 0) {
            ForEach(Array(bands.enumerated()), id: \.offset) { _, band in
                bandView(band)
            }
        }
    }

    @ViewBuilder private func bandView(_ band: ShellBand) -> some View {
        switch band {
        case .turnedOff:
            Band(.down, band.words(in: zone)) {
                bandButton(InstalledServiceWords.openSettings) {
                    Task { await installed?.openSystemSettings() }
                }
            }
        case .doesNotStart:
            Band(.down, band.words(in: zone))
        case .reading:
            Band(.calm, band.words(in: zone)) { EmptyView() }
        case .safeMode:
            Band(.safe, band.words(in: zone)) {
                if opens(.leaveSafeMode) {
                    bandButton(ChatsInOrderWords.leaveSafeMode) {
                        Task { await leave.press(acts: acts, store: store, navigation: navigation) }
                    }
                    .disabled(leave.leaving)
                }
                TextLink(BandWords.whatHappened) { navigation.openTop(.notices) }
            }
        case .modelDown(let down):
            Band(.safe, band.words(in: zone)) {
                if down.ownersApp == nil {
                    bandButton(BandWords.startItAgain) {
                        Task { await restart.press(steps: steps, from: stepSource) }
                    }
                    .disabled(restart.starting)
                }
                if opens(.status) {
                    TextLink(BandWords.status) { navigation.openTop(.status) }
                }
            }
            if down.ownersApp == nil, let failed = restart.failed {
                didNotStart(failed)
            }
        case .reader:
            Band(.down, band.words(in: zone)) {
                // A press can start neither a service turned off in System
                // Settings nor a version that doesn't start.
                if !bands.contains(.turnedOff), !bands.contains(.doesNotStart) {
                    bandButton(BandWords.startLamplighter, action: actions.startService)
                }
            }
        case .trial:
            Band(.calm, band.words(in: zone)) {
                if let backToMine = actions.backToMine {
                    TextLink(BandWords.backToMine, action: backToMine)
                }
            }
        case .starting, .reconnecting, .catchingUp, .readAgain, .notKnown:
            Band(.calm, band.words(in: zone))
        }
    }

    /// The step's own failure, under the model's band: the agent may not
    /// be there yet, which is not the model being down.
    @ViewBuilder private func didNotStart(_ saying: StepSaying) -> some View {
        switch saying {
        case .words(let words): Band(.down, BandWords.didNotStart + " " + words)
        case .message(let text):
            Band(.down, BandWords.didNotStart) { RecordTextView(text, role: .note) }
        }
    }

    private func bandButton(_ words: AppWords, action: @escaping @MainActor () -> Void)
        -> some View
    {
        Button(action: action) { Text(verbatim: words.text) }
            .buttonStyle(.canvas(.ink, height: .small))
    }
}

/// The bands' words.
enum BandWords {
    static let whatHappened: AppWords = "What happened"
    static let startLamplighter: AppWords = "Start Lamplighter"
    static let backToMine: AppWords = "Back to mine"
    static let startItAgain: AppWords = "Start it again"
    static let status: AppWords = "Status"
    static let didNotStart: AppWords = "The model did not start."
}
