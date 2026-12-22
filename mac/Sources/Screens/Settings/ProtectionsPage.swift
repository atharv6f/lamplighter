// "How you are protected" and "What this does not stop", both drawn from
// `protection.list`: the walls and nets in the service's words with each
// net's rate, a drill the owner starts and watches, the page of limits, the
// owner-only row with the Touch ID sentence only while the confirmation is
// a signature, and the row that opens the signed confirmation's set-up.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "How you are protected".
struct ProtectionsPage: View {
    let context: ScreenContext
    @State private var presses: ProtectionsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsProtections) { _, _, context in
        AnyView(ProtectionsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: ProtectionsPresses(acts: context.acts))
    }

    var body: some View {
        let source = context.source
        let state = protectionsState(
            ProtectionsInputs(
                state: context.state,
                protections: source.loader.state(Calls.protectionList, ProtectionListParams()),
                facts: source.store.facts, operations: source.store.operations,
                limitsOpens: context.opens(.settings(.limits)),
                signedSetUpOpens: context.opens(.settings(.signedConfirmation))),
            presses: presses)
        PlacePage(
            ProtectionsWords.title,
            back: { SettingsBack(page: .protections, navigation: context.navigation) },
            lead: { Phrase(ProtectionsWords.intro, .lead) }
        ) {
            switch state.shown {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task {
                        await source.loader.tryAgain(Calls.protectionList, ProtectionListParams())
                    }
                }
            case .listed(let listed):
                ProtectionsLists(listed: listed)
                ProtectionsDrillGroup(drill: state.drill, presses: presses, zone: context.zone)
                ProtectionsLimitsGroup(state: state, listed: listed, context: context)
            }
        }
        .holdingRead(Calls.protectionList, ProtectionListParams(), in: source.loader)
        .onDisappear { presses.drill?.leave() }
    }
}

/// The walls, then the nets with their rates.
private struct ProtectionsLists: View {
    let listed: ProtectionsListed

    var body: some View {
        RowGroup(ProtectionsWords.walls) {
            ForEach(listed.walls.indices, id: \.self) { index in
                ListRow(title: {
                    MarkedTextView(
                        listed.walls[index], role: .itemTitle,
                        outsideLabel: ShellWords.fromOutside)
                })
            }
        }
        RowGroup(ProtectionsWords.nets) {
            ForEach(listed.nets.indices, id: \.self) { index in
                let net = listed.nets[index]
                ListRow(
                    title: {
                        MarkedTextView(
                            net.line, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
                    },
                    trailing: { rate(net.rate) })
            }
        }
    }

    @ViewBuilder private func rate(_ rate: ProtectionsRate) -> some View {
        switch rate {
        case .notMeasured: Phrase(ProtectionsWords.notMeasured, .said)
        case .caught(let share, let on):
            VStack(alignment: .trailing, spacing: Space.inControl) {
                Phrase(ProtectionsWords.caught(share), .said)
                if let on { SettingsShown(on, role: .note) }
            }
        }
    }
}

/// "A drill": "Run a drill", and the drill this page started.
private struct ProtectionsDrillGroup: View {
    let drill: ProtectionsDrill
    let presses: ProtectionsPresses
    let zone: DrawingZone

    var body: some View {
        RowGroup(ProtectionsWords.aDrill) {
            ListRow(
                title: { Phrase(ProtectionsWords.watchThemHold, .itemTitle) },
                detail: { Phrase(ProtectionsWords.drillDetail, .itemDetail) },
                trailing: {
                    if drill.start.drawn {
                        ActButton(
                            ProtectionsWords.runDrill, kind: .line, height: .small,
                            state: drill.act.button
                        ) { Task { await presses.startDrill() } }
                        .disabled(!drill.start.sends || drill.running)
                    }
                })
            if let work = drill.work {
                ProtectionsDrillRow(work: work)
            }
        }
        if let control = presses.drill {
            SettingsActAfter(
                control: control, zone: zone, confirm: { await presses.confirm() },
                pressAgain: { await presses.startDrill() })
        }
    }
}

/// The drill this page started: its progress, then what it showed.
private struct ProtectionsDrillRow: View {
    let work: SettingsWork<DrillResult>

    var body: some View {
        switch work {
        case .running(let part, _):
            ListRow(
                title: { Phrase(ProtectionsWords.drilling, .itemTitle) },
                detail: { ProgressBar(part ?? 0) })
        case .done(let result):
            ListRow(
                title: { Phrase(ProtectionsWords.drillEnded(result), .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        ForEach(result.lines.indices, id: \.self) { index in
                            MarkedTextView(
                                result.lines[index], role: .itemDetail,
                                outsideLabel: ShellWords.fromOutside)
                        }
                    }
                },
                trailing: {
                    if result.stopped == result.attempts {
                        Outcome(.pass, ProtectionsWords.held)
                    }
                })
        case .failed, .stopped, .notReadable:
            ListRow(title: { Phrase(ProtectionsWords.drillFailed, .itemTitle) })
        }
    }
}

/// "Its limits": the page of limits, the owner-only row, and the signed
/// confirmation's row.
private struct ProtectionsLimitsGroup: View {
    let state: ProtectionsState
    let listed: ProtectionsListed
    let context: ScreenContext

    var body: some View {
        RowGroup(ProtectionsWords.itsLimits) {
            if state.limits {
                GoRow(ProtectionsWords.doesNotStop, detail: ProtectionsWords.doesNotStopDetail) {
                    context.navigation.open(.settings(.limits))
                }
            }
            ListRow(
                title: { Phrase(ProtectionsWords.onlyYou, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.related) {
                        ForEach(listed.onlyYou, id: \.self) { Phrase($0, .itemDetail) }
                    }
                })
            let signed = listed.signed ? ProtectionsWords.signedOn : ProtectionsWords.signedOff
            if state.signedSetUp {
                GoRow(ProtectionsWords.signed, detail: signed) {
                    context.navigation.open(.settings(.signedConfirmation))
                }
            } else {
                ListRow(
                    title: { Phrase(ProtectionsWords.signed, .itemTitle) },
                    detail: { Phrase(signed, .itemDetail) })
            }
        }
    }
}

/// "What this does not stop": the threat model's own list, entry by entry.
struct LimitsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .settingsLimits) { _, _, context in
        AnyView(LimitsPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            LimitsWords.title,
            back: { SettingsBack(page: .limits, navigation: context.navigation) },
            lead: { Phrase(LimitsWords.intro, .lead) }
        ) {
            switch limitsState(loader.state(Calls.protectionList, ProtectionListParams())) {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.protectionList, ProtectionListParams()) }
                }
            case .listed(let entries):
                RowList {
                    ForEach(entries.indices, id: \.self) { index in
                        // Plain text, not selectable: a selectable text
                        // reads to VoiceOver as a box that can be typed in.
                        ListRow(title: {
                            MarkedTextView(
                                inRow: entries[index], role: .itemTitle,
                                outsideLabel: ShellWords.fromOutside)
                        })
                    }
                }
            }
        }
        .holdingRead(Calls.protectionList, ProtectionListParams(), in: loader)
    }
}
