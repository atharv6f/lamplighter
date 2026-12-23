// The usage page, "SetUsage" and "SetUsageLocal": today against the caps in
// two cards, the last days' bars, where today's money went by model, and
// the limits, each changed in place. With only the model on this Mac the
// spend card is "No price" and the money is taken out. A change that raises
// a cap comes back with the service's card, and a refusal with its line,
// under the limit that was changed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The usage page.
struct SetUsagePage: View {
    let context: ScreenContext
    @State private var presses: SetUsagePresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsUsage) { _, _, context in
        AnyView(SetUsagePage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: SetUsagePresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let state = setUsageState(
            SetUsageInputs(
                state: context.state, usage: loader.state(Calls.usageGet, UsageGetParams()),
                models: loader.state(Calls.modelList, ModelListParams()),
                facts: context.source.store.facts, zone: context.zone),
            presses: presses)
        PlacePage(SetUsageWords.title) {
            switch state.shown {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.usageGet, UsageGetParams()) }
                }
            case .read(let read):
                UsageMeters(read: read)
                if !read.week.isEmpty {
                    UsageWeek(read: read)
                }
                if let spend = read.spend, !read.byModel.isEmpty {
                    UsageByModel(read: read, spent: spend.count)
                }
                UsageLimits(
                    limits: read.limits, local: state.local, presses: presses,
                    zone: context.zone)
            }
        }
        .holdingRead(Calls.usageGet, UsageGetParams(), in: loader)
        .onDisappear { presses.caps?.leave() }
    }
}

extension TextRole {
    /// A count in a usage card: "$0.40", "14".
    fileprivate static let usageFigure = TextRole(.pageTitle, Palette.ink, oneLine: true)
    /// What a count is "of", beside it.
    fileprivate static let usageOf = TextRole(.body, Palette.ink3)
    /// The note under a card's bar.
    fileprivate static let usageNote = TextRole(.small, Palette.ink3)
    /// A bar's value and day.
    fileprivate static let usageBar = TextRole(.small, Palette.ink3, oneLine: true)
    /// Today's bar's value and day.
    fileprivate static let usageBarToday = TextRole(.small, Palette.ink, oneLine: true)
}

/// A soft card of the usage page's top row.
private struct UsageCard<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) { content }
            .padding(
                EdgeInsets(
                    top: Space.inCard, leading: Space.inCard, bottom: Space.inCard,
                    trailing: Space.inCard)
            )
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
    }
}

/// Today's spend and runs side by side, or the runs and "No price".
private struct UsageMeters: View {
    let read: SetUsageRead

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(alignment: .top, spacing: Space.inCard) {
                if let spend = read.spend {
                    meter(spend)
                    meter(read.runs)
                } else {
                    meter(read.runs)
                    UsageCard {
                        Phrase(SetUsageWords.noPrice, .usageFigure)
                        Phrase(SetUsageWords.noPriceDetail, .usageNote)
                    }
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            if let unpriced = read.unpricedToday {
                Phrase(unpriced, .note)
            }
        }
    }

    private func meter(_ meter: SetUsageMeter) -> some View {
        UsageCard {
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                Phrase(meter.count, .usageFigure)
                Phrase(meter.ofCap, .usageOf)
            }
            ProgressBar(meter.share)
            Phrase(meter.resets, .usageNote)
        }
    }
}

/// The last days' bars, today last and dark.
private struct UsageWeek: View {
    let read: SetUsageRead

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack {
                Phrase(SetUsageWords.lastDays, .label)
                Spacer()
                Phrase(read.weekTotal, .groupNote)
            }
            HStack(alignment: .bottom, spacing: Space.blocks) {
                ForEach(read.week.indices, id: \.self) { index in
                    bar(read.week[index])
                }
            }
            .padding(
                EdgeInsets(
                    top: Space.inCard, leading: Space.inCard, bottom: Space.inCard,
                    trailing: Space.inCard)
            )
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
        }
    }

    /// One day: its value, its bar, and its name, at the foot of a column
    /// as tall as the canvas's.
    private func bar(_ day: SetUsageDay) -> some View {
        let role: TextRole = day.isToday ? .usageBarToday : .usageBar
        return VStack(spacing: Space.related) {
            Spacer(minLength: 0)
            Phrase(day.cost, role)
            RoundedRectangle(cornerRadius: Radius.small)
                .fill(day.isToday ? Palette.ink : Palette.soft)
                // The tallest bar leaves room in the column for its two
                // labels; a bar never vanishes, so a day of no spend shows.
                .frame(maxWidth: 44)
                .frame(height: max(3, day.height * 64))
            SettingsShown(day.label, role: role)
        }
        .frame(maxWidth: .infinity)
        .frame(height: 112)
    }
}

/// Where today's money went, model by model, and how many runs moved up.
private struct UsageByModel: View {
    let read: SetUsageRead
    let spent: AppWords

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            RowGroup(SetUsageWords.whereItWent(spent)) {
                ForEach(read.byModel.indices, id: \.self) { index in
                    let row = read.byModel[index]
                    ListRow(
                        title: { RecordTextView(row.model, role: .itemTitle) },
                        trailing: { Phrase(row.cost, .said) })
                }
            }
            if let moved = read.movedUp {
                Phrase(moved, .note)
            }
        }
    }
}

/// The limits, each changed in place, and the card of a change the
/// service asks to confirm.
private struct UsageLimits: View {
    let limits: SetUsageLimits
    let local: Bool
    let presses: SetUsagePresses
    let zone: DrawingZone
    @State private var dayCost = ""
    @State private var dayRuns = ""
    @State private var editingRun = false
    @State private var run = UsageRunForm()

    var body: some View {
        SettingsGroup(
            SetUsageWords.limits, note: local ? SetUsageWords.localNote : SetUsageWords.note
        ) {
            if let cost = limits.dayCost {
                SettingsRow(
                    title: { Phrase(SetUsageWords.spendInADay, .itemTitle) },
                    detail: { cameBack(for: .dayCost) },
                    control: {
                        // The day's spend is the cap most often changed, so its
                        // field takes the keys as the page opens.
                        field(SetUsageWords.spendInADay, text: $dayCost, shown: cost) { typed in
                            guard let cap = SetUsageTyped.dollars(typed) else { return nil }
                            return { await presses.setDayCost(cap) }
                        }
                        .takesTheKeysAsItOpens()
                    })
            }
            SettingsRow(
                title: { Phrase(SetUsageWords.runsInADay, .itemTitle) },
                detail: { cameBack(for: .dayRuns) },
                control: {
                    field(SetUsageWords.runsInADay, text: $dayRuns, shown: limits.dayRuns) {
                        typed in
                        guard let cap = SetUsageTyped.count(typed) else { return nil }
                        return { await presses.setDayRuns(cap) }
                    }
                })
            SettingsRow(
                title: { Phrase(SetUsageWords.oneRun, .itemTitle) },
                detail: {
                    if editingRun {
                        UsageRunFields(form: $run) { limits in
                            editingRun = false
                            Task { await presses.setRunLimits(limits) }
                        }
                    } else {
                        Phrase(limits.oneRun, .itemDetail)
                    }
                    cameBack(for: .oneRun)
                },
                control: {
                    if limits.change.drawn, !editingRun {
                        TextLink(SetUsageWords.change) {
                            run = UsageRunForm(limits.runLimits)
                            editingRun = true
                        }
                        .disabled(!limits.change.sends)
                    }
                })
        }
        if case .disabled(let state) = limits.change {
            Phrase(state.controlsOffWords, .note)
        }
    }

    /// What came back from the last change, under the limit it changed: the
    /// card of a raise to confirm, or why the change was refused.
    @ViewBuilder private func cameBack(for limit: SetUsageLimit) -> some View {
        if presses.pressedLast == limit, let control = presses.caps {
            SettingsActAfter(
                control: control, zone: zone, confirm: { await presses.confirm() })
        }
    }

    /// A cap's field: it shows the cap as it stands, and sends what was
    /// typed when the owner presses Return and it reads as a value.
    private func field(
        _ name: AppWords, text: Binding<String>, shown: AppWords,
        send: @escaping (String) -> (@MainActor () async -> Void)?
    ) -> some View {
        TextField(name.text, text: text)
            .fieldLook()
            .frame(width: 96)
            .multilineTextAlignment(.trailing)
            .disabled(!limits.change.sends)
            .onAppear { text.wrappedValue = shown.text }
            .onChange(of: shown) { text.wrappedValue = shown.text }
            .onSubmit {
                guard let press = send(text.wrappedValue) else {
                    text.wrappedValue = shown.text
                    return
                }
                Task { await press() }
            }
    }
}

/// What the owner types into one run's limits.
private struct UsageRunForm {
    var steps = ""
    var minutes = ""
    var tokens = ""
    var dollars = ""

    init() {}

    /// The form, filled with the limits as they stand.
    init(_ limits: RunLimits) {
        steps = "\(limits.steps)"
        minutes = "\(limits.seconds / 60)"
        tokens = "\(limits.tokens)"
        // Dollars as the field reads them back: "1.0", "0.05".
        dollars = String(Double(limits.cost) / 1_000_000)
    }

    /// The limits typed, when each field reads as a value.
    var limits: RunLimits? {
        SetUsageTyped.runLimits(steps: steps, minutes: minutes, tokens: tokens, cost: dollars)
    }
}

/// One run's four fields and "Save". With only the model on this Mac the
/// money field is still there, since the limit is still in the settings.
private struct UsageRunFields: View {
    @Binding var form: UsageRunForm
    let save: (RunLimits) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                labelled(SetUsageWords.steps, $form.steps)
                labelled(SetUsageWords.minutes, $form.minutes)
                labelled(SetUsageWords.tokens, $form.tokens)
                labelled(SetUsageWords.dollars, $form.dollars)
            }
            if form.limits == nil {
                Phrase(SetUsageWords.notAValue, .note)
            }
            Button(SetUsageWords.save.text) {
                if let limits = form.limits { save(limits) }
            }
            .buttonStyle(.canvas(.ink, height: .small))
            .disabled(form.limits == nil)
        }
        .padding(.top, Space.related)
    }

    private func labelled(_ name: AppWords, _ text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(name, .detailName)
            TextField(name.text, text: text).fieldLook()
        }
    }
}
