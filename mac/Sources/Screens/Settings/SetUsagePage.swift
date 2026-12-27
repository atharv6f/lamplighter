// The usage page, "SetUsage" and "SetUsageLocal": today in two cards, the
// last days' bars, where today's money went by model, and the limits, each a
// field that is empty until the owner sets one. With only the model on this
// Mac the spend card is "No price" and the money is taken out. What a change
// comes back with stands under the limit that was changed.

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
                facts: context.source.store.facts, zone: context.zone))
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
                UsageLimitGroups(read: read, presses: presses, zone: context.zone)
            }
        }
        .holdingRead(Calls.usageGet, UsageGetParams(), in: loader)
        .onDisappear { presses.limits?.leave() }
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
                Phrase(meter.of, .usageOf)
            }
            if let nearing = meter.nearing {
                ProgressBar(nearing.share)
                Phrase(nearing.resets, .usageNote)
            }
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

/// The limits on a day and on one run, a field for each.
private struct UsageLimitGroups: View {
    let read: SetUsageRead
    let presses: SetUsagePresses
    let zone: DrawingZone

    var body: some View {
        group(SetUsageWords.dayLimits, read.limits.day)
        group(SetUsageWords.runLimits, read.limits.run)
        if case .disabled(let state) = read.limits.change {
            Phrase(state.controlsOffWords, .note)
        }
    }

    private func group(_ label: AppWords, _ rows: [SetUsageLimitRow]) -> some View {
        SettingsGroup(label) {
            ForEach(rows, id: \.limit) { row in
                UsageLimitRow(row: row, read: read, presses: presses, zone: zone)
            }
        }
    }
}

/// One limit: its name and its field. What is typed is sent on Return, or
/// when the owner goes on to something else, as in macOS's own settings.
private struct UsageLimitRow: View {
    let row: SetUsageLimitRow
    let read: SetUsageRead
    let presses: SetUsagePresses
    let zone: DrawingZone
    @State private var typed = ""
    @State private var notAValue = false
    /// What was sent last, which leaving the field does not send again.
    @State private var sent: String?
    @FocusState private var typing: Bool

    var body: some View {
        SettingsRow(
            title: { Phrase(SetUsageWords.name(row.limit), .itemTitle) },
            detail: {
                if notAValue {
                    Phrase(SetUsageWords.notAValue(row.limit), .itemDetail)
                } else if let detail = SetUsageWords.detail(row.limit) {
                    Phrase(detail, .itemDetail)
                }
                if presses.pressedLast == row.limit, let control = presses.limits {
                    SettingsActAfter(control: control, zone: zone) { await control.confirm() }
                }
            },
            control: {
                if row.limit == .dayCost {
                    // The one limit most often changed, so its field takes
                    // the keys as the page opens.
                    field.takesTheKeysAsItOpens()
                } else {
                    field
                }
            })
    }

    private var field: some View {
        TextField(text: $typed, prompt: Text(verbatim: SetUsageWords.noLimit.text)) {
            Text(verbatim: SetUsageWords.name(row.limit).text)
        }
        // A plain field on the Mac does not take its name from the label
        // view, so VoiceOver would call every one of these "No limit".
        .accessibilityLabel(Text(verbatim: SetUsageWords.nameSaid(row.limit).text))
        .fieldLook()
        .frame(width: 96)
        .multilineTextAlignment(.trailing)
        .disabled(!read.limits.change.sends)
        .focused($typing)
        .onAppear { typed = row.shown }
        .onChange(of: row.shown) {
            typed = row.shown
            sent = nil
        }
        .onChange(of: typed) { notAValue = false }
        .onChange(of: typing) { if !typing, typed != sent { send() } }
        .onSubmit { send() }
    }

    private func send() {
        guard typed != row.shown else { return }
        switch SetUsageTyped(typed, for: row.limit) {
        case .noLimit: set(nil)
        case .value(let value): set(value)
        case .notAValue: notAValue = true
        }
    }

    private func set(_ value: Int?) {
        // As the field will show it once the change is read back.
        typed = SetUsageTyped.shown(value, for: row.limit)
        sent = typed
        Task { await presses.set(row.limit, to: value, over: read) }
    }
}
