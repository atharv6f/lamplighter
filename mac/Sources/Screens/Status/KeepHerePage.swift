// "Work offline": the switch with since when, the card of the
// service's challenge when switching off, what it holds while on, and the
// work held now, each row opening its chat or its job. The page holds
// `privacy.keep_here`; the switch shows the service's answer, never a guess,
// so it moves once the service says it did.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The keep-here page.
struct KeepHerePage: View {
    let context: ScreenContext
    @State private var keepSwitch: KeepHereSwitch

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .keepHere) { _, _, context in
        AnyView(KeepHerePage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // The main source's switch is the app's, shared with the menu bar's
        // panel; another source's is made here, so the first frame has its
        // act. SwiftUI keeps the first.
        _keepSwitch = State(
            initialValue: context.keepHere
                ?? KeepHereSwitch(acts: context.acts, loader: context.source.loader))
    }

    var body: some View {
        let navigation = context.navigation
        let read = context.source.loader.state(Calls.privacyKeepHere, PrivacyKeepHereParams())
        PlacePage(
            KeepHereWords.title, width: .settings,
            back: {
                // Named for the page it came from: the status page, or the
                // settings page it was opened from, as Privacy.
                BackLink(navigation.settingsOpenedFrom?.entry.words ?? StatusWords.status) {
                    // The page it came from, or the status page anew when
                    // this one was opened some other way.
                    if navigation.canGoBack {
                        navigation.back()
                    } else {
                        navigation.openTop(.status)
                    }
                }
            },
            lead: { Phrase(KeepHereWords.lead, .lead) }
        ) {
            switch read {
            case .loaded(let answer):
                KeepHereContent(
                    state: keepHereState(
                        answer, sessions: context.source.store.sessions, now: context.now(),
                        zone: context.zone),
                    keepSwitch: keepSwitch, context: context
                )
                .onChange(of: answer.heldHash) { keepSwitch.heldChanged() }
            case .failed:
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(ReadWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                        Task {
                            await context.source.loader.tryAgain(
                                Calls.privacyKeepHere, PrivacyKeepHereParams())
                        }
                    }
                }
            case .notAsked, .loading:
                EmptyView()
            }
        }
        .holdingRead(Calls.privacyKeepHere, PrivacyKeepHereParams(), in: context.source.loader)
    }
}

/// The page once the service's answer is held.
private struct KeepHereContent: View {
    let state: KeepHereState
    let keepSwitch: KeepHereSwitch
    let context: ScreenContext

    var body: some View {
        SettingsCard {
            SettingsRow(
                title: { Phrase(KeepHereWords.title, .settingName) },
                detail: { Phrase(state.line, .note) },
                control: {
                    Toggle(isOn: switchedTo) { Text(verbatim: KeepHereWords.title.text) }
                        .toggleStyle(.canvasSwitch)
                        .disabled(!(keepSwitch.control?.state.isAtAnEnd ?? false))
                })
        }
        if let control = keepSwitch.control {
            KeepHereAfter(keepSwitch: keepSwitch, control: control, zone: context.zone)
        }
        RowGroup(KeepHereWords.whileOn) {
            ForEach(KeepHereWords.holds.indices, id: \.self) { index in
                ListRow(
                    title: { Phrase(KeepHereWords.holds[index].title, .settingName) },
                    detail: { Phrase(KeepHereWords.holds[index].detail, .note) })
            }
        }
        if !state.held.isEmpty {
            RowGroup(KeepHereWords.heldNow) {
                ForEach(state.held.indices, id: \.self) { index in
                    HeldWorkRow(row: state.held[index], context: context)
                }
            }
        }
    }

    /// The switch shows what the service said. A press sends the act, and
    /// the switch moves once the answer is read again.
    private var switchedTo: Binding<Bool> {
        Binding(
            get: { state.on },
            set: { on in
                Task {
                    if on {
                        await keepSwitch.turnOn()
                    } else {
                        await keepSwitch.turnOff()
                    }
                }
            })
    }
}

/// Under the switch, here or on the status page: the card of the service's
/// challenge, and the lines after the act with the presses they offer.
struct KeepHereAfter: View {
    let keepSwitch: KeepHereSwitch
    let control: ActControl<PrivacySetKeepHereParams, PrivacySetKeepHereReturns>
    let zone: DrawingZone

    var body: some View {
        if let card = control.card {
            // The switch is drawn near the foot of the status page, so its
            // card could open below the window's edge.
            ChallengeCardView(
                card: card, state: control.state, zone: zone,
                confirm: { Task { await keepSwitch.confirm() } }, cancel: { control.cancel() }
            )
            .comesIntoViewAsItOpens()
        }
        if let after = actAfter(
            control.state, canTryAgain: control.canTryAgain,
            proofNotPossible: control.proofNotPossible)
        {
            // After a refusal the owner presses the switch again.
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { await control.tryAgain() }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
            .comesIntoViewAsItOpens()
        }
    }
}

/// A piece of held work: its chat or its job, what it wants, when a job's
/// catch-up time ends, and "Held", the row opening its page where the gate
/// opens it.
private struct HeldWorkRow: View {
    let row: HeldRow
    let context: ScreenContext

    var body: some View {
        if let route = row.opens, context.opens(route) {
            Button(action: { context.navigation.open(route) }) {
                HStack(spacing: Space.inCard) {
                    words
                    Outcome(.idle, KeepHereWords.held)
                    Chevron()
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
        } else {
            HStack(spacing: Space.inCard) {
                words
                Outcome(.idle, KeepHereWords.held)
            }
        }
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            switch row.name {
            case .chat(.named(let name)): RecordTextView(name, role: .settingName)
            case .chat(.firstWords(let words)):
                MarkedTextView(
                    inRow: words, role: .settingName, outsideLabel: ShellWords.fromOutside)
            case .chat(.unnamed): Phrase(ShellWords.unnamedChat, .settingName)
            case .job(let name, let when):
                HStack(spacing: 0) {
                    RecordTextView(name, role: .settingName)
                    Phrase(", " + when, .settingName)
                }
            case nil: EmptyView()
            }
            MarkedTextView(row.wants, role: .note, outsideLabel: ShellWords.fromOutside)
            if let lapses = row.lapses { Phrase(lapses, .note) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
